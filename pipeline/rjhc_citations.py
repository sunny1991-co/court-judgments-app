"""Rajasthan High Court neutral citations, read from the court's own judgment PDFs.

hcraj.nic.in's citation search sits behind a captcha, so it is not used. Since 2023 the
court prints the neutral citation at the top of every page of its judgments, e.g.
"[2024:RJ-JP:26117]". The eCourts open-data copy of each PDF (public AWS bucket, the same
files the app already links) is read once; only the first page's opening text is used.

A citation is kept only when the bench code matches the bench the order came from
(JP = Jaipur, JD = Jodhpur) and its year equals the year of the order's date. PDFs that
fail to download are retried on a later run; PDFs read without a citation are remembered
so they are not downloaded again. Rows found earlier are never dropped.

Input: the published hc_8_9_<year>_<n>.json.gz files (in <data_dir>).
Output (in <out_dir>):
  rjhc_cit_<year>.json.gz     {"cols": ["cnr", "citation", "file"], "rows": [...]}
  rjhc_cit_checked.json.gz    PDF file names already read (with or without a citation)
  rjhc_cit_index.json         counts per year for the app

Usage: python -m pipeline.rjhc_citations <data_dir> <out_dir> [<previous_dir>]
"""
import datetime as dt
import gzip
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import fitz

COURT = "8_9"
FIRST_YEAR = 2023
BUCKET = "https://indian-high-court-judgments.s3.ap-south-1.amazonaws.com/data/pdf/"
BENCH_CODE = {"jaipur": "JP", "rhcjodh240618": "JD"}
CITATION = re.compile(r"\[\s*(20\d{2})\s*:\s*RJ-(JP|JD)\s*:\s*(\d{1,6})\s*\]")
FILE = re.compile(r"^RJHC\d{12}_\d{1,4}_\d{4}-\d{2}-\d{2}\.pdf$")
COLS = ["cnr", "citation", "file"]
MAX_PDF = 40 * 1024 * 1024
BUDGET = float(os.environ.get("RJHC_SECONDS", str(40 * 60)))
WORKERS = int(os.environ.get("RJHC_WORKERS", "16"))
UA = {"User-Agent": "Mozilla/5.0 (compatible; open-legal-archive)"}


def gz_json(path):
    return json.loads(gzip.decompress(Path(path).read_bytes()))


def write_gz(path, data):
    Path(path).write_bytes(gzip.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0))


def jobs(data_dir):
    """(year, cnr, bench, date, file) for every order of 2023 or later, newest first."""
    out = []
    for p in sorted(Path(data_dir).glob(f"hc_{COURT}_20[2-9][0-9]_*.json.gz"), reverse=True):
        d = gz_json(p)
        c = {k: i for i, k in enumerate(d["cols"])}
        for r in d["rows"]:
            cnr, bench, date, file, year = r[c["cnr"]], r[c["bench"]], r[c["date"]], r[c["file"]], r[c["year"]]
            if (isinstance(year, int) and year >= FIRST_YEAR and bench in BENCH_CODE and FILE.match(str(file))
                    and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(date)) and re.fullmatch(r"RJHC\d{12}", str(cnr))):
                out.append((year, cnr, bench, date, file))
    out.sort(key=lambda j: j[3], reverse=True)
    return out


def citation_of(text, bench, date):
    """The citation printed on the page, or "" when it is missing or does not fit the order."""
    found = {m.groups() for m in CITATION.finditer(text[:800])}
    if len(found) != 1:
        return ""
    year, code, no = found.pop()
    if code != BENCH_CODE[bench] or year != date[:4] or int(no) < 1:
        return ""
    return f"{year}:RJ-{code}:{int(no)}"


def read_pdf(job):
    """(job, citation or "", ok) — ok is False when the PDF could not be read (retry later)."""
    year, cnr, bench, date, file = job
    url = f"{BUCKET}year={year}/court={COURT}/bench={bench}/{file}"
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                raw = r.read(MAX_PDF + 1)
            if len(raw) > MAX_PDF or not raw.startswith(b"%PDF-"):
                return job, "", True
            with fitz.open(stream=raw, filetype="pdf") as doc:
                text = doc[0].get_text() if doc.page_count else ""
            return job, citation_of(text, bench, date), True
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                return job, "", True
        except Exception:
            pass
        time.sleep(3 * (i + 1))
    return job, "", False


def main(data_dir, out_dir, prev_dir=None):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    prev = Path(prev_dir) if prev_dir else None
    by_year, checked = {}, set()
    if prev:
        for p in prev.glob("rjhc_cit_20*.json.gz"):
            d = gz_json(p)
            if d.get("cols") == COLS:
                by_year[int(p.name[9:13])] = {r[2]: r for r in d["rows"]}
        if (prev / "rjhc_cit_checked.json.gz").exists():
            checked = set(gz_json(prev / "rjhc_cit_checked.json.gz"))
    todo = [j for j in jobs(data_dir) if j[4] not in checked]
    start, read, found, failed = time.time(), 0, 0, 0
    with ThreadPoolExecutor(WORKERS) as pool:
        for k in range(0, len(todo), WORKERS * 8):
            if time.time() - start > BUDGET:
                break
            for (year, cnr, bench, date, file), cit, ok in pool.map(read_pdf, todo[k:k + WORKERS * 8]):
                if not ok:
                    failed += 1
                    continue
                checked.add(file)
                read += 1
                if cit:
                    by_year.setdefault(year, {})[file] = [cnr, cit, file]
                    found += 1
    index = {"years": {}, "updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
             "source": "Neutral citation printed on Rajasthan High Court judgment PDFs (eCourts open data copy)"}
    for year, rows in sorted(by_year.items()):
        name = f"rjhc_cit_{year}.json.gz"
        write_gz(out_dir / name, {"cols": COLS, "rows": sorted(rows.values(), key=lambda r: r[2])})
        index["years"][str(year)] = {"file": name, "rows": len(rows)}
    write_gz(out_dir / "rjhc_cit_checked.json.gz", sorted(checked))
    index["checked"] = len(checked)
    index["pending"] = len(todo) - read
    (out_dir / "rjhc_cit_index.json").write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    report = {"read": read, "found": found, "failed": failed, "pending": index["pending"],
              "checked_total": len(checked), "rows_total": sum(len(v) for v in by_year.values())}
    print(json.dumps(report))
    return report


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
