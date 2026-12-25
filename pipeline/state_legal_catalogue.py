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

from pipeline import indiacode_state_rules
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urljoin, urlsplit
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
    hosts.add("indiacode.gov.in")   # state rules under BNS/BNSS/BSA (pipeline.indiacode_state_rules)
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


def read(url, hosts, limit=MAX, check=True, post=None):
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
            headers = {"User-Agent": AGENT}
            if post is not None:
                headers["Content-Type"] = "application/json; charset=utf-8"
            with build_opener(*handlers).open(Request(url, data=post, headers=headers), timeout=45) as res:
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


DOC_MAX = 40 * 1024 * 1024


def gone(e):
    return isinstance(e, HTTPError) and e.code in (404, 410)


def failed(d, e, now, gone_status):
    """A 404/410 drops the verification; a timeout or other error keeps an earlier one."""
    d.update(checked_at=now, error=str(e)[:200])
    if gone(e) or d.get("status") != "verified_pdf":
        d["status"] = gone_status if gone(e) else "source_link"
        d.pop("bytes", None)
        d.pop("sha256", None)


def doc_limit(d):
    """Seed documents may declare a larger official PDF (e.g. a full code); capped at DOC_MAX.
    A court's own rules page may hold large scanned rule books (RJ creche guidelines, 2026), so those
    may be read up to DOC_MAX too."""
    if d.get("source") == "rules":
        return DOC_MAX
    try:
        return min(DOC_MAX, max(MAX, int(d.get("max_bytes", 0))))
    except (TypeError, ValueError):
        return MAX


def doc_key(url):
    """One key for the two addresses hcraj.nic.in gives the same file
    (view.php?file_path=rule/X.pdf and hcraj_admin/uploadfile/rule/X.pdf)."""
    p = urlsplit(url)
    m = re.search(r"(?:^|&)file_path=([^&]+)", p.query)
    if m:
        return p.hostname + ":" + unquote(m.group(1)).lstrip("/")
    if "/uploadfile/" in p.path:
        return p.hostname + ":" + unquote(p.path.split("/uploadfile/", 1)[1])
    return url


class Links(HTMLParser):
    # pattern: the seed may say which links on its rules page are the page's own documents
    # (e.g. RJ "file_path=rule/"); those are kept whatever their title says.
    def __init__(self, base, hosts, pattern=None):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.hosts = hosts
        self.pattern = re.compile(pattern) if pattern else None
        self.heading = ""      # last heading that is not itself a link ("Volume I")
        self.section = ""      # last such heading in a cell spanning rows ("Circular Letters / Orders (upto Mar 31, 2011)")
        self.spans = False
        self.in_heading = None
        self.current = None
        self.current_tag = None
        self.row = None
        self.rows = []

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = {"text": [], "links": []}
        a = dict(attrs)
        if tag == "td":
            self.spans = "rowspan" in a
        # allahabadhighcourt.in opens its rule books from headings: onClick="location.href='/rules/x.pdf'"
        go = re.search(r"location\.href\s*=\s*['\"]([^'\"]+)['\"]", a.get("onclick") or "")
        if tag == "a" or go:
            self.current = [urljoin(self.base, (go.group(1) if go else a.get("href", "")).strip()), []]
            self.current_tag = tag
        elif tag in ("h1", "h2", "h3", "h4"):
            self.in_heading = []

    def handle_data(self, data):
        if self.current:
            self.current[1].append(data)
        elif self.in_heading is not None:
            self.in_heading.append(data)
        if self.row is not None and not self.current:
            self.row["text"].append(data)       # the row's own words, not its link labels ("ODT PDF DOC")

    def add(self, url, title):
        own = title
        if title and len(title) <= 25 and not RULE_WORDS.search(title) and self.heading:
            # A short label ("Part III", "Index") is named by the headings it sits under on the page;
            # whether it is a rule document is still judged by its own words or its address.
            title = " — ".join(dict.fromkeys(x for x in (self.section, self.heading, title) if x))
        if allowed(url, self.hosts) and re.search(r"\.pdf(?:[?#]|$)", url, re.I) and title and len(title) <= 500:
            if RULE_WORDS.search(own) or (self.pattern and self.pattern.search(url)):
                self.rows.append({"id": hashlib.sha256(url.encode()).hexdigest(), "title": title, "source": "rules", "url": url, "status": "source_link"})

    def handle_endtag(self, tag):
        if self.in_heading is not None and tag in ("h1", "h2", "h3", "h4") and not self.current:
            text = " ".join(" ".join(self.in_heading).split())
            if text:
                self.heading = text
                if self.spans:
                    self.section = text
            self.in_heading = None
        if self.current and tag == self.current_tag:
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
                generic = re.fullmatch(r"(?:pdf|doc|odt|view|download|click here|देखें|डाउनलोड)", label, re.I)
                # A link's own words name the document; "PDF"/"View" fall back to the row's words.
                self.add(url, label if label and not generic else (title or label))
            self.row = None


def _date(text):
    """First d/m/yyyy or d-m-yyyy date in text, as yyyy-mm-dd ('' if none)."""
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b", text or "")
    return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}" if m else ""


class _Rows(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.row, self.cell, self.href = [], None, None, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "tr":
            self.row = []
        elif tag == "td" and self.row is not None:
            self.cell = []
        elif tag == "a" and self.row is not None and a.get("href"):
            self.href = a["href"]

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag == "td" and self.cell is not None:
            self.row.append(" ".join(" ".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if self.row:
                self.rows.append((self.row, self.href))
            self.row, self.href = None, None


def uprera_items(raw, base):
    """UP-RERA 'Important Judgement' list (official web service; order PDFs on up-rera.in)."""
    p = _Rows()
    p.feed(json.loads(raw)["d"])
    out = []
    for cells, href in p.rows:
        if len(cells) < 7 or not href or not href.startswith("ViewDocument?Param="):
            continue
        _, number, complainant, promoter, project, bench, date = cells[:7]
        out.append({"id": "uprera-" + re.sub(r"[^A-Za-z0-9]+", "-", number).strip("-"),
                    "title": f"{complainant} बनाम {promoter}", "case": "शिकायत " + number,
                    "project": project, "bench": bench, "date": _date(date), "url": urljoin(base, href),
                    "source": "rera", "court": "UP RERA"})
    return out


def collect_judgments(seed, hosts, previous_items, failures, now):
    """Official judgment / order lists declared in the seed; earlier items are kept."""
    items = {x["url"]: x for x in previous_items if allowed(x.get("url", ""), hosts)}
    for src in seed["sources"]:
        try:
            if src["mode"] == "uprera_judgments":
                new = uprera_items(read(src["url"], hosts, 2 * 1024 * 1024, post=b"{}"), src["url"].rsplit("/", 2)[0] + "/")
            else:
                continue
            print(src["id"], "official items:", len(new), flush=True)
            for x in new:
                items[x["url"]] = {**items.get(x["url"], {}), **x}
        except Exception as e:
            failures.append({"source": src["url"], "reason": str(e)[:200]})
            print("Judgment source unavailable:", src["url"], type(e).__name__, str(e)[:180], flush=True)
    # Verify the order PDFs (UP-RERA).
    todo = sorted((x for x in items.values() if x["source"] == "rera"), key=lambda x: x.get("checked_at", ""))
    for x in todo[:12]:
        try:
            data = read(x["url"], hosts)
            if b"%PDF-" not in data[:1024]:
                raise ValueError("not a PDF")
            x.update(status="verified_pdf", bytes=len(data), checked_at=now)
            x.pop("error", None)
        except Exception as e:
            failed(x, e, now, "broken")
        time.sleep(1)
    return sorted(items.values(), key=lambda x: (x.get("date", ""), x["url"]), reverse=True)


# India Code's public REST API (also used by pipeline.indiacode_acts and law_archive) answers
# robots.txt with HTTP 500; its API and bitstream addresses are read without the robots step.
API_HOSTS = {indiacode_state_rules.HOST}


def _ic_fetch(url, hosts, limit):
    return read(url, hosts, limit, check=False), url


def main(state, out, previous=None):
    if state not in SEEDS:
        raise ValueError("unknown state: " + state)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    seed = json.loads(SEEDS[state].read_text())
    if seed.get("state") != state:
        raise ValueError("seed/state mismatch")
    hosts = seed_hosts(seed)
    docs = {doc_key(d["url"]): d for d in seed["documents"]}
    old = {}
    if previous and Path(previous).is_file():
        old = json.loads(Path(previous).read_text())
        if old.get("state") != state:
            raise ValueError("not " + state + " catalogue")
        for d in old.get("documents", []):
            if allowed(d["url"], hosts) and d.get("source") in ("rules", "stamp", indiacode_state_rules.SOURCE):
                docs.setdefault(doc_key(d["url"]), d)   # the same file under two addresses is kept once
    failures = []
    # Each state declares its own rules page(s); nothing state-specific is hardcoded here.
    pages = list(dict.fromkeys((s["url"], s.get("link_pattern")) for s in seed["sources"] if s["mode"] == "rules"))
    for page, pattern in pages:
        try:
            p = Links(page, hosts, pattern)
            p.feed(read(page, hosts, 3 * 1024 * 1024).decode("utf-8", "replace"))
            on_page = {}
            for d in p.rows:
                on_page.setdefault(doc_key(d["url"]), d)
            for k, d in on_page.items():
                known = docs.setdefault(k, d)
                # The official page's own title and address win; earlier checks of the same file stay.
                known.update(title=d["title"], url=d["url"], listed=True)
            if on_page:
                # A file the official page no longer lists (a replaced edition) is kept, marked as older.
                for k, d in docs.items():
                    if d.get("source") == "rules" and k not in on_page:
                        d["listed"] = False
            print("Official rule links discovered:", len(on_page), flush=True)
            if p.rows:
                break
        except Exception as e:
            failures.append({"source": page, "reason": str(e)[:200]})
            print("Rule source unavailable:", page, type(e).__name__, str(e)[:180], flush=True)
    try:
        found = indiacode_state_rules.documents(state, lambda url, limit: _ic_fetch(url, hosts, limit))
        print("India Code rules/notifications under BNS/BNSS/BSA:", len(found), "found,",
              indiacode_state_rules.merge(docs, found, doc_key), "new", flush=True)
    except Exception as e:
        failures.append({"source": indiacode_state_rules.API, "reason": str(e)[:200]})
        print("India Code unavailable:", type(e).__name__, str(e)[:180], flush=True)
    # Metadata-first: no automatic republishing of uncertain copyright / privacy material.
    # Keep verified PDFs on their official servers and record actual HTTP verification.
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    # Unverified PDFs first, then the ones checked longest ago.
    candidates = sorted(docs.values(), key=lambda d: (d.get("status") == "verified_pdf", d.get("checked_at", ""), d["url"]))
    for d in candidates[:12]:
        try:
            api = urlsplit(d["url"]).hostname in API_HOSTS
            data = read(d["url"], hosts, doc_limit(d), check=False) if api else read(d["url"], hosts, doc_limit(d))
            if b"%PDF-" not in data[:1024]:
                raise ValueError("not a PDF")
            d.update(status="verified_pdf", bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), checked_at=now)
            d.pop("error", None)
        except Exception as e:
            failed(d, e, now, "source_link")
            print("PDF verification unavailable:", d["id"], type(e).__name__, str(e)[:180], flush=True)
        time.sleep(1)
    judgments = collect_judgments(seed, hosts, old.get("judgments", []), failures, now)
    seed.update(documents=sorted(docs.values(), key=lambda d: (d.get("listed") is False, d["title"])), judgments=judgments, updated_at=now, failures=failures)
    (out / (state + "_legal.json")).write_text(json.dumps(seed, ensure_ascii=False, indent=2), encoding="utf-8")
    print(state.upper(), "catalogue:", len(docs), "document references;",
          sum(d["status"] == "verified_pdf" for d in docs.values()), "verified source PDFs;",
          len(judgments), "official judgments/orders;", len(failures), "source failures", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
