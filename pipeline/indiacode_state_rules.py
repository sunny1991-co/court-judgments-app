"""State rules and notifications that India Code files under the new criminal laws (BNS, BNSS, BSA).

India Code (indiacode.gov.in, Legislative Department) files each state's subordinate legislation with
its parent Act: metadata `dc.identifier.state_name` and `dc.identifier.act_name`. We list only items
whose state is exactly the one asked for, whose collection is subordinate legislation (never the Act
text itself) and whose parent Act is one of the three new criminal laws. Each document points to the
official PDF on India Code; nothing is interpreted or summarised.
"""
import json
import re
from urllib.parse import urlencode, urlsplit

API = "https://indiacode.gov.in/server/api/"
HOST = "indiacode.gov.in"
STATES = {"mp": "Madhya Pradesh", "rj": "Rajasthan", "up": "Uttar Pradesh"}
QUERIES = ("Nagarik Suraksha Sanhita", "Nagrik Suraksha Sanhita", "Nyaya Sanhita", "Sakshya Adhiniyam")
PARENT = re.compile(r"Bh[a]?rat[i]?ya\s+(?:Nyaya\s+Sanhita|Nag[a]?rik\s+Suraksha\s+Sanhita|Sakshya\s+Adhiniyam)", re.I)
KINDS = {"RULE", "NOTIFICATION", "REGULATION", "ORDER", "CIRCULAR", "ORDINANCE"}
SOURCE = "indiacode_criminal"
PAGE = 100
MAX_PAGES = 40


def _json(fetch, url):
    if urlsplit(url).hostname != HOST or not url.startswith(API):
        raise ValueError("outside India Code API: " + url)
    raw, final = fetch(url, 4_000_000)
    if not final.startswith(API):
        raise ValueError("unexpected final URL")
    return json.loads(raw)


def _meta(item):
    return {k: v[0].get("value", "") for k, v in item.get("metadata", {}).items() if v}


def wanted(meta, state_name):
    return (meta.get("dc.identifier.state_name") == state_name
            and meta.get("dc.identifier.collection", "").upper() in KINDS
            and bool(PARENT.search(meta.get("dc.identifier.act_name", ""))))


def _pdfs(fetch, uuid):
    out = []
    bundles = _json(fetch, f"{API}core/items/{uuid}/bundles")
    for b in bundles.get("_embedded", {}).get("bundles", []):
        if b.get("name") != "ORIGINAL":
            continue
        for x in _json(fetch, b["_links"]["bitstreams"]["href"]).get("_embedded", {}).get("bitstreams", []):
            href = x["_links"]["content"]["href"]
            if x.get("name", "").lower().endswith(".pdf") and href.startswith(API + "core/bitstreams/"):
                out.append((x["name"], href))
    return out


def documents(state, fetch):
    """Official PDFs of `state`'s rules/notifications under BNS, BNSS or BSA, as catalogue documents."""
    name = STATES[state]
    items = {}
    for q in QUERIES:
        for n in range(MAX_PAGES):
            data = _json(fetch, API + "discover/search/objects?" + urlencode(dict(dsoType="item", size=PAGE, page=n, query=q)))
            res = data["_embedded"]["searchResult"]
            for o in res["_embedded"]["objects"]:
                it = o["_embedded"]["indexableObject"]
                m = _meta(it)
                if wanted(m, name):
                    items[it["uuid"]] = m
            if n + 1 >= res["page"]["totalPages"]:
                break
    docs = []
    for uuid, m in sorted(items.items()):
        files = _pdfs(fetch, uuid)
        for fname, href in files:
            lang = " (हिंदी)" if re.search(r"hindi", fname, re.I) else " (English)" if len(files) > 1 else ""
            docs.append({
                "id": "ic-" + href.rsplit("/", 2)[-2],
                "title": m.get("dc.title", "").strip() + lang,
                "source": SOURCE,
                "url": href,
                "status": "source_link",
                "act": m.get("dc.identifier.act_name", "").strip(),
                "kind": m.get("dc.identifier.collection", "").upper(),
                "date": m.get("dc.date.issued", ""),
            })
    return docs


def same_title(title):
    """Title key for spotting one rule book listed twice ("The ... Rule 2024" = "... Rules, 2024.")."""
    t = re.sub(r"\s*\((?:हिंदी|English)\)$", "", title or "").lower()
    t = re.sub(r"^the\s+", "", t)
    t = re.sub(r"\brules\b", "rule", t)
    return re.sub(r"\W+", "", t)


def merge(docs, found, key):
    """Add India Code documents not already listed (same file address, or the same rules from another
    official source). A copy kept from an earlier run that duplicates another source is removed."""
    others = {same_title(d.get("title")) for d in docs.values() if d.get("source") != SOURCE}
    for k in [k for k, d in docs.items() if d.get("source") == SOURCE and same_title(d.get("title")) in others]:
        del docs[k]
    added = 0
    for d in found:
        k = key(d["url"])
        if k in docs:
            old = docs[k]
            for f in ("title", "act", "kind", "date"):
                old[f] = d[f]
            continue
        if same_title(d["title"]) in others:
            continue
        docs[k] = d
        added += 1
    return added
