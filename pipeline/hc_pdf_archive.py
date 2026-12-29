"""Back up the important MP, Rajasthan and UP High Court judgment PDFs (original bytes, verified).

"Important" means only what the court itself marked:
  MP  (mphc.gov.in)   judgments marked AFR (approved for reporting). When the eCourts open-data copy holds
                      exactly one order of the same case on the same date, that copy is backed up instead
                      (its entry names the mphc.gov.in link in "for"), so MP does not wait for
                      mphc.gov.in, which has not answered since 21-12-2026. The Hindi translation links that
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
import hashlib
import json
import os
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
import ssl
import threading

import fitz

from pipeline.journal_pdf_archive import ATTRIBUTION as JOURNAL_ATTRIBUTION, validate_pdf_bytes
from pipeline.mirror_public_assets import download, inventory
from pipeline.mphc_citations import official_pdf
from pipeline.rjhc_citations import AFR_COLS, AHC, BUCKET

INDEX = "hc_pdf_archive.json.gz"
MAX_BYTES = int(float(os.environ.get("HC_ARCHIVE_MAX_GB", "20")) * 1024**3)
RUN_MINUTES = float(os.environ.get("HC_ARCHIVE_MINUTES", "50"))
MAX_PDF = 24 * 1024**2
RETRY_AFTER = 86400
# GitHub allows this repository's workflows 5,000 API requests an hour in all (the first run on
# 22-12-2026 used them up with 2-3 requests per PDF). Now each saved PDF costs one request (the
# release list is read once per run) and a run saves at most this many, leaving most for the rest.
MAX_SAVES = int(os.environ.get("HC_ARCHIVE_MAX_SAVES", "800"))
STOP_AFTER_STORE_ERRORS = 5
# A court site that fails this many times in a row is left alone for the rest of the run (e.g.
# mphc.gov.in timed out for every request on 22-12-2026); its PDFs are not marked as failed.
HOST_DOWN_AFTER = 8
ATTRIBUTION = ("Original PDFs from the courts' own websites (mphc.gov.in, hcraj.nic.in) and the eCourts "
               "open-data copy of Indian High Court Judgments (Dattam Labs, AWS Open Data Registry, CC BY 4.0); "
               "bytes unchanged.")
RJ_HINDI = re.compile(r"^https://hcraj\.nic\.in/(rhcjodh240618|jaipur)/orders/\d{4}/\d{8,20}_\d{1,4}_H\.pdf$")
UP_FILE = AHC.file
UP_BENCH = set(AHC.bench_code)
MP_CODE = "23_23"
MP_BENCH = {"mphc_db_jbp", "mphc_db_ind", "mphc_db_gwl"}
MP_FILE = re.compile(r"^MPHC\d{12}_\d{1,4}_\d{4}-\d{2}-\d{2}\.pdf$")
RJ_CODE = "8_9"
RJ_BENCH = {"jaipur", "rhcjodh240618"}
RJ_FILE = re.compile(r"^RJHC\d{12}_\d{1,4}_\d{4}-\d{2}-\d{2}\.pdf$")
EC_COLS = ["title", "judge", "cnr", "date", "disposal", "desc", "bench", "file", "year", "citation"]
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                      "dec"), 1)}
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def gz_json(path):
    return json.loads(gzip.decompress(Path(path).read_bytes()))


def up_url(year, bench, file, court=AHC.code):
    return f"{BUCKET}year={int(year)}/court={court}/bench={quote(bench, safe='_')}/{quote(file, safe='-_.')}"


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
        m = re.fullmatch(r"/data/pdf/year=((?:19|20)\d{2})/court=(9_13|23_23|8_9)/bench=([a-z0-9_]+)/([^/]+)", p.path)
        if not m:
            return False
        if m.group(2) == MP_CODE:
            return m.group(3) in MP_BENCH and bool(MP_FILE.match(m.group(4)))
        if m.group(2) == RJ_CODE:
            return m.group(1).startswith("20") and m.group(3) in RJ_BENCH and bool(RJ_FILE.match(m.group(4)))
        return m.group(1).startswith("20") and m.group(3) in UP_BENCH and bool(UP_FILE.match(m.group(4)))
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


def order_date(url):
    """Date of the order in an mphc.gov.in PDF name, e.g. ..._FinalOrder_22-Jan-2013.pdf or _19-09-2024_digi.pdf."""
    m = re.search(r"_(\d{1,2})-([A-Za-z]{3}|\d{1,2})-((?:19|20)\d{2})(?:_digi)?\.pdf$", url or "")
    if not m:
        return ""
    mon = m.group(2)
    mon = int(mon) if mon.isdigit() else MONTHS.get(mon.lower(), 0)
    day = int(m.group(1))
    if not (1 <= mon <= 12 and 1 <= day <= 31):
        return ""
    return f"{m.group(3)}-{mon:02d}-{day:02d}"


def case_key(text):
    """("WP", 6774, 2015) from "WP 6774/2015" (mphc.gov.in) or "WP/6774/2015 of ..." (eCourts title)."""
    m = re.match(r"\s*([A-Z][A-Z.()\- ]{0,20}?)\s*[/ ]\s*(\d{1,7})\s*/\s*((?:19|20)\d{2})\b", text or "")
    return (re.sub(r"[\s.]", "", m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def file_date(name):
    m = re.search(r"_(\d{4}-\d{2}-\d{2})\.pdf$", name or "")
    return m.group(1) if m else ""


def wrong_copy(url, entry):
    """An eCourts copy kept for an AFR judgment whose PDF name carries another date (matched before the fix)."""
    return bool(entry.get("for")) and file_date(url) != entry.get("date")


class MpCopies:
    """eCourts open-data orders of the MP High Court, by (case type, number, year) and date."""

    def __init__(self):
        self.by_case = {}
        self.orders = []          # every valid order: (date, eCourts link)

    def add(self, table):
        if table.get("cols") != EC_COLS:
            return
        for r in table.get("rows", []):
            title, bench, file, year = r[0], r[6], str(r[7] or ""), r[8]
            # The order's own date is the one in the PDF name. The row's date can be a later hearing
            # (27-12-2026: a 2023 order filed under a 2026 date was matched to a 2026 AFR judgment).
            date = file_date(file)
            k = case_key(title)
            if (DATE.match(date) and bench in MP_BENCH and MP_FILE.match(file)
                    and isinstance(year, int) and 1950 <= year <= 2099):
                u = up_url(year, bench, file, MP_CODE)
                self.orders.append((date, u))
                if k:
                    self.by_case.setdefault(k, []).append((date, u))

    def find(self, case, date):
        """The one eCourts order of this case on this date, else "" (none, or several: not certain)."""
        k = case_key(case)
        hits = {u for d, u in self.by_case.get(k, ()) if d == date} if k and date else set()
        return next(iter(hits)) if len(hits) == 1 and allowed(next(iter(hits))) else ""


def mp_ecourts_candidates(table, copies):
    """MP AFR judgments whose order is in the eCourts copy: (eCourts link, item naming the mphc.gov.in link)."""
    c = {k: i for i, k in enumerate(table.get("cols", []))}
    if not {"case", "pdf", "afr", "date"} <= set(c):
        return
    for r in table.get("rows", []):
        if not r[c["afr"]]:
            continue
        src = official_pdf(r[c["pdf"]] or "")
        u = copies.find(r[c["case"]], order_date(src)) if src else ""
        if u:
            yield u, {"court": "MP", "kind": "afr", "date": order_date(src), "for": src}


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
    if url.startswith(BUCKET):
        # Since 29-12-2026 the bucket serves these PDFs only inside its tar bundles (pipeline.ecourts_tars).
        from pipeline import ecourts_tars
        raw = ecourts_tars.source().get(url)
        if len(raw) > MAX_PDF:
            raise ValueError("PDF too large")
    else:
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
    copies = MpCopies()
    for name in sorted(a for a in assets if re.fullmatch(r"hc_23_23_\w+\.json\.gz", a)):
        copies.add(read_asset(name))
    for name in sorted(a for a in assets if re.fullmatch(r"mphc_cit_\d{4}\.json\.gz", a)):
        table = read_asset(name)
        ec = dict(mp_ecourts_candidates(table, copies))
        via = {x["for"] for x in ec.values()}
        pending.update((u, x) for u, x in mp_candidates(table) if u not in via)
        pending.update(ec)
    if "rjhc_hindi.json.gz" in assets:
        pending.update(rj_candidates(read_asset("rjhc_hindi.json.gz")))
    if "ahc_afr.json.gz" in assets:
        pending.update(up_candidates(read_asset("ahc_afr.json.gz")))
    return pending


def gh(*args, check=True):
    return subprocess.run(["gh", *args], check=check, capture_output=True, text=True)


class Releases:
    """The journal-pdfs-xx releases, listed once per run, so saving a PDF costs one API request."""

    def __init__(self, repo, work, runner=gh):
        self.repo, self.work, self.gh = repo, Path(work), runner
        self.tags = {}
        for page in range(1, 50):
            rows = json.loads(self.gh("api", f"repos/{repo}/releases?per_page=100&page={page}").stdout)
            for r in rows:
                if str(r.get("tag_name", "")).startswith("journal-pdfs-"):
                    self.tags[r["tag_name"]] = {"id": int(r["id"]), "assets": {a["name"]: int(a["size"]) for a in r.get("assets", [])}}
            if len(rows) < 100:
                break

    def save(self, raw):
        digest = hashlib.sha256(raw).hexdigest()
        tag, name = "journal-pdfs-" + digest[:2], digest + ".pdf"
        link = f"https://github.com/{self.repo}/releases/download/{tag}/{name}"
        rel = self.tags.get(tag)
        if rel is None:
            out = self.gh("api", "-X", "POST", f"repos/{self.repo}/releases", "-f", f"tag_name={tag}",
                          "-f", f"name=Open court PDF archive {digest[:2]}", "-f", "make_latest=false",
                          "-f", "body=" + JOURNAL_ATTRIBUTION).stdout
            rel = self.tags[tag] = {"id": int(json.loads(out)["id"]), "assets": {}}
        if name in rel["assets"]:
            if rel["assets"][name] != len(raw):
                raise ValueError("existing archive size mismatch")
            return digest, link                       # same bytes already stored (e.g. by the journal backup)
        if len(rel["assets"]) >= 900:
            raise ValueError("archive shard full")
        p = self.work / name
        p.write_bytes(raw)
        try:
            try:
                self.gh("api", "-X", "POST", "-H", "Content-Type: application/pdf", "--input", str(p),
                        f"https://uploads.github.com/repos/{self.repo}/releases/{rel['id']}/assets?name={name}")
            except subprocess.CalledProcessError as exc:
                if "rate limit" in str(exc.stderr or "").lower():
                    raise
                self.gh("release", "upload", tag, str(p), "--repo", self.repo)   # two requests, same result
        finally:
            p.unlink(missing_ok=True)
        rel["assets"][name] = len(raw)
        return digest, link


def run(state, pending, save, now, deadline, workers=4, max_saves=None):
    """Download and store new PDFs until the time, storage or request budget ends. Returns last_run."""
    max_saves = MAX_SAVES if max_saves is None else max_saves
    entries, failures = state["entries"], state["failures"]
    total = sum(int(e["bytes"]) for e in entries.values())
    jobs = select_jobs(pending, entries, failures, now)
    saved = attempted = deferred = store_errors = 0
    full = False
    streak, down = {}, set()
    host = lambda u: urlsplit(u).netloc
    with ThreadPoolExecutor(workers) as pool:
        for k in range(0, len(jobs), workers * 4):
            if time.monotonic() > deadline or full or saved >= max_saves or store_errors >= STOP_AFTER_STORE_ERRORS:
                break
            batch = [j for j in jobs[k:k + workers * 4] if host(j[0]) not in down]

            def get(job):
                try:
                    return job, fetch_pdf(job[0]), None
                except Exception as exc:
                    return job, None, exc
            for (url, item), got, exc in pool.map(get, batch):
                if saved >= max_saves or store_errors >= STOP_AFTER_STORE_ERRORS:
                    break
                if host(url) in down:
                    continue
                attempted += 1
                if exc is not None:
                    deferred += 1
                    streak[host(url)] = streak.get(host(url), 0) + 1
                    if streak[host(url)] >= HOST_DOWN_AFTER:
                        down.add(host(url))
                        print("Source not answering, skipped for this run:", host(url), flush=True)
                    else:
                        failures[url] = now
                    print("Deferred", item["court"], type(exc).__name__, str(exc)[:120], flush=True)
                    continue
                streak[host(url)] = 0
                raw, pages = got
                if total + len(raw) > MAX_BYTES:
                    print("Backup storage limit reached", flush=True)
                    full = True
                    break
                try:
                    digest, link = save(raw)
                except Exception as exc:              # GitHub side (e.g. request limit): the source is fine
                    store_errors += 1
                    deferred += 1
                    print("Store failed", type(exc).__name__, str(getattr(exc, "stderr", "") or exc)[:160], flush=True)
                    continue
                store_errors = 0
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
            "by_court": by, "pending": left, "bytes": total, "storage_limit": MAX_BYTES, "sources_down": sorted(down)}


def main(work):
    repo = os.environ["GITHUB_REPOSITORY"]
    work.mkdir(parents=True, exist_ok=True)
    assets = inventory(repo)

    def read_asset(name):
        download(work, (name, assets[name]))
        p = work / name
        return json.loads(gzip.decompress(p.read_bytes()) if name.endswith(".gz") else p.read_bytes())
    if INDEX in assets:
        state = read_asset(INDEX)
    elif os.environ.get("HC_ARCHIVE_FIRST_RUN") == "1":
        state = {"entries": {}, "failures": {}}
    else:
        # Never start an empty index by accident: it would replace the real one at upload.
        raise RuntimeError(INDEX + " missing from data-latest; set HC_ARCHIVE_FIRST_RUN=1 only for a first run")
    if not all(isinstance(state.get(k), dict) for k in ("entries", "failures")):
        raise ValueError("invalid prior state")
    pending = gather(read_asset, assets)
    # An AFR judgment already kept from mphc.gov.in is not kept a second time from eCourts.
    # Drop copies matched to the wrong order before 27-12-2026; the court's own link is queued again.
    for u in [u for u, e in state["entries"].items() if wrong_copy(u, e)]:
        print("Removed wrongly matched copy:", u, "for", state["entries"].pop(u)["for"], flush=True)
    pending = {u: x for u, x in pending.items() if x.get("for") not in state["entries"]}
    last = run(state, pending, Releases(repo, work).save, int(time.time()), time.monotonic() + RUN_MINUTES * 60)
    state.update(attribution=ATTRIBUTION, updated=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 last_run=last)
    # Write the index first, so the PDFs saved in this run are never lost from it.
    (work / INDEX).write_bytes(gzip.compress(json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0))
    for attempt in range(4):
        try:
            current = inventory(repo)
            break
        except subprocess.CalledProcessError:
            if attempt == 3:
                raise
            time.sleep(120)
    if current.get(INDEX) != assets.get(INDEX):
        (work / INDEX).unlink()
        raise RuntimeError("Archive index changed during run; refusing overwrite")
    print(json.dumps(last), flush=True)
    return last


if __name__ == "__main__":
    import sys
    main(Path(sys.argv[1]))
