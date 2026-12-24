"""Download public release assets using their advertised browser URLs.
One paginated API listing, not an authenticated API request per file.
Verify size and SHA-256 (when advertised); never deploy a partial download.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

def inventory(repo):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("invalid repository")
    release = json.loads(subprocess.check_output(["gh","api",f"repos/{repo}/releases/tags/data-latest"]))
    rid = int(release["id"])
    # Page by hand: `gh api --paginate` can stop after the first page without an error. A short
    # listing once made a run miss hc_pdf_archive.json.gz, start a fresh index and overwrite the
    # real one (23-12-2026). The listing must hold every asset the release itself reports.
    assets = []
    for n in range(1, 101):
        page = json.loads(subprocess.check_output(["gh","api",f"repos/{repo}/releases/{rid}/assets?per_page=100&page={n}"]))
        assets += page
        if len(page) < 100:
            break
    expected_count = len(release.get("assets") or [])
    if len(assets) < expected_count:
        raise ValueError(f"incomplete release inventory: listed {len(assets)} of {expected_count} assets")
    out = {}
    for a in assets:
        name = a["name"]
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name) or name in (".","..") or name in out:
            raise ValueError("invalid or duplicate asset name")
        expected = f"https://github.com/{repo}/releases/download/data-latest/{name}"
        if a["browser_download_url"] != expected or a.get("state") != "uploaded":
            raise ValueError("invalid asset URL or incomplete upload: "+name)
        out[name] = (expected,int(a["size"]),a.get("digest") or "",int(a["id"]))
    if "manifest.json" not in out or len(out)<=10:
        raise ValueError("incomplete release inventory")
    return out

def valid(path, size, digest):
    if not path.is_file() or path.stat().st_size!=size:
        return False
    if digest:
        with path.open("rb") as f:
            return digest=="sha256:"+hashlib.file_digest(f,"sha256").hexdigest()
    return True

def download(directory, pair):
    name,(url,size,digest,_)=pair
    dest=directory/name
    temp=directory/(name+".part")
    if valid(dest,size,digest):
        return
    try:
        subprocess.run(["curl","--fail","--silent","--show-error","--location","--proto","=https","--proto-redir","=https","--retry","6","--retry-all-errors","--retry-delay","15","--max-time","180","--output",str(temp),url],check=True)
        if not valid(temp,size,digest):
            raise ValueError("asset size or hash mismatch: "+name)
        temp.replace(dest)
    finally:
        temp.unlink(missing_ok=True)

def clear_snapshot(directory):
    """Remove every file from a rejected snapshot before retrying a fresh inventory."""
    for path in directory.iterdir():
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink(missing_ok=True)

def main(directory):
    repo=os.environ["GITHUB_REPOSITORY"]
    directory=Path(directory)
    directory.mkdir(parents=True,exist_ok=True)
    # Archive jobs can replace journal_pdf_archive.json while a mirror is downloading
    # the release. Retry only when the advertised release inventory actually changed;
    # otherwise preserve the original integrity failure and refuse deployment.
    for attempt in range(3):
        assets=inventory(repo)
        clear_snapshot(directory)
        try:
            with ThreadPoolExecutor(max_workers=4) as pool:
                for _ in pool.map(lambda pair: download(directory,pair), assets.items()):
                    pass
        except ValueError:
            current=inventory(repo)
            if current != assets and attempt < 2:
                print(f"Release changed during download; retrying fresh snapshot ({attempt + 2}/3)",flush=True)
                continue
            raise
        current=inventory(repo)
        if current != assets:
            if attempt < 2:
                print(f"Release changed after download; retrying fresh snapshot ({attempt + 2}/3)",flush=True)
                continue
            raise RuntimeError("release kept changing during mirror; refuse to deploy mixed snapshot")
        print("Verified public release assets:",len(assets))
        return
    raise RuntimeError("could not obtain a stable release snapshot")

if __name__=="__main__":
    main(sys.argv[1])
