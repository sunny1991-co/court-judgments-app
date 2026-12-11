"""Conservative SC parallel-citation lookup from public Judges Library tables.
Only exact, unambiguous SCR keys; retain source URL and printed PDF page.
No publisher text or judgment PDF copies.
"""
import collections
import gzip
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
import fitz
from pipeline.mirror_public_assets import inventory, download

SOURCES = (
    "https://thc.nic.in/library/AIR%20to%20SCR%20and%20other%20%28Link%20No.2%20of%205%29.pdf",
    "https://thc.nic.in/library/SCC%20to%20SCR%20and%20Other%20%28Link%20No.3%20of5%29.pdf",
)
INDEX = "journal_parallel.json"
MAX_PDF = 100 * 1024 * 1024
YEAR = r"(?:19|20)\d{2}"
# Single-volume historical SCR is distinct from a numbered volume; do not guess.
REPORT = re.compile(r"^[\[(]?(?P<year>"+YEAR+r")[\]) ]*\s*(?:\(\s*(?P<vol1>\d{1,2})\s*\)|(?P<vol2>\d{1,2})\s+)?\s*(?P<journal>SCR|SCC)\s+(?P<page>\d{1,5})$")
AIR = re.compile(r"^(?P<year>"+YEAR+r")\s+AIR\s+(?P<page>\d{1,5})$")
def parse(value):
    s=" ".join(str(value or "").upper().replace("S.C.R.","SCR").replace("S.C.C.","SCC").split())
    m=REPORT.fullmatch(s)
    if m:
        j,y,v,p=m["journal"],int(m["year"]),int(m["vol1"] or m["vol2"] or 0),int(m["page"])
        if p<1 or (j=="SCC" and not v):
            return None
        return j,y,v,p
    m=AIR.fullmatch(s)
    if m and int(m["page"]):
        return "AIR",int(m["year"]),0,int(m["page"])
    return None

def strict_row(line):
    parts=line.split("=")
    if len(parts)<2:
        return None
    parsed=[parse(s) for s in parts]
    # Discard rows with unsupported supplements, extraneous text or duplicate journal columns.
    if any(x is None for x in parsed) or len({x[0] for x in parsed})!=len(parsed):
        return None
    by={x[0]:x for x in parsed}
    if "SCR" not in by or not ({"AIR","SCC"} & by.keys()):
        return None
    return by

def display(key):
    j,y,v,p=key
    if j=="AIR":
        return f"AIR {y} SC {p}"
    return f"({y}) {v} {j} {p}" if v else f"{y} {j} {p}"

def extract(doc,url):
    for i,page in enumerate(doc):
        for line in page.get_text(sort=True).splitlines():
            row=strict_row(line)
            if row:
                for j in ("AIR","SCC"):
                    if j in row:
                        yield row["SCR"],row[j],{"source":url,"page":i+1}

def match(table, facts):
    cols=table["cols"]
    by=collections.defaultdict(list)
    for row in table["rows"]:
        x=dict(zip(cols,row))
        key=parse(x.get("citation"))
        if key and key[0]=="SCR" and x.get("path") and x.get("year"):
            by[key].append(str(x["year"])+":"+str(x["path"]))
    options=collections.defaultdict(dict)
    reverse=collections.defaultdict(set)
    for scr,cit,source in facts:
        reverse[cit].add(scr)
        options[(scr,cit[0])][cit]=source
    entries={}
    for (scr,journal),candidates in options.items():
        ids=by.get(scr,[])
        # Both SCR->journal and journal->SCR must be one-to-one; no guesses.
        if len(ids)!=1 or len(candidates)!=1:
            continue
        cit,source=next(iter(candidates.items()))
        if len(reverse[cit])!=1:
            continue
        entries.setdefault(ids[0],{"scr":display(scr),"citations":[]})["citations"].append(
            {"citation":display(cit),"journal":journal,**source})
    return entries

def allowed(url):
    try:
        p=urlsplit(url)
        return p.scheme=="https" and p.netloc=="thc.nic.in" and p.path.startswith("/library/") and p.path.endswith(".pdf") and not p.query and not p.fragment
    except ValueError:
        return False
class Redirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not allowed(newurl):
            raise ValueError("unexpected redirect")
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def fetch(url):
    if not allowed(url):
        raise ValueError("invalid source URL")
    with build_opener(Redirect()).open(Request(url,headers={"User-Agent":"KaagazKit citation research/1.0"}),timeout=90) as r:
        if not allowed(r.geturl()):
            raise ValueError("unexpected final URL")
        raw=r.read(MAX_PDF+1)
    if len(raw)>MAX_PDF or not raw.startswith(b"%PDF-") or b"%%EOF" not in raw[-4096:]:
        raise ValueError("invalid source PDF")
    return raw

def main(work):
    repo=os.environ["GITHUB_REPOSITORY"]
    work.mkdir(parents=True,exist_ok=True)
    assets=inventory(repo)
    download(work,("sc.json.gz",assets["sc.json.gz"]))
    table=json.loads(gzip.decompress((work/"sc.json.gz").read_bytes()))
    facts=[]; sources=[]
    for url in SOURCES:
        raw=fetch(url)
        with fitz.open(stream=raw,filetype="pdf") as doc:
            if doc.is_encrypted or doc.is_repaired or doc.page_count<100:
                raise ValueError("unexpected table structure")
            rows=list(extract(doc,url))
            if len(rows)<100:
                raise ValueError("table extraction incomplete")
            facts.extend(rows)
            sources.append({"url":url,"sha256":hashlib.sha256(raw).hexdigest(),"pages":doc.page_count,"facts":len(rows)})
            print("Source parsed",url,doc.page_count,len(rows),flush=True)
    entries=match(table,facts)
    counts=collections.Counter(c["journal"] for e in entries.values() for c in e["citations"])
    if min(counts.get("AIR",0),counts.get("SCC",0))<50:
        raise ValueError("insufficient exact matches; refuse publication")
    if INDEX in assets:
        download(work,(INDEX,assets[INDEX]))
        old=json.loads((work/INDEX).read_text())
        if len(entries)<len(old["entries"])*0.95:
            raise ValueError("parallel coverage unexpectedly decreased")
    current=inventory(repo)
    if any(current.get(k)!=assets.get(k) for k in ("sc.json.gz",INDEX)):
        raise RuntimeError("source or parallel index changed; retry on next run")
    result={"source":"Supreme Court Judges Library, via High Court of Tripura public equivalent citation tables",
            "sources":sources,"counts":dict(counts),"entries":entries}
    (work/INDEX).write_text(json.dumps(result,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    print("Exact parallel citation matches",json.dumps({"entries":len(entries),"counts":counts}),flush=True)

if __name__=="__main__":
    main(Path(sys.argv[1]))
