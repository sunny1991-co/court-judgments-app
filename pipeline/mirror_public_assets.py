"""Download public release assets using their advertised browser URLs.
One paginated API listing, not an authenticated API request per file.
Verify size and SHA-256 (when advertised); never deploy a partial download.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

# GitHub's release CDN can briefly return 502/504 for otherwise valid assets.
# Keep curl's default transient-status retry policy, but allow a longer window.
CURL_RETRY_ARGS = [
    "--retry", "5",
    "--retry-delay", "10",
    "--retry-max-time", "300",
    "--max-time", "180",
]


def inventory(repo):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("invalid repository")
    release = json.loads(subprocess.check_output(["gh", "api", f"repos/{repo}/releases/tags/data-latest"]))
    rid = int(release["id"])
    pages = json.loads(subprocess.check_output(["gh", "api", "--paginate", "--slurp", f"repos/{repo}/releases/{rid}/assets?per_page=100"]))
    assets = [a for page in pages for a in page]
    out = {}
    for a in assets:
        name = a["name"]
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name) or name in (".", "..") or name in out:
            raise ValueError("invalid or duplicate asset name")
        expected = f"https://github.com/{repo}/releases/download/data-latest/{name}"
        if a["browser_download_url"] != expected or a.get("state") != "uploaded":
            raise ValueError("invalid asset URL or incomplete upload: " + name)
        out[name] = (expected, int(a["size"]), a.get("digest") or "", int(a["id"]))
    if "manifest.json" not in out or len(out) <= 10:
        raise ValueError("incomplete release inventory")
    return out


def valid(path, size, digest):
    if not path.is_file() or path.stat().st_size != size:
        return False
    if digest:
        with path.open("rb") as f:
            return digest == "sha256:" + hashlib.file_digest(f, "sha256").hexdigest()
    return True


def download(directory, pair):
    name, (url, size, digest, _) = pair
    dest = directory / name
    temp = directory / (name + ".part")
    if valid(dest, size, digest):
        return
    try:
        subprocess.run(
            [
                "curl", "--fail", "--silent", "--show-error", "--location",
                "--proto", "=https", "--proto-redir", "=https",
                *CURL_RETRY_ARGS,
                "--output", str(temp), url,
            ],
            check=True,
        )
        if not valid(temp, size, digest):
            raise ValueError("asset size or hash mismatch: " + name)
        temp.replace(dest)
    finally:
        temp.unlink(missing_ok=True)


def main(directory):
    repo = os.environ["GITHUB_REPOSITORY"]
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    assets = inventory(repo)
    with ThreadPoolExecutor(max_workers=4) as pool:
        for _ in pool.map(lambda pair: download(directory, pair), assets.items()):
            pass
    if inventory(repo) != assets:
        raise RuntimeError("release changed during mirror; refuse to deploy mixed snapshot")
    print("Verified public release assets:", len(assets))


if __name__ == "__main__":
    main(sys.argv[1])
