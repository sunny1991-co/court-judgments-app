"""Second free store for our own MP High Court judgment PDFs: GitHub Releases of this repository.

Owner's choice (28-12-2026): "GitHub Releases wala muft rasta shuru karo". The Hugging Face dataset
(pipeline.hf_mp_backup) holds up to 17 GB; the rest goes here. The same candidates are used, taken
from the other end (oldest first), and every judgment already in the Hugging Face index is skipped,
so the two stores do not hold the same judgment twice and meet in the middle.

Bundles are the same plain month tars, uploaded as release assets: release mp-pdfs-<year>, asset
<year-month>-<part>.tar (about 1 GB each, far below GitHub's 2 GB asset and 1,000-asset limits).
The index (release mp-pdfs-index, gh_mp_index.json.gz) is uploaded only after its bundles, so it
never names a missing file. Release assets answer HTTP range requests, so one PDF can be read back.

Usage: python -m pipeline.gh_mp_backup <work_dir> <data_dir>   (needs the gh CLI with GH_TOKEN)
"""
import gzip
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from pipeline import hf_mp_backup as B

REPO = os.environ.get("GITHUB_REPOSITORY", "sunny1991-co/court-judgments-app")
INDEX_TAG, INDEX = "mp-pdfs-index", "gh_mp_index.json.gz"
HF_INDEX = "https://huggingface.co/datasets/ayansh0979/mp-high-court-judgments/resolve/main/index.json.gz"
MAX_BYTES = int(float(os.environ.get("GH_MAX_GB", "200")) * 1024 ** 3)
MAX_FILES = int(os.environ.get("GH_MAX_FILES", "6000"))
NOTES = ("Our own backup of MP High Court judgment PDFs (original bytes, unchanged), from mphc.gov.in and the "
         "Indian High Court Judgments open data (Dattam Labs, AWS Open Data Registry, CC BY 4.0). Plain tar month "
         "bundles; the index is in release mp-pdfs-index (gh_mp_index.json.gz).")


def asset(path):
    """pdfs/2015/2015-03-001.tar -> (release tag, asset name)."""
    _, year, name = path.split("/")
    return f"mp-pdfs-{year}", name


def plan(cands, hf_files, own_files):
    """Candidates for this store: oldest first, none that either store already holds."""
    return [(u, m) for u, m in reversed(cands) if m["for"] not in hf_files and m["for"] not in own_files]


def gh(*args, check=True):
    return subprocess.run(["gh", *args], check=check, capture_output=True, text=True)


def upload(work, tars, asset_of=asset, title="MP High Court PDFs", notes=NOTES):
    """Each bundle to its year's release (made when missing). Returns {bundle path: download URL}."""
    urls = {}
    for path, data in sorted(tars.items()):
        tag, name = asset_of(path)
        if gh("release", "view", tag, "-R", REPO, check=False).returncode:
            gh("release", "create", tag, "-R", REPO, "--title", f"{title} {tag[-4:]}", "--notes", notes,
               "--latest=false")
        f = Path(work) / name
        f.write_bytes(data)
        for attempt in range(4):
            r = gh("release", "upload", tag, str(f), "-R", REPO, check=False)
            if not r.returncode:
                break
            time.sleep(30 * (attempt + 1))
        else:
            raise RuntimeError(f"upload failed: {tag}/{name}: {r.stderr[:200]}")
        f.unlink()
        urls[path] = f"https://github.com/{REPO}/releases/download/{tag}/{name}"
    return urls


def main(work, data_dir):
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(HF_INDEX, timeout=120) as r:
        hf = json.loads(gzip.decompress(r.read()))
    if hf.get("schema") != B.SCHEMA or len(hf.get("files", {})) < 1000:
        raise RuntimeError("Hugging Face index not readable; refusing to run (would copy its PDFs twice)")
    if gh("release", "download", INDEX_TAG, "-R", REPO, "-p", INDEX, "-D", str(work / "prev"),
          check=False).returncode == 0:
        index = json.loads(gzip.decompress((work / "prev" / INDEX).read_bytes()))
        if index.get("schema") != B.SCHEMA:
            raise ValueError("index has another layout")
    elif os.environ.get("GH_FIRST_RUN") == "1":
        # Never start over on top of an index that exists but could not be downloaded.
        r = gh("release", "view", INDEX_TAG, "-R", REPO, "--json", "assets", "--jq", ".assets[].name", check=False)
        if r.returncode == 0 and INDEX in r.stdout.split():
            raise RuntimeError("the GitHub index exists but could not be downloaded; refusing to start over")
        index = {"schema": B.SCHEMA, "files": {}, "parts": {}, "failed": {}}
    else:
        raise RuntimeError("previous GitHub index missing; set GH_FIRST_RUN=1 only for the very first run")
    cands = B.candidates(data_dir)
    if len(cands) < 1000:
        raise RuntimeError(f"only {len(cands)} MP candidates; refusing to run")
    todo = plan(cands, hf["files"], index["files"])
    tars, rows, stats = B.run(index, todo, workers=12, max_bytes=MAX_BYTES, max_files=MAX_FILES)
    stats["hf_total"] = len(hf["files"])
    print(json.dumps({"store": "github-releases", **stats}), flush=True)
    if not rows:
        return stats
    urls = upload(work, tars)
    for r in rows.values():
        r[0] = urls[r[0]]
    index.update(attribution=B.ATTRIBUTION, updated_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                 last_run=stats, cols=["bundle_url", "offset", "size", "sha256", "date", "kind", "source"])
    out = work / INDEX
    out.write_bytes(gzip.compress(json.dumps(index, separators=(",", ":")).encode(), mtime=0))
    if gh("release", "view", INDEX_TAG, "-R", REPO, check=False).returncode:
        gh("release", "create", INDEX_TAG, "-R", REPO, "--title", "MP High Court PDFs: index", "--notes", NOTES,
           "--latest=false")
    gh("release", "upload", INDEX_TAG, str(out), "--clobber", "-R", REPO)
    return stats


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
