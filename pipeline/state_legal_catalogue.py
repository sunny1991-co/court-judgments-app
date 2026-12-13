"""Public legal document catalogue, run the same way for every covered state
(Madhya Pradesh, Rajasthan, Uttar Pradesh). No case searches, CAPTCHA, or
private records. A state's seed lists its own official sources; nothing
here is hardcoded per state beyond which seed file to read.
"""
import hashlib
import json
import re
import ssl
import sys
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

from pipeline.tls_repair import repaired_context

ROOT = Path(__file__).resolve().parents[1]
SEEDS = {
    "mp": ROOT / "android/app/src/main/assets/www/mp_legal_seed.json",
    "rj": ROOT / "android/app/src/main/assets/www/rj_legal_seed.json",
    "up": ROOT / "android/app/src/main/assets/www/up_legal_seed.json",
}
AGENT = "AdvocateLegalCatalogue/1.0"
MAX = 15 * 1024 * 1024
MAX_TRANSIENT_RETRIES = 2
RULE_WORDS = re.compile(r"rules?|regulations?|नियम|विनियम", re.I)

_repaired = {}
robots = {}


def seed_hosts(seed):
    hosts = {urlsplit(s["url"]).hostname for s in seed.get("sources", [])}
    hosts |= {urlsplit(d["url"]).hostname for d in seed.get("documents", [])}
    hosts.add("upload.indiacode.nic.in")
    return {h for h in hosts if h}


def allowed(url, hosts):
    p = urlsplit(url)
    return p.scheme == "https" and p.hostname in hosts and not p.username and not p.password and p.port in (None, 443)


class Redirect(HTTPRedirectHandler):
    def __init__(self, hosts):
        super().__init__()
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed(newurl, self.hosts):
            raise ValueError("redirect outside approved official sources")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def read(url, hosts, limit=MAX, check=True):
    if not allowed(url, hosts):
        raise ValueError("unapproved URL")
    host = urlsplit(url).hostname
    if check:
        p = urlsplit(url)
        base = p.scheme + "://" + p.netloc
        if base not in robots:
            rp = RobotFileParser()
            rp.set_url(base + "/robots.txt")
            # Fail closed on an unavailable robots file (404 means no declared rules).
            try:
                rp.parse(read(base + "/robots.txt", hosts, 512000, False).decode("utf-8", "replace").splitlines())
            except HTTPError as e:
                if e.code != 404:
                    raise
                rp.parse([])
            robots[base] = rp
        if not robots[base].can_fetch(AGENT, url):
            raise ValueError("robots disallows access")
    attempts = 0
    while True:
        handlers = [Redirect(hosts)]
        if host in _repaired:
            handlers.append(HTTPSHandler(context=_repaired[host]))
        try:
            with build_opener(*handlers).open(Request(url, headers={"User-Agent": AGENT}), timeout=45) as res:
                data = res.read(limit + 1)
            break
        except URLError as e:
            if isinstance(e.reason, ssl.SSLCertVerificationError) and host not in _repaired:
                fixed = repaired_context(host)
                if fixed is None:
                    raise
                _repaired[host] = fixed
                continue
            attempts += 1
            if attempts > MAX_TRANSIENT_RETRIES:
                raise
            time.sleep(3 * attempts)
    if len(data) > limit:
        raise ValueError("response exceeds size limit")
    return data


class Links(HTMLParser):
    def __init__(self, base, hosts):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.hosts = hosts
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
        if allowed(url, self.hosts) and re.search(r"\.pdf(?:[?#]|$)", url, re.I) and title and len(title) <= 500:
            if RULE_WORDS.search(title):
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
                self.add(url, label if RULE_WORDS.search(label) else title)
            self.row = None


def main(state, out, previous=None):
    if state not in SEEDS:
        raise ValueError("unknown state: " + state)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    seed = json.loads(SEEDS[state].read_text())
    if seed.get("state") != state:
        raise ValueError("seed/state mismatch")
    hosts = seed_hosts(seed)
    docs = {d["url"]: d for d in seed["documents"]}
    if previous and Path(previous).is_file():
        old = json.loads(Path(previous).read_text())
        if old.get("state") != state:
            raise ValueError("not " + state + " catalogue")
        for d in old.get("documents", []):
            if allowed(d["url"], hosts) and d.get("source") in ("rules", "stamp"):
                docs[d["url"]] = d
    failures = []
    # Each state declares its own rules page(s); nothing state-specific is hardcoded here.
    pages = list(dict.fromkeys(s["url"] for s in seed["sources"] if s["mode"] == "rules"))
    for page in pages:
        try:
            p = Links(page, hosts)
            p.feed(read(page, hosts, 3 * 1024 * 1024).decode("utf-8", "replace"))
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
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    candidates = sorted(docs.values(), key=lambda d: (d.get("checked_at", ""), d["url"]))
    for d in candidates[:12]:
        try:
            data = read(d["url"], hosts)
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
    (out / (state + "_legal.json")).write_text(json.dumps(seed, ensure_ascii=False, indent=2), encoding="utf-8")
    print(state.upper(), "catalogue:", len(docs), "document references;",
          sum(d["status"] == "verified_pdf" for d in docs.values()), "verified source PDFs;",
          len(failures), "source failures", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
