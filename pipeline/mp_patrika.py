"""KaagazKit फ़ैसला पत्रिका (MP): a rule-based journal of the MP High Court's own AFR judgments.

Every judgment the High Court marked "Approved For Reporting" whose PDF is kept in our backup
(hc_pdf_archive) is read, and only what its text prints is taken: the laws it names
("Section 482 of the Code of Criminal Procedure, 1973") and the citations it quotes
("(2019) 14 SCC 646", "2024 INSC 435", "2023:MPHC-JBP:1234"). Nothing is written by a model:
no headnote, no summary. Case details come from mphc.gov.in's own records (mphc_cit_*.json.gz).

Output mp_patrika.json.gz (release patrika-data):
  {"schema", "updated_utc", "cols": COLS, "rows": [...], "pending", "no_text"}
State is the previous output: a judgment already read is not read again.

Usage: python -m pipeline.mp_patrika <out_dir> <data_dir> [<previous mp_patrika.json.gz>]
  data_dir holds hc_pdf_archive.json.gz and mphc_cit_<year>.json.gz
"""
import gzip
import hashlib
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

import fitz

SCHEMA = 1
OUT = "mp_patrika.json.gz"
COLS = ["citation", "case", "date", "pet", "res", "judge", "pet_adv", "res_adv", "pdf", "backup", "acts", "cites",
        "treat"]
BACKUP = re.compile(r"^https://github\.com/sunny1991-co/court-judgments-app/releases/download/journal-pdfs-[0-9a-f]{2}/([0-9a-f]{64})\.pdf$")
MPHC = re.compile(r"^https://mphc\.gov\.in/(?:storage/upload|upload)/[^?#\s]+\.pdf$")
TIME_BUDGET = float(os.environ.get("PATRIKA_TIME_BUDGET", "2400"))
MAX_PDF = 40 * 1024 ** 2

_YEAR = r"(?:19|20)\d{2}"
CITES = re.compile("|".join([
    rf"\(\s*{_YEAR}\s*\)\s*\d{{1,3}}\s+SCC\s+\d{{1,4}}",
    rf"\b{_YEAR}\s+SCC\s+OnLine\s+(?:SC|MP)\s+\d{{1,6}}",
    rf"\bAIR\s+{_YEAR}\s+(?:SC|MP)\s+\d{{1,5}}",
    rf"\b{_YEAR}\s*:\s*MPHC\s*-\s*(?:JBP|IND|GWL)\s*:\s*\d{{1,7}}",
    rf"\b{_YEAR}\s*:\s*AHC(?:\s*-\s*LKO)?\s*:\s*\d{{1,7}}",
    rf"\b{_YEAR}\s+INSC\s+\d{{1,5}}",
    rf"\(\s*{_YEAR}\s*\)\s*\d{{1,2}}\s+SCR\s+\d{{1,4}}",
    rf"\b{_YEAR}\s*\(\s*\d\s*\)\s*MPLJ\s+\d{{1,4}}",
    rf"\bILR\s*[\[(]?\s*{_YEAR}\s*[\])]?\s*MP\s+\d{{1,5}}",
]))
# A section/article list: "302, 307 and 34", "11(6)", "438 & 439"
_SEC = r"[0-9]{1,4}[A-Z]{0,2}(?:\s*\(\s*[0-9a-z]{1,4}\s*\))*"
_SECS = rf"({_SEC}(?:\s*(?:,|/|&|and|r/w|read\s+with)\s*{_SEC}){{0,8}})"
# "Section 482 of the Code of Criminal Procedure, 1973", "Article 226 of the Constitution of India"
_LAWYEAR = r"(?:18|19|20)\d{2}"
_WORD = r"[A-Z][A-Za-z'’.()\-]*"
LAW = re.compile(
    rf"\b(?:Sections?|Secs?\.|S\.|Articles?|Art\.)\s*{_SECS}\s+of\s+(?:the\s+)?"
    rf"(Constitution\s+of\s+India|Code\s+of\s+(?:Civil|Criminal)\s+Procedure(?:\s*,?\s*{_LAWYEAR})?|"
    rf"{_WORD}(?:\s+(?:of|and|for|the|in|to|on|&|{_WORD})){{0,9}}?\s+(?:Act|Code|Sanhita|Adhiniyam)"
    rf"(?:\s*,?\s*{_LAWYEAR})?)")
# "Section 302 IPC", "Sections 438 and 439 of Cr.P.C.", "u/s 138 of N.I. Act": short names the courts print
SHORT = {"IPC": r"I\.?\s?P\.?\s?C\.?", "CrPC": r"Cr\.?\s?P\.?\s?C\.?", "CPC": r"C\.?\s?P\.?\s?C\.?",
         "BNS": r"B\.?\s?N\.?\s?S\.?(?!\s?S)", "BNSS": r"B\.?\s?N\.?\s?S\.?\s?S\.?", "BSA": r"B\.?\s?S\.?\s?A\.?",
         "NDPS Act": r"N\.?\s?D\.?\s?P\.?\s?S\.?\s+Act", "NI Act": r"N\.?\s?I\.?\s+Act"}
LAW_SHORT = re.compile(
    rf"\b(?:Sections?|Secs?\.|S\.|u/ss?\.?|U/[Ss]s?\.?)\s*{_SECS}\s+(?:of\s+(?:the\s+)?)?"
    rf"({'|'.join(f'(?:{v})' for v in SHORT.values())})(?![A-Za-z])")
# The full names of the short ones above: only exact, unambiguous names (the 1898 CrPC is not 1973's).
FULL = {"Indian Penal Code": "IPC", "Indian Penal Code, 1860": "IPC", "Code of Criminal Procedure, 1973": "CrPC",
        "Code of Civil Procedure, 1908": "CPC", "Bharatiya Nyaya Sanhita, 2023": "BNS",
        "Bharatiya Nagarik Suraksha Sanhita, 2023": "BNSS", "Bharatiya Sakshya Adhiniyam, 2023": "BSA",
        "Narcotic Drugs and Psychotropic Substances Act, 1985": "NDPS Act", "Negotiable Instruments Act, 1881": "NI Act"}
GENERIC = {"the", "said", "this", "that", "principal", "above", "aforesaid", "amending", "amended", "new", "old",
           "same", "such", "parent", "central", "state", "relevant", "present", "an", "any", "his", "her", "their"}


def tidy(s):
    return re.sub(r"\s+", " ", s).strip()


def cite_key(s):
    """One spelling per citation: "(2004)12 SCC 360" and "(2004) 12 SCC 360" are the same."""
    s = tidy(s)
    s = re.sub(r"\s*([():\[\]-])\s*", r"\1", s)
    s = re.sub(r"\)(?=\w)", ") ", s)
    s = re.sub(r"(?<=\w)\(", " (", s)
    return s.replace("ILR[", "ILR [").replace("ILR(", "ILR (")


def _sections(text):
    return [re.sub(r"\s+", "", x) for x in re.split(r"\s*(?:,|/|&|\band\b|r/w|read\s+with)\s*", text) if x.strip()]


def laws(text):
    """[[law, [sections...]], ...] as the judgment prints them, most cited law first (at most 15 laws).
    Only a full law name or one of the fixed short names (IPC, CrPC, ...) is kept: "the Act" is not."""
    found = {}

    def add(name, secs):
        d = found.setdefault(name, {"n": 0, "s": []})
        d["n"] += 1
        for x in secs:
            if x not in d["s"] and len(d["s"]) < 30:
                d["s"].append(x)
    for m in LAW.finditer(text):
        name = tidy(m.group(2)).rstrip(",")
        words = name.split()
        if re.fullmatch(r"Constitution\s+of\s+India", name):
            name = "Constitution of India"
        elif len(words) < 2 or words[0].lower() in GENERIC or re.fullmatch(r"(?:[A-Z]\.){1,3} (?:Act|Code)", name):
            continue          # "the Act", "U.P. Act": not a law's name
        name = re.sub(r"\s*,\s*(?=\d{4}$)", ", ", name)
        add(FULL.get(name, name), _sections(m.group(1)))
    for m in LAW_SHORT.finditer(text):
        short = next(k for k, v in SHORT.items() if re.fullmatch(v, m.group(2)))
        add(short, _sections(m.group(1)))
    # "Hindu Marriage Act" and "Hindu Marriage Act, 1955" in one judgment are one law, when only one year is named.
    for name in [n for n in found if not re.search(r"\d{4}$", n)]:
        dated = [n for n in found if re.fullmatch(re.escape(name) + r", \d{4}", n)]
        if len(dated) == 1:
            d, keep = found.pop(name), found[dated[0]]
            keep["n"] += d["n"]
            keep["s"] += [x for x in d["s"] if x not in keep["s"]][:max(0, 30 - len(keep["s"]))]
    order = sorted(found.items(), key=lambda a: (-a[1]["n"], a[0]))
    return [[n, d["s"]] for n, d in order][:15]


def cites(text, own=""):
    out, seen = [], {cite_key(own)} if own else set()
    for m in CITES.finditer(text):
        k = cite_key(m.group(0))
        if k not in seen:
            seen.add(k)
            out.append(k)
    return out[:60]


# What a court says of an earlier judgment that no longer binds. Kept only when the court's words follow
# that citation directly, in the same sentence, with no other citation between: "[(2005) 3 SCC 389] ... is,
# accordingly, overruled", "(1995) 2 SCC 584 is not good law". A citation that merely shares a sentence with
# "overruled" (it may be the judgment that overruled, or affirmed) is not marked.
_ADV = r"(?:\s*,?\s*(?:hereby|accordingly|thus|therefore|partly|expressly|impliedly|clearly|also|now|rightly|wholly|thereby)\s*,?)*"
TREAT = [("overruled", re.compile(
             rf"\b(?:is|was|are|were|stands|stand|be|been|being){_ADV}\s+over-?ruled\b", re.I)),
         ("not_good_law", re.compile(
             rf"\b(?:is|was|are|were|be){_ADV}\s+(?:not|no\s+longer)\s+(?:a\s+)?(?:good|correct)\s+law\b|"
             rf"\bdoes\s+not\s+(?:correctly\s+)?lay\s+down\s+(?:the\s+)?(?:correct\s+|good\s+)?law\b", re.I)),
         ("per_incuriam", re.compile(rf"\b(?:is|was|are|were|be|been|being){_ADV}\s+(?:rendered\s+)?per\s+incuriam\b", re.I))]
_STOP = re.compile(r"(?<=[a-z0-9)\]])\.\s+(?=[A-Z(])|;\s+|\n")
# Page headers repeat a judgment's own neutral citation ("NEUTRAL CITATION NO. 2024:MPHC-JBP:56995").
_HEADER = re.compile(r"neutral\s+citation\s+(?:no\.?|number)?\s*:?\s*$", re.I)
_REACH = 220
# Between the citation and the court's words: no negation ("had not been overruled"), and no other
# judgment speaking ("... (2015) 10 SCC 94 has considered ... and held that Divya is not a good law").
_NEG = re.compile(r"\b(?:not|never|neither|nor|cannot)\b|n['’]t\b", re.I)
_OTHER = re.compile(r"\b(?:held|holds|holding|observed|considered|explain\w*|said|says|followed|relied)\b", re.I)
_NOISE = re.compile(r"Signed\s+by:.*?Signature\s+Not\s+Verified|NEUTRAL\s+CITATION\s+NO\.?\s*\S+", re.I | re.S)


def treatments(text, own=""):
    """[[citation, kind, words]]: each citation the court says is overruled, not (or no longer) good law,
    or per incuriam, in words that follow it directly (see TREAT); at most 20. "words" is the court's own
    sentence from its start up to those words, at most 360 characters."""
    out, seen, own = [], set(), cite_key(own) if own else ""
    for m in CITES.finditer(text):
        k = cite_key(m.group(0))
        if k == own or _HEADER.search(text[max(0, m.start() - 30):m.start()]):
            continue
        tail = text[m.end():m.end() + _REACH]
        cut = [x.start() for x in (_STOP.search(tail), CITES.search(tail)) if x]
        tail = tail[:min(cut)] if cut else tail
        before = text[max(0, m.start() - 80):m.start()]
        for kind, rx in TREAT:
            v = rx.search(tail)
            gap = tail[:v.start()] if v else ""
            words = gap + (v.group(0) if v and kind != "not_good_law" else "")
            if v and (_NEG.search(words) or _OTHER.search(gap) or _NEG.search(before.rsplit(".", 1)[-1])):
                continue
            if v and (k, kind) not in seen:
                seen.add((k, kind))
                left = [x.end() for x in _STOP.finditer(text, max(0, m.start() - 600), m.start())]
                start = left[-1] if left else max(0, m.start() - 200)
                end = m.end() + v.end()
                start = max(start, end - 360)
                out.append([k, kind, ("…" if start and not left else "") + tidy(_NOISE.sub(" ", text[start:end]))])
                break
    return out[:20]


def read_pdf(raw):
    with fitz.open(stream=raw, filetype="pdf") as doc:
        if doc.is_encrypted:
            raise ValueError("encrypted PDF")
        return tidy(" ".join(p.get_text() for p in doc))


def fetch(url, sha):
    m = BACKUP.match(url or "")
    if not m or m.group(1) != sha:
        raise ValueError("not our backup")
    req = urllib.request.Request(url, headers={"User-Agent": "KaagazKit patrika/1.0"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                raw = r.read(MAX_PDF + 1)
            break
        except Exception as exc:
            if attempt == 2:
                raise
            time.sleep((60 if "429" in str(exc) else 5) * (attempt + 1))
    if len(raw) > MAX_PDF or hashlib.sha256(raw).hexdigest() != sha:
        raise ValueError("backup does not match its hash")
    return raw


def upgrade(prev, cols):
    """A previous file of the same schema whose columns lack only "treat" gains it as None (not yet read)."""
    if prev.get("schema") != SCHEMA:
        raise ValueError("previous patrika has another layout")
    if prev.get("cols") == cols:
        return prev
    if prev.get("cols") == cols[:-1] and cols[-1] == "treat":
        prev["rows"] = [r + [None] for r in prev.get("rows", [])]
        prev["cols"] = cols
        return prev
    raise ValueError("previous patrika has another layout")


def treat_stats(rows, cols):
    t = [r[cols.index("treat")] for r in rows]
    return {"treat_read": sum(x is not None for x in t), "treat_rows": sum(bool(x) for x in t),
            "treat_marks": sum(len(x or []) for x in t)}


def afr_rows(data_dir):
    rows = []
    for p in sorted(Path(data_dir).glob("mphc_cit_*.json.gz")):
        d = json.loads(gzip.decompress(p.read_bytes()))
        c = d.get("cols", [])
        if not {"citation", "case", "date", "pet", "res", "pet_adv", "res_adv", "pdf", "afr", "judge"} <= set(c):
            continue
        rows += [dict(zip(c, r)) for r in d["rows"] if r[c.index("afr")] and MPHC.match(str(r[c.index("pdf")] or ""))]
    return rows


def backups(archive):
    """mphc.gov.in PDF link -> backup entry (kept from mphc.gov.in itself, or from eCourts with "for")."""
    from pipeline.hc_pdf_archive import wrong_copy
    own, copies = {}, {}
    for src, e in archive.get("entries", {}).items():
        if e.get("court") != "MP" or e.get("kind") != "afr" or not BACKUP.match(e.get("url", "")):
            continue
        if MPHC.match(src):
            own[src] = e                       # the court's own PDF is preferred
        elif MPHC.match(e.get("for") or "") and not wrong_copy(src, e):
            copies.setdefault(e["for"], e)
    return {**copies, **own}


def main(out_dir, data_dir, previous=None, fetcher=fetch, clock=time.monotonic):
    prev = {}
    if previous and os.path.exists(previous):
        prev = upgrade(json.loads(gzip.decompress(Path(previous).read_bytes())), COLS)
    elif not os.environ.get("PATRIKA_FIRST_RUN"):
        raise RuntimeError("previous patrika missing; set PATRIKA_FIRST_RUN=1 only for the very first run")
    done = {r[COLS.index("pdf")]: r for r in prev.get("rows", [])}
    no_text = set(prev.get("no_text", []))
    archive = json.loads(gzip.decompress((Path(data_dir) / "hc_pdf_archive.json.gz").read_bytes()))
    kept = backups(archive)
    # A row whose backup is no longer the kept copy (e.g. a wrongly matched copy was removed) is read again.
    for pdf in [k for k, r in done.items() if kept.get(k, {}).get("url") != r[COLS.index("backup")]]:
        print("patrika: dropped row with a replaced backup", pdf, file=sys.stderr)
        done.pop(pdf)
    afr = afr_rows(data_dir)
    if len(afr) < 1000:
        raise RuntimeError(f"only {len(afr)} MP AFR judgments found; refusing to publish")
    start, read, failed = clock(), 0, 0
    todo = [a for a in sorted(afr, key=lambda a: str(a["date"]), reverse=True)
            if a["pdf"] in kept and a["pdf"] not in done and a["pdf"] not in no_text]
    # Rows read before "treat" existed are read once more (after the new ones) to add it.
    todo += [a for a in sorted(afr, key=lambda a: str(a["date"]), reverse=True)
             if a["pdf"] in done and done[a["pdf"]][COLS.index("treat")] is None]
    for a in todo:
        if clock() - start > TIME_BUDGET:
            break
        e = kept[a["pdf"]]
        try:
            text = read_pdf(fetcher(e["url"], e["sha256"]))
        except Exception as exc:
            failed += 1
            print("patrika: skipped", a["pdf"], type(exc).__name__, str(exc)[:120], file=sys.stderr)
            continue
        read += 1
        if len(text) < 200:          # scanned page without text: nothing can be taken from it honestly
            no_text.add(a["pdf"])
            continue
        done[a["pdf"]] = [a["citation"] or "", a["case"] or "", a["date"] or "", a["pet"] or "", a["res"] or "",
                          a["judge"] or "", a["pet_adv"] or "", a["res_adv"] or "", a["pdf"], e["url"],
                          laws(text), cites(text, a["citation"] or ""), treatments(text, a["citation"] or "")]
    if read and failed > read:
        raise RuntimeError(f"{failed} backups could not be read ({read} read); refusing to publish")
    rows = sorted(done.values(), key=lambda r: (r[2], r[0]), reverse=True)
    if len(rows) < len(prev.get("rows", [])) - 50:
        raise RuntimeError("patrika shrank; refusing to publish")
    out = {"schema": SCHEMA, "updated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "cols": COLS,
           "rows": rows, "no_text": sorted(no_text),
           "afr_total": len(afr), "pending": sum(1 for a in afr if a["pdf"] not in done and a["pdf"] not in no_text),
           "source": "Madhya Pradesh High Court AFR judgments (mphc.gov.in records); laws and citations as printed in each judgment"}
    if prev and prev.get("rows") == rows and set(prev.get("no_text", [])) == no_text and prev.get("pending") == out["pending"]:
        out = prev
    os.makedirs(out_dir, exist_ok=True)
    Path(out_dir, OUT).write_bytes(gzip.compress(json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0))
    print(json.dumps({"rows": len(rows), "read": read, "failed": failed, "no_text": len(no_text),
                      "pending": out["pending"], "afr_total": len(afr), **treat_stats(rows, COLS)}))
    return out


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
