"""Keep judgments that the public source dropped, instead of stopping the whole daily update.

On 29-12-2026 the eCourts dataset lost 20 rows of one High Court year (court 27_1, 2025: 386,281 -> 386,261),
and check_snapshot.py (rightly) refused to publish a smaller index, so nothing was updated for days. Our rule
is to keep old data: for a High Court year that shrank a little, the rows of the published shard that are no
longer in the new build are added back (matched by CNR, date and PDF file, or the whole row when there is no CNR), and the
manifest records how many were kept. A large drop is left alone, so check_snapshot.py still stops it for a
person to look at (it may be a broken source, not a correction).

Usage: python pipeline/keep_dropped.py <old manifest.json> <out dir>   (downloads old shards with gh)
"""
from __future__ import annotations

import gzip
import json
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

PART_ROWS = 60_000          # same as build_index.py
MAX_KEEP = 2_000            # rows per court-year; more than this needs a person
MAX_SHARE = 0.01            # and at most 1% of that court-year


def _read(path: Path) -> dict:
    return json.loads(gzip.decompress(path.read_bytes()))


def _write(path: Path, cols: list, rows: list) -> int:
    with open(path, "wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=9, mtime=0) as gz:
        gz.write(json.dumps({"cols": cols, "rows": rows}, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    return path.stat().st_size


def _key(row: list) -> str:
    # One case (CNR) has many orders, so the order's date and PDF file name go with it; a row without a
    # CNR is matched as a whole.
    if len(row) > 7 and row[2]:
        return json.dumps([row[2], row[3], row[7]], ensure_ascii=False)
    return json.dumps(row, ensure_ascii=False)


def gh_download(names: list[str], dest: Path) -> None:
    args = ["gh", "release", "download", "data-latest", "-D", str(dest), "--clobber"]
    for n in names:
        args += ["-p", n]
    subprocess.run(args, check=True)


def keep(old: dict, out: Path, download=gh_download) -> dict:
    """Add dropped rows back into out/ and its manifest. Returns {"court/label": rows kept}."""
    manifest_path = out / "manifest.json"
    new = json.loads(manifest_path.read_text(encoding="utf-8"))
    new_courts = {c["code"]: c for c in new["hc"]}
    kept = {}
    for court in old.get("hc", []):
        nc = new_courts.get(court["code"])
        if not nc:
            continue
        new_shards = {s["label"]: s for s in nc["shards"]}
        for shard in court["shards"]:
            ns = new_shards.get(shard["label"])
            if not ns or ns["count"] >= shard["count"]:
                continue
            drop = shard["count"] - ns["count"]
            if drop > MAX_KEEP or drop > shard["count"] * MAX_SHARE:
                print("too many dropped, left for review:", court["code"], shard["label"], drop, flush=True)
                continue
            with tempfile.TemporaryDirectory() as tmp:
                download(shard["files"], Path(tmp))
                old_rows, cols = [], None
                for name in shard["files"]:
                    d = _read(Path(tmp) / name)
                    cols = cols or d["cols"]
                    old_rows += d["rows"]
            rows, new_cols = [], None
            for name in ns["files"]:
                d = _read(out / name)
                new_cols = new_cols or d["cols"]
                rows += d["rows"]
            if cols != new_cols:
                print("columns changed, left for review:", court["code"], shard["label"], flush=True)
                continue
            have = Counter(_key(r) for r in rows)      # a multiset: the same order can be listed twice
            back = []
            for r in old_rows:
                k = _key(r)
                if have[k]:
                    have[k] -= 1
                else:
                    back.append(r)
            if not back:
                continue
            rows = sorted(rows + back, key=lambda r: r[3], reverse=True)
            for name in ns["files"]:
                (out / name).unlink()
            prefix = f"hc_{court['code']}_{shard['label']}_"
            names, size = [], 0
            for k in range(0, len(rows), PART_ROWS):
                name = f"{prefix}{k // PART_ROWS + 1}.json.gz"
                size += _write(out / name, cols, rows[k:k + PART_ROWS])
                names.append(name)
            ns.update(files=names, count=len(rows), bytes=size)
            kept[f"{court['code']}/{shard['label']}"] = len(back)
            print("kept from previous build:", court["code"], shard["label"], len(back), flush=True)
    if kept:
        new["hc_count"] = sum(s["count"] for c in new["hc"] for s in c["shards"])
        new["kept_from_previous"] = {**old.get("kept_from_previous", {}), **kept}
        manifest_path.write_text(json.dumps(new, ensure_ascii=False, indent=1), encoding="utf-8")
    return kept


if __name__ == "__main__":
    keep(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), Path(sys.argv[2]))
