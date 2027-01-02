"""High Court neutral citations, read from the court's own judgment PDFs (Rajasthan, Allahabad).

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

Allahabad High Court (pipeline.ahc_citations) works the same way: its PDFs open with
"Neutral Citation No. - 2023:AHC:232249" (Lucknow bench: AHC-LKO, Division Bench: -DB) and
the files are named ahc_cit_*.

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
from dataclasses import dataclass
from pathlib import Path

import fitz
fitz.TOOLS.mupdf_display_errors(False)   # broken embedded fonts are common; the text is still read

BUCKET = "https://indian-high-court-judgments.s3.ap-south-1.amazonaws.com/data/pdf/"


@dataclass(frozen=True)
class Court:
    code: str            # eCourts open-data court code
    prefix: str          # output file prefix, e.g. rjhc_cit
    first_year: int
    last_year: int       # newest year whose PDFs carry the citation as text
    bench_code: dict     # eCourts bench -> code printed in the citation
    cit: re.Pattern      # groups: year, code, number[, DB]
    file: re.Pattern
    cnr: re.Pattern
    head: int            # characters at the top of page 1 that are read
    source: str
    code_prefix: str = ""  # printed before the bench code, e.g. "RJ-"
    afr: re.Pattern = None   # the court's "Approved For Reporting" mark at the top of page 1
    checked: str = ""        # name of the "already read" list (default <prefix>_checked)

    def fmt(self, year, code, no, db=None):
        return f"{year}:{self.code_prefix}{code}:{int(no)}{'-DB' if db else ''}"


RJ = Court("8_9", "rjhc_cit", 2023, 2100, {"jaipur": "JP", "rhcjodh240618": "JD"},
           re.compile(r"\[\s*(20\d{2})\s*:\s*RJ-(JP|JD)\s*:\s*(\d{1,6})\s*\]"),
           re.compile(r"^RJHC\d{12}_\d{1,4}_\d{4}-\d{2}-\d{2}\.pdf$"), re.compile(r"RJHC\d{12}"), 800,
           "Neutral citation printed on Rajasthan High Court judgment PDFs (eCourts open data copy)", "RJ-")
# Allahabad: 2023 PDFs nearly all carry the citation as text, 2024 about half, 2025-26 none
# (checked 22-12-2026 on 78 random orders). 2025-26 are still read for the court's own
# "A.F.R." (approved for reporting) mark, which is kept in ahc_afr.json.gz.
AHC = Court("9_13", "ahc_cit", 2023, 2026, {"cisdb_16012018": "AHC", "cishclko": "AHC-LKO"},
            re.compile(r"Neutral\s+Citation\s+No\.?\s*-?\s*(20\d{2})\s*:\s*(AHC(?:-LKO)?)\s*:\s*(\d{1,7})(?:\s*-\s*(DB)\b)?"),
            re.compile(r"^(?:UPHC\d{12}_\d{1,4}_\d{4}-\d{2}-\d{2}|orders_20\d{2}_\d{15}_\d{1,3})\.pdf$"), re.compile(r"UPHC\d{12}"), 400,
            "Neutral citation printed on Allahabad High Court judgment PDFs (eCourts open data copy)",
            afr=re.compile(r"(?m)^[ \t]*A\.?[ \t]?F\.?[ \t]?R\.?[ \t]*$"), checked="ahc_read")
COLS = ["cnr", "citation", "file"]
AFR_COLS = ["cnr", "date", "bench", "file", "year"]
MAX_PDF = 40 * 1024 * 1024
BUDGET = float(os.environ.get("CIT_SECONDS", os.environ.get("RJHC_SECONDS", str(40 * 60))))
WORKERS = int(os.environ.get("CIT_WORKERS", os.environ.get("RJHC_WORKERS", "16")))
UA = {"User-Agent": "Mozilla/5.0 (compatible; open-legal-archive)"}


def gz_json(path):
    return json.loads(gzip.decompress(Path(path).read_bytes()))


def write_gz(path, data):
    Path(path).write_bytes(gzip.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0))


def jobs(data_dir, cfg=RJ):
    """(year, cnr, bench, date, file) for every order in the court's citation years, newest first."""
    out = []
    for p in sorted(Path(data_dir).glob(f"hc_{cfg.code}_20[2-9][0-9]_*.json.gz"), reverse=True):
        d = gz_json(p)
        c = {k: i for i, k in enumerate(d["cols"])}
        for r in d["rows"]:
            cnr, bench, date, file, year = r[c["cnr"]], r[c["bench"]], r[c["date"]], r[c["file"]], r[c["year"]]
            if (isinstance(year, int) and cfg.first_year <= year <= cfg.last_year and bench in cfg.bench_code
                    and cfg.file.match(str(file)) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(date))
                    and cfg.cnr.fullmatch(str(cnr))):
                out.append((year, cnr, bench, date, file))
    out.sort(key=lambda j: j[3], reverse=True)
    return out


def citation_of(text, bench, date, cfg=RJ):
    """The citation printed on the page, or "" when it is missing or does not fit the order."""
    found = {cfg.fmt(*m.groups()) for m in cfg.cit.finditer(text[:cfg.head])}
    if len(found) != 1:
        return ""
    cit = found.pop()
    year, code, no = cit.split(":")
    code = code[len(cfg.code_prefix):]
    if code != cfg.bench_code[bench] or year != date[:4] or int(no.split("-")[0]) < 1:
        return ""
    return cit


def is_afr(text, cfg):
    """True when the court printed its A.F.R. mark on a line of its own at the top of page 1."""
    return bool(cfg.afr and cfg.afr.search(text[:cfg.head]))


def read_pdf(job, cfg=RJ):
    """(job, citation or "", ok, afr) — ok is False when the PDF could not be read (retry later)."""
    year, cnr, bench, date, file = job
    url = f"{BUCKET}year={year}/court={cfg.code}/bench={bench}/{file}"
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                raw = r.read(MAX_PDF + 1)
            if len(raw) > MAX_PDF or not raw.startswith(b"%PDF-"):
                return job, "", True, False
            with fitz.open(stream=raw, filetype="pdf") as doc:
                text = doc[0].get_text() if doc.page_count else ""
            return job, citation_of(text, bench, date, cfg), True, is_afr(text, cfg)
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                return job, "", True, False
        except Exception:
            pass
        time.sleep(3 * (i + 1))
    return job, "", False, False


def check_previous(prev, cfg, by_year, checked, afr, afr_name):
    """Refuse to go on when earlier results did not download in full.

    On 02-01-2027 a GitHub HTTP 500 during `gh release upload --clobber` removed the Allahabad year files
    from data-latest; the next runs found the list of PDFs already read but no citations, and published
    empty files. Every PDF read is in the checked list, so citations found earlier must be there too."""
    index = prev / f"{cfg.prefix}_index.json"
    if index.exists():
        old = json.loads(index.read_text(encoding="utf-8"))
        for year, v in old.get("years", {}).items():
            if len(by_year.get(int(year), {})) < v.get("rows", 0):
                raise RuntimeError(f"previous {cfg.prefix} {year} file missing or short; refusing to publish")
        if cfg.afr and len(afr) < old.get("afr", {}).get("rows", 0):
            raise RuntimeError(f"previous {afr_name} missing or short; refusing to publish")
    if len(checked) > 1000 and not by_year:
        raise RuntimeError(f"{len(checked)} PDFs were read before but no {cfg.prefix} year files were found")
    if cfg.afr and len(checked) > 1000 and not afr:
        raise RuntimeError(f"{len(checked)} PDFs were read before but {afr_name} is missing or empty")


def main(data_dir, out_dir, prev_dir=None, cfg=RJ):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    prev = Path(prev_dir) if prev_dir else None
    by_year, checked, afr = {}, set(), {}
    checked_name = f"{cfg.checked or cfg.prefix + '_checked'}.json.gz"
    afr_name = f"{cfg.prefix.split('_')[0]}_afr.json.gz"
    if prev:
        for p in prev.glob(f"{cfg.prefix}_20*.json.gz"):
            d = gz_json(p)
            if d.get("cols") == COLS:
                by_year[int(p.name[len(cfg.prefix) + 1:][:4])] = {r[2]: r for r in d["rows"]}
        if (prev / checked_name).exists():
            checked = set(gz_json(prev / checked_name))
        if cfg.afr and (prev / afr_name).exists():
            d = gz_json(prev / afr_name)
            if d.get("cols") == AFR_COLS:
                afr = {r[3]: r for r in d["rows"]}
        check_previous(prev, cfg, by_year, checked, afr, afr_name)
    todo = [j for j in jobs(data_dir, cfg) if j[4] not in checked]
    start, read, found, failed = time.time(), 0, 0, 0
    with ThreadPoolExecutor(WORKERS) as pool:
        for k in range(0, len(todo), WORKERS * 8):
            if time.time() - start > BUDGET:
                break
            batch = todo[k:k + WORKERS * 8]
            for res in pool.map(read_pdf, batch, [cfg] * len(batch)):
                (year, cnr, bench, date, file), cit, ok = res[:3]
                if ok and len(res) > 3 and res[3]:
                    afr[file] = [cnr, date, bench, file, year]
                if not ok:
                    failed += 1
                    continue
                checked.add(file)
                read += 1
                if cit:
                    by_year.setdefault(year, {})[file] = [cnr, cit, file]
                    found += 1
    index = {"years": {}, "updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
             "source": cfg.source}
    for year, rows in sorted(by_year.items()):
        name = f"{cfg.prefix}_{year}.json.gz"
        write_gz(out_dir / name, {"cols": COLS, "rows": sorted(rows.values(), key=lambda r: r[2])})
        index["years"][str(year)] = {"file": name, "rows": len(rows)}
    write_gz(out_dir / checked_name, sorted(checked))
    if cfg.afr:
        write_gz(out_dir / afr_name, {"cols": AFR_COLS, "rows": sorted(afr.values(), key=lambda r: (r[1], r[3]), reverse=True)})
        index["afr"] = {"file": afr_name, "rows": len(afr)}
    index["checked"] = len(checked)
    index["pending"] = len(todo) - read
    (out_dir / f"{cfg.prefix}_index.json").write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    report = {"read": read, "found": found, "failed": failed, "pending": index["pending"],
              "checked_total": len(checked), "rows_total": sum(len(v) for v in by_year.values()), "afr_total": len(afr)}
    print(json.dumps(report))
    return report


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
