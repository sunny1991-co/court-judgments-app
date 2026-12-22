"""Back up the important MP, Rajasthan and UP High Court judgment PDFs (original bytes, verified).

"Important" means only what the court itself marked:
  MP  (mphc.gov.in)   judgments marked AFR (approved for reporting). The Hindi translation links that
                      mphc.gov.in's own API gives (/order_translated/...) answered 404 from GitHub on
                      22-12-2026, so they are read only when MP_HINDI=1 is set.
  RJ  (hcraj.nic.in)  every official Hindi translation
  UP  (eCourts copy)  judgments carrying the court's own "A.F.R." mark on page 1 (pipeline.ahc_citations)

The app always opens the court's link first; the backup is offered next to it in case that link
stops working. Files go to the same GitHub releases as the journal backup (journal-pdfs-xx, named by
SHA-256, so an identical file is stored once) and are never overwritten. This backup has its own
storage cap (HC_ARCHIVE_MAX_GB, default 20 GB), so with the journal backup (about 18 GB) the total
stays inside the 40 GB agreed with the owner.

Index: hc_pdf_archive.json.gz in data-latest
  {"entries": {source_url: {"court","kind","date","sha256","bytes","pages","url"}}, "failures": {...}, ...}

Usage: python -m pipeline.hc_pdf_archive <work_dir>
"""
import gzip
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
import ssl
import threading

import fitz

from pipeline.journal_pdf_archive import store, validate_pdf_bytes
from pipeline.mirror_public_assets import download, inventory
from pipeline.mphc_citations import official_pdf
from pipeline.rjhc_citations import AFR_COLS, AHC, BUCKET

INDEX = "hc_pdf_archive.json.gz"
MAX_BYTES = int(float(os.environ.get("HC_ARCHIVE_MAX_GB", "20")) * 1024**3)
RUN_MINUTES = float(os.environ.get("HC_ARCHIVE_MINUTES", "50"))
MAX_PDF = 24 * 1024**2
RETRY_AFTER = 86400
ATTRIBUTION = ("Original PDFs from the courts' own websites (mphc.gov.in, hcraj.nic.in) and the eCourts "
               "open-data copy of Indian High Court Judgments (Dattam Labs, AWS Open Data Registry, CC BY 4.0); "
               "bytes unchanged.")
RJ_HINDI = re.compile(r"^https://hcraj\.nic\.in/(rhcjodh240618|jaipur)/orders/\d{4}/\d{8,20}_\d{1,4}_H\.pdf$")
UP_FILE = AHC.file
UP_BENCH = set(AHC.bench_code)
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def gz_json(path):
    return json.loads(gzip.decompress(Path(path).read_bytes()))


def up_url(year, bench, file):
    return f"{BUCKET}year={int(year)}/court={AHC.code}/bench={quote(bench, safe='_')}/{quote(file, safe='-_.')}"


def allowed(url):
    """Only plain https PDF links of the three official sources."""
    try:
        p = urlsplit(url)
    except ValueError:
        return False
    if p.scheme != "https" or p.query or p.fragment or p.port is not None or p.username:
        return False
    if p.netloc == "mphc.gov.in":
        return official_pdf(url) == url
    if p.netloc == "hcraj.nic.in":
        return bool(RJ_HINDI.match(url))
    if p.netloc == urlsplit(BUCKET).netloc:
        m = re.fullmatch(r"/data/pdf/year=(20\d{2})/court=9_13/bench=([a-z0-9_]+)/([^/]+)", p.path)
        return bool(m and m.group(2) in UP_BENCH and UP_FILE.match(m.group(3)))
    return False


MP_HINDI = os.environ.get("MP_HINDI") == "1"


def mp_candidates(table, hindi=None):
    """MP: AFR judgments; official Hindi translations too when enabled (see MP_HINDI)."""
    hindi = MP_HINDI if hindi is None else hindi
    c = {k: i for i, k in enumerate(table.get("cols", []))}
    if not {"pdf", "hi_pdf", "afr", "date"} <= set(c):
        return
    for r in table.get("rows", []):
        date = str(r[c["date"]] or "")
        if not DATE.match(date):
            continue
        if r[c["afr"]]:
            u = official_pdf(r[c["pdf"]] or "")
            if u and allowed(u):
                yield u, {"court": "MP", "kind": "afr", "date": date}
        h = official_pdf(r[c["hi_pdf"]] or "") if hindi else ""
        if h and allowed(h):
            yield h, {"court": "MP", "kind": "hindi", "date": date}


def rj_candidates(table):
    c = {k: i for i, k in enumerate(table.get("cols", []))}
    if not {"hi_pdf", "date"} <= set(c):
        return
    for r in table.get("rows", []):
        u, date = str(r[c["hi_pdf"]] or ""), str(r[c["date"]] or "")
        if DATE.match(date) and allowed(u):
            yield u, {"court": "RJ", "kind": "hindi", "date": date}


def up_candidates(table):
    if table.get("cols") != AFR_COLS:
        return
    for cnr, date, bench, file, year in table.get("rows", []):
        if not (DATE.match(str(date)) and bench in UP_BENCH and UP_FILE.match(str(file))
                and isinstance(year, int) and 2000 <= year <= 2099):
            continue
        u = up_url(year, bench, file)
        if allowed(u):
            yield u, {"court": "UP", "kind": "afr", "date": date}


def select_jobs(pending, entries, failures, now):
    """Courts take turns (MP, RJ, UP), newest first in each; a failed source waits a day."""
    queues = {}
    for u, x in sorted(pending.items(), key=lambda a: (a[1]["date"], a[0]), reverse=True):
        if u in entries or (u in failures and now - failures[u] < RETRY_AFTER):
            continue
        queues.setdefault(x["court"], []).append((u, x))
    out, order = [], [queues[k] for k in ("MP", "RJ", "UP") if k in queues]
    for i in range(max((len(q) for q in order), default=0)):
        out += [q[i] for q in order if i < len(q)]
    return out


class Redirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed(newurl):
            raise ValueError("unexpected redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_CTX, _CTX_LOCK = {}, threading.Lock()


def context(host):
    """Verified TLS context; government hosts that omit their intermediate certificate are
    repaired the way a browser does (pipeline.tls_repair), never by turning verification off."""
    with _CTX_LOCK:
        if host not in _CTX:
            ctx = None
            if host in ("mphc.gov.in", "hcraj.nic.in"):
                try:
                    from pipeline.tls_repair import repaired_context
                    ctx = repaired_context(host)
                except Exception:
                    ctx = None
            _CTX[host] = ctx or ssl.create_default_context()
        return _CTX[host]


def fetch_pdf(url):
    if not allowed(url):
        raise ValueError("unapproved source")
    time.sleep(0.5)
    opener = build_opener(HTTPSHandler(context=context(urlsplit(url).netloc)), Redirect())
    with opener.open(Request(url, headers={"User-Agent": "KaagazKit open court archive/1.0"}), timeout=60) as r:
        if not allowed(r.geturl()):
            raise ValueError("unapproved final source")
        raw = r.read(MAX_PDF + 1)
    validate_pdf_bytes(raw)
    with fitz.open(stream=raw, filetype="pdf") as doc:
        if doc.is_encrypted or doc.is_repaired or not doc.page_count:
            raise ValueError("invalid PDF")
        pages = doc.page_count
    return raw, pages


def gather(read_asset, assets):
    """Every candidate from the published MP, RJ and UP files."""
    pending = {}
    for name in sorted(a for a in assets if re.fullmatch(r"mphc_cit_\d{4}\.json\.gz", a)):
        pending.update(mp_candidates(read_asset(name)))
    if "rjhc_hindi.json.gz" in assets:
        pending.update(rj_candidates(read_asset("rjhc_hindi.json.gz")))
    if "ahc_afr.json.gz" in assets:
        pending.update(up_candidates(read_asset("ahc_afr.json.gz")))
    return pending


def run(state, pending, save, now, deadline, workers=4):
    """Download and store new PDFs until the time or storage budget ends. Returns last_run."""
    entries, failures = state["entries"], state["failures"]
    total = sum(int(e["bytes"]) for e in entries.values())
    jobs = select_jobs(pending, entries, failures, now)
    saved = attempted = deferred = 0
    full = False
    with ThreadPoolExecutor(workers) as pool:
        for k in range(0, len(jobs), workers * 4):
            if time.monotonic() > deadline or full:
                break
            batch = jobs[k:k + workers * 4]

            def get(job):
                try:
                    return job, fetch_pdf(job[0]), None
                except Exception as exc:
                    return job, None, exc
            for (url, item), got, exc in pool.map(get, batch):
                attempted += 1
                if exc is not None:
                    failures[url] = now
                    deferred += 1
                    print("Deferred", item["court"], type(exc).__name__, str(exc)[:120], flush=True)
                    continue
                raw, pages = got
                if total + len(raw) > MAX_BYTES:
                    print("Backup storage limit reached", flush=True)
                    full = True
                    break
                try:
                    digest, link = save(raw)
                except Exception as exc:
                    failures[url] = now
                    deferred += 1
                    print("Store failed", type(exc).__name__, str(exc)[:120], flush=True)
                    continue
                entries[url] = {**item, "sha256": digest, "bytes": len(raw), "pages": pages, "url": link}
                failures.pop(url, None)
                total += len(raw)
                saved += 1
    left = sum(1 for u in pending if u not in entries)
    by = {}
    for e in entries.values():
        k = f'{e["court"]}_{e["kind"]}'
        by[k] = by.get(k, 0) + 1
    return {"attempted": attempted, "saved": saved, "deferred": deferred, "total": len(entries),
            "by_court": by, "pending": left, "bytes": total, "storage_limit": MAX_BYTES}


def main(work):
    repo = os.environ["GITHUB_REPOSITORY"]
    work.mkdir(parents=True, exist_ok=True)
    assets = inventory(repo)

    def read_asset(name):
        download(work, (name, assets[name]))
        p = work / name
        return json.loads(gzip.decompress(p.read_bytes()) if name.endswith(".gz") else p.read_bytes())
    state = read_asset(INDEX) if INDEX in assets else {"entries": {}, "failures": {}}
    if not all(isinstance(state.get(k), dict) for k in ("entries", "failures")):
        raise ValueError("invalid prior state")
    pending = gather(read_asset, assets)
    last = run(state, pending, lambda raw: store(raw, work, repo), int(time.time()),
               time.monotonic() + RUN_MINUTES * 60)
    state.update(attribution=ATTRIBUTION, updated=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 last_run=last)
    current = inventory(repo)
    if current.get(INDEX) != assets.get(INDEX):
        raise RuntimeError("Archive index changed during run; refusing overwrite")
    (work / INDEX).write_bytes(gzip.compress(json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0))
    print(json.dumps(last), flush=True)
    return last


if __name__ == "__main__":
    import sys
    main(Path(sys.argv[1]))
