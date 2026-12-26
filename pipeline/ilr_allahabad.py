"""Index of the Indian Law Reports (Allahabad Series), the High Court's own law report.

The High Court publishes every monthly issue as a free PDF: English issues are listed at
https://www.allahabadhighcourt.in/ILR/ and Hindi issues at https://www2.allahabadhighcourt.in/ilr/hindi.jsp.
For each English issue we find every reported judgment by its printed head ("ORIGINAL JURISDICTION ...
DATED: ALLAHABAD 12.01.2010") and record what the issue prints there: date, bench, judges, case number and,
where the issue prints one, the citation such as "(2026) 9 ILRA 722". The title comes from the issue's
alphabetical index (when the party name is found again on the judgment's page) or from the running header
of the following pages (when it matches the parties printed in the head). A judgment whose title cannot be
confirmed either way is left out; nothing is inferred. Hindi issues are listed whole, without entries,
because their PDF text breaks Devanagari conjuncts. Each entry gives the PDF page where the judgment starts.
With ILR_BACKUP_DIR set, every issue PDF (English and Hindi) is also written there unchanged, named by its
SHA-256, for release ilr-pdfs: the app then still opens the issue when the court's site is down.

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
DONE = ("ok", "no_entries", "listed")
BACKUP = "https://github.com/sunny1991-co/court-judgments-app/releases/download/ilr-pdfs/"  # an issue in one of these states is not fetched again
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
        if urlsplit(url).hostname not in HOSTS or not re.search(r"/(?:ilr-(?:19|20)\d{2}|ilr_hindi)/[^/]+$", url):
            continue  # only monthly issues (the list page also links court orders)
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


INDEX_EN = re.compile(r"^(?P<title>.+?\S)\s+Page\s*[-–:.]?\s*(?P<page>\d{1,5})\s*$", re.M)
CITATION = re.compile(r"\(\s*((?:19|20)\d{2})\s*\)\s*(\d{1,2})\s*ILRA\s*(\d{1,5})")
# The head of every reported judgment: "ORIGINAL JURISDICTION / CIVIL SIDE / DATED: ALLAHABAD 12.01.2010".
START = re.compile(r"JURISDICTION\s*\n(?:[^\n]*\n){0,3}?\s*DATED\s*[:;]?\s*(ALLAHABAD|LUCKNOW)?\s*[:,]?\s*"
                   r"(\d{1,2})\s*[.\-/]\s*(\d{1,2})\s*[.\-/]\s*((?:19|20)\d{2})", re.I)
HEADER = re.compile(r"^\s*\d{0,2}\s*All[.\]]*\s+(?P<title>\S.*?\S)\s*(?:\d{1,5})?\s*$")
PARTY_END = re.compile(r"(?:\.{2,}|…|–|-)+\s*(?:Petitioner|Applicant|Appellant|Revisionist|Plaintiff|Respondent|Opposite|Defendant|Accused)s?\b.*$", re.I)


def _norm(s):
    s = unicodedata.normalize("NFKC", s or "").lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _tokens(title):
    """Distinctive words of the first party's name, used to tie a title to a judgment."""
    first = re.split(r"\s+(?:vs?\.?|versus)\s+", title, maxsplit=1, flags=re.I)[0]
    stop = {"and", "anr", "ors", "others", "another", "the", "of", "m", "s", "smt", "sri", "shri", "dr", "km",
            "mr", "mrs", "ms", "state", "u", "p", "up", "thru", "through", "c", "mohd"}
    words = [w for w in _norm(first).split() if len(w) > 2 and w not in stop and not w.isdigit()]
    return words[:3]


SHIFTED_DATED = "'$7('"


def _vowels(s):
    letters = [c for c in s.lower() if "a" <= c <= "z"]
    return sum(c in "aeiou" for c in letters) / len(letters) if len(letters) >= 3 else 0.0


def unshift(text):
    """Some 1999-2001 issues use a font whose text is stored shifted by 29 code points ("'$7('" = "DATED").
    Decode only on such pages, and only lines that are clearly shifted; keep everything else as printed."""
    if SHIFTED_DATED not in text:
        return text
    out, last = [], None
    for l in text.split("\n"):  # not splitlines(): the shifted ":" is stored as \x1d, a line separator
        if not re.search(r"[a-z]", l):
            d = "".join(chr(ord(c) + 29) if 0 < ord(c) < 0x5E and c not in " \t\r" else c for c in l)
            if _vowels(d) > _vowels(l) + 0.1:
                l = d.replace("\u00bd", "...")
        l = l.replace("\u2556", "\u2019")
        if l != last:
            out.append(l)
        last = l
    return "\n".join(out)


def printed_page(text):
    """Printed page number in a page's running header."""
    for l in [l.strip() for l in text.splitlines() if l.strip()][:4]:
        if re.fullmatch(r"\d{1,5}", l):
            return int(l)
        m = re.match(r"^(\d{1,5})\s{2,}\S", l) or re.search(r"\S\s{2,}(\d{1,5})$", l)
        if m:
            return int(m.group(1))
    return None


def header_title(text):
    for l in [l for l in text.splitlines() if l.strip()][:4]:
        m = HEADER.match(l)
        if m and re.search(r"\s(?:V|Vs|Versus)\.?\s", m.group("title")):
            return re.sub(r"\s+", " ", m.group("title")).strip(" .")
    return ""


def parse_index(pages):
    """{printed page: title} from the issue's alphabetical index, when the issue has one."""
    out = {}
    for t in pages:
        if len(INDEX_EN.findall(t)) < 3:
            continue
        for m in INDEX_EN.finditer(t):
            title = re.sub(r"\s+", " ", m.group("title")).strip(" .-")
            if re.search(r"\b(?:vs?\.?|versus)\b", title, re.I):
                out.setdefault(int(m.group("page")), title)
    return out


def block_details(block):
    """Date, bench, judges, case number and parties printed at the head of one judgment."""
    m = START.search(block)
    d = {}
    dd, mm, yy = int(m.group(2)), int(m.group(3)), int(m.group(4))
    if 1 <= dd <= 31 and 1 <= mm <= 12:
        d["date"] = f"{yy:04d}-{mm:02d}-{dd:02d}"
    if m.group(1):
        d["bench"] = m.group(1).title()
    lines = [re.sub(r"\s+", " ", l).strip() for l in block[m.end():].splitlines()]
    lines = [l for l in lines if l][:60]
    try:
        vs = next(i for i, l in enumerate(lines) if re.fullmatch(r"(?:Versus|Vs\.?|V/s)", l, re.I))
    except StopIteration:
        return d
    judges, i = [], 0
    if lines and re.fullmatch(r"BEFORE", lines[0], re.I):
        i = 1
        while i < vs and len(lines[i]) < 120:
            if re.search(r"\bHON", lines[i], re.I):
                if not judges or lines[i] != judges[-1]:
                    judges.append(lines[i])
            elif judges and not re.search(r"\bJ\.?,?$", judges[-1]) and not re.search(r"\bNo\b", lines[i], re.I) and len(lines[i]) < 60:
                judges[-1] += " " + lines[i]
            else:
                break
            i += 1
    if judges:
        d["judges"] = judges
    head = lines[i:vs]
    case = next((k for k, l in enumerate(head) if re.search(r"\bNo\b\.?.*\bof\s+(?:19|20)\d{2}\b", l, re.I)), None)
    if case is not None:
        d["case_no"] = head[case][:160]
        head = head[case + 1:]
    pet = PARTY_END.sub("", " ".join(head)).strip(" .")
    tail = []
    for l in lines[vs + 1:vs + 8]:
        if re.match(r"Counsel\b", l, re.I):
            break
        tail.append(l)
    res = PARTY_END.sub("", " ".join(tail)).strip(" .")
    if pet and res:
        d["_parties"] = f"{pet} Vs. {res}"
    return d


def parse_issue(path, issue):
    """Entries of one English issue PDF. Returns (entries, stats)."""
    import fitz  # PyMuPDF
    fitz.TOOLS.mupdf_display_errors(False)
    doc = fitz.open(path)
    pages = [unshift(p.get_text()) for p in doc]
    n = len(pages)
    index = parse_index(pages[:40])
    stats = {"pdf_pages": n, "index_rows": len(index), "starts": 0}
    entries, seen = [], set()
    for i, t in enumerate(pages):
        for m in START.finditer(t):
            stats["starts"] += 1
            block = t[m.start():] + "\n" + (pages[i + 1] if i + 1 < n else "")
            d = block_details(block)
            above = CITATION.findall(t[max(0, m.start() - 400):m.start()])
            p = printed_page(t)
            # The judgment's own page: the printed page of the page it starts on.
            title = index.get(p) if p else None
            if title and _tokens(title) and not all(w in _norm(block[:3000]) for w in _tokens(title)):
                title = None
            if not title:
                parties = d.get("_parties", "")
                toks = _tokens(parties)
                if not toks:
                    continue
                for j in range(i + 1, min(n, i + 4)):
                    h = header_title(pages[j])
                    if h and all(w in _norm(h) for w in toks):
                        title = h
                        break
            if not title or not p:
                continue
            key = (p, title)
            if key in seen:
                continue
            seen.add(key)
            e = {"title": title, "page": p, "pdf_page": i + 1}
            for k in ("date", "bench", "case_no", "judges"):
                if k in d:
                    e[k] = d[k]
            for y, v, pg in above[-1:]:
                if int(y) == issue["year"] and int(pg) == p:
                    e["citation"] = f"({int(y)}) {int(v)} ILRA {int(pg)}"
            entries.append(e)
    stats["found"] = len(entries)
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
    backup_dir = os.environ.get("ILR_BACKUP_DIR")
    if backup_dir:
        os.makedirs(backup_dir, exist_ok=True)

    def complete(old, it):
        return (bool(old) and old.get("url") == it["url"] and old.get("status") in DONE
                and (not backup_dir or bool(old.get("backup"))))

    started, done, failed = time.time(), 0, []
    for it in listed:
        old = issues.get(it["key"])
        if complete(old, it):
            continue
        if done >= MAX_ISSUES_PER_RUN or time.time() - started > TIME_BUDGET:
            break
        if it["lang"] != "en" and not backup_dir:
            # Hindi issues are listed whole: their PDF text breaks conjuncts, so names would be wrong.
            issues[it["key"]] = dict(it, status="listed", entries=[])
            continue
        try:
            data = read(it["url"], MAX_PDF)
            if not data.startswith(b"%PDF"):
                raise ValueError("not a PDF")
            sha = hashlib.sha256(data).hexdigest()
            if (old and old.get("url") == it["url"] and old.get("status") in DONE
                    and old.get("sha256", sha) == sha):
                rec = dict(old)  # already indexed from these very bytes: only the backup is added
            elif it["lang"] != "en":
                rec = dict(it, status="listed", entries=[])
            else:
                with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
                    f.write(data)
                    f.flush()
                    entries, stats = parse_issue(f.name, it)
                rec = dict(it, status="ok" if entries else "no_entries", entries=entries, **stats)
            rec.update(sha256=sha, bytes=len(data))
            if backup_dir:
                # The issue exactly as the court publishes it, kept so the app still opens it if the site is down.
                with open(os.path.join(backup_dir, sha + ".pdf"), "wb") as f:
                    f.write(data)
                rec["backup"] = BACKUP + sha + ".pdf"
            issues[it["key"]] = rec
        except Exception as e:  # keep the previous copy of this issue, if any
            failed.append(it["key"])
            print("ILR issue failed:", it["url"], type(e).__name__, str(e)[:200], file=sys.stderr)
        done += 1
    if failed and len(failed) == done:
        raise RuntimeError(f"all {done} ILR issues fetched in this run failed; refusing to publish")
    pending = [it["key"] for it in listed if not complete(issues.get(it["key"]), it)]
    total = sum(len(v.get("entries", [])) for v in issues.values())
    out = {"schema": SCHEMA, "source": [ENGLISH_LIST, HINDI_LIST],
           "updated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "issues": issues,
           "last_run": {"listed": len(listed), "processed": done, "failed": failed, "pending": len(pending),
                        "entries": total,
                        "with_citation": sum(1 for v in issues.values() for e in v.get("entries", []) if e.get("citation"))}}
    if total < sum(len(v.get("entries", [])) for v in issues_prev.values()):
        raise RuntimeError("ILR index shrank; refusing to publish")
    if prev and issues == issues_prev and not failed:
        out = prev  # nothing new: publish the same bytes, so the website is not redeployed
    with open(os.path.join(out_dir, "ilr_allahabad.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(json.dumps(out["last_run"]))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
