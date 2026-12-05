"""India Code (DSpace) page parsers for Kanoon Khoj. Pure functions: HTML in, data out.

Written to be tolerant: India Code tables and link texts change, so rows are recognised by
their act handle link (handle/123456789/<n>) and the cells around it, not by fixed columns.
"""
from __future__ import annotations

import html as htmllib
import re
from urllib.parse import urljoin

import os
BASE = os.environ.get("INDIACODE_BASE", "https://indiacode.gov.in/")  # moved from www.indiacode.nic.in in 2026
HANDLE = re.compile(r"handle/123456789/(\d+)")
DATE = re.compile(r"\b(\d{1,2}[-/ ](?:\d{1,2}|[A-Za-z]{3,9})[-/ ]\d{4}|\d{4}-\d{2}-\d{2})\b")
STATES = {
    "central": ["Central Acts", "Central"],
    "up": ["Uttar Pradesh"],
    "mp": ["Madhya Pradesh"],
    "rj": ["Rajasthan"],
    "dl": ["Delhi", "National Capital Territory of Delhi"],
}
STATE_NAME = {"central": "Kendra", "up": "Uttar Pradesh", "mp": "Madhya Pradesh", "rj": "Rajasthan", "dl": "Delhi"}
KNOWN = {"central": ["1362"], "up": ["2510", "2511"], "mp": [], "rj": [], "dl": []}


def text(s: str) -> str:
    s = re.sub(r"<script.*?</script>|<style.*?</style>", " ", s or "", flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", htmllib.unescape(s)).strip()


def parse_browse(page: str):
    """Rows of a browse/search listing → [{id, date, no, title, url}]."""
    out, seen = [], set()
    for row in re.findall(r"<tr\b.*?</tr>", page or "", flags=re.S | re.I):
        cells = re.findall(r"<td\b[^>]*>(.*?)</td>", row, flags=re.S | re.I)
        if len(cells) < 2:
            continue
        m = HANDLE.search(row)
        if not m:
            continue
        hid = m.group(1)
        if hid in seen:
            continue
        texts = [text(c) for c in cells]
        date = next((DATE.search(t).group(1) for t in texts if DATE.search(t)), "")
        no = next((t for t in texts if re.fullmatch(r"(?:Act\s*No\.?\s*)?\d{1,4}[A-Z]?(?:\s*(?:of|/)\s*\d{4})?", t, re.I)), "")
        cands = [t for t in texts if t and t.lower() not in ("view", "view...", "details") and t != date and t != no]
        title = max(cands, key=len) if cands else ""
        if len(title) < 6:
            continue
        seen.add(hid)
        out.append({"id": hid, "date": date, "no": no, "title": title, "url": BASE + "handle/123456789/" + hid})
    return out


def year_of(title: str, date: str = "") -> str:
    m = re.search(r"\b(1[6-9]\d\d|20\d\d)\b", title or "") or re.search(r"(1[6-9]\d\d|20\d\d)", date or "")
    return m.group(1) if m else ""


def discover(pages: list[str]):
    """Find collection handles for each state from India Code index pages: link text with the state name."""
    found = {k: [] for k in STATES}
    for page in pages:
        for href, label in re.findall(r"<a\b[^>]*href=[\"']([^\"']*handle/123456789/\d+[^\"']*)[\"'][^>]*>(.*?)</a>", page or "", flags=re.S | re.I):
            lab = text(label)
            hid = HANDLE.search(href).group(1)
            for key, names in STATES.items():
                if any(n.lower() in lab.lower() for n in names) and ("act" in lab.lower() or key != "central") and hid not in found[key]:
                    found[key].append(hid)
    for key, ids in KNOWN.items():
        found[key] += [i for i in ids if i not in found[key]]
    return found


def browse_url(hid: str, offset: int = 0) -> str:
    return f"{BASE}handle/123456789/{hid}/browse?type=shorttitle&rpp=100&offset={offset}"


def collection_matches(page: str, key: str) -> bool:
    """Is this browse page really this state's collection? (title/heading mentions the state)."""
    head = text((re.search(r"<title[^>]*>(.*?)</title>", page or "", re.S | re.I) or [None, ""])[1])
    heads = " ".join(text(h) for h in re.findall(r"<h[1-3][^>]*>(.*?)</h[1-3]>", page or "", re.S | re.I))
    blob = (head + " " + heads).lower()
    return any(n.lower() in blob for n in STATES[key])


def parse_act(page: str, url: str = BASE):
    """Act page → PDF links (English/Hindi) and amendment / notification links."""
    pdf_en = pdf_hi = ""
    for href, label in re.findall(r"<a\b[^>]*href=[\"']([^\"']*bitstream/[^\"']+?\.pdf[^\"']*)[\"'][^>]*>(.*?)</a>", page or "", flags=re.S | re.I):
        full = urljoin(url, htmllib.unescape(href))
        hint = (text(label) + " " + href).lower()
        if ("hindi" in hint or "_h." in hint or "हिन्दी" in hint or "हिंदी" in hint) and not pdf_hi:
            pdf_hi = full
        elif not pdf_en:
            pdf_en = full
    amend = []
    for href, label in re.findall(r"<a\b[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", page or "", flags=re.S | re.I):
        lab = text(label)
        if re.search(r"amend|notification|संशोधन|अधिसूचना", lab, re.I) and 5 < len(lab) < 220:
            item = [lab, urljoin(url, htmllib.unescape(href))]
            if item not in amend:
                amend.append(item)
    return {"pdf_en": pdf_en, "pdf_hi": pdf_hi, "amend": amend[:25]}
