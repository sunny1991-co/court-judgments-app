"""Our own copies of the ILR (M.P.) digests and the High Court rule books listed on mphc.gov.in/ilr.

The MP catalogue (mp_legal_catalogue.py) lists these books with their official link; this keeps a copy of
each PDF, byte for byte as the High Court publishes it (nothing added or changed), in the GitHub release
`mp-ilr-digests`, so an advocate can still open the book when mphc.gov.in is slow or down (it often does
not answer at night). Each catalogue entry gets "copy": {"url", "sha256", "bytes", "saved"}. A copy is
kept when the source fails later; the book is downloaded again only when the size the court reports
changes (and a new copy saved only when its bytes differ).

Usage: python pipeline/mp_ilr_copies.py out/mp_legal.json
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import mp_legal_catalogue as M

REPO = "sunny1991-co/court-judgments-app"
TAG = "mp-ilr-digests"
MAX = 300 * 1024 ** 2               # the 2023 yearly digest alone is 110 MB
SOURCE = re.compile(r"^https://mphc\.gov\.in/ilr/docs/[^/?#]+\.pdf$", re.I)


def asset_name(url: str, sha: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", url.rsplit("/", 1)[1].rsplit(".", 1)[0]).strip("_")[:80] or "ilr"
    return f"{stem}_{sha[:12]}.pdf"


def gh(*args, check=True):
    return subprocess.run(["gh", *args], check=check, capture_output=True, text=True)


def gh_upload(path: Path) -> str:
    if gh("release", "view", TAG, check=False).returncode:
        gh("release", "create", TAG, "--title", "ILR (M.P.) digests - our copies", "--latest=false", "--notes",
           "Unchanged copies of the ILR (M.P.) digests and High Court rule books published at https://mphc.gov.in/ilr/ .")
    have = {a["name"] for a in json.loads(gh("release", "view", TAG, "--json", "assets").stdout)["assets"]}
    if path.name not in have:
        gh("release", "upload", TAG, str(path))
    return f"https://github.com/{REPO}/releases/download/{TAG}/{path.name}"


def save(catalogue: dict, read=lambda url: M.read(M.clean_url(url), MAX), upload=gh_upload) -> dict:
    today = datetime.now(timezone.utc).date().isoformat()
    done = {"saved": 0, "same": 0, "failed": 0}
    for d in catalogue.get("documents", []):
        if d.get("source") != "ilr" or d.get("status") != "verified_pdf" or not SOURCE.match(d.get("url", "")):
            continue
        if d.get("copy") and d["copy"].get("bytes") == d.get("bytes"):
            done["same"] += 1                       # the size the court reports is unchanged: no download
            continue
        try:
            data = read(d["url"])
            if b"%PDF-" not in data[:1024]:
                raise ValueError("not a PDF")
        except Exception as e:                      # keep the copy we have; try again next run
            done["failed"] += 1
            print("ILR copy not refreshed:", d["title"][:80], type(e).__name__, str(e)[:120], flush=True)
            continue
        sha = hashlib.sha256(data).hexdigest()
        if d.get("copy", {}).get("sha256") == sha:
            done["same"] += 1
            continue
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / asset_name(d["url"], sha)
            path.write_bytes(data)
            url = upload(path)
        d["copy"] = {"url": url, "sha256": sha, "bytes": len(data), "saved": today}
        done["saved"] += 1
        print("ILR copy saved:", d["title"][:80], len(data), flush=True)
    return done


def carry(catalogue: dict, previous: dict) -> None:
    """A rebuilt catalogue starts from the seed; bring back the copies already made."""
    old = {d["url"]: d["copy"] for d in previous.get("documents", []) if d.get("copy")}
    for d in catalogue.get("documents", []):
        if d["url"] in old and "copy" not in d:
            d["copy"] = old[d["url"]]


if __name__ == "__main__":
    path = Path(sys.argv[1])
    cat = json.loads(path.read_text(encoding="utf-8"))
    if len(sys.argv) > 2 and Path(sys.argv[2]).is_file():
        carry(cat, json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")))
    print(json.dumps(save(cat)), flush=True)
    path.write_text(json.dumps(cat, ensure_ascii=False, indent=1), encoding="utf-8")
