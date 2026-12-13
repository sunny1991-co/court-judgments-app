"""Incremental public-law archive. No auth/captcha bypass; HTTPS only.
Archive PDFs contain the government pages and a separate original research note.
Keep a version history, not a claim of a consolidated/current law.
"""
import hashlib
import json
import re
import ssl
import subprocess
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlsplit, urljoin, urlunsplit
from urllib.error import URLError
from urllib.request import Request, build_opener, HTTPRedirectHandler, HTTPSHandler

import fitz
from pipeline import indiacode_catalogue as ic
from pipeline.tls_repair import repaired_context
from collector.indiacode import parse_browse, parse_act, collection_matches, year_of

ROOT = Path(__file__).resolve().parents[1]
WWW = ROOT / "android/app/src/main/assets/www"
REPO = "sunny1991-co/court-judgments-app"
OLD = "https://www.indiacode.nic.in/"
HOSTS = {"indiacode.gov.in", "www.indiacode.nic.in", "upload.indiacode.nic.in",
         "egazette.gov.in", "www.egazette.gov.in", "legislative.gov.in", "www.legislative.gov.in", "www.mha.gov.in", "www.mohua.gov.in", "landrevenue.rajasthan.gov.in", "cdn.s3waas.gov.in", "mdamoradabad.up.gov.in", "invest.up.gov.in", "consumeraffairs.gov.in", "www.labour.gov.in", "www.meity.gov.in", "www.wcd.gov.in"}
COLLECTIONS = {"central":"1362","mp":"2497","rj":"2505","up":"2510"}
# Direct official Acts linked by MHA Judicial Division:
# https://www.mha.gov.in/judicial-wing-division
MHA_PDFS = {
    "BNS": "https://www.mha.gov.in/files/documents/250883_english01042024.pdf",
    "BSA": "https://www.mha.gov.in/files/documents/250882_english_01042024_0.pdf",
    "BNSS": "https://www.mha.gov.in/files/documents/250884_2english_01042024.pdf",
    "CRPC": "https://www.mha.gov.in/files/acts_rules_documets/ccp1973.pdf",
    "IPC": "https://www.mha.gov.in/files/acts_rules_documets/IPC1860.pdf",
}
# Direct published Acts identified from the responsible ministry's government pages.
# Original editions are not necessarily consolidated texts.
CENTRAL_PDFS = {
    "CPA": "https://consumeraffairs.gov.in/public/upload/files/CP%20Act%202019_1732700731.pdf",
    "WAGES": "https://www.labour.gov.in/static/uploads/2025/06/c328da14bbb15fc4ad571dc33e7a4ab3.pdf",
    "IT": "https://www.meity.gov.in/static/uploads/2024/02/Information-Technology-Act-2000.pdf",
    "HMA": "https://indiacode.gov.in/server/api/core/bitstreams/526166d6-239d-4b6c-8999-c776179dea69/content",
}
# Source-matched alternatives from government department publications.
STATE_PDFS = {
    "MPLRC": "https://cdn.s3waas.gov.in/s3bf8229696f7a3bb4700cfddef19fa23f/uploads/2020/03/2020030682.pdf",
    "RJLRA": "https://indiacode.gov.in/server/api/core/bitstreams/fb492fed-dfd4-4f0f-8f6a-c5fb1695cf09/content",
    "UPTENANCY": "https://mdamoradabad.up.gov.in/assets/pdf/uploads/acts/1753520240-%28Regulation-of-Urban-Premises-Tenancy-Act%2C-2021%29.pdf",
}
EXTRA_STATE = [
    {"title":"Rajasthan Tenancy Act, 1955","hi":"राजस्थान काश्तकारी अधिनियम, 1955","state":"rj","type":"act","date":"1955","url":"https://landrevenue.rajasthan.gov.in/content/dam/landrevenue/revenuedepartment/pdf/Acts/RAJASTHAN%20TENENCY%20ACT%201955.pdf"},
    {"title":"Uttar Pradesh Revenue Code (Amendment) Act, 2020","hi":"उत्तर प्रदेश राजस्व संहिता (संशोधन) अधिनियम, 2020","state":"up","type":"act","date":"2020","url":"https://invest.up.gov.in/wp-content/uploads/2020/10/Revenue-Code-Amendment-2020_compressed.pdf"},
]
# Keep existing catalogue identities; replace only the failing download URL.
# New India Code bitstreams matched to published titles and, for Jan Vishwas, Gazette ID.
INDIACODE_ALTERNATIVES = {
    "https://landrevenue.rajasthan.gov.in/content/dam/landrevenue/revenuedepartment/pdf/Acts/RAJASTHAN%20TENENCY%20ACT%201955.pdf":
        "https://indiacode.gov.in/server/api/core/bitstreams/556ec019-7573-44c3-8bf6-2eab6cdd3298/content",
    "https://egazette.gov.in/WriteReadData/2026/271642.pdf":
        "https://indiacode.gov.in/server/api/core/bitstreams/90b713e4-6edb-4de6-aeb9-7767388ede95/content",
}
LIMIT = 24 * 1024 * 1024
TODAY = datetime.now(timezone.utc).date().isoformat()
MAX_ATTEMPTS = 60
RECHECK_DAYS = 30
RETRY_DAYS = 2

def official(url):
    try:
        u = urlsplit(url)
        return u.scheme == "https" and u.hostname in HOSTS and not u.username and not u.password and u.port in (None,443)
    except ValueError:
        return False

class SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not official(newurl):
            raise ValueError("unapproved redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def source_variants(url):
    if not official(url):
        return []
    u = urlsplit(url)
    alt = {"egazette.gov.in":"www.egazette.gov.in","www.egazette.gov.in":"egazette.gov.in",
           "legislative.gov.in":"www.legislative.gov.in","www.legislative.gov.in":"legislative.gov.in"}.get(u.hostname)
    return [url] + ([urlunsplit((u.scheme,alt,u.path,u.query,u.fragment))] if alt else [])

# Hosts whose incomplete TLS chain was repaired this run (see tls_repair).
_repaired = {}

def _open(candidate):
    """Open with full certificate verification; if the server omitted its
    intermediate certificate, repair the chain once per host and retry."""
    host = urlsplit(candidate).hostname
    while True:
        handlers = [SafeRedirect()]
        if host in _repaired:
            handlers.append(HTTPSHandler(context=_repaired[host]))
        req = Request(candidate, headers={"User-Agent":"KaagazKit public legal reference archive/1.0"})
        try:
            return build_opener(*handlers).open(req, timeout=30)
        except URLError as e:
            if isinstance(e.reason, ssl.SSLCertVerificationError) and host not in _repaired:
                fixed = repaired_context(host)
                if fixed is not None:
                    _repaired[host] = fixed
                    continue
            raise

def fetch(url, cap=LIMIT):
    variants = source_variants(url)
    if not variants:
        raise ValueError("not an approved official HTTPS source")
    errors = []
    for candidate in variants:
        time.sleep(1)
        try:
            with _open(candidate) as r:
                if not official(r.geturl()):
                    raise ValueError("unapproved final URL")
                raw = r.read(cap + 1)
                if len(raw) > cap:
                    raise ValueError("size cap")
                return raw, r.geturl()
        except Exception as exc:
            errors.append(candidate + ": " + type(exc).__name__ + " " + str(exc)[:350])
    raise RuntimeError("; ".join(errors))

def read(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return default

def checked_pdf(raw):
    if not raw.startswith(b"%PDF-") or b"%%EOF" not in raw[-4096:]:
        raise ValueError("not a complete PDF")
    doc = fitz.open(stream=raw, filetype="pdf")
    if doc.is_encrypted or doc.page_count < 1 or doc.is_repaired:
        doc.close()
        raise ValueError("PDF encrypted, empty or repaired")
    return doc

def archive_copy(raw, item, source):
    """Preserve source page content; prepend separately identified original research matter."""
    with checked_pdf(raw) as original, fitz.open() as result:
        page = result.new_page(width=595, height=842)
        title = str(item.get("title","Government legal document"))
        title_ascii = title.encode("ascii","ignore").decode().strip() or "Government legal document (see original title in catalogue)"
        note = ("KAAGAZKIT ADVOCATE | RESEARCH COPY\n\n" + title_ascii[:250] +
                "\n\nJurisdiction: " + str(item.get("state","unknown")) +
                "\nDocument classification: " + str(item.get("type","act catalogue entry")) +
                "\nRecorded date (not necessarily commencement): " + str(item.get("date",item.get("published","unknown"))) +
                "\nArchived: " + TODAY + "\n\nOfficial source:\n" + source +
                "\n\nResearch note: This historical source copy is not a consolidated or certified statement of the law. "
                "Before citing a provision, compare its text with later amendments, repeal and savings provisions. "
                "For the relevant date and jurisdiction check the commencement clause and any separate commencement notification. "
                "A bill or unclassified Gazette entry does not establish that a law is in force. "
                "The following pages reproduce the source document; this first page is added by KaagazKit and is not part of the government text.\n\n"
                "Original PDF SHA-256:\n" + hashlib.sha256(raw).hexdigest())
        if page.insert_textbox(fitz.Rect(45,45,550,797),note,fontsize=10,fontname="helv",lineheight=1.3)<0:
            raise ValueError("research note exceeds page")
        result.insert_pdf(original)
        data = result.tobytes(garbage=4,deflate=True)
    with checked_pdf(data) as check:
        if check.page_count < 2:
            raise ValueError("archive copy missing source pages")
    if len(data) > LIMIT:
        raise ValueError("archive size cap")
    return data

def candidates(work):
    app = (WWW/"app.js").read_text()
    raw = app.split("const BOOK_STARTER = ",1)[1].split(".map(([state,title,hi,key,url,topic,lang])",1)[0]
    for row in json.loads(raw):
        state,title,hi,key,url,topic,*lang = row
        yield {"title":title,"hi":hi,"state":state,"date":year_of(title),"type":"act","url":url,
               "pdfs":[MHA_PDFS[key]] if key in MHA_PDFS else ([CENTRAL_PDFS[key]] if key in CENTRAL_PDFS else ([STATE_PDFS[key]] if key in STATE_PDFS else ([url] if lang and lang[0] in ("en","hi","both") else [])))}
    for x in EXTRA_STATE:
        yield dict(x,pdfs=[INDIACODE_ALTERNATIVES.get(x["url"],x["url"])])
    for x in read(WWW/"law-updates-seed.json",{}).get("entries",[]):
        yield dict(x,url=x["pdf"],pdfs=[INDIACODE_ALTERNATIVES.get(x["pdf"],x["pdf"])])
    for x in read(work/"gazette_updates.json",{}).get("entries",[]):
        if x.get("pdf"):
            yield dict(x,url=x["pdf"],pdfs=[INDIACODE_ALTERNATIVES.get(x["pdf"],x["pdf"])])
    table=read(work/"acts.json",{})
    for row in table.get("rows",[]):
        x=dict(zip(table.get("cols",[]),row))
        yield dict(x,pdfs=[x[k] for k in ("pdf_en","pdf_hi") if x.get(k)])

def discover(index):
    yield from ic.discover(fetch,index)

def gh(*args,check=True):
    return subprocess.run(["gh",*args],check=check,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)

def publish_asset(raw, item, url, directory):
    digest=hashlib.sha256(raw).hexdigest()
    tag="law-pdfs-"+digest[:2]
    name="law-"+digest+".pdf"
    f=directory/name
    f.write_bytes(archive_copy(raw,item,url))
    if gh("release","view",tag,check=False).returncode:
        gh("release","create",tag,"--title","Legal source archive "+digest[:2],"--latest=false","--notes","Research copies with source and original research notes.")
    existing=json.loads(gh("release","view",tag,"--json","assets").stdout)["assets"]
    if not any(x["name"]==name for x in existing):
        if len(existing)>=950:
            raise ValueError("archive shard full")
        gh("release","upload",tag,str(f))
    f.unlink()
    return {"sha256":digest,"source":url,"archived":TODAY,
            "url":f"https://github.com/{REPO}/releases/download/{tag}/{name}"}

# Jurisdictions no longer covered. Their already archived PDF versions stay
# published (never deleted), but their queue rows get no new download attempts.
RETIRED_STATES = {"dl"}

def archive_order(pending,today):
    """Prioritize new laws and rotate old backlog; bounded retries and refreshes."""
    pending={u:x for u,x in pending.items() if x.get("state") not in RETIRED_STATES}
    now=datetime.fromisoformat(today).date()
    def age(x):
        try:
            return (now-datetime.fromisoformat(x.get("attempted","")).date()).days
        except (TypeError,ValueError):
            return 99999
    def year(u):
        return int(year_of(pending[u].get("title",""),pending[u].get("date","")) or 0)
    fresh=[u for u,x in pending.items() if not x.get("attempted")]
    failed=[u for u,x in pending.items() if x.get("attempted") and x.get("error") and age(x)>=RETRY_DAYS]
    refresh=[u for u,x in pending.items() if x.get("attempted") and not x.get("error") and age(x)>=RECHECK_DAYS]
    newest=[]
    for state in ("central","mp","rj","up"):
        newest.extend(sorted((u for u in fresh if pending[u].get("state")==state),key=lambda u:(-year(u),u))[:4])
    retries=sorted(failed,key=lambda u:(pending[u]["attempted"],u))
    rechecks=sorted(refresh,key=lambda u:(pending[u]["attempted"],u))
    backlog=sorted(fresh,key=lambda u:(year(u),u))
    return list(dict.fromkeys(newest+retries[:5]+rechecks[:5]+backlog+retries[5:]+rechecks[5:]))

def run(work):
    index=json.loads((work/"law_archive.json").read_text(encoding="utf-8"))
    if not isinstance(index,dict) or not isinstance(index.get("entries"),dict) or not index["entries"]:
        raise ValueError("Missing or invalid previous law archive; refusing to reset the published collection")
    previous_versions={(k,v["sha256"]) for k,row in index["entries"].items() for v in row["versions"]}
    entries=index.setdefault("entries",{})
    pending=index.setdefault("pending",{})
    # Previously collected items remain queued across daily runs.
    for item in list(candidates(work))+list(discover(index)):
        url=item.get("url","")
        if not official(url) or not item.get("title"):
            continue
        old=pending.get(url,{})
        pending[url]={**old,**item}
    done=0
    attempted=0
    for url in archive_order(pending,TODAY):
        if attempted>=MAX_ATTEMPTS:
            break
        item=pending[url]
        attempted+=1
        item["attempted"]=TODAY
        try:
            links=[u for u in item.get("pdfs",[]) if official(u)]
            if item.get("india_item"):
                links=ic.resolve(fetch,item,LIMIT)
            if not links:
                raw,final=fetch(url,4_000_000)
                if raw.startswith(b"%PDF-"):
                    links=[url]
                else:
                    info=parse_act(raw.decode("utf-8","replace"),final)
                    links=[u for u in (info["pdf_en"],info["pdf_hi"]) if official(u)]
            if not links:
                raise ValueError("no official PDF discovered")
            for link in dict.fromkeys(links):
                raw,final=fetch(link)
                with checked_pdf(raw):
                    pass
                digest=hashlib.sha256(raw).hexdigest()
                row=entries.setdefault(link,{"title":item["title"],"state":item.get("state",""),"versions":[]})
                if not any(v["sha256"]==digest for v in row["versions"]):
                    row["versions"].insert(0,publish_asset(raw,item,final,work))
                    done+=1
                row["latest_sha256"]=digest
                row["checked"]=TODAY
                row["title"]=item["title"]
                row["state"]=item.get("state","")
                row["hi"]=item.get("hi","")
                row["date"]=item.get("date",item.get("published",""))
                row["type"]=item.get("type","")
                row["catalogue_url"]=url
                row["source"]=link
                print("archived source", item["title"][:120], digest, flush=True)
            item.pop("error",None)
        except Exception as exc:
            item["error"]=type(exc).__name__+": "+str(exc)[:120]
            print("not archived",item.get("title","")[:100],item["error"],flush=True)
    index["checked_at"]=datetime.now(timezone.utc).isoformat()
    index["last_run"]={"attempted":attempted,"new_versions":done,"saved_sources":len([x for x in entries.values() if x["versions"]]),"catalogue_sources":len(pending)}
    # Empty/unverified rows must never display an archive download.
    index["entries"]={k:v for k,v in entries.items() if v["versions"]}
    retained={(k,v["sha256"]) for k,row in index["entries"].items() for v in row["versions"]}
    if not previous_versions.issubset(retained):
        raise ValueError("Archive would lose prior PDF versions; publication refused")
    (work/"law_archive.json").write_text(json.dumps(index,ensure_ascii=False),encoding="utf-8")
    print(json.dumps(index["last_run"]))

if __name__=="__main__":
    import sys
    run(Path(sys.argv[1]))
