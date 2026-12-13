"""Dhara search data from the official texts (branch law-texts): BNS sections with full text,
the BNSS First Schedule (punishment / cognizable / bailable / court) and IPC ↔ BNS mapping.

Tables are read from word positions (pdftotext -bbox), not from guessed spacing, so a value
cannot slip into the wrong column. Every output row keeps its source.
"""
from __future__ import annotations

import html
import json
import re
import subprocess
import sys
from pathlib import Path

SEC = re.compile(r"^(\d{1,3}[A-Z]?)\.(?:\s+|(?=[A-Z(“\"]))")


def words(pdf: Path, first: int | None = None, last: int | None = None):
    """[(page, xMin, yMin, xMax, yMax, text)] for every word."""
    args = ["pdftotext", "-bbox"] + (["-f", str(first)] if first else []) + (["-l", str(last)] if last else []) + [str(pdf), "-"]
    out = subprocess.run(args, capture_output=True, text=True, check=True).stdout
    res, page = [], (first or 1) - 1
    for part in re.split(r"(<page [^>]*>)", out):
        if part.startswith("<page "):
            page += 1
            continue
        for a, b, c, d, w in re.findall(r'xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">([^<]*)<', part):
            res.append((page, float(a), float(b), float(c), float(d), html.unescape(w)))
    return res


def lines_of(ws, tol=6.0):
    """Group one page's words into lines (y within tol), each sorted by x."""
    out = []
    for w in sorted(ws, key=lambda w: (w[2], w[1])):
        if out and abs(out[-1][0] - w[2]) <= tol:
            out[-1][1].append(w)
        else:
            out.append([w[2], [w]])
    return [(y, sorted(ln, key=lambda w: w[1])) for y, ln in out]


# ---------------- BNS sections (full text) ----------------
def bns_sections(pdf: Path, stop=r"^THE (?:FIRST )?SCHEDULE$"):
    ws = words(pdf)
    pages = {}
    for w in ws:
        pages.setdefault(w[0], []).append(w)
    body_lines, chapter, margins, stopped = [], "", [], False
    for p in sorted(pages):
        if stopped:
            break
        pw = [w for w in pages[p] if 70 < w[2] < 800 and not set(w[5]) <= set("_")]
        if not pw:
            continue
        lns = lines_of(pw)

        # first body word of each long line (side-margin titles sit left of x≈100 on these pages)
        starts = [round(next(w for w in ln if w[1] >= 100)[1]) for _, ln in lns if len(ln) > 6 and any(w[1] >= 100 for w in ln)]
        if not starts:
            continue
        # body left edge: the smallest line start that repeats (indented first lines start further right)
        left = min(x for x in set(starts) if sum(1 for y in starts if abs(y - x) <= 2) >= 2) if len(starts) > 1 else starts[0]
        # body right edge: justified lines all end at the same x, so take the most common line end
        # (lines that carry a right-side margin title end further right and must not move the edge)
        ends = [round(w[3]) for _, ln in lns if len(ln) > 7 for w in [max((w for w in ln if w[3] < 470 + 60), key=lambda w: w[3])]]
        ends = [round(ln[-1][3]) for _, ln in lns if len(ln) > 7]
        right = max(set(ends), key=lambda x: sum(1 for e in ends if abs(e - x) <= 2)) if ends else 9999
        for y, ln in lns:
            margins += [(p, w[2], w[1], w[5]) for w in ln if not (w[1] >= left - 3 and w[3] <= right + 3)]
            body = [w for w in ln if w[1] >= left - 3 and w[3] <= right + 3]
            if not body:
                continue
            # a side-margin title can reach into the body area: drop words before a section number ("10.")
            for i, w in enumerate(body[:3]):
                if i and re.fullmatch(r"\d{1,3}[A-Z]?\.", w[5]) and w[1] - body[i - 1][3] > 6:
                    body = body[i:]
                    break
            text = " ".join(w[5] for w in body)
            if re.match(stop, text.strip()) and len(body_lines) > 50:
                stopped = True
                break
            m = re.fullmatch(r"(CHAPTER|PART)\s+([IVXLC]+)", text.strip())
            if m:
                chapter = m.group(1) + " " + m.group(2)
                body_lines.append(("CHAPTER", chapter))
                continue
            body_lines.append(("L", text, p, body[0][2]))
    secs, cur, expect, title_next = {}, None, 1, False
    chapters = {}
    chap = ""
    for item in body_lines:
        kind, text = item[0], item[1]
        if kind == "CHAPTER":
            chap, title_next = text, True
            continue
        if title_next and text.isupper() and not SEC.match(text):
            chapters[chap] = (chapters.get(chap, "") + " " + text).strip()
            continue
        title_next = False
        m = SEC.match(text)
        lone = re.fullmatch(r"(\d{1,3}[A-Z]?)\.", text.strip())
        if lone and cur and expect <= int(re.match(r"\d+", lone.group(1)).group()) <= expect + 8:
            # the number sat just below its first line: that line was added to the previous section
            prev_last = cur["text"].rsplit("\n", 1)
            moved = prev_last[1] if len(prev_last) == 2 else ""
            if moved:
                cur["text"] = prev_last[0]
            num = lone.group(1)
            cur = {"no": num, "chapter": chap, "text": moved, "at": (item[2], item[3])}
            secs[num] = cur
            expect = int(re.match(r"\d+", num).group()) + 1
            continue
        if m and expect <= int(re.match(r"\d+", m.group(1)).group()) <= expect + 8:
            num = m.group(1)
            cur = {"no": num, "chapter": chap, "text": text[m.end():].strip(), "at": (item[2], item[3])}
            secs[num] = cur
            expect = int(re.match(r"\d+", num).group()) + 1
        elif cur:
            cur["text"] += ("\n" if re.match(r"^\((\d+|[a-z]{1,4})\)|^(Explanation|Illustration|Provided|Exception)", text) else " ") + text
    # side-margin title: the margin words on the same page from the section's first line down,
    # until a gap (the next title) — the Gazette prints each section's short title there
    for s in secs.values():
        p0, y0 = s.get("at", (0, 0))
        ws_ = sorted([m for m in margins if m[0] == p0 and m[1] >= y0 - 14 and not set(m[3]) <= set("_")], key=lambda m: (round(m[1]), m[2]))
        # a title may start one line above the section's first line, but only if that line begins a block
        above = [m for m in margins if m[0] == p0 and y0 - 30 < m[1] < y0 - 14]
        if ws_ and ws_[0][1] < y0 - 4 and above:
            ws_ = [m for m in ws_ if m[1] >= y0 - 4]
        title, last_y = [], None
        for _, y, _, t in ws_:
            if last_y is not None and y - last_y > 14:
                break
            if re.fullmatch(r"\d{1,4}|Sec\.|\d+\]", t):
                continue
            title.append(t)
            last_y = y
        t = re.sub(r"\s+", " ", " ".join(title))
        t = re.sub(r"\b(?:\d+ )?of (?:1[89]|20)\d\d\.\s*", "", t)  # footnote refs like "39 of 1925." in the margin
        t = re.sub(r"\b(\w+), (?=.*\b\1\b)", "", t)  # a stray word from the line above: "When police warrant, may arrest without warrant"
        t = re.split(r"(?<=[a-z)])\.\s+(?=[A-Z])", t)[0]  # a sub-heading below the title ("... appearance. Provisions of this Chapter ...")
        s["mtitle"] = t.strip(" .,")[:160]
    for s in secs.values():
        s["text"] = re.sub(r"[ \t]+", " ", s["text"]).strip()
    # small capitals come out as "O F OFFENCES": join a lone capital with the capital word after it
    def tidy(v):
        v = re.sub(r"\b([A-Z])((?: [A-Z]\b)+)", lambda m: m.group(1) + m.group(2).replace(" ", ""), v)  # "O F" → "OF"
        v = re.sub(r"\b([A-HJ-NP-Z]) ([A-Z]{2,})", r"\1\2", v)  # "G ENERAL" → "GENERAL" (I, O can be words)
        v = re.sub(r"\s+-\s+", "-", v)
        return re.sub(r"\s+([,.;:])", r"\1", v)
    chapters = {k: tidy(v) for k, v in chapters.items()}
    return secs, chapters


# ---------------- BNSS First Schedule (classification of offences under BNS) ----------------
NUM1 = re.compile(r"^\d{1,3}[A-Z]?(\([0-9a-z]+\))*$|^\([0-9a-z]+\)$")


def schedule(pdf: Path):
    ws = words(pdf)
    pages = {}
    for w in ws:
        pages.setdefault(w[0], []).append(w)
    entries, cur, started, section = [], None, False, ""
    for p in sorted(pages):
        pw = pages[p]
        txt = " ".join(w[5] for w in pw)
        if not started:
            if "LASSIFICATION" in txt and "SCHEDULE" in txt.upper() and "BHARATIYA NYAYA SANHITA" in txt.upper():
                started = True
            else:
                continue
        if "AGAINST OTHER LAWS" in txt.upper():
            stop_y = min(w[2] for w in pw if w[5].upper().startswith("LAWS"))
            pw = [w for w in pw if w[2] < stop_y - 20]
        lns = lines_of([w for w in pw if 70 < w[2] < 800])
        head = next((ln for _, ln in lns if [w[5] for w in ln][:6] == ["1", "2", "3", "4", "5", "6"]), None)
        if not head:
            continue
        cx = [(w[1] + w[3]) / 2 for w in head[:6]]
        bounds = [None] + [(cx[i] + cx[i + 1]) / 2 for i in range(1, 5)]   # columns 3..6 by midpoints
        hy = head[0][2]
        for y, ln in lns:
            if y <= hy + 2:
                continue
            cols = [[] for _ in range(6)]
            for w in ln:
                x = w[1]
                if x < cx[1] - 45 and NUM1.match(w[5]):
                    cols[0].append(w[5])
                elif x < bounds[1]:
                    cols[1].append(w[5])
                elif x < bounds[2]:
                    cols[2].append(w[5])
                elif x < bounds[3]:
                    cols[3].append(w[5])
                elif x < bounds[4]:
                    cols[4].append(w[5])
                else:
                    cols[5].append(w[5])
            c = [" ".join(x) for x in cols]
            new = bool(c[0]) or (c[3][:1].isupper() and c[4][:1].isupper())
            if c[0]:
                num = c[0].replace(" ", "")
                section = num if not num.startswith("(") else re.match(r"\d+[A-Z]?", section or "0").group() + num
            if new:
                cur = {"section": section, "offence": "", "punishment": "", "cognizable": "", "bailable": "", "court": ""}
                entries.append(cur)
            if cur is None:
                continue
            for k, v in zip(("offence", "punishment", "cognizable", "bailable", "court"), c[1:]):
                if v:
                    cur[k] = (cur[k] + " " + v).strip()
    for e in entries:
        e["base"] = re.match(r"\d+[A-Z]?", e["section"]).group() if re.match(r"\d", e["section"]) else ""
        cg, bl = e["cognizable"].lower(), e["bailable"].lower()
        e["cog"] = "depends" if cg.startswith("according") else "non" if "non-cognizable" in cg or "non cognizable" in cg else "yes" if "cognizable" in cg else ""
        e["bail"] = "depends" if bl.startswith("according") else "non" if "non-bailable" in bl or "non bailable" in bl else "yes" if "bailable" in bl else ""
    return [e for e in entries if e["base"] and e["offence"]]


# ---------------- IPC ↔ BNS (UP Police corresponding-section table) ----------------
def ipc_map(txt: str):
    out, cur_bns = [], ""
    for line in txt.splitlines():
        if not line.strip() or "CHAPTER" in line.upper():
            continue
        parts = re.split(r"\s{3,}", line.strip(), maxsplit=1)
        if len(parts) == 1:  # columns sometimes touch: "85. Husband or ... 498A. Husband or ..."
            m2 = re.search(r"\s((?:\d{1,3}[A-Z]{0,2}\.|New Sub-Section|New Section)\s.*)$", parts[0][25:])
            if m2:
                cut = 25 + m2.start(1)
                parts = [parts[0][:cut].strip(), parts[0][cut:].strip()]
        left = parts[0].strip()
        right = parts[1].strip() if len(parts) > 1 else ""
        m = re.match(r"^(\d{1,3}[A-Z]?(?:\(\d+\))?(?:\([a-z]+\))?)\.?\s*(.*)", left)
        if m and (right or m.group(2)):
            cur_bns = m.group(1)
            r = re.match(r"^(\d{1,3}[A-Z]{0,2})\.\s*(.*)", right)
            out.append({"bns": cur_bns, "bns_title": m.group(2).strip(" ."), "ipc": r.group(1) if r else ("NEW" if right.lower().startswith("new") else ""),
                        "ipc_title": (r.group(2) if r else right).strip()})
        elif left.lower().startswith("deleted") and right:
            r = re.match(r"^(\d{1,3}[A-Z]{0,2})\.\s*(.*)", right)
            if r:
                out.append({"bns": "DELETED", "bns_title": "", "ipc": r.group(1), "ipc_title": r.group(2).strip()})
    return out


def bprd_map(txt: str):
    """BPR&D correspondence table: 'BNS-section  Subject  IPC-section(s)  Summary' → [(bns, [ipc...])]."""
    out = []
    for line in txt.splitlines():
        m = re.match(r"^\s{0,3}(\d{1,3}[A-Z]?(?:\(\d+\))?(?:\([a-z]+\))?)\s{2,}(\S.*?)\s{2,}((?:\d{1,3}[A-Z]{0,2})(?:\s*(?:and|,|&|to)\s*\d{1,3}[A-Z]{0,2})*)(?:\s{2,}|$)", line)
        if m:
            out.append((m.group(1), re.findall(r"\d{1,3}[A-Z]{0,2}", m.group(3))))
    return out


OLDNUM = r"\d{1,3}[A-Z]{0,2}"


def pairs_for(txt: str, law: str):
    """(new section, [old sections]) from a BPR&D correspondence table; each law's table has its own layout."""
    if law == "BNS":
        return bprd_map(txt)
    out = []
    lines = txt.splitlines()
    for i, line in enumerate(lines):
        if law == "BNSS":   # 'BNSS  Subject  CrPC  Summary'  — CrPC may touch the summary ("41 No change.")
            m = re.match(r"^\s{0,4}(\d{1,3}[A-Z]?(?:\(\d+\))?)\s{2,}(\S.*?)\s{2,}(" + OLDNUM + r"(?:\s*(?:&|and|,)\s*" + OLDNUM + r")*)(\s*&)?(?:\s|$)", line)
            if m:
                olds = re.findall(OLDNUM, m.group(3))
                # "41 &" with the rest of the CrPC list wrapped onto the next line ("41A").
                if m.group(4) and i + 1 < len(lines):
                    nxt = re.match(r"^\s+\S.*?\s{2,}(" + OLDNUM + r"(?:\s*(?:&|and|,)\s*" + OLDNUM + r")*)(?:\s{2,}|$)", lines[i + 1])
                    if nxt:
                        olds += re.findall(OLDNUM, nxt.group(1))
                out.append((m.group(1), olds))
        else:               # 'BSA  IEA  Subject  Summary' — IEA like "3, para 1", "IEA 3", "New"
            # The column gap can shrink to one space ("118 113B         Presumption ...").
            m = re.match(r"^\s{0,10}(\d{1,3}(?:\s?\(\s?\w{1,4}\s?\))*)(?:\s{2,}|\s+(?=IEA\b)|\s(?=" + OLDNUM + r"\s{2,}))(?:IEA\s+)?(" + OLDNUM + r"(?:\s*(?:&|and|,)\s*" + OLDNUM + r")*)(?:,\s*para\s*\d+)?\b", line)
            if m and not re.match(r"^\s*\d{4}\b", line):
                out.append((re.sub(r"\s", "", m.group(1)), re.findall(OLDNUM, m.group(2))))
                continue
            # "Proviso  27 ..." / "Second proviso 29 ..." rows: the BSA section number ends the
            # wrapped first column ("to" / "section" / "23").
            m = re.match(r"^(?:[Pp]roviso|(?:First|Second|Third)(?:\s+proviso)?)\s+(" + OLDNUM + r")\s+\S", line)
            if m and not re.search(r"proviso", line, re.I) and not (i + 1 < len(lines) and lines[i + 1].startswith("proviso")):
                m = None
            if m:
                for follow in lines[i + 1:i + 7]:
                    sec = re.match(r"^(\d{1,3})\s*$", follow) or re.match(r"^(\d{1,3})\s{2,}", follow) if not re.match(r"^\s", follow) else None
                    if sec:
                        out.append((sec.group(1), [m.group(1)]))
                        break
    return out


def old_map(txt: str, law: str = "BNS"):
    """BPR&D correspondence table → {new_section_base: [old sections]} and rows for old → new."""
    rows, new_old = [], {}
    for new, olds in pairs_for(txt, law):
        base = re.match(r"\d+[A-Z]?", new).group()
        for o in olds:
            rows.append({"new": new, "old": o})
            if o not in new_old.setdefault(base, []):
                new_old[base].append(o)
    return new_old, rows


ACTS = {
    "BNS": dict(name="Bharatiya Nyaya Sanhita, 2023", pdf="bns_en", n=358, old="IPC", cmp="cmp_bns_ipc"),
    "BNSS": dict(name="Bharatiya Nagarik Suraksha Sanhita, 2023", pdf="bnss_en", n=531, old="CrPC", cmp="cmp_bnss_crpc"),
    "BSA": dict(name="Bharatiya Sakshya Adhiniyam, 2023", pdf="bsa_en", n=170, old="IEA", cmp="cmp_bsa_iea"),
}


def main(texts: Path, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    src = json.loads((texts / "sources.json").read_text())
    summary = {}
    sched = schedule(texts / "bnss_en.pdf")
    for e in sched:
        e["heading"] = not (e["punishment"] or e["cognizable"] or e["bailable"] or e["court"])
    by_sec = {}
    for e in sched:
        by_sec.setdefault(e["base"], []).append({k: e[k] for k in ("section", "offence", "punishment", "court", "cog", "bail", "heading")})
    for law, a in ACTS.items():
        secs, chapters = bns_sections(texts / f"{a['pdf']}.pdf")
        cmp_txt = (texts / f"{a['cmp']}.txt").read_text(encoding="utf-8", errors="replace") if (texts / f"{a['cmp']}.txt").exists() else ""
        new_old, rows = old_map(cmp_txt, law)
        titles, change = {}, {}
        if law == "BNS":  # UP Police table: titles + IPC links (BPR&D table adds what it misses)
            imap = ipc_map((texts / "cmp_bns_ipc_up.txt").read_text(encoding="utf-8", errors="replace"))
            for r in imap:
                if r["bns"] != "DELETED" and r["bns_title"] and "(" not in r["bns"]:
                    t = r["bns_title"]
                    change.setdefault(r["bns"], "new" if re.search(r"\(new", t, re.I) else "changed" if re.search(r"\(change", t, re.I) else "")
                    titles.setdefault(r["bns"], re.sub(r"\s*\((?:new|change)[^)]*\)\s*", " ", t, flags=re.I).strip(" ."))
                base = re.match(r"\d+[A-Z]?", r["bns"]).group() if re.match(r"\d", r["bns"]) else None
                if base and r["ipc"] and r["ipc"] != "NEW":
                    if r["ipc"] not in new_old.setdefault(base, []):
                        new_old[base].append(r["ipc"])
                    rows.append({"new": r["bns"], "old": r["ipc"]})
        out_rows = []
        for no, s in secs.items():
            out_rows.append({"no": no, "title": s.get("mtitle") or titles.get(no, ""), "change": change.get(no, ""), "chapter": s["chapter"],
                             "chapter_title": chapters.get(s["chapter"], ""), "text": s["text"], "old": new_old.get(no, []),
                             "schedule": by_sec.get(no, []) if law == "BNS" else []})
        seen, old_rows = set(), []
        for r in rows:
            k = (r["new"], r["old"])
            if k not in seen:
                seen.add(k); old_rows.append(r)
        data = {"law": law, "name": a["name"], "old_law": a["old"],
                "sources": {k: src.get(k, {}).get("url") for k in (a["pdf"], a["cmp"], "bnss_en", "cmp_bns_ipc_up") if src.get(k)},
                "note": "First Schedule (BNSS) entries indicate the substance of each section; the section text is the law." if law == "BNS" else "",
                "sections": out_rows, "old_to_new": old_rows}
        (out / f"{law.lower()}.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        summary[law] = {"sections": len(out_rows), "expected": a["n"], "with_title": sum(1 for r in out_rows if r["title"]),
                        "with_old": sum(1 for r in out_rows if r["old"]), "old_rows": len(old_rows),
                        "with_schedule": sum(1 for r in out_rows if r["schedule"])}
    print(json.dumps(summary, indent=1))
    return summary


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
