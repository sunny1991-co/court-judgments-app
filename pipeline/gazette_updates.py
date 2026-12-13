"""Read recent Gazette listing metadata; never infer assent, legal type or commencement.
Only explicit official PDF links are accepted; if missing, users can search by Gazette ID.
Keep the previous feed if fetching or parsing fails.
"""
import json
import re
import ssl
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler, HTTPSHandler
from html.parser import HTMLParser

from pipeline.tls_repair import repaired_context

HOME = "https://egazette.gov.in/"
HOMES = (HOME, "https://www.egazette.gov.in/")
_repaired = {}

def official(url):
    try:
        u = urlsplit(url)
        return u.scheme == "https" and u.hostname in {"egazette.gov.in","www.egazette.gov.in"} and not u.username and not u.password and u.port in (None,443)
    except ValueError:
        return False

class SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not official(newurl):
            raise ValueError("unexpected redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

ID = re.compile(r"CG-[A-Z]{2}-[EW]-\d{8}-\d{5,9}", re.I)
DATE = re.compile(r"\b\d{1,2}-[A-Za-z]{3}-\d{4}\b")
PDF = re.compile(r"^https://(?:www\.)?egazette\.gov\.in/WriteReadData/\d{4}/\d+\.pdf$", re.I)

class Rows(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows, self.row, self.cell = [], None, None
    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = {"cells": [], "links": []}
        elif self.row is not None and tag == "td":
            self.cell = []
        elif self.row is not None and tag == "a":
            self.row["links"].append(dict(attrs).get("href", ""))
    def handle_data(self, text):
        if self.cell is not None:
            self.cell.append(text)
    def handle_endtag(self, tag):
        if tag == "td" and self.row is not None and self.cell is not None:
            self.row["cells"].append(" ".join(" ".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row, self.cell = None, None

def parse(html, base=HOME):
    p = Rows()
    p.feed(html)
    found = {}
    for row in p.rows:
        cells = row["cells"]
        joined = " ".join(cells)
        ident, date = ID.search(joined), DATE.search(joined)
        if not ident or not date or len(cells) < 3:
            continue
        try:
            published = datetime.strptime(date[0], "%d-%b-%Y").date().isoformat()
            if datetime.strptime(published, "%Y-%m-%d").date() > datetime.now(timezone.utc).date():
                continue
        except ValueError:
            continue
        # Portal's recent table: Ministry, Subject, Publish Date, Gazette ID, Download.
        ministry, title = cells[0], cells[1]
        if not title or len(title) > 400 or not ministry:
            continue
        pdf = next((u for href in row["links"] if PDF.fullmatch(u := urljoin(base, href))), "")
        found[ident[0].upper()] = {"id": ident[0].upper(), "published": published,
            "title": title, "ministry": ministry, "type": "gazette_listing", "state": "central",
            "url": HOME, "pdf": pdf}
    return list(found.values())

def main(out, previous=None):
    entries = []
    errors = []
    for home in HOMES:
        host = urlsplit(home).hostname
        try:
            while True:
                handlers = [SafeRedirect()]
                if host in _repaired:
                    handlers.append(HTTPSHandler(context=_repaired[host]))
                req = Request(home, headers={"User-Agent": "KaagazKit public Gazette index/1.0"})
                try:
                    with build_opener(*handlers).open(req, timeout=40) as r:
                        if not official(r.geturl()):
                            raise ValueError("unexpected redirect")
                        raw = r.read(4_000_001)
                        if len(raw) > 4_000_000:
                            raise ValueError("listing exceeds size limit")
                        entries = parse(raw.decode("utf-8", "replace"), r.geturl())
                    break
                except URLError as e:
                    if isinstance(e.reason, ssl.SSLCertVerificationError) and host not in _repaired:
                        fixed = repaired_context(host)
                        if fixed is None:
                            raise
                        _repaired[host] = fixed
                        continue
                    raise
            if entries:
                break
            raise ValueError("No Gazette rows")
        except Exception as exc:
            msg = home + ": " + type(exc).__name__ + " " + str(exc)[:200]
            print(msg, flush=True)
            errors.append(msg)
    if not entries:
        raise RuntimeError("No verified Gazette listing; preserve previous feed: " + "; ".join(errors))
    # Preserve previously observed recent entries; this is a listing, not legal verification.
    prior = json.loads(Path(previous).read_text()) if previous and Path(previous).is_file() else {}
    by_id = {x["id"]: x for x in prior.get("entries", []) if ID.fullmatch(str(x.get("id","")))}
    by_id.update({x["id"]: x for x in entries})
    result = {"checked_at": datetime.now(timezone.utc).isoformat(),
              "entries": sorted(by_id.values(), key=lambda x: x["published"], reverse=True)[:100]}
    Path(out).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    print("Gazette listing entries:", len(entries))

if __name__ == "__main__":
    main(*sys.argv[1:])
