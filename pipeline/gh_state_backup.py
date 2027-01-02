"""Our own copy of Rajasthan and Allahabad (UP) High Court judgment PDFs, in GitHub Releases.

Owner (28-12-2026): after MP, "UP aur Rajasthan ki apni PDF bhi" (priority MP, then Rajasthan, then UP).
The PDFs are the eCourts open-data copies (Dattam Labs, AWS Open Data Registry, CC BY 4.0), bytes
unchanged, the same files the app already links. Newest judgments first; Rajasthan before UP in each run.

Same bundles as the MP stores (pipeline.hf_mp_backup): plain month tars, at most about 1 GB, as release
assets <court>-pdfs-<year>/<year-month>-<part>.tar; the index of each court (<court>_pdfs_index.json.gz in
release state-pdfs-index) is uploaded only after its bundles, so it never names a missing file. Each
court stops at its own size limit (GH_STATE_MAX_GB, default 100 GB per court).

Usage: python -m pipeline.gh_state_backup <work_dir> <data_dir>   (needs the gh CLI with GH_TOKEN)
"""
import gzip
import json
import os
import re
import sys
import time
from pathlib import Path

from pipeline import gh_mp_backup as G
from pipeline import hc_pdf_archive as H
from pipeline import hf_mp_backup as B

INDEX_TAG = "state-pdfs-index"
MAX_BYTES = int(float(os.environ.get("GH_STATE_MAX_GB", "100")) * 1024 ** 3)
MAX_FILES = int(os.environ.get("GH_STATE_MAX_FILES", "6000"))     # per court per run
COURTS = {   # in this order: Rajasthan first (owner's priority)
    "rj": {"code": H.RJ_CODE, "bench": H.RJ_BENCH, "file": H.RJ_FILE, "name": "Rajasthan High Court"},
    "up": {"code": H.AHC.code, "bench": H.UP_BENCH, "file": H.UP_FILE, "name": "Allahabad High Court"},
}
NOTES = ("Our own backup of {name} judgment PDFs (original bytes, unchanged), from the Indian High Court "
         "Judgments open data (Dattam Labs, AWS Open Data Registry, CC BY 4.0). Plain tar month bundles; the "
         "index is in release state-pdfs-index ({court}_pdfs_index.json.gz).")


def index_name(court):
    return f"{court}_pdfs_index.json.gz"


def asset_of(court):
    def f(path):
        """pdfs/2025/2025-03-001.tar -> (rj-pdfs-2025, 2025-03-001.tar)"""
        _, year, name = path.split("/")
        return f"{court}-pdfs-{year}", name
    return f


def shard_order(name):
    """hc_8_9_2026_2.json.gz -> sorts newest year first, then its parts; decades ('1990s') last."""
    m = re.fullmatch(r"hc_\d+_\d+_(\d{4}|\d{3}0s)_(\d+)\.json\.gz", name)
    return (-int(m.group(1)[:4]), int(m.group(2))) if m else (0, 0)


def candidates(data_dir, court, have, want):
    """Up to `want` judgments of this court not in `have` (index files + failed), newest first:
    [(eCourts link, {"date", "kind": "ecourts", "for": link})]. Shards are read newest year first and
    reading stops once enough are found, so a run never holds the whole court's list in memory."""
    c = COURTS[court]
    out, seen = [], set()
    files = sorted((p for p in Path(data_dir).glob(f"hc_{c['code']}_*.json.gz")), key=lambda p: shard_order(p.name))
    for p in files:
        t = json.loads(gzip.decompress(p.read_bytes()))
        if t.get("cols") != H.EC_COLS:
            continue
        for r in t.get("rows", []):
            bench, file, year = r[6], str(r[7] or ""), r[8]
            date = H.file_date(file) or str(r[3] or "")
            if not (bench in c["bench"] and c["file"].match(file) and isinstance(year, int) and H.DATE.match(date)):
                continue
            u = H.up_url(year, bench, file, c["code"])
            if u in have or u in seen or not H.allowed(u):
                continue
            seen.add(u)
            out.append((u, {"date": date, "kind": "ecourts", "for": u}))
        if len(out) >= want:
            break
    return sorted(out, key=lambda x: (x[1]["date"], x[0]), reverse=True)


def load_index(work, court):
    name = index_name(court)
    if G.gh("release", "download", INDEX_TAG, "-R", G.REPO, "-p", name, "-D", str(Path(work) / "prev"),
            check=False).returncode == 0:
        index = json.loads(gzip.decompress((Path(work) / "prev" / name).read_bytes()))
        if index.get("schema") != B.SCHEMA:
            raise ValueError("index has another layout")
        return index
    if os.environ.get(f"GH_FIRST_RUN_{court.upper()}") == "1":
        r = G.gh("release", "view", INDEX_TAG, "-R", G.REPO, "--json", "assets", "--jq", ".assets[].name", check=False)
        if r.returncode == 0 and name in r.stdout.split():
            raise RuntimeError(f"{name} exists but could not be downloaded; refusing to start over")
        return {"schema": B.SCHEMA, "files": {}, "parts": {}, "failed": {}}
    raise RuntimeError(f"previous {name} missing; set GH_FIRST_RUN_{court.upper()}=1 only for its very first run")


def backup(work, data_dir, court, fetcher=B.fetch, upload=G.upload, publish=None):
    Path(work).mkdir(parents=True, exist_ok=True)
    index = load_index(work, court)
    have = set(index["files"]) | set(index["failed"])
    cands = candidates(data_dir, court, have, MAX_FILES * 3)
    if not cands and not index["files"]:
        raise RuntimeError(f"no {court} judgments in the published lists; refusing to run")
    tars, rows, stats = B.run(index, cands, fetcher=fetcher, workers=12, max_bytes=MAX_BYTES, max_files=MAX_FILES)
    stats.pop("pending", None)    # only this run's slice was listed
    print(json.dumps({"store": "github-releases", "court": court, **stats}), flush=True)
    if not rows:
        return stats
    name = COURTS[court]["name"]
    urls = upload(work, tars, asset_of=asset_of(court), title=f"{name} PDFs",
                  notes=NOTES.format(name=name, court=court))
    for r in rows.values():
        r[0] = urls[r[0]]
    index.update(attribution=NOTES.format(name=name, court=court),
                 updated_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), last_run=stats,
                 cols=["bundle_url", "offset", "size", "sha256", "date", "kind", "source"])
    out = Path(work) / index_name(court)
    out.write_bytes(gzip.compress(json.dumps(index, separators=(",", ":")).encode(), mtime=0))
    (publish or publish_index)(out)
    return stats


def publish_index(path):
    if G.gh("release", "view", INDEX_TAG, "-R", G.REPO, check=False).returncode:
        G.gh("release", "create", INDEX_TAG, "-R", G.REPO, "--title", "Rajasthan and UP High Court PDFs: index",
             "--notes", "Indexes of our own Rajasthan and UP High Court PDF backups.", "--latest=false")
    G.gh("release", "upload", INDEX_TAG, str(path), "--clobber", "-R", G.REPO)


def main(work, data_dir):
    Path(work).mkdir(parents=True, exist_ok=True)
    return {court: backup(work, data_dir, court) for court in COURTS}


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
