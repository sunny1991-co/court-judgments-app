"""KaagazKit फ़ैसला पत्रिका (UP): the Allahabad High Court judgments that carry the court's own
"A.F.R." mark (pipeline.ahc_citations, ahc_afr.json.gz), read from the PDFs kept in our backup.

Same rules as the MP patrika (pipeline.mp_patrika): only what each judgment prints is taken (laws with
sections, quoted citations); no model, no summary. Case title, judge and neutral citation come from the
eCourts open-data record of that PDF (hc_9_13_*.json.gz).

Output up_patrika.json.gz (release patrika-data). Usage:
  python -m pipeline.up_patrika <out_dir> <data_dir> [<previous up_patrika.json.gz>]
  data_dir holds ahc_afr.json.gz, hc_pdf_archive.json.gz, ahc_cit_*.json.gz and hc_9_13_<year>_*.json.gz
"""
import gzip
import json
import os
import re
import sys
import time
from pathlib import Path

from pipeline import hc_pdf_archive as H
from pipeline import mp_patrika as P

SCHEMA = 1
OUT = "up_patrika.json.gz"
COLS = ["citation", "title", "date", "judge", "bench", "pdf", "backup", "acts", "cites", "treat"]
BENCH = {"cisdb_16012018": "इलाहाबाद", "cishclko": "लखनऊ"}


def afr_files(data_dir):
    d = json.loads(gzip.decompress((Path(data_dir) / "ahc_afr.json.gz").read_bytes()))
    if d.get("cols") != H.AFR_COLS:
        raise ValueError("ahc_afr.json.gz has another layout")
    out = {}
    for cnr, date, bench, file, year in d["rows"]:
        if bench in H.UP_BENCH and H.UP_FILE.match(str(file)) and isinstance(year, int):
            u = H.up_url(year, bench, file)
            if H.allowed(u):
                out[u] = {"file": file, "bench": bench, "date": H.file_date(file) or date}
    return out


def records(data_dir, files):
    """eCourts record (title, judge) and the neutral citation printed on each wanted PDF (ahc_cit_*)."""
    want, out = set(files), {}
    cit = {}
    # Only the year files (ahc_cit_2024.json.gz); ahc_cit_checked.json.gz is a plain list of names read.
    for p in sorted(Path(data_dir).glob("ahc_cit_*.json.gz")):
        if not re.fullmatch(r"ahc_cit_\d{4}\.json\.gz", p.name):
            continue
        t = json.loads(gzip.decompress(p.read_bytes()))
        if isinstance(t, dict) and t.get("cols") == ["cnr", "citation", "file"]:
            cit.update((r[2], r[1]) for r in t["rows"] if r[2] in want and r[1])
    for p in sorted(Path(data_dir).glob("hc_9_13_*.json.gz")):
        t = json.loads(gzip.decompress(p.read_bytes()))
        if t.get("cols") != H.EC_COLS:
            continue
        for r in t["rows"]:
            if r[7] in want:
                out[r[7]] = {"title": r[0] or "", "judge": r[1] or "", "citation": cit.get(r[7], "")}
    return out


def main(out_dir, data_dir, previous=None, fetcher=P.fetch, clock=time.monotonic):
    prev = {}
    if previous and os.path.exists(previous):
        prev = P.upgrade(json.loads(gzip.decompress(Path(previous).read_bytes())), COLS)
    elif not os.environ.get("PATRIKA_FIRST_RUN"):
        raise RuntimeError("previous UP patrika missing; set PATRIKA_FIRST_RUN=1 only for the very first run")
    afr = afr_files(data_dir)
    if len(afr) < 1000:
        raise RuntimeError(f"only {len(afr)} UP AFR judgments found; refusing to publish")
    archive = json.loads(gzip.decompress((Path(data_dir) / "hc_pdf_archive.json.gz").read_bytes()))
    kept = {u: e for u, e in archive.get("entries", {}).items()
            if u in afr and e.get("court") == "UP" and P.BACKUP.match(e.get("url", ""))}
    done = {r[COLS.index("pdf")]: r for r in prev.get("rows", [])
            if kept.get(r[COLS.index("pdf")], {}).get("url") == r[COLS.index("backup")]}
    no_text = set(prev.get("no_text", []))
    meta = records(data_dir, [afr[u]["file"] for u in kept])
    start, read, failed = clock(), 0, 0
    newest = lambda us: sorted(us, key=lambda u: afr[u]["date"], reverse=True)
    todo = newest(u for u in kept if u not in done and u not in no_text)
    # Rows read before "treat" existed are read once more (after the new ones) to add it.
    todo += newest(u for u in done if u in afr and done[u][COLS.index("treat")] is None)
    for u in todo:
        if clock() - start > P.TIME_BUDGET:
            break
        e, a = kept[u], afr[u]
        try:
            text = P.read_pdf(fetcher(e["url"], e["sha256"]))
        except Exception as exc:
            failed += 1
            print("up patrika: skipped", u, type(exc).__name__, str(exc)[:120], file=sys.stderr)
            continue
        read += 1
        if len(text) < 200:
            no_text.add(u)
            continue
        m = meta.get(a["file"], {})
        done[u] = [m.get("citation", ""), m.get("title", ""), a["date"], m.get("judge", ""),
                   BENCH.get(a["bench"], ""), u, e["url"], P.laws(text), P.cites(text, m.get("citation", "")),
                   P.treatments(text, m.get("citation", ""))]
    if read and failed > read:
        raise RuntimeError(f"{failed} backups could not be read ({read} read); refusing to publish")
    rows = sorted(done.values(), key=lambda r: (r[2], r[5]), reverse=True)
    if len(rows) < len(prev.get("rows", [])) - 50:
        raise RuntimeError("UP patrika shrank; refusing to publish")
    out = {"schema": SCHEMA, "updated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "cols": COLS,
           "rows": rows, "no_text": sorted(no_text), "afr_total": len(afr),
           "pending": sum(1 for u in afr if u not in done and u not in no_text),
           "source": "Allahabad High Court judgments marked A.F.R. (eCourts open data); laws and citations as printed"}
    if prev and prev.get("rows") == rows and set(prev.get("no_text", [])) == no_text and prev.get("pending") == out["pending"]:
        out = prev
    os.makedirs(out_dir, exist_ok=True)
    Path(out_dir, OUT).write_bytes(gzip.compress(json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0))
    print(json.dumps({"rows": len(rows), "read": read, "failed": failed, "no_text": len(no_text),
                      "pending": out["pending"], "afr_total": len(afr), **P.treat_stats(rows, COLS)}))
    return out


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
