"""Restore published law state without mistaking an HTTP failure for an empty archive."""
import json
import os
import sys
from pathlib import Path
from pipeline.mirror_public_assets import inventory, download

def restore(directory, mode):
    if mode not in ("archive", "gazette"):
        raise ValueError("unknown mode")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    repo = os.environ["GITHUB_REPOSITORY"]
    assets = inventory(repo)
    names = ("law_archive.json","acts.json","gazette_updates.json") if mode == "archive" else ("gazette_updates.json",)
    if mode == "archive" and "law_archive.json" not in assets:
        raise RuntimeError("Published archive index missing; do not replace existing collection")
    for name in names:
        if name not in assets:
            print("Optional release file absent:", name)
            continue
        download(directory,(name,assets[name]))
        data=json.loads((directory/name).read_text(encoding="utf-8"))
        if not isinstance(data,dict):
            raise ValueError("Invalid published JSON: "+name)
        if name=="law_archive.json" and (not isinstance(data.get("entries"),dict) or not data["entries"]):
            raise ValueError("Invalid or empty published archive")
        if name=="gazette_updates.json" and not isinstance(data.get("entries"),list):
            raise ValueError("Invalid published Gazette feed")
    current=inventory(repo)
    if any(current.get(name)!=assets.get(name) for name in names):
        raise RuntimeError("Law state changed during restore; refuse to use mixed snapshot")

if __name__=="__main__":
    restore(sys.argv[1],sys.argv[2])
