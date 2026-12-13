"""Build the app's search data from the public court datasets (S3, anonymous).

Output (folder out/), uploaded as assets of the GitHub release `data-latest`:
  manifest.json            courts, shards, counts, update time
  sc.json.gz               all Supreme Court judgments (small)
  hc_<court>_<label>.json.gz   one High Court, one year (or a decade for
                               old years, to stay under GitHub's asset limit)
Each data file: {"cols": [...], "rows": [[...], ...]} (compact).
PDF links are rebuilt in the app from the row (court/year/bench/file).
"""
from __future__ import annotations

import gzip
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import duckdb
from source_inventory import live_inventory, groups as inventory_groups, changed_groups, fingerprint

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "out")
SC = "s3://indian-supreme-court-judgments/metadata/parquet/*/*.parquet"
HC = "s3://indian-high-court-judgments/metadata/parquet/*/*/*/*.parquet"
DESC_SC, DESC_HC = 300, 200
PART_ROWS = 60_000  # keep each file small enough for a phone to open
DECADE_BEFORE = 2000  # older years are grouped by decade

con = duckdb.connect()
con.execute("INSTALL httpfs; LOAD httpfs; SET s3_region='ap-south-1'; SET threads=4;")


def clean(s, n=None):
    if s is None:
        return ""
    s = re.sub(r"[=\-_*]{4,}", " ", str(s))
    s = re.sub(r"\s+", " ", s).strip()
    return s[:n] if n else s


def write(name: str, cols: list, rows: list) -> int:
    path = OUT / name
    # mtime=0: same data -> same bytes, so unchanged files need no re-upload
    with open(path, "wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=9, mtime=0) as gz:
        gz.write(json.dumps({"cols": cols, "rows": rows}, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    return path.stat().st_size


def sc(files: list[str]) -> dict:
    if not files:
        raise ValueError("No SC parquet files")
    file_list = "[" + ",".join("'" + x.replace("'", "''") + "'" for x in files) + "]"
    q = f"""SELECT title, petitioner, respondent, judge, citation, case_id, cnr, decision_date,
                   disposal_nature, description, path, year
            FROM read_parquet({file_list}, hive_partitioning=true, union_by_name=true)"""
    rows = []
    for t, pet, res, j, cit, cid, cnr, d, disp, desc, path, year in con.execute(q).fetchall():
        try:
            iso = datetime.strptime(str(d), "%d-%m-%Y").date().isoformat()
        except ValueError:
            iso = f"{year}-01-01" if year else ""
        rows.append([clean(t), clean(pet), clean(res), clean(j), clean(cit), clean(cid), clean(cnr),
                     iso, clean(disp), clean(desc, DESC_SC), clean(path), int(year) if year else None])
    rows.sort(key=lambda r: r[7], reverse=True)
    cols = ["title", "petitioner", "respondent", "judge", "citation", "case_id", "cnr", "date",
            "disposal", "desc", "path", "year"]
    size = write("sc.json.gz", cols, rows)
    years = sorted({r[11] for r in rows if r[11]})
    return {"file": "sc.json.gz", "count": len(rows), "bytes": size,
            "years": [years[0], years[-1]] if years else []}


def hc_files() -> dict[str, list[str]]:
    """All metadata parquet files per court (court=XX_YY) from the bucket listing."""
    import subprocess
    out = subprocess.run(["aws", "s3", "ls", "--no-sign-request", "--recursive",
                          "s3://indian-high-court-judgments/metadata/parquet/"],
                         capture_output=True, text=True, check=True).stdout
    files: dict[str, list[str]] = {}
    for line in out.splitlines():
        key = line.split()[-1] if line.strip() else ""
        m = re.search(r"court=([0-9]+_[0-9]+)/", key)
        if m and key.endswith(".parquet"):
            files.setdefault(m.group(1), []).append("s3://indian-high-court-judgments/" + key)
    return files


BAD_FILES: list[str] = []
HC_HTTP = "https://indian-high-court-judgments.s3.ap-south-1.amazonaws.com/"
PDF_SETS: dict[tuple, set | None] = {}
PDF_STATS: dict[str, dict] = {}  # per court; a rebuilt court replaces its own counts


def _get(url: str, tries: int = 3) -> bytes | None:
    """GET a public S3 object; None when it does not exist (404/403)."""
    import time
    import urllib.error
    import urllib.request
    for k in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 404):
                return None
            err = exc
        except OSError as exc:
            err = exc
        time.sleep(2 * (k + 1))
    raise RuntimeError(f"S3 read failed: {url}: {err}")


def _listed(prefix: str) -> set:
    """File names under a data/pdf prefix from the bucket listing (paged)."""
    from urllib.parse import quote
    names, token = set(), None
    while True:
        url = HC_HTTP + "?list-type=2&max-keys=1000&prefix=" + quote(prefix) + (
            "&continuation-token=" + quote(token) if token else "")
        x = (_get(url) or b"").decode("utf-8", "replace")
        names |= {k.rsplit("/", 1)[1] for k in re.findall(r"<Key>([^<]*)</Key>", x)}
        m = re.search(r"<NextContinuationToken>([^<]*)", x)
        if not m:
            return names
        token = m.group(1)


def pdf_set(year: int, code: str, bench: str) -> set | None:
    """PDF files that really exist for one year/court/bench. The metadata lists some judgments
    whose PDF was never uploaded (e.g. MP Gwalior bench 2025-26); those rows get no PDF link.
    The tar index (data/tar/.../data.index.json) lists exactly the files under data/pdf/.
    None means the check itself failed: the link is then kept as before."""
    key = (year, code, bench)
    if key not in PDF_SETS:
        try:
            raw = _get(f"{HC_HTTP}data/tar/year={year}/court={code}/bench={bench}/data.index.json")
            if raw is not None:
                PDF_SETS[key] = {f for p in json.loads(raw).get("parts", []) for f in p.get("files", [])}
            else:
                PDF_SETS[key] = _listed(f"data/pdf/year={year}/court={code}/bench={bench}/")
        except (RuntimeError, ValueError) as exc:
            print("PDF CHECK SKIPPED", key, exc, flush=True)
            PDF_SETS[key] = None
    return PDF_SETS[key]


def hc_court(code: str, files: list[str]) -> tuple[str, dict]:
    """All rows of one High Court, grouped by year (or decade for old years).
    One file at a time: a damaged file is skipped and reported, not fatal."""
    groups, names = {}, {}
    for k in [k for k in PDF_SETS if k[1] == code]:  # a rebuild re-reads what exists now
        del PDF_SETS[k]
    stats = PDF_STATS[code] = {"checked": 0, "missing": 0, "unverified": 0}
    from concurrent.futures import ThreadPoolExecutor
    wanted = {(int(m.group(1)), m.group(2)) for m in (re.search(r"year=(\d{4})/court=[^/]+/bench=([^/]+)/", f) for f in files) if m}
    with ThreadPoolExecutor(12) as pool:  # read the PDF lists in parallel; results are cached
        list(pool.map(lambda yb: pdf_set(yb[0], code, yb[1]), sorted(wanted)))
    for f in files:
        m = re.search(r"year=(\d{4})/court=[^/]+/bench=([^/]+)/", f)
        if not m:
            continue
        year, bench = int(m.group(1)), m.group(2)
        label = str(year) if year >= DECADE_BEFORE else f"{year // 10 * 10}s"
        try:
            have = {r[0] for r in con.execute(
                f"DESCRIBE SELECT * FROM read_parquet('{f}', hive_partitioning=false)").fetchall()}
            want = ["title", "judge", "cnr", "decision_date", "disposal_nature", "description", "pdf_link", "court", "citation"]
            sel = ", ".join(c if c in have else f"NULL AS {c}" for c in want)  # mobile files lack some columns
            rows = con.execute(f"SELECT {sel} FROM read_parquet('{f}', hive_partitioning=false)").fetchall()
        except Exception as exc:  # damaged / unreadable file
            BAD_FILES.append(f"{f}: {type(exc).__name__}")
            print("SKIP", f, type(exc).__name__, str(exc)[:120], flush=True)
            continue
        have_pdf = pdf_set(year, code, bench)
        for t, j, cnr, d, disp, desc, link, cname, citation in rows:
            if cname:
                names[cname] = names.get(cname, 0) + 1
            iso = d.date().isoformat() if hasattr(d, "date") else str(d or "")[:10]
            file = os.path.basename(str(link)) if link else ""
            if file:
                stats["checked"] += 1
                if have_pdf is None:
                    stats["unverified"] += 1
                elif file not in have_pdf:
                    stats["missing"] += 1
                    file = ""
            groups.setdefault(label, []).append(
                [clean(t), clean(j), clean(cnr), iso, clean(disp), clean(desc, DESC_HC), bench, file, year, clean(citation)])
    for k in [k for k in PDF_SETS if k[1] == code]:  # free memory: ~19 million names in all courts
        del PDF_SETS[k]
    name = max(names, key=names.get) if names else code
    return name, groups


def build_court(code, files):
    name, groups = hc_court(code, files)
    if BAD_FILES:
        raise RuntimeError("Unreadable source files: " + "; ".join(BAD_FILES[:10]))
    if not groups:
        raise ValueError("Empty High Court: " + code)
    # Remove only this court's previous intermediate shards when redoing it.
    for old in OUT.glob(f"hc_{code}_*.json.gz"):
        old.unlink()
    shards = []
    for label in sorted(groups, reverse=True):
        rows = sorted(groups[label], key=lambda r: r[3], reverse=True)
        names, size = [], 0
        for k in range(0, len(rows), PART_ROWS):
            fname = f"hc_{code}_{label}_{k // PART_ROWS + 1}.json.gz"
            size += write(fname, ["title", "judge", "cnr", "date", "disposal", "desc", "bench", "file", "year", "citation"],
                          rows[k:k + PART_ROWS])
            names.append(fname)
        shards.append({"label": label, "files": names, "count": len(rows), "bytes": size})
    print("HC", code, name, sum(x["count"] for x in shards), flush=True)
    return {"code": code, "name": name, "shards": shards}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    snapshot = live_inventory()
    expected = inventory_groups(snapshot)
    if len(expected) < 26:
        raise ValueError("Expected SC and at least 25 High Courts")
    manifest = {"source": "registry.opendata.aws: indian-supreme-court-judgments, indian-high-court-judgments (CC-BY-4.0)",
                "hc": [], "citation_schema": 1}
    courts = {}
    pending = set(expected)
    for attempt in range(4):
        print("Inventory pass", attempt + 1, "groups to build:", sorted(pending), flush=True)
        for code in sorted(pending, key=lambda k: (k != "sc", k)):
            entries = expected.get(code)
            if not entries:
                raise ValueError("Source group disappeared: " + code)
            files = ["s3://" + row[0] + "/" + row[1] for row in entries]
            if code == "sc":
                manifest["sc"] = sc(files)
                print("SC", manifest["sc"], flush=True)
            else:
                courts[code] = build_court(code, files)
        latest = live_inventory()
        pending = changed_groups(snapshot, latest)
        if not pending:
            break
        print("Source changed; rebuilding only affected groups:", sorted(pending), flush=True)
        snapshot, expected = latest, inventory_groups(latest)
    else:
        raise RuntimeError("Source kept changing; existing published release left intact")
    manifest["hc"] = sorted(courts.values(), key=lambda c: c["name"])
    manifest["hc_count"] = sum(x["count"] for c in courts.values() for x in c["shards"])
    manifest["skipped_damaged_files"] = BAD_FILES
    manifest["hc_pdf_check"] = {k: sum(v[k] for v in PDF_STATS.values()) for k in ("checked", "missing", "unverified")}
    print("PDF CHECK", manifest["hc_pdf_check"], {c: v for c, v in PDF_STATS.items() if v["missing"]}, flush=True)
    manifest["updated_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    manifest["source_fingerprint"] = fingerprint(snapshot)
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    files = len(list(OUT.iterdir()))
    print("FILES", files, "HC rows", manifest["hc_count"], flush=True)
    if files > 990:
        raise SystemExit("too many release assets; raise DECADE_BEFORE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
