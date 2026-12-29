"""Where each of our own judgment PDFs is kept, split into 256 small files the app reads one at a time.

Our copies (owner, 28-12-2026) sit inside plain tar month bundles: MP in the Hugging Face dataset and in
GitHub Releases (mp-pdfs-*), Rajasthan and UP in GitHub Releases (rj-pdfs-*, up-pdfs-*). Since eCourts
stopped serving single High Court PDFs (29-12-2026), the app opens a judgment from our copy: it reads
pdfl_<xx>.json.gz (xx = the low byte of the FNV-1a hash of the judgment's PDF link, as the app links it),
asks for just that PDF's bytes from the bundle (an HTTP range) and checks their SHA-256.

Each file: {"schema": 1, "bundles": [bundle URL, ...], "rows": {pdf link: [bundle no., offset, size, sha256]}}.
A judgment is listed under the court's link and, when we saved it from the eCourts copy, that link too.

Usage: python -m pipeline.pdf_lookup <out_dir>
"""
import gzip
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

REPO = os.environ.get("GITHUB_REPOSITORY", "sunny1991-co/court-judgments-app")
HF = "https://huggingface.co/datasets/ayansh0979/mp-high-court-judgments/resolve/main/"
GH = f"https://github.com/{REPO}/releases/download/"
INDEXES = [("hf", HF + "index.json.gz"), ("gh", GH + "mp-pdfs-index/gh_mp_index.json.gz"),
           ("gh", GH + "state-pdfs-index/rj_pdfs_index.json.gz"), ("gh", GH + "state-pdfs-index/up_pdfs_index.json.gz")]
BUNDLE = re.compile(r"^(?:" + re.escape(HF) + r"pdfs/\d{4}/\d{4}-\d{2}-\d{3}\.tar|" + re.escape(GH) +
                    r"(?:mp|rj|up)-pdfs-\d{4}/\d{4}-\d{2}-\d{3}\.tar)$")
KEY = re.compile(r"^https://(?:mphc\.gov\.in/|indian-high-court-judgments\.s3\.ap-south-1\.amazonaws\.com/data/pdf/)\S+\.pdf$")
SHA = re.compile(r"^[0-9a-f]{64}$")
MAX_PDF = 20 * 1024 ** 2


def shard(url):
    """Low byte of the 32-bit FNV-1a hash of the link's UTF-8 bytes, as 2 hex digits (same as app.js)."""
    h = 0x811C9DC5
    for b in url.encode():
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return f"{h & 0xFF:02x}"


def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "KaagazKit"}), timeout=180) as r:
        return json.loads(gzip.decompress(r.read()))


def build(indexes):
    """indexes: [(kind, index dict)] -> {shard: {"bundles": [...], "rows": {...}}}"""
    out = {}
    for kind, index in indexes:
        if index.get("schema") != 1:
            raise ValueError("index has another layout")
        for key, r in index.get("files", {}).items():
            bundle = (HF + r[0]) if kind == "hf" else r[0]
            off, size, sha, src = r[1], r[2], r[3], r[6] if len(r) > 6 else ""
            if not (BUNDLE.match(bundle) and isinstance(off, int) and off >= 0 and isinstance(size, int)
                    and 0 < size <= MAX_PDF and SHA.match(str(sha))):
                continue
            for k in {key, src}:
                if k and KEY.match(k):
                    s = out.setdefault(shard(k), {"schema": 1, "bundles": [], "at": {}, "rows": {}})
                    if bundle not in s["at"]:
                        s["at"][bundle] = len(s["bundles"])
                        s["bundles"].append(bundle)
                    s["rows"].setdefault(k, [s["at"][bundle], off, size, sha])
    for s in out.values():
        del s["at"]
    return out


def main(out_dir):
    got = []
    for kind, url in INDEXES:
        got.append((kind, fetch(url)))
    total = sum(len(i.get("files", {})) for _, i in got)
    if total < 10000:
        raise RuntimeError(f"only {total} PDFs in our indexes; refusing to publish a smaller lookup")
    shards = build(got)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for i in range(256):
        s = shards.get(f"{i:02x}", {"schema": 1, "bundles": [], "rows": {}})
        (out / f"pdfl_{i:02x}.json.gz").write_bytes(
            gzip.compress(json.dumps(s, separators=(",", ":")).encode(), mtime=0))
    keys = sum(len(s["rows"]) for s in shards.values())
    print(json.dumps({"pdfs": total, "links": keys, "files": 256}), flush=True)
    return keys


if __name__ == "__main__":
    main(sys.argv[1])
