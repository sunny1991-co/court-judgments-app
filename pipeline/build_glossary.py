"""Legal Dictionary for the app from the official Tri-lingual Legal Glossary (English - Marathi - Hindi),
Regional Language Unit, Official Languages Wing, Legislative Department, Ministry of Law and Justice.

The PDF's own text layer is wrong for many Hindi glyphs (copying gives "अगधगनयम" for "अधिनियम"), so the
Hindi is rebuilt from the glyphs with the embedded font's cmap and GSUB tables, then put back into
logical order (pre-base i-matra and reph). Rows come from the table's grid lines.

Usage: python pipeline/build_glossary.py <glossary.pdf> <out.json> [review.md]
"""
from __future__ import annotations

import collections
import json
import re
import sys

import pymupdf
from fontTools.ttLib import TTFont

SOURCE = {
    "name": "Tri-lingual Legal Glossary (English–Marathi–Hindi), Regional Language Unit, Official Languages Wing, "
            "Legislative Department, Ministry of Law and Justice",
    "url": "https://cdnbbsr.s3waas.gov.in/s380537a945c7aaa788ccfcdf1b99b5d8f/uploads/2023/01/2023011068.pdf",
    "index": "https://legislative.gov.in/legal-glossary/",
}
HALANT, I_MATRA, RA_H = "्", "ि", "र्"
SIGNS = set("िँंःाीुूृॄॅॆेैॉॊोौ़")
COLS = ("en", "ref", "mr", "hi")


# ---------------- glyphs -> Unicode ----------------
def glyph_strings(font_bytes):
    import io
    t = TTFont(io.BytesIO(font_bytes))
    order = t.getGlyphOrder()
    gid = {n: i for i, n in enumerate(order)}
    m = {gid[n]: chr(c) for c, n in t.getBestCmap().items()}
    g = t["GSUB"].table
    feat_of = collections.defaultdict(set)
    for fr in g.FeatureList.FeatureRecord:
        for li in fr.Feature.LookupListIndex:
            feat_of[li].add(fr.FeatureTag)
    rules = []
    for li, lk in enumerate(g.LookupList.Lookup):
        for st in lk.SubTable:
            typ = lk.LookupType
            if typ == 7:
                typ, st = st.ExtSubTable.LookupType, st.ExtSubTable
            if typ == 1:
                rules += [(gid[b], [gid[a]], feat_of[li]) for a, b in st.mapping.items()]
            elif typ == 4:
                for first, ligs in st.ligatures.items():
                    rules += [(gid[lg.LigGlyph], [gid[first]] + [gid[c] for c in lg.Component], feat_of[li]) for lg in ligs]
    reph = set()
    for _ in range(12):
        changed = False
        for tgt, src, feats in rules:
            if tgt not in m and all(s in m for s in src):
                m[tgt] = "".join(m[s] for s in src)
                if "rphf" in feats:
                    reph.add(tgt)
                changed = True
        if not changed:
            break
    for tgt, src, _ in rules:
        if tgt in m and any(s in reph for s in src):
            reph.add(tgt)
    return m, reph


def is_cons(ch):
    return "क" <= ch <= "ह" or "क़" <= ch <= "य़"


def decode(runs, m, reph, unknown):
    """[(gid, pdf_text)] in visual order -> logical Unicode."""
    out, pending_i = [], False
    for k, (g, pdf) in enumerate(runs):
        if g is None:                       # a space between words
            if pending_i:
                out.append(I_MATRA); pending_i = False
            out.append(" ")
            continue
        p = pdf if g == -2 else m.get(g)       # -2: a Latin letter inside a Hindi cell
        if p is None:
            p = pdf
            unknown[g] += 1
        if p == I_MATRA:
            pending_i = True
            continue
        if g in reph and RA_H in p:
            j = len(out)
            while j > 0 and out[j - 1] and all(ch in SIGNS for ch in out[j - 1]):
                j -= 1
            if j > 0:
                j -= 1
            while j > 0 and out[j - 1].endswith(HALANT):
                j -= 1
            out.insert(j, RA_H)
            p = p.replace(RA_H, "", 1)
            if not p:
                continue
        out.append(p)
        if pending_i and p and (is_cons(p[-1]) or p[-1] == "़"):
            nxt = runs[k + 1] if k + 1 < len(runs) else (None, "")
            if not (nxt[0] is not None and m.get(nxt[0], nxt[1]) == "़"):
                out.append(I_MATRA); pending_i = False
    if pending_i:
        out.append(I_MATRA)
    s = "".join(out).replace("\xa0", " ").replace("‍", "").replace("‌", "")
    return re.sub(r"\s+", " ", s).strip()


# ---------------- table ----------------
def grid(page):
    H, V = set(), set()
    for d in page.get_drawings():
        for it in d["items"]:
            if it[0] == "l":
                a, b = it[1], it[2]
                if abs(a.y - b.y) < 1 and abs(a.x - b.x) > 20:
                    H.add(round(a.y))
                elif abs(a.x - b.x) < 1 and abs(a.y - b.y) > 5:
                    V.add(round(a.x))
            elif it[0] == "re":
                r = it[1]
                if r.height < 2 and r.width > 20:
                    H.add(round(r.y0))
                elif r.width < 2 and r.height > 5:
                    V.add(round(r.x0))
    merge = lambda xs: [x for i, x in enumerate(sorted(xs)) if i == 0 or x - sorted(xs)[i - 1] > 3]
    return merge(H), merge(V)


def is_dev(sp):
    return any(0x900 <= c[0] <= 0x97F for c in sp["chars"])


def cell_text(spans, fonts, unknown):
    """Spans of one cell -> text, line by line; Hindi spans decoded from glyphs."""
    lines = []
    for sp in sorted(spans, key=lambda s: (round(s["bbox"][1] / 4), s["bbox"][0])):
        if lines and abs(lines[-1][0] - sp["bbox"][1]) < 4:
            lines[-1][1].append(sp)
        else:
            lines.append([sp["bbox"][1], [sp]])
    out = []
    for _, sps in lines:
        sps.sort(key=lambda s: s["bbox"][0])
        dev = [s for s in sps if s["font"] in fonts]
        if dev:
            runs, prev_x1 = [], None
            for s in sps:
                if s["font"] not in fonts:
                    txt = "".join(chr(c[0]) for c in s["chars"] if c[0] > 0)
                    if txt.strip():
                        runs.append((None, " ")); runs += [(-2, ch) for ch in txt.strip()]
                    else:
                        runs.append((None, " "))
                    continue
                # word spaces are their own (Courier/Calibri) spans; a gap between Hindi spans is not a space
                for c in s["chars"]:
                    if c[0] == 32:
                        runs.append((None, " ")); continue
                    if c[1] >= 0:
                        runs.append([c[1], chr(c[0]) if c[0] > 0 else ""])
                    elif runs and runs[-1][0] not in (None, -2):
                        runs[-1][1] += chr(c[0]) if c[0] > 0 else ""
                prev_x1 = s["bbox"][2]
            m, reph = fonts[dev[0]["font"]]
            # trailing nbsp/zwj glyphs inside a word ("अन्‍य") are not word gaps
            runs = [r for r in runs if not (r[0] not in (None, -2) and m.get(r[0], r[1]) in ("\xa0", "‍", "‌"))]
            out.append(decode([tuple(r) for r in runs], m, reph, unknown))
        else:
            out.append(re.sub(r"\s+", " ", "".join("".join(chr(c[0]) for c in s["chars"] if c[0] > 0) for s in sps)).strip())
    return " ".join(x for x in out if x).strip()


REF_START = re.compile(r"^(?:S\s*\.|s\s*\.|Sec|Art|Sch|Long|Seventh|Second|First|Third|Fourth|Fifth|Sixth|Eighth|Ninth|Tenth|Preamble|Title|"
                       r"O\s*\.|Ord|R\s*\.|Rule|Para|Appen|Schd|Schld|\d|Section|Clause|Reg|Form|Item|Entry|M\.?N|m\.?n|Expl|Ill|prov|Part|"
                       r"Chapter|Annex|List|Heading|Sub|Note|Definition|Explanation|Article|Short)", re.I)


def rows(pdf_path):
    """Grid rows; a row cut by a page break (first row of a page with no reference of its own) is
    joined to the row before it."""
    prev = None
    for rec in _rows(pdf_path):
        if prev and rec.pop("_first") and (not REF_START.match(rec["ref"]) or not rec["en"].strip()):
            for k in COLS:
                prev[k] = (prev[k] + " " + rec[k]).strip()
            continue
        rec.pop("_first", None)
        if prev:
            yield prev
        prev = rec
    if prev:
        yield prev


def _rows(pdf_path):
    doc = pymupdf.open(pdf_path)
    fonts, unknown = {}, collections.Counter()
    for pno in range(len(doc)):
        for f in doc.get_page_fonts(pno):
            xref, name = f[0], f[3]
            base = name.split("+", 1)[-1]          # traces name the font without the subset prefix
            if "Nirmala" in base and base not in fonts:
                fonts[base] = glyph_strings(doc.extract_font(xref)[3])
    for pno in range(len(doc)):
        page = doc[pno]
        H, V = grid(page)
        if len(V) < 5 or len(H) < 2:
            continue
        xs = V[:5]
        cells = collections.defaultdict(list)
        for sp in page.get_texttrace():
            x0, y0, x1, y1 = sp["bbox"]
            cx, cy = (x0 + min(x1, x0 + 20)) / 2, (y0 + y1) / 2
            col = next((i for i in range(4) if xs[i] <= cx < xs[i + 1]), None)
            row = next((i for i in range(len(H) - 1) if H[i] <= cy < H[i + 1]), None)
            if col is not None and row is not None:
                cells[(row, col)].append(sp)
        first = True
        for r in range(len(H) - 1):
            rec = {k: cell_text(cells.get((r, i), []), fonts, unknown) for i, k in enumerate(COLS)}
            if any(rec.values()):
                rec["page"], rec["_first"] = pno + 1, first
                first = False
                yield rec
    rows.unknown = unknown


# ---------------- checks ----------------
VALID = re.compile(r"^[ऀ-ॿ ;,()\-–.'/0-9]+$")
BAD = [re.compile(p) for p in (
    r"(?:^|[ ;,(])[ा-्ंँः]",   # word starting with a vowel sign / halant
    r"[ा-ौ][ा-ौ]",                    # two vowel signs together
    r"[ऀ-ॿ][A-Za-z]|[A-Za-z][ऀ-ॿ]",
)]


# a colon after these is a visarga; after the prefixes the word is joined (निः शक्तता -> निःशक्तता)
VISARGA_PREFIX = re.compile(r"(?:^|(?<=[ ;,(]))(?:नि|अंत|मन|पुर|दु|बहि)$")
VISARGA_WORD = re.compile(r"(?:पुन|[\u0900-\u097F]+त)$")


def tidy_hi(hi):
    """Typing habits of the source: a colon for visarga (पुन : -> पुनः), spaced hyphens, open brackets."""
    def colon(m):
        left = m.group(1)
        if VISARGA_PREFIX.search(left):
            return left + "ः"
        if VISARGA_WORD.search(left):
            return left + "ः "
        return left + " ; "                       # otherwise the colon separates two equivalents
    hi = re.sub(r"([\u0900-\u097F]+)\s*:\s*", colon, hi)
    hi = re.sub(r"\s*[-‐–]\s*(?=[\u0900-\u097F])", "-", hi)
    hi = re.sub(r"\s+([,)])", r"\1", re.sub(r"\(\s+", "(", hi))
    hi = re.sub(r",(?=\S)", ", ", hi)
    if hi.count("(") > hi.count(")"):
        hi += ")"
    hi = re.sub(r"\s+", " ", hi).strip(" ;,")
    return re.sub(r"(?:\s*;\s*)+", " ; ", hi)


def problems(hi):
    p = []
    if not hi:
        p.append("empty")
    elif not VALID.match(hi):
        p.append("non-Hindi characters")
    for b in BAD:
        if b.search(hi):
            p.append("odd Devanagari: " + b.pattern[:20])
    return p


def clean_en(en):
    en = re.sub(r"\s+", " ", en).strip(" .,;")
    en = re.sub(r"^([A-Z]) ([a-z])", r"\1\2", en)          # drop capital set apart: "H abeas corpus"
    en = re.sub(r"(\w)- (\w)", r"\1-\2", en)                 # "rent- free"
    en = re.sub(r"\(\s+", "(", re.sub(r"\s+\)", ")", en))
    return en


PREPOSITION = re.compile(r"^(?:in|of|by|for|on|at|to|with|under|as|from|upon|into|within|without|subject|according|"
                         r"save|except|notwithstanding|whereas|where|when|if|after|before|than|the|a|an)\b", re.I)


def lockable(en, hi):
    """Forced into a translation only when it is a fixed noun phrase: two or more English words, one Hindi
    equivalent, not a verb (करना/होना…: the sentence decides the form) and not a phrase whose word order
    changes in Hindi (in accordance with X -> X के अनुसार)."""
    return (len(en.split()) >= 2 and len(hi) == 1 and len(hi[0]) >= 3 and "(" not in en
            and not PREPOSITION.match(en) and not re.search(r"ना$|ने$|नी$", hi[0].split()[-1])
            and not re.search(r"\b(?:of|to|with|by|for|in|on)$", en, re.I))


def build(pdf_path):
    terms, review = collections.OrderedDict(), []
    for rec in rows(pdf_path):
        en, hi, ref = clean_en(rec["en"]), tidy_hi(rec["hi"]), re.sub(r"\s+", " ", rec["ref"]).strip()
        if not en or re.fullmatch(r"[A-Z]|English|English Term|Words?|.*Hindi.*", en, re.I) or len(en) > 80:
            if hi and en and not re.fullmatch(r"[A-Z]", en):
                review.append((rec["page"], en, hi, "skipped header-like row"))
            continue
        if not re.search(r"[a-z]", en, re.I):
            continue
        bad = problems(hi)
        if bad:
            review.append((rec["page"], en, hi, "; ".join(bad)))
            continue
        hi_list = [h.strip(" -–") for h in re.split(r"\s*[;]\s*", hi) if h.strip(" -–")]
        key = en.lower()
        t = terms.setdefault(key, {"en": en, "hi": [], "ref": []})
        for h in hi_list:
            if h not in t["hi"]:
                t["hi"].append(h)
        if ref and ref not in t["ref"]:
            t["ref"].append(ref)
    out = []
    for t in terms.values():
        words = len(t["en"].split())
        out.append({"en": t["en"], "hi": " ; ".join(t["hi"]), "ref": " | ".join(t["ref"][:3]),
                    # only fixed multi-word legal phrases with one Hindi equivalent are forced into translations
                    "lock": lockable(t["en"], t["hi"])})
    return out, review


def main():
    pdf, out_path = sys.argv[1], sys.argv[2]
    review_path = sys.argv[3] if len(sys.argv) > 3 else None
    terms, review = build(pdf)
    unknown = getattr(rows, "unknown", {})
    json.dump({"source": SOURCE, "count": len(terms), "terms": terms}, open(out_path, "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))
    print(f"{len(terms)} terms, {sum(t['lock'] for t in terms)} locked, {len(review)} rows for review, "
          f"glyphs taken from the PDF text layer: {dict(unknown)}")
    if review_path:
        with open(review_path, "w", encoding="utf-8") as f:
            f.write(f"# Legal glossary: rows left out ({len(review)})\n\n| page | English | Hindi (as read) | why |\n|---|---|---|---|\n")
            for p, en, hi, why in review:
                f.write(f"| {p} | {en} | {hi} | {why} |\n")


if __name__ == "__main__":
    main()
