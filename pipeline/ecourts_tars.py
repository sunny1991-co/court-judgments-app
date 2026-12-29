"""eCourts open-data High Court PDFs, read from the dataset's tar bundles.

On 29-12-2026 (about 00:00 UTC) the Indian High Court Judgments bucket stopped serving single PDFs
(data/pdf/...: 403 Access Denied, for every court and year) while the same PDFs stay public in tar
bundles: data/tar/year=Y/court=C/bench=B/part-<time>.tar, listed in that folder's data.index.json
(which part holds which file name). This reads a wanted PDF from its part (data.tar or part-<time>.tar): the part is downloaded once,
its PDFs are unpacked to disk, and the next PDFs of the same part are read from there. A few parts are
kept; the oldest are deleted. Bytes are unchanged (the caller checks them as before).
"""
import hashlib
import json
import os
import re
import shutil
import tarfile
import tempfile
import threading
from collections import OrderedDict
from pathlib import Path
from urllib.parse import unquote
from urllib.request import Request, urlopen

ROOT = "https://indian-high-court-judgments.s3.ap-south-1.amazonaws.com/"
PDF_URL = re.compile(re.escape(ROOT) + r"data/pdf/year=(\d{4})/court=(\d{1,2}_\d{1,2})/bench=([a-z0-9_]+)/([^/]+\.pdf)$")
PART = re.compile(r"^(?:part-\d{8}T\d{6}Z|data)\.tar$")
NAME = re.compile(r"^[A-Za-z0-9_.-]+\.pdf$")
KEEP_PARTS = int(os.environ.get("TAR_KEEP_PARTS", "12"))
MAX_BYTES = int(float(os.environ.get("TAR_MAX_GB", "60")) * 1024 ** 3)       # downloaded per run
UA = {"User-Agent": "KaagazKit open court archive/1.0"}


class NotInTars(ValueError):
    """The bundles do not hold this PDF (permanent for this file)."""


def _get(url, timeout=120):
    return urlopen(Request(url, headers=UA), timeout=timeout)


class TarSource:
    def __init__(self, work=None, opener=_get, keep=KEEP_PARTS, max_bytes=MAX_BYTES):
        self.work = Path(work or tempfile.mkdtemp(prefix="ecourts-tars-"))
        self.open, self.keep, self.max_bytes = opener, keep, max_bytes
        self.indexes, self.parts = {}, OrderedDict()           # folder -> {file: part}; part key -> dir
        self.lock, self.locks = threading.Lock(), {}
        self.downloaded = 0
        self.stats = {"parts": 0, "bytes": 0, "pdfs": 0}

    def _key_lock(self, key):
        with self.lock:
            return self.locks.setdefault(key, threading.Lock())

    def folder(self, year, court, bench):
        return f"{ROOT}data/tar/year={year}/court={court}/bench={bench}/"

    def index(self, folder):
        with self._key_lock(folder):
            if folder not in self.indexes:
                with self.open(folder + "data.index.json") as r:
                    d = json.loads(r.read())
                where = {}
                for p in d.get("parts", []):
                    if PART.match(str(p.get("name", ""))):
                        for f in p.get("files", []):
                            if isinstance(f, str) and NAME.match(f):
                                where[f] = p["name"]
                self.indexes[folder] = where
            return self.indexes[folder]

    def part(self, folder, name):
        key = folder + name
        with self._key_lock(key):
            with self.lock:
                if key in self.parts:
                    self.parts.move_to_end(key)
                    return self.parts[key]
                if self.downloaded >= self.max_bytes:
                    raise OSError("tar download budget for this run used up")
            d = self.work / (hashlib.sha256(key.encode()).hexdigest()[:16])
            d.mkdir(parents=True, exist_ok=True)
            tmp = d / "part.tar"
            with self.open(folder + name, timeout=600) as r, open(tmp, "wb") as out:
                shutil.copyfileobj(r, out, 1 << 20)
            size = tmp.stat().st_size
            with tarfile.open(tmp) as tar:
                for m in tar:
                    # Plain file names only, as the index lists them; older data.tar parts write "./name".
                    name_in = m.name[2:] if m.name.startswith("./") else m.name
                    if m.isfile() and NAME.match(name_in):
                        src = tar.extractfile(m)
                        with open(d / name_in, "wb") as out:
                            shutil.copyfileobj(src, out, 1 << 20)
            tmp.unlink()
            with self.lock:
                self.downloaded += size
                self.stats["parts"] += 1
                self.stats["bytes"] += size
                self.parts[key] = d
                while len(self.parts) > self.keep:
                    _, old = self.parts.popitem(last=False)
                    shutil.rmtree(old, ignore_errors=True)
            return d

    def where(self, url):
        """(folder, part name) holding this PDF, None if the bundles lack it, "" for other links."""
        m = PDF_URL.match(url)
        if not m:
            return ""
        folder = self.folder(m.group(1), m.group(2), m.group(3))
        name = self.index(folder).get(unquote(m.group(4)))
        return (folder, name) if name else None

    def group(self, cands, url=lambda c: c[0]):
        """Candidates in the same order, except that the others in a candidate's part come right after it,
        so a run reads whole parts instead of one PDF from each of many. Other links keep their place."""
        groups, order = {}, []
        for c in cands:
            try:
                w = self.where(url(c))
            except Exception:       # index unreadable: the candidate keeps its place
                w = None
            k = w if w else ("one", len(order))
            if k not in groups:
                groups[k] = []
                order.append(k)
            groups[k].append(c)
        return [c for k in order for c in groups[k]]

    def get(self, url):
        m = PDF_URL.match(url)
        if not m:
            raise ValueError("not an eCourts High Court PDF link")
        year, court, bench, file = m.group(1), m.group(2), m.group(3), unquote(m.group(4))
        folder = self.folder(year, court, bench)
        name = self.index(folder).get(file)
        if not name:
            raise NotInTars("PDF not in the eCourts tar bundles")
        d = self.part(folder, name)
        try:
            raw = (d / file).read_bytes()
        except FileNotFoundError:
            with self.lock:
                kept = d in self.parts.values()
            if kept:      # the part is here and does not hold it: the index was wrong for this file
                raise NotInTars("PDF listed in the index but not in its tar part")
            raise OSError("part was cleared; try again later")
        with self.lock:
            self.stats["pdfs"] += 1
        return raw


_SOURCE = None


def source():
    global _SOURCE
    if _SOURCE is None:
        _SOURCE = TarSource(os.environ.get("TAR_WORK"))
    return _SOURCE
