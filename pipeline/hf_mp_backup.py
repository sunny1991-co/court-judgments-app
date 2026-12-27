"""Our own copy of MP High Court judgment PDFs on Hugging Face (public dataset, free account).

Owner's choice (27-12-2026): start with about 17 GB, in order:
  1. every judgment the High Court marked AFR (approved for reporting), then
  2. its other judgments from 2024 on, newest first,
as listed in mphc.gov.in's own records (mphc_cit_*). Each PDF is taken from the eCourts open-data copy
when that copy certainly holds the same order (see pipeline.hc_pdf_archive), else from mphc.gov.in.
Bytes unchanged and checked (%PDF header, %%EOF trailer, opens as a PDF; SHA-256 kept). Index keys
are the court's own PDF links, the ones the app shows.

Hugging Face asks for fewer than 100k files per dataset, so PDFs go into month bundles
(pdfs/<year>/<year-month>-<part>.tar, plain tar, never rewritten). index.json.gz records, for
every PDF, its bundle, byte offset, size and SHA-256, so one PDF can be read back with an HTTP
range request. Bundles and index are committed together, so the index never names a missing file.

Needs HF_TOKEN (write). The dataset is <token owner>/mp-high-court-judgments.
Usage: python -m pipeline.hf_mp_backup <work_dir> <data_dir>
  data_dir holds hc_23_23_*.json.gz, mphc_cit_*.json.gz and hc_pdf_archive.json.gz (data-latest)
"""
import gzip
import hashlib
import io
import json
import os
import sys
import tarfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pipeline import hc_pdf_archive as H
from pipeline.journal_pdf_archive import validate_pdf_bytes

REPO_NAME = "mp-high-court-judgments"
INDEX = "index.json.gz"
SCHEMA = 1
MAX_BYTES = int(float(os.environ.get("HF_MAX_GB", "17")) * 1024 ** 3)
MAX_FILES = int(os.environ.get("HF_MAX_FILES", "4000"))          # per run
TIME_BUDGET = float(os.environ.get("HF_TIME_BUDGET", "2400"))
PART_BYTES = 1024 ** 3                                            # a bundle is at most about 1 GB
RECENT_FROM = int(os.environ.get("HF_RECENT_FROM", "2024"))
ATTRIBUTION = ("Madhya Pradesh High Court judgments, original PDF bytes unchanged, from mphc.gov.in and the Indian "
               "High Court Judgments open data (Dattam Labs, AWS Open Data Registry, CC BY 4.0).")
CARD = """---
license: cc-by-4.0
language:
- en
- hi
pretty_name: Madhya Pradesh High Court judgments (PDF)
tags:
- legal
- india
- court-judgments
---
# Madhya Pradesh High Court judgments (PDF)

Original judgment PDFs of the High Court of Madhya Pradesh, unchanged, kept as a public backup for the
KaagazKit Advocate app (https://kaagazkit.pages.dev/advocate/).

- Source: the High Court's own website (mphc.gov.in) and the Indian High Court Judgments open data
  (Dattam Labs, AWS Open Data Registry, CC BY 4.0). Judgments are public court records.
- Contents: judgments the High Court marked "Approved For Reporting", and all judgments from 2024 on.
- `pdfs/<year>/<year-month>-<part>.tar`: plain tar bundles of the PDFs.
- `index.json.gz`: keyed by the court's own PDF link; for each PDF its bundle, byte offset, size,
  SHA-256, date, kind ("afr" or "recent") and the link it was downloaded from. A single PDF can be read with an HTTP range request on the bundle.

Confirm any judgment from the court's own records before relying on it.
"""


def candidates(data_dir):
    """[(source url, {"date", "kind", "for"})], AFR first, then the newest judgments; each judgment once.
    "for" is the court's own PDF link (mphc.gov.in), the key the app knows; the source is the eCourts
    copy when it certainly holds that order (pipeline.hc_pdf_archive), else the court's own PDF."""
    d = Path(data_dir)
    load = lambda p: json.loads(gzip.decompress(p.read_bytes()))
    copies = H.MpCopies()
    for p in sorted(d.glob("hc_23_23_*.json.gz")):
        copies.add(load(p))
    afr, recent = {}, {}
    for p in sorted(d.glob("mphc_cit_*.json.gz")):
        t = load(p)
        via = {x["for"]: u for u, x in H.mp_ecourts_candidates(t, copies)}
        c = {k: i for i, k in enumerate(t.get("cols", []))}
        if not {"pdf", "afr", "date"} <= set(c):
            continue
        for r in t.get("rows", []):
            own = H.official_pdf(r[c["pdf"]] or "")
            date = H.order_date(own) if own else ""
            if not (own and H.allowed(own) and H.DATE.match(date)):
                continue
            if r[c["afr"]]:
                afr[own] = (via.get(own) or own, {"date": date, "kind": "afr", "for": own})
            elif int(date[:4]) >= RECENT_FROM:
                recent[own] = (own, {"date": date, "kind": "recent", "for": own})
    key = lambda a: (a[1]["date"], a[0])
    out = sorted(afr.values(), key=key, reverse=True)
    out += sorted((v for k, v in recent.items() if k not in afr), key=key, reverse=True)
    return out


def fetch(url):
    raw, _pages = H.fetch_pdf(url)
    return validate_pdf_bytes(raw)


def bundle(items, parts):
    """items: [(url, meta, raw)] -> ({bundle path: tar bytes}, {url: index row}). parts: bundles so far per month."""
    by_month = {}
    for u, m, raw in items:
        by_month.setdefault(m["date"][:7], []).append((u, m, raw))
    tars, rows = {}, {}
    for month, group in sorted(by_month.items()):
        chunk, size = [], 0
        for it in group + [None]:
            if it is None or (chunk and size + len(it[2]) > PART_BYTES):
                n = parts.get(month, 0) + 1
                parts[month] = n
                path = f"pdfs/{month[:4]}/{month}-{n:03d}.tar"
                buf = io.BytesIO()
                names = {}
                with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tar:
                    for u, m, raw in chunk:
                        name = hashlib.sha256(m["for"].encode()).hexdigest()[:20] + "_" + m["for"].rsplit("/", 1)[1][-70:]
                        info = tarfile.TarInfo(name)
                        info.size, info.mtime, info.mode = len(raw), 0, 0o644
                        tar.addfile(info, io.BytesIO(raw))
                        names[name] = (u, m, raw)
                # Read the finished tar back: offset_data is where each PDF's bytes start.
                with tarfile.open(fileobj=io.BytesIO(buf.getvalue())) as tar:
                    for t in tar.getmembers():
                        u, m, raw = names[t.name]
                        rows[m["for"]] = [path, t.offset_data, len(raw), hashlib.sha256(raw).hexdigest(), m["date"],
                                          m["kind"], u]
                tars[path] = buf.getvalue()
                chunk, size = [], 0
            if it is not None:
                chunk.append(it)
                size += len(it[2])
    return tars, rows


def run(index, cands, fetcher=fetch, clock=time.monotonic, workers=8):
    """Fetch new PDFs within the run's budgets. Returns (tars, new rows, stats); index is updated in place."""
    files, parts = index["files"], index["parts"]
    total = sum(r[2] for r in files.values())
    todo = [(u, m) for u, m in cands if m["for"] not in files and u not in index["failed"]][:MAX_FILES]
    start, got, failed, full = clock(), [], 0, False
    streak, down = {}, set()
    host = lambda u: u.split("/", 3)[2]
    with ThreadPoolExecutor(workers) as pool:
        for k in range(0, len(todo), workers * 4):
            if clock() - start > TIME_BUDGET or full:
                break
            batch = [j for j in todo[k:k + workers * 4] if host(j[0]) not in down]

            def one(job):
                try:
                    return job, fetcher(job[0]), None
                except Exception as exc:
                    return job, None, exc
            for (u, m), raw, exc in pool.map(one, batch):
                if exc is not None:
                    failed += 1
                    if isinstance(exc, ValueError) and "PDF" in str(exc):   # a bad file stays bad: not asked again
                        index["failed"][u] = str(exc)[:80]
                    else:
                        # A site that keeps failing (mphc.gov.in times out for days at a time) is left for
                        # this run, so the eCourts copies behind it are still saved.
                        streak[host(u)] = streak.get(host(u), 0) + 1
                        if streak[host(u)] >= H.HOST_DOWN_AFTER:
                            down.add(host(u))
                    continue
                streak[host(u)] = 0
                if total + len(raw) > MAX_BYTES:
                    full = True
                    break
                total += len(raw)
                got.append((u, m, raw))
    tars, rows = bundle(got, parts)
    files.update(rows)
    left = sum(1 for u, m in cands if m["for"] not in files and u not in index["failed"])
    stats = {"saved": len(rows), "failed": failed, "total": len(files), "bytes": total, "limit": MAX_BYTES,
             "pending": left, "storage_full": full, "sources_down": sorted(down)}
    return tars, rows, stats


def main(work, data_dir):
    from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_download
    from huggingface_hub.utils import EntryNotFoundError

    api = HfApi(token=os.environ["HF_TOKEN"])
    repo = f'{api.whoami()["name"]}/{REPO_NAME}'
    api.create_repo(repo, repo_type="dataset", private=False, exist_ok=True)
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    try:
        p = hf_hub_download(repo, INDEX, repo_type="dataset", token=os.environ["HF_TOKEN"], local_dir=work / "prev")
        index = json.loads(gzip.decompress(Path(p).read_bytes()))
        if index.get("schema") != SCHEMA:
            raise ValueError("index has another layout")
    except EntryNotFoundError:
        index = {"schema": SCHEMA, "files": {}, "parts": {}, "failed": {}}
    cands = candidates(data_dir)
    if len(cands) < 1000:
        raise RuntimeError(f"only {len(cands)} MP candidates; refusing to run")
    tars, rows, stats = run(index, cands)
    print(json.dumps({"repo": repo, **stats}), flush=True)
    if not rows:
        return stats
    index.update(attribution=ATTRIBUTION, updated_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                 last_run=stats, cols=["bundle", "offset", "size", "sha256", "date", "kind", "source"])
    ops = [CommitOperationAdd(path, data) for path, data in tars.items()]
    ops.append(CommitOperationAdd(INDEX, gzip.compress(json.dumps(index, separators=(",", ":")).encode(), mtime=0)))
    ops.append(CommitOperationAdd("README.md", CARD.encode()))
    api.create_commit(repo, ops, repo_type="dataset",
                      commit_message=f"Add {len(rows)} MP High Court PDFs ({stats['total']} in all)")
    return stats


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
