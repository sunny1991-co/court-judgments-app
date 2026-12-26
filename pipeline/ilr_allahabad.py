"""Index of the Indian Law Reports (Allahabad Series), the High Court's own law report.

The High Court publishes every monthly issue as a free PDF: English issues are listed at
https://www.allahabadhighcourt.in/ILR/ and Hindi issues at https://www2.allahabadhighcourt.in/ilr/hindi.jsp.
For each issue we read its alphabetical index (party names and printed page numbers) and the first page of
each reported judgment (date, bench, case number, judges and, where the issue prints it, the citation such as
"(2025) 6 ILRA 2"). Only what the issue itself prints is recorded; nothing is inferred. An entry is kept only
when the party names from the index are found again on the judgment's first page. The PDFs stay on the
court's site: each entry links to the official PDF at the judgment's page.

Usage: python -m pipeline.ilr_allahabad OUT_DIR [PREVIOUS_JSON]
"""
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import unicodedata
from collections import Counter
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

ENGLISH_LIST = "https://www.allahabadhighcourt.in/ILR/"
HINDI_LIST = "https://www2.allahabadhighcourt.in/ilr/hindi.jsp"
HOSTS = {"www.allahabadhighcourt.in", "www2.allahabadhighcourt.in"}
AGENT = "AdvocateLegalCatalogue/1.0 (official ILR index)"
MAX_PDF = 80_000_000
MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
SCHEMA = 1
MAX_ISSUES_PER_RUN = int(os.environ.get("ILR_MAX_ISSUES", "400"))
TIME_BUDGET = int(os.environ.get("ILR_TIME_BUDGET", str(5 * 3600)))


class _Redirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).hostname not in HOSTS or urlsplit(newurl).scheme != "https":
            raise ValueError("redirect outside the High Court site: " + newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def read(url, limit=4_000_000):
    if urlsplit(url).hostname not in HOSTS or urlsplit(url).scheme != "https":
        raise ValueError("outside the High Court site: " + url)
    last = None
    for attempt in range(3):
        try:
            with build_opener(_Redirect()).open(Request(url, headers={"User-Agent": AGENT}), timeout=120) as r:
                data = r.read(limit + 1)
            if len(data) > limit:
                raise ValueError("too large: " + url)
            return data
        except ValueError:
            raise
        except Exception as e:  # network errors: retry with backoff
            last = e
            time.sleep(5 * (attempt + 1))
    raise last


def issues_from_list(html, base, lang):
    """Issue PDFs linked from a list page: [{key, url, lang, year, month, label}] in page order."""
    out, seen = [], set()
    html = re.sub(r"<!--.*?-->", "", html, flags=re.S)  # commented-out (unpublished) months
    for href, text in re.findall(r"<a[^>]*href=[\"']([^\"']+\.pdf)[\"'][^>]*>(.*?)</a>", html, re.S | re.I):
        url = urljoin(base, href.strip())
        if urlsplit(url).hostname not in HOSTS:
            continue
        name = url.rsplit("/", 1)[-1]
        y = re.search(r"((?:19|20)\d{2})", name) or re.search(r"ilr-((?:19|20)\d{2})/", url)
        m = re.match(r"([a-z]{3})", name.lower())
        if not y or url in seen:
            continue
        seen.add(url)
        month = MONTHS.get(m.group(1)) if m else None
        label = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", text)).strip()
        out.append({"key": f"{lang}:{name}", "url": url, "lang": lang, "year": int(y.group(1)),
                    "month": month, "label": label})
    return out


DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
INDEX_EN = re.compile(r"^(?P<title>.+?\S)\s+Page\s*[-–:.]?\s*(?P<page>\d{1,5})\s*$", re.M)
INDEX_HI = re.compile(r"^(?P<title>.+?\S)\s+पृष्ठ\s*[-–:.]?\s*(?P<page>[\d०-९]{1,5})\s*$", re.M)
CITATION = re.compile(r"\(\s*((?:19|20)\d{2})\s*\)\s*(\d{1,2})\s*ILRA\s*(\d{1,5})")
DATED = re.compile(r"(?:DATED|Dated|दिनांक|दिनाांक)\s*[:\-]?\s*(ALLAHABAD|LUCKNOW|Allahabad|Lucknow|इलाहाबाद|लखनऊ|प्रयागराज)?\s*[:\-,]?\s*(\d{1,2})[.\-/](\d{1,2})[.\-/]((?:19|20)\d{2})")


def _norm(s):
    s = unicodedata.normalize("NFKC", s or "").lower()
    return re.sub(r"[^a-z0-9\u0900-\u097f]+", " ", s).strip()


def _tokens(title):
    """Distinctive words of the first party's name, used to confirm the judgment's first page."""
    first = re.split(r"\s+(?:vs?\.?|versus|बनाम)\s+", title, maxsplit=1, flags=re.I)[0]
    stop = {"and", "anr", "ors", "others", "another", "the", "of", "m", "s", "smt", "sri", "shri", "dr", "km",
            "mr", "mrs", "ms", "state", "u", "p", "up", "एवां", "एवं", "अन्य", "और", "व", "श्री", "श्रीमती"}
    words = [w for w in _norm(first).split() if len(w) > 2 and w not in stop and not w.isdigit()]
    return words[:3]


def printed_page(text):
    """Printed page number at the top of a page (the running header's first or last number)."""
    lines = [l.strip() for l in text.translate(DEV_DIGITS).splitlines() if l.strip()][:3]
    for l in lines:
        if re.fullmatch(r"\d{1,5}", l):
            return int(l)
        m = re.match(r"^(\d{1,5})\s{2,}\S", l) or re.search(r"\S\s{2,}(\d{1,5})$", l)
        if m:
            return int(m.group(1))
    return None


def parse_index(pages, lang):
    """(title, printed page) pairs from the issue's alphabetical index pages."""
    rx = INDEX_HI if lang == "hi" else INDEX_EN
    out = []
    for t in pages:
        if not re.search(r"ALPHABETICAL INDEX|वर्णमाला|INDEX", t, re.I) and not rx.search(t):
            continue
        for m in rx.finditer(t.translate(DEV_DIGITS)):
            title = re.sub(r"\s+", " ", m.group("title")).strip(" .-")
            if re.search(r"\b(?:vs?\.?|versus)\b|बनाम", title, re.I):
                out.append((title, int(m.group("page"))))
    return out


def first_page_details(text, lang):
    t = text.translate(DEV_DIGITS)
    d = {}
    c = CITATION.search(t)
    if c:
        d["citation"] = f"({c.group(1)}) {int(c.group(2))} ILRA {int(c.group(3))}"
        d["_cit_page"] = int(c.group(3))
    m = DATED.search(t)
    if m:
        dd, mm, yy = int(m.group(2)), int(m.group(3)), int(m.group(4))
        if 1 <= dd <= 31 and 1 <= mm <= 12:
            d["date"] = f"{yy:04d}-{mm:02d}-{dd:02d}"
        place = (m.group(1) or "").lower()
        d["bench"] = ("Lucknow" if place in ("lucknow", "लखनऊ") else
                      "Allahabad" if place in ("allahabad", "इलाहाबाद", "प्रयागराज") else "")
        if not d["bench"]:
            del d["bench"]
    lines = [re.sub(r"\s+", " ", l).strip() for l in t.splitlines()]
    for l in lines:
        if re.search(r"\b(?:No\.?|Nos\.?)\s*[-–]?\s*\d+.*\bof\s+(?:19|20)\d{2}\b|संख्या\s*[-–]?\s*\d+.*वर्ष\s*(?:19|20)\d{2}", l, re.I):
            d["case_no"] = l[:160]
            break
    judges = []
    for i, l in enumerate(lines):
        if re.fullmatch(r"(?:BEFORE|Before|समक्ष)", l):
            for x in lines[i + 1:i + 6]:
                if re.search(r"HON|Hon|माननीय|न्यायमूर्ति", x) and len(x) < 120:
                    judges.append(x)
                elif judges:
                    break
            break
    if judges:
        d["judges"] = judges
    return d


def parse_issue(path, issue):
    """Entries of one issue PDF. Returns (entries, stats)."""
    import fitz  # PyMuPDF
    fitz.TOOLS.mupdf_display_errors(False)
    doc = fitz.open(path)
    n = len(doc)
    head = [doc[i].get_text() for i in range(min(n, 40))]
    index = parse_index(head, issue["lang"])
    stats = {"pdf_pages": n, "index_rows": len(index)}
    if not index:
        return [], stats
    # Offset between printed page numbers and PDF pages, from the running headers.
    offsets = Counter()
    step = max(1, n // 60)
    for i in range(0, n, step):
        p = printed_page(doc[i].get_text())
        if p:
            offsets[i - (p - 1)] += 1
    if not offsets:
        return [], stats
    entries, cache = [], {}

    def text(i):
        if i not in cache:
            cache[i] = doc[i].get_text() if 0 <= i < n else ""
        return cache[i]

    top = [o for o, _ in offsets.most_common(3)]
    for title, page in index:
        toks = _tokens(title)
        found = None
        for off in top:
            for delta in (0, -1, 1, -2, 2):
                i = page - 1 + off + delta
                body = _norm(text(i)[:2500])
                if toks and all(w in body for w in toks) and (DATED.search(text(i).translate(DEV_DIGITS)) or
                                                              CITATION.search(text(i).translate(DEV_DIGITS))):
                    found = i
                    break
            if found is not None:
                break
        if found is None:
            continue
        d = first_page_details(text(found), issue["lang"])
        if d.pop("_cit_page", page) != page:
            d.pop("citation", None)  # a printed citation must name this very page
        e = {"title": title, "page": page, "pdf_page": found + 1, "year": issue["year"],
             "month": issue["month"], "lang": issue["lang"], "url": issue["url"]}
        e.update(d)
        e["id"] = hashlib.sha1(f"{issue['key']}:{page}:{title}".encode()).hexdigest()[:16]
        entries.append(e)
    stats["entries"] = len(entries)
    return entries, stats


def main(out_dir, previous=None):
    os.makedirs(out_dir, exist_ok=True)
    prev = {}
    if previous and os.path.exists(previous):
        prev = json.load(open(previous, encoding="utf-8"))
    elif not os.environ.get("ILR_FIRST_RUN"):
        raise RuntimeError("previous ILR index missing; set ILR_FIRST_RUN=1 only for the very first run")
    issues_prev = prev.get("issues", {})
    listed = issues_from_list(read(ENGLISH_LIST).decode("utf-8", "replace"), ENGLISH_LIST, "en")
    listed += issues_from_list(read(HINDI_LIST).decode("utf-8", "replace"),
                               HINDI_LIST, "hi")
    if len(listed) < 50:
        raise RuntimeError(f"only {len(listed)} ILR issues listed; refusing to publish a short index")
    issues = dict(issues_prev)
    started, done, failed = time.time(), 0, []
    for it in listed:
        old = issues.get(it["key"])
        if old and old.get("url") == it["url"] and old.get("status") == "ok":
            continue
        if done >= MAX_ISSUES_PER_RUN or time.time() - started > TIME_BUDGET:
            break
        try:
            data = read(it["url"], MAX_PDF)
            with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
                f.write(data)
                f.flush()
                entries, stats = parse_issue(f.name, it)
            issues[it["key"]] = dict(it, sha256=hashlib.sha256(data).hexdigest(), bytes=len(data),
                                     status="ok" if entries else "no_index", entries=entries, **stats)
        except Exception as e:  # keep the previous copy of this issue, if any
            failed.append(it["key"])
            print("ILR issue failed:", it["url"], type(e).__name__, str(e)[:200], file=sys.stderr)
        done += 1
    pending = [it["key"] for it in listed if issues.get(it["key"], {}).get("status") not in ("ok", "no_index")]
    total = sum(len(v.get("entries", [])) for v in issues.values())
    out = {"schema": SCHEMA, "source": [ENGLISH_LIST, HINDI_LIST],
           "updated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "issues": issues,
           "last_run": {"listed": len(listed), "processed": done, "failed": failed, "pending": len(pending),
                        "entries": total,
                        "with_citation": sum(1 for v in issues.values() for e in v.get("entries", []) if e.get("citation"))}}
    if total < sum(len(v.get("entries", [])) for v in issues_prev.values()):
        raise RuntimeError("ILR index shrank; refusing to publish")
    with open(os.path.join(out_dir, "ilr_allahabad.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(json.dumps(out["last_run"]))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
