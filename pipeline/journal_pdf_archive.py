"""Back up journal-cited judgment PDFs (original bytes, verified) up to the storage cap.

The app always opens the public source first; the backup is used if that link stops working.
Supreme Court judgments are archived first, then High Courts, newest and oldest in turn."""
import gzip
import hashlib
import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

import fitz
from pipeline.mirror_public_assets import inventory, download

SC = "https://indian-supreme-court-judgments.s3.ap-south-1.amazonaws.com/data/pdf/"
HC = "https://indian-high-court-judgments.s3.ap-south-1.amazonaws.com/data/pdf/"
INDEX = "journal_pdf_archive.json"
MAX_ATTEMPTS = int(os.environ.get("JOURNAL_ARCHIVE_ATTEMPTS", "5000"))  # per run; 8 runs a day
# Each run stops after this many minutes, so the job always ends inside its timeout.
RUN_MINUTES = float(os.environ.get("JOURNAL_ARCHIVE_MINUTES", "50"))
# Owner asked (13-12-2026) to back up every journal-cited PDF that can be downloaded.
# All ~35,700 cited PDFs average about 0.5 MB (about 18 GB); the cap leaves headroom.
MAX_BYTES = int(float(os.environ.get("JOURNAL_ARCHIVE_MAX_GB", "40")) * 1024**3)
MAX_PDF = 24 * 1024**2
ATTRIBUTION = "Indian Supreme Court Judgments / Indian High Court Judgments, Pradeep Vanga / Dattam Labs, AWS Open Data Registry, CC BY 4.0; original PDF bytes unchanged."
PATTERNS = (
    r"\bAIR\s+(?:19|20)\d{2}\s+[A-Z]{2,15}(?:\s+[A-Z]{2,15})?\s+\d+\b",
    r"\b(?:19|20)\d{2}[\s)\]]+\d+\s+(?:SCC|SCR)\s+\d+\b",
    r"\b(?:19|20)\d{2}[\s)\]]+CRI(?:MINAL)?\s*L(?:AW)?\s*J(?:OURNAL)?\s+\d+\b",
    r"\b(?:19|20)\d{2}\s+IN[A-Z]{2,10}\s+\d+\b",
    r"\b(?:19|20)\d{2}:[A-Z]{2,12}:\d+\b",
)
def has_citation(raw):
    s = re.sub(r"\b([A-Z])\.(?=[A-Z])", r"\1", str(raw or "").upper())
    s = re.sub(r"\s+", " ", s.replace(".", " "))
    return any(re.search(p, s) for p in PATTERNS)

def component(value):
    v = str(value or "")
    if not v or v in (".", "..") or "/" in v or "\\" in v:
        raise ValueError("invalid source path component")
    return quote(v, safe="-_.()")

def allowed(url):
    try:
        p = urlsplit(url)
        return (p.scheme == "https" and p.netloc in {urlsplit(SC).netloc, urlsplit(HC).netloc}
                and p.path.startswith("/data/pdf/") and p.path.endswith(".pdf")
                and not p.query and not p.fragment and ".." not in p.path.split("/"))
    except ValueError:
        return False

def candidates(table, court=None):
    cols = table["cols"]
    if "citation" not in cols:
        return
    for row in table["rows"]:
        x = dict(zip(cols, row))
        if not has_citation(x.get("citation")):
            continue
        try:
            year = int(x["year"])
            if not 1900 <= year <= 2099:
                continue
            if court:
                url = HC + f"year={year}/court={component(court)}/bench={component(x['bench'])}/{component(x['file'])}"
            else:
                url = SC + f"year={year}/english/{component(x['path'])}_EN.pdf"
            if allowed(url):
                yield url, {"citation":str(x["citation"])[:1000], "date":str(x.get("date") or ""), "court":court or "SC"}
        except (KeyError, TypeError, ValueError):
            continue

class Redirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed(newurl):
            raise ValueError("unexpected redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def validate_pdf_bytes(raw):
    """Report cheap byte-level rejection reasons separately; never relax PDF checks."""
    if len(raw) > MAX_PDF:
        raise ValueError(f"PDF exceeds pilot size limit: {len(raw)} bytes (maximum {MAX_PDF})")
    if not raw.startswith(b"%PDF-"):
        raise ValueError("invalid PDF header: missing %PDF- signature")
    if b"%%EOF" not in raw[-4096:]:
        raise ValueError("incomplete PDF: missing %%EOF trailer")
    return raw

def fetch_pdf(url):
    if not allowed(url):
        raise ValueError("unapproved source")
    time.sleep(0.5)
    with build_opener(Redirect()).open(Request(url, headers={"User-Agent":"KaagazKit open court archive/1.0"}), timeout=35) as r:
        if not allowed(r.geturl()):
            raise ValueError("unapproved final source")
        raw = r.read(MAX_PDF+1)
    validate_pdf_bytes(raw)
    with fitz.open(stream=raw, filetype="pdf") as doc:
        if doc.is_encrypted or doc.is_repaired or not doc.page_count:
            raise ValueError("invalid PDF")
        pages = doc.page_count
    return raw, pages

def gh(*args, check=True):
    return subprocess.run(["gh", *args], check=check, capture_output=True, text=True)

def store(raw, directory, repo):
    digest = hashlib.sha256(raw).hexdigest()
    tag = "journal-pdfs-" + digest[:2]
    name = digest + ".pdf"
    if gh("release","view",tag,check=False).returncode:
        gh("release","create",tag,"--title","Open court PDF archive "+digest[:2],"--latest=false",
           "--notes",ATTRIBUTION+" https://registry.opendata.aws/indian-supreme-court-judgments/ https://registry.opendata.aws/indian-high-court-judgments/ https://creativecommons.org/licenses/by/4.0/")
    assets = json.loads(gh("release","view",tag,"--json","assets").stdout)["assets"]
    matches = [x for x in assets if x["name"]==name]
    if matches and matches[0]["size"]!=len(raw):
        raise ValueError("existing archive size mismatch")
    if not matches:
        if len(assets)>=900:
            raise ValueError("archive shard full")
        p = directory/name
        p.write_bytes(raw)
        try:
            gh("release","upload",tag,str(p))
        finally:
            p.unlink(missing_ok=True)
    return digest, f"https://github.com/{repo}/releases/download/{tag}/{name}"

def select_jobs(pending, entries, failures, now, checked=None, limit=None):
    """Next PDFs to back up: recovered failures first, then Supreme Court, then High Courts;
    within each, newest and oldest alternate. A source that failed is retried after a day."""
    limit = MAX_ATTEMPTS if limit is None else limit
    ready = [(u,x) for u,x in pending.items() if u not in entries and now-failures.get(u,0)>=86400]
    retry = sorted((a for a in ready if a[0] in failures),key=lambda a:failures[a[0]])[:5]
    def mixed(rows):
        newest = sorted(rows,key=lambda a:(a[1]["date"],a[0]),reverse=True)
        oldest = newest[::-1]
        out = []
        for a,b in zip(newest,oldest):
            out += [a,b]
        return out
    sc = [a for a in ready if a[1].get("court")=="SC"]
    hc = [a for a in ready if a[1].get("court")!="SC"]
    return list(dict(retry+mixed(sc)+mixed(hc)).items())[:limit]

def main(work):
    repo = os.environ["GITHUB_REPOSITORY"]
    work.mkdir(parents=True, exist_ok=True)
    assets = inventory(repo)
    def read_asset(name):
        download(work,(name,assets[name]))
        p=work/name
        return json.loads(gzip.decompress(p.read_bytes()) if name.endswith(".gz") else p.read_bytes())
    if INDEX in assets:
        state = read_asset(INDEX)
    elif os.environ.get("JOURNAL_ARCHIVE_FIRST_RUN") == "1":
        state = {"entries":{}, "failures":{}, "pending":{}, "cursor":0}
    else:
        # Never start an empty index by accident: it would replace the real one (35,685 PDFs) at upload.
        raise RuntimeError(INDEX + " missing from data-latest; set JOURNAL_ARCHIVE_FIRST_RUN=1 only for a first run")
    if not all(isinstance(state.get(k),dict) for k in ("entries","failures","pending")):
        raise ValueError("invalid prior state")
    entries,failures,pending = (state[k] for k in ("entries","failures","pending"))
    checked=state.setdefault("checked",{})
    if not isinstance(checked,dict):
        raise ValueError("invalid source check state")
    m = read_asset("manifest.json")
    pending.update(candidates(read_asset(m["sc"]["file"])))
    shards = [(f,c["code"]) for c in m["hc"] for s in c["shards"] for f in s["files"]]
    # Rotate across historical HC shards and revisit newest per court over successive runs.
    if shards:
        pos=int(state.get("cursor",0))%len(shards)
        for i in range(min(4,len(shards))):
            f,c=shards[(pos+i)%len(shards)]
            pending.update(candidates(read_asset(f),c))
        state["cursor"]=(pos+min(4,len(shards)))%len(shards)
    # Retain only unarchived candidates. Never overwrite an archived original.
    for u in entries:
        pending.pop(u,None)
    total=sum(int(e["bytes"]) for e in entries.values())
    now=int(time.time())
    saved=attempted=healthy=deferred=0
    deadline=time.monotonic()+RUN_MINUTES*60
    for url,item in select_jobs(pending,entries,failures,now,checked):
        if time.monotonic()>deadline:
            print("Run time budget reached",flush=True)
            break
        attempted+=1
        try:
            raw,pages=fetch_pdf(url)
            healthy+=1
            if total+len(raw)>MAX_BYTES:
                print("Backup storage limit reached",flush=True)
                deferred+=1
                break
            digest,link=store(raw,work,repo)
            entries[url]={**item,"sha256":digest,"bytes":len(raw),"pages":pages,"url":link}
            total+=len(raw); saved+=1
            pending.pop(url,None); failures.pop(url,None); checked.pop(url,None)
            print("Archived",digest,pages,flush=True)
        except Exception as exc:
            failures[url]=now
            deferred+=1
            print("Deferred",type(exc).__name__,str(exc)[:160],flush=True)
    state.update(attribution=ATTRIBUTION, updated=datetime.now(timezone.utc).isoformat(),
                 last_run={"attempted":attempted,"healthy_sources":healthy,"deferred":deferred,"saved":saved,"total":len(entries),"pending_discovered":len(pending),"bytes":total,"storage_limit":MAX_BYTES})
    # Guard against concurrent source release changes before committing the index.
    current=inventory(repo)
    if current.get(INDEX)!=assets.get(INDEX):
        raise RuntimeError("Archive index changed during run; refusing overwrite")
    (work/INDEX).write_text(json.dumps(state,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    print(json.dumps(state["last_run"]),flush=True)

PUBLISH_EVERY = 5000

def next_steps(run):
    """After a run: start the next one, and/or republish the website?
    GitHub starts only some scheduled runs, so a run that saved PDFs starts the next
    while cited PDFs remain and the cap is not reached. The website is republished
    once per PUBLISH_EVERY saved PDFs and when the backup is done (Cloudflare's free
    plan allows 500 deploys a month)."""
    saved, total = int(run["saved"]), int(run["total"])
    done = int(run["pending_discovered"]) == 0 or int(run["bytes"]) >= int(run["storage_limit"])
    chain = saved > 0 and not done
    publish = total // PUBLISH_EVERY != (total - saved) // PUBLISH_EVERY or (done and saved > 0)
    return chain, publish

if __name__=="__main__":
    import sys
    if sys.argv[1] == "--next":
        state = json.loads(Path(sys.argv[2]).read_text())
        chain, publish = next_steps(state["last_run"])
        print(f"chain={'1' if chain else '0'}")
        print(f"publish={'1' if publish else '0'}")
    else:
        main(Path(sys.argv[1]))
