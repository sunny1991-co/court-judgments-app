"""MP-only public legal document catalogue. No case searches, CAPTCHA, or private records."""
import hashlib
import json
import os
import re
import sys
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen, HTTPRedirectHandler, build_opener
from urllib.robotparser import RobotFileParser

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "android/app/src/main/assets/www/mp_legal_seed.json"
HOSTS = {"www.mphc.gov.in", "mphc.gov.in", "portal.mphc.gov.in", "upload.indiacode.nic.in"}
AGENT = "AdvocateLegalCatalogue/1.0"
MAX = 15 * 1024 * 1024


def allowed(url):
    p = urlsplit(url)
    return p.scheme == "https" and p.hostname in HOSTS and not p.username and not p.password and p.port in (None, 443)


class Redirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed(newurl):
            raise ValueError("redirect outside approved official sources")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


opener = build_opener(Redirect())
robots = {}


def read(url, limit=MAX, check=True):
    if not allowed(url):
        raise ValueError("unapproved URL")
    if check:
        p = urlsplit(url)
        base = p.scheme + "://" + p.netloc
        if base not in robots:
            rp = RobotFileParser()
            rp.set_url(base + "/robots.txt")
            # Fail closed on an unavailable robots file (404 means no declared rules).
            from urllib.error import HTTPError
            try:
                rp.parse(read(base + "/robots.txt", 512000, False).decode("utf-8", "replace").splitlines())
            except HTTPError as e:
                if e.code != 404:
                    raise
                rp.parse([])
            robots[base] = rp
        if not robots[base].can_fetch(AGENT, url):
            raise ValueError("robots disallows access")
    with opener.open(Request(url, headers={"User-Agent": AGENT}), timeout=45) as res:
        data = res.read(limit + 1)
    if len(data) > limit:
        raise ValueError("response exceeds size limit")
    return data


class Links(HTMLParser):
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.current = None
        self.row = None
        self.rows = []

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = {"text": [], "links": []}
        if tag == "a":
            self.current = [urljoin(self.base, dict(attrs).get("href", "")), []]

    def handle_data(self, data):
        if self.current:
            self.current[1].append(data)
        if self.row is not None:
            self.row["text"].append(data)

    def add(self, url, title):
        if allowed(url) and re.search(r"\.pdf(?:[?#]|$)", url, re.I) and title and len(title) <= 500:
            if re.search(r"rules?|regulations?|नियम|विनियम", title, re.I):
                self.rows.append({"id": hashlib.sha256(url.encode()).hexdigest(), "title": title, "source": "rules", "url": url, "status": "source_link"})

    def handle_endtag(self, tag):
        if tag == "a" and self.current:
            url, parts = self.current
            title = " ".join(" ".join(parts).split())
            if self.row is None:
                self.add(url, title)
            else:
                self.row["links"].append((url, title))
            self.current = None
        if tag == "tr" and self.row is not None:
            title = " ".join(" ".join(self.row["text"]).split())
            for url, label in self.row["links"]:
                self.add(url, label if re.search(r"rules?|regulations?|नियम|विनियम", label, re.I) else title)
            self.row = None


def main(out, previous=None):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    seed = json.loads(SEED.read_text())
    docs = {d["url"]: d for d in seed["documents"]}
    if previous and Path(previous).is_file():
        old = json.loads(Path(previous).read_text())
        if old.get("state") != "mp":
            raise ValueError("not MP catalogue")
        for d in old.get("documents", []):
            if allowed(d["url"]) and d.get("source") in ("rules", "stamp"):
                docs[d["url"]] = d
    failures = []
    # Official legacy and current public rule catalogues; each respects its own robots policy.
    pages = list(dict.fromkeys([s["url"] for s in seed["sources"] if s["mode"] == "rules"] + ["https://portal.mphc.gov.in/rules"]))
    for page in pages:
        try:
            p = Links(page)
            p.feed(read(page, 3*1024*1024).decode("utf-8", "replace"))
            for d in p.rows:
                docs.setdefault(d["url"], d)
            print("Official rule links discovered:", len(p.rows), flush=True)
            if p.rows:
                break
        except Exception as e:
            failures.append({"source": page, "reason": str(e)[:200]})
            print("Rule source unavailable:", page, type(e).__name__, str(e)[:180], flush=True)
    # Metadata-first: no automatic republishing of uncertain copyright / privacy material.
    # Keep verified PDFs on their official servers and record actual HTTP verification.
    # Limit each run, then rotate unverified links first.
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    candidates = sorted(docs.values(), key=lambda d: (d.get("checked_at", ""), d["url"]))
    for d in candidates[:12]:
        try:
            data = read(d["url"])
            if b"%PDF-" not in data[:1024]:
                raise ValueError("not a PDF")
            d.update(status="verified_pdf", bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), checked_at=now)
            d.pop("error", None)
        except Exception as e:
            d.update(status="source_link", checked_at=now, error=str(e)[:200])
            d.pop("bytes", None)
            d.pop("sha256", None)
            print("PDF verification unavailable:", d["id"], type(e).__name__, str(e)[:180], flush=True)
        time.sleep(1)
    seed.update(documents=sorted(docs.values(), key=lambda d: d["title"]), updated_at=now, failures=failures)
    (out/"mp_legal.json").write_text(json.dumps(seed, ensure_ascii=False, indent=2), encoding="utf-8")
    print("MP catalogue:", len(docs), "document references;", sum(d["status"] == "verified_pdf" for d in docs.values()), "verified source PDFs;", len(failures), "source failures", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv)>2 else None)
