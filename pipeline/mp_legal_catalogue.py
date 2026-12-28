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
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit, quote, unquote
from urllib.request import Request, urlopen, HTTPRedirectHandler, HTTPSHandler, build_opener
from urllib.robotparser import RobotFileParser

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import indiacode_state_rules  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "android/app/src/main/assets/www/mp_legal_seed.json"
HOSTS = {"www.mphc.gov.in", "mphc.gov.in", "portal.mphc.gov.in", "upload.indiacode.nic.in", "indiacode.gov.in"}
# India Code's public REST API answers robots.txt with HTTP 500; its API and bitstream addresses
# are read without the robots step (as in pipeline.indiacode_acts and law_archive).
API_HOSTS = {"indiacode.gov.in"}
AGENT = "AdvocateLegalCatalogue/1.0"
MAX = 15 * 1024 * 1024
# Full rule books (e.g. MP HC Services Rules 2017, as amended to 05.07.2024) exceed 15 MB.
PDF_MAX = 40 * 1024 * 1024
# Hosts a certificate's own Authority-Information-Access field is allowed to
# name when we go fetch a missing intermediate (never a legal-document host).
CA_FETCH_HOSTS = {"crt.sectigo.com", "crt.usertrust.com", "crt.comodoca.com",
                  "cacerts.digicert.com", "secure.globalsign.com"}
MAX_TRANSIENT_RETRIES = 2


def allowed(url):
    p = urlsplit(url)
    return p.scheme == "https" and p.hostname in HOSTS and not p.username and not p.password and p.port in (None, 443)


RULE_WORDS = re.compile(r"rules?|regulations?|amend|नियम|विनियम|संशोधन", re.I)


def clean_url(url):
    """Official links contain raw spaces and '&amp;'; percent-encode the path once (idempotent)."""
    p = urlsplit(url.strip())
    path = quote(unquote(p.path), safe="/()&,.-_~'")
    return p._replace(path=path).geturl()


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


def _shared_repair(host):
    """The pipeline-wide repair also follows multi-level chains and Let's Encrypt issuers."""
    try:
        sys.path.insert(0, str(ROOT))
        from pipeline.tls_repair import repaired_context
        return repaired_context(host)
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
                fixed = _repaired_context(host) or _shared_repair(host)
                if fixed is not None:
                    _repaired[host] = fixed
                    continue  # retry now with the completed chain; doesn't spend the retry budget
                raise
            attempts += 1
            if attempts > MAX_TRANSIENT_RETRIES:
                raise
            time.sleep(3 * attempts)


class Links(HTMLParser):
    """Rule PDFs from the official rules page: table rows (old layout), list items
    with <span class="rule-title" title="..."> and a "View" link (2026 layout), or a
    link whose own text names the rule."""
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.current = None
        self.row = None
        self.item = None
        self.rows = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "tr":
            self.row = {"text": [], "links": []}
        if tag == "li" and "rule-item" in (a.get("class") or ""):
            self.item = {"title": "", "links": []}
        if tag == "span" and self.item is not None and "rule-title" in (a.get("class") or ""):
            self.item["title"] = " ".join((a.get("title") or "").split())
        if tag == "a":
            self.current = [urljoin(self.base, a.get("href", "")), []]

    def handle_data(self, data):
        if self.current:
            self.current[1].append(data)
        if self.row is not None:
            self.row["text"].append(data)

    def add(self, url, title):
        url = clean_url(url)
        if allowed(url) and re.search(r"\.pdf(?:[?#]|$)", url, re.I) and title and len(title) <= 500:
            if RULE_WORDS.search(title) and not any(d["url"] == url for d in self.rows):
                self.rows.append({"id": hashlib.sha256(url.encode()).hexdigest(), "title": title, "source": "rules", "url": url, "status": "source_link"})

    def handle_endtag(self, tag):
        if tag == "a" and self.current:
            url, parts = self.current
            title = " ".join(" ".join(parts).split())
            if self.item is not None:
                self.item["links"].append(url)
            elif self.row is None:
                self.add(url, title)
            else:
                self.row["links"].append((url, title))
            self.current = None
        if tag == "li" and self.item is not None:
            for url in self.item["links"]:
                self.add(url, self.item["title"])
            self.item = None
        if tag == "tr" and self.row is not None:
            title = " ".join(" ".join(self.row["text"]).split())
            for url, label in self.row["links"]:
                self.add(url, label if RULE_WORDS.search(label) else title)
            self.row = None


ILR_BASE = "https://mphc.gov.in/ilr/"


def ilr_documents(index_html):
    """ILR (M.P.) digests listed on the ILR home page. The monthly issues are left out:
    their PDF links on mphc.gov.in answer 404 (checked 13 Dec 2026, with and without Referer)."""
    docs, seen = [], set()
    for m in re.finditer(r'href="(docs/[^"]*Digest[^"]*\.pdf)"[^>]*>([^<]*)<', index_html, re.I):
        url = clean_url(ILR_BASE + m.group(1))
        name = re.sub(r"\s*available.*$", "", " ".join(m.group(2).split()), flags=re.I).strip(" .")
        if allowed(url) and url not in seen:
            seen.add(url)
            docs.append({"id": "ilr-digest-" + hashlib.sha256(url.encode()).hexdigest()[:12],
                         "title": "ILR (M.P.) डाइजेस्ट — " + (name or unquote(url.rsplit("/", 1)[1])),
                         "source": "ilr", "url": url, "status": "source_link"})
    return docs


def ilr_digest_page(html):
    """Every book on the ILR digest page (digest.html): one card per book, with its name (h4) and
    period (span) and a flipbook link to docs/<file>. The subscription / department forms are left out."""
    docs, seen = [], set()
    for card in re.split(r'class="member-info"', html)[1:]:
        m = re.search(r'href="(?:flip\.html\?url=)?(docs/[^"?#]+\.pdf)"', card, re.I)
        h4 = re.search(r"<h4>(.*?)</h4>", card, re.I | re.S)
        if not m or not h4 or re.search(r"FORM OF HC|department State", m.group(1), re.I):
            continue
        text = lambda x: " ".join(unescape(re.sub(r"<[^>]+>", " ", x)).split())
        span = re.search(r"<span>(.*?)</span>", card, re.I | re.S)
        name = text(h4.group(1)) + (" (" + text(span.group(1)) + ")" if span and text(span.group(1)) else "")
        url = clean_url(ILR_BASE + m.group(1))
        if allowed(url) and url not in seen and name:
            seen.add(url)
            kind = "डाइजेस्ट" if re.search(r"digest|डाइजेस्ट", name + url, re.I) else "प्रकाशन"
            docs.append({"id": "ilr-digest-" + hashlib.sha256(url.encode()).hexdigest()[:12],
                         "title": "ILR (M.P.) " + kind + " — " + name,
                         "source": "ilr", "url": url, "status": "source_link"})
    return docs


def check_pdf(url):
    """(bytes, sha256) for PDFs within MAX; large ILR books are checked by their first
    bytes and the size the server reports, without downloading the whole book."""
    if urlsplit(url).path.startswith("/ilr/"):
        if not allowed(url):
            raise ValueError("unapproved URL")
        req = Request(url, headers={"User-Agent": AGENT, "Range": "bytes=0-2047"})
        host = urlsplit(url).hostname
        handlers = [Redirect()] + ([HTTPSHandler(context=_repaired[host])] if host in _repaired else [])
        try:
            res = build_opener(*handlers).open(req, timeout=45)
        except URLError as e:
            if isinstance(e.reason, ssl.SSLCertVerificationError) and host not in _repaired:
                fixed = _repaired_context(host) or _shared_repair(host)
                if fixed is None:
                    raise
                _repaired[host] = fixed
                res = build_opener(Redirect(), HTTPSHandler(context=fixed)).open(req, timeout=45)
            else:
                raise
        with res:
            head = res.read(2048)
            total = (res.headers.get("Content-Range") or "").rpartition("/")[2] or res.headers.get("Content-Length") or "0"
        if b"%PDF-" not in head[:1024]:
            raise ValueError("not a PDF")
        return int(total) if total.isdigit() else 0, ""
    data = read(url, PDF_MAX, check=False) if urlsplit(url).hostname in API_HOSTS else read(url, PDF_MAX)
    if b"%PDF-" not in data[:1024]:
        raise ValueError("not a PDF")
    return len(data), hashlib.sha256(data).hexdigest()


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
            if allowed(d["url"]) and d.get("source") in ("rules", "stamp", "ilr", indiacode_state_rules.SOURCE) and "/ilr/assets/" not in d["url"]:
                docs[d["url"]] = d
    failures = []
    # Official legacy and current public rule catalogues; each respects its own robots policy.
    # mphc.gov.in first: portal.mphc.gov.in is not reachable from outside India.
    pages = list(dict.fromkeys(["https://mphc.gov.in/rules"] + [s["url"] for s in seed["sources"] if s["mode"] == "rules"] + ["https://portal.mphc.gov.in/rules"]))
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
    try:
        found = ilr_documents(read(ILR_BASE + "index.html", 3*1024*1024).decode("utf-8", "replace"))
        for d in found:
            docs.setdefault(d["url"], d)
        print("ILR digests listed:", len(found), flush=True)
    except Exception as e:
        failures.append({"source": ILR_BASE + "index.html", "reason": str(e)[:200]})
        print("ILR list unavailable:", type(e).__name__, str(e)[:180], flush=True)
    # The monthly ILR issues are not added: in a real browser the court's own viewer gets 404 for
    # every one of them (checked 27 Dec 2026). The digest books on digest.html do open.
    try:
        found = ilr_digest_page(read(ILR_BASE + "digest.html", 3*1024*1024).decode("utf-8", "replace"))
        print("ILR digest page books:", len(found), sum(docs.setdefault(d["url"], d) is d for d in found), "new", flush=True)
    except Exception as e:
        failures.append({"source": ILR_BASE + "digest.html", "reason": str(e)[:200]})
        print("ILR digest page unavailable:", type(e).__name__, str(e)[:180], flush=True)
    try:
        found = indiacode_state_rules.documents("mp", lambda url, limit: (read(url, limit, check=False), url))
        print("India Code rules/notifications under BNS/BNSS/BSA:", len(found), "found,",
              indiacode_state_rules.merge(docs, found, lambda u: u), "new", flush=True)
    except Exception as e:
        failures.append({"source": indiacode_state_rules.API, "reason": str(e)[:200]})
        print("India Code unavailable:", type(e).__name__, str(e)[:180], flush=True)
    # Metadata-first: no automatic republishing of uncertain copyright / privacy material.
    # Keep verified PDFs on their official servers and record actual HTTP verification.
    # Limit each run, then rotate unverified links first.
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    candidates = sorted(docs.values(), key=lambda d: (d.get("checked_at", ""), d["url"]))
    down = 0  # consecutive network failures: mphc.gov.in may be unreachable for hours
    for d in candidates[:int(os.environ.get("MP_LEGAL_VERIFY", "40"))]:
        if down >= 3:
            print("Source not responding; leaving the remaining PDFs for the next run", flush=True)
            break
        try:
            size, digest = check_pdf(d["url"])
            down = 0
            d.update(status="verified_pdf", bytes=size, checked_at=now)
            if digest:
                d["sha256"] = digest
            else:
                d.pop("sha256", None)
            d.pop("error", None)
        except Exception as e:
            gone = getattr(e, "code", None) in (404, 410)
            network = isinstance(e, (URLError, OSError)) and not isinstance(e, HTTPError)
            down = down + 1 if network else 0
            if not gone and d.get("status") == "verified_pdf":
                # A timeout or DNS hiccup does not undo an earlier verification; the
                # next run checks it again. Only 404/410 marks a verified PDF broken.
                d.update(checked_at=now, error=str(e)[:200])
            else:
                d.update(status="broken" if gone else "source_link", checked_at=now, error=str(e)[:200])
                d.pop("bytes", None)
                d.pop("sha256", None)
            print("PDF verification unavailable:", d["id"], type(e).__name__, str(e)[:180], flush=True)
        time.sleep(1)
    seed.update(documents=sorted(docs.values(), key=lambda d: d["title"]), updated_at=now, failures=failures)
    (out/"mp_legal.json").write_text(json.dumps(seed, ensure_ascii=False, indent=2), encoding="utf-8")
    print("MP catalogue:", len(docs), "document references;", sum(d["status"] == "verified_pdf" for d in docs.values()), "verified source PDFs;",
          sum(d["status"] == "broken" for d in docs.values()), "broken (hidden);", len(failures), "source failures", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv)>2 else None)
