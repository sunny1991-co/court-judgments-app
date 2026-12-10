"""Read recent Gazette listing metadata; never infer assent, legal type or commencement.
Only explicit official PDF links are accepted; if missing, users can search by Gazette ID.
Keep the previous feed if fetching or parsing fails.
"""
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from html.parser import HTMLParser

HOME = "https://egazette.gov.in/"
ID = re.compile(r"CG-[A-Z]{2}-[EW]-\d{8}-\d{5,9}", re.I)
DATE = re.compile(r"\b\d{1,2}-[A-Za-z]{3}-\d{4}\b")
PDF = re.compile(r"^https://egazette\.gov\.in/WriteReadData/\d{4}/\d+\.pdf$", re.I)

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

def parse(html):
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
        pdf = next((u for href in row["links"] if PDF.fullmatch(u := urljoin(HOME, href))), "")
        found[ident[0].upper()] = {"id": ident[0].upper(), "published": published,
            "title": title, "ministry": ministry, "type": "gazette_listing", "state": "central",
            "url": HOME, "pdf": pdf}
    return list(found.values())

def main(out, previous=None):
    req = Request(HOME, headers={"User-Agent": "KaagazKit public Gazette index/1.0"})
    with urlopen(req, timeout=40) as r:
        if urlsplit(r.url).hostname != "egazette.gov.in":
            raise ValueError("unexpected redirect")
        html = r.read(4_000_000).decode("utf-8", "replace")
    entries = parse(html)
    if not entries:
        raise ValueError("No Gazette rows; do not replace the previous feed")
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
