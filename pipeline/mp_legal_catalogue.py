"""MP-only public legal document catalogue. No case searches, CAPTCHA, or private records."""
import hashlib
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen, HTTPRedirectHandler, HTTPSHandler, build_opener
from urllib.robotparser import RobotFileParser

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "android/app/src/main/assets/www/mp_legal_seed.json"
HOSTS = {"www.mphc.gov.in", "mphc.gov.in", "portal.mphc.gov.in", "upload.indiacode.nic.in"}
AGENT = "AdvocateLegalCatalogue/1.0"
MAX = 15 * 1024 * 1024
# Hosts a certificate's own Authority-Information-Access field is allowed to
# name when we go fetch a missing intermediate (never a legal-document host).
CA_FETCH_HOSTS = {"crt.sectigo.com", "crt.usertrust.com", "crt.comodoca.com",
                  "cacerts.digicert.com", "secure.globalsign.com"}
MAX_TRANSIENT_RETRIES = 2


def allowed(url):
    p = urlsplit(url)
    return p.scheme == "https" and p.hostname in HOSTS and not p.username and not p.password and p.port in (None, 443)


class Redirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed(newurl):
            raise ValueError("redirect outside approved official sources")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


robots = {}
# Per-host repaired SSL contexts, filled in only after a real verification
# failure on that exact host (see _repaired_context). Hosts never needing
# repair keep using the plain default-verified connection.
_repaired = {}


def _ca_issuer_url(der_cert):
    """Read the certificate's own (public) Authority Information Access
    'CA Issuers' URL via the system openssl binary. Returns None rather than
    raising for anything unexpected -- this is a best-effort lookup, never a
    trust decision by itself."""
    try:
        pem = ssl.DER_cert_to_PEM_cert(der_cert)
        out = subprocess.run(["openssl", "x509", "-text", "-noout"], input=pem.encode(),
                              capture_output=True, timeout=10)
        text = out.stdout.decode("ascii", "replace")
        m = re.search(r"CA Issuers\s*-\s*URI:\s*(https?://\S+)", text)
        return m.group(1) if m else None
    except Exception:
        return None


def _repaired_context(host, timeout=20):
    """Some official servers (observed: www.mphc.gov.in) do not send their
    intermediate certificate during the handshake -- a server misconfiguration,
    not an insecure site. This completes the chain the same way a browser's
    automatic AIA fetch would: read the ONE missing certificate's location out
    of the server's own leaf certificate, fetch that single public certificate
    from the certificate authority's own infrastructure (never from the court
    site, and only from a fixed allowlist of real CA hosts), and hand it to a
    normal, fully-verifying SSLContext as a known intermediate.

    This never lowers the bar for the real request: the final fetch still
    verifies hostname and a full chain to a system-trusted root; it only
    supplies the one certificate the server forgot to send. Any failure
    anywhere in this repair returns None so the caller fails closed exactly
    as before."""
    try:
        probe = ssl.create_default_context()
        probe.check_hostname = False
        probe.verify_mode = ssl.CERT_NONE
        with socket.create_connection((host, 443), timeout=timeout) as sock:
            with probe.wrap_socket(sock, server_hostname=host) as tls:
                leaf_der = tls.getpeercert(binary_form=True)
        issuer_url = _ca_issuer_url(leaf_der)
        if not issuer_url or urlsplit(issuer_url).hostname not in CA_FETCH_HOSTS:
            return None
        with urlopen(Request(issuer_url, headers={"User-Agent": AGENT}), timeout=timeout) as res:
            cert_bytes = res.read(1_000_000)
        try:
            pem = cert_bytes.decode("ascii")
            if "BEGIN CERTIFICATE" not in pem:
                raise ValueError("not PEM")
        except (UnicodeDecodeError, ValueError):
            pem = ssl.DER_cert_to_PEM_cert(cert_bytes)
        fixed = ssl.create_default_context()
        fixed.load_verify_locations(cadata=pem)
        return fixed
    except Exception:
        return None


def _fetch(url, limit):
    host = urlsplit(url).hostname
    handlers = [Redirect()]
    if host in _repaired:
        handlers.append(HTTPSHandler(context=_repaired[host]))
    with build_opener(*handlers).open(Request(url, headers={"User-Agent": AGENT}), timeout=45) as res:
        data = res.read(limit + 1)
    if len(data) > limit:
        raise ValueError("response exceeds size limit")
    return data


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
    host = urlsplit(url).hostname
    attempts = 0
    while True:
        try:
            return _fetch(url, limit)
        except URLError as e:
            # urllib wraps both a bad chain and a slow/flaky government
            # server as URLError; tell them apart by the wrapped reason.
            if (isinstance(e.reason, ssl.SSLCertVerificationError)
                    and host not in _repaired):
                fixed = _repaired_context(host)
                if fixed is not None:
                    _repaired[host] = fixed
                    continue  # retry now with the completed chain; doesn't spend the retry budget
                raise
            attempts += 1
            if attempts > MAX_TRANSIENT_RETRIES:
                raise
            time.sleep(3 * attempts)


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
