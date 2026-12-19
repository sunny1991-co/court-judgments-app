"""Rajasthan High Court: official Hindi translations of its judgments.

Source: the court's own public lists (no login, no captcha):
  https://hcraj.nic.in/hcraj/translated_jud_rhc.php    Principal Seat, Jodhpur
  https://hcraj.nic.in/hcraj/translated_jud_rhcb.php   Bench at Jaipur
Each row: case (type / no / year), "Petitioner Vs. Respondent", date of disposal and a
direct link to the Hindi PDF on hcraj.nic.in. The neutral-citation and judgment searches
of hcraj.nic.in sit behind a captcha, so they are not read.

Only rows whose case, date and PDF link pass strict checks are kept. Rows read earlier are
never dropped: a page that fails, or comes back much shorter, keeps its previous rows.
Output: rjhc_hindi.json.gz {"cols": COLS, "rows": [...], "updated", "benches"}

Usage: python -m pipeline.rjhc_hindi <out_dir> [<previous_dir>]
"""
import datetime as dt
import gzip
import html
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

BASE = "https://hcraj.nic.in"
PAGES = {  # bench id (as in the PDF path and in the eCourts open data) -> list page
    "rhcjodh240618": BASE + "/hcraj/translated_jud_rhc.php",
    "jaipur": BASE + "/hcraj/translated_jud_rhcb.php",
}
COLS = ["case", "pet", "res", "date", "bench", "hi_pdf"]
FILE = "rjhc_hindi.json.gz"
PDF = re.compile(r"^/(rhcjodh240618|jaipur)/orders/(\d{4})/(\d{8,20}_\d{1,4})_H\.pdf$")
CASE = re.compile(r"^([A-Z][A-Z0-9.()-]{0,19})\s*/\s*0*(\d{1,7})\s*/\s*(\d{4})$")
UA = {"User-Agent": "Mozilla/5.0 (compatible; open-legal-archive)", "Accept-Language": "hi-IN,en;q=0.8"}
TRIES = int(os.environ.get("RJHC_TRIES", "4"))


def clean(s):
    s = re.sub(r"<[^>]+>", " ", str(s or ""))
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def iso(day):
    try:
        d = dt.datetime.strptime(clean(day), "%d.%m.%Y").date()
    except ValueError:
        return ""
    return d.isoformat() if dt.date(1950, 1, 1) <= d <= dt.date.today() + dt.timedelta(days=1) else ""


def parse(page, bench):
    """Rows of one list page; rows that fail any check are skipped (and counted)."""
    rows, bad = [], 0
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S | re.I):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S | re.I)
        if len(tds) < 5:
            continue
        hrefs = re.findall(r"href=[\"']([^\"']+_H\.pdf)[\"']", tds[4], re.I)
        m_case = CASE.match(clean(tds[1]).upper())
        date = iso(tds[3])
        m_pdf = PDF.match(hrefs[0]) if len(hrefs) == 1 else None
        if not (m_case and date and m_pdf and m_pdf.group(1) == bench):
            bad += 1
            continue
        kind, no, year = m_case.groups()
        if not (1950 <= int(year) <= int(date[:4])):
            bad += 1
            continue
        title = clean(tds[2])
        parts = re.split(r"\s+Vs\.?\s+", title, maxsplit=1, flags=re.I)
        pet, res = (parts + [""])[:2]
        rows.append([f"{kind.replace('.', '')}/{no}/{year}", pet.strip(), res.strip(), date, bench, BASE + hrefs[0]])
    return rows, bad


def fetch(url):
    last = None
    for i in range(TRIES):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                if r.status == 200:
                    return r.read(20_000_000).decode("utf-8", "replace")
                last = RuntimeError(f"HTTP {r.status}")
        except Exception as e:  # network / timeout / reset: hcraj.nic.in is often slow
            last = e
        time.sleep(15 * (i + 1))
    raise RuntimeError(f"{url}: {last}")


def load(path):
    try:
        d = json.loads(gzip.decompress(Path(path).read_bytes()))
        return d["rows"] if d.get("cols") == COLS else []
    except (OSError, ValueError, KeyError, EOFError):
        return []


def merge(old, new):
    """Union by PDF link; today's reading wins for a link seen in both."""
    out = {r[5]: r for r in old}
    out.update({r[5]: r for r in new})
    return sorted(out.values(), key=lambda r: (r[3], r[5]), reverse=True)


def main(out_dir, prev_dir=None):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    old = load(Path(prev_dir) / FILE) if prev_dir else []
    report, fresh = {}, []
    for bench, url in PAGES.items():
        before = sum(1 for r in old if r[4] == bench)
        try:
            rows, bad = parse(fetch(url), bench)
        except RuntimeError as e:
            report[bench] = {"error": str(e)[:200], "kept_previous": before}
            continue
        if len(rows) < max(1, before // 2):  # a cut-off page must not look like a smaller list
            report[bench] = {"error": f"only {len(rows)} rows (had {before})", "kept_previous": before}
            continue
        fresh += rows
        report[bench] = {"rows": len(rows), "skipped": bad}
    rows = merge(old, fresh)
    if not rows:
        raise SystemExit("no rows read and none from before; nothing published")
    benches = {b: sum(1 for r in rows if r[4] == b) for b in PAGES}
    data = {"cols": COLS, "rows": rows, "benches": benches,
            "updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "source": "hcraj.nic.in — Rajasthan High Court, translated judgments (official)"}
    (out_dir / FILE).write_bytes(gzip.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0))
    report.update(total=len(rows), benches=benches)
    print(json.dumps(report, ensure_ascii=False))
    return report


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
