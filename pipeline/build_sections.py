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
def bns_sections(pdf: Path):
    ws = words(pdf)
    pages = {}
    for w in ws:
        pages.setdefault(w[0], []).append(w)
    body_lines, chapter = [], ""
    for p in sorted(pages):
        pw = [w for w in pages[p] if 70 < w[2] < 800 and not set(w[5]) <= set("_")]
        if not pw:
            continue
        lns = lines_of(pw)
        # first body word of each long line (side-margin titles sit left of x≈100 on these pages)
        starts = [round(next(w for w in ln if w[1] >= 100)[1]) for _, ln in lns if len(ln) > 6 and any(w[1] >= 100 for w in ln)]
        if not starts:
            continue
        # body left edge: the smallest line start that repeats (indented first lines start further right;
        # side-margin titles are short lines, excluded by the word count)
        left = min(x for x in set(starts) if sum(1 for y in starts if abs(y - x) <= 2) >= 2) if len(starts) > 1 else starts[0]
        ends = sorted(ln[-1][3] for _, ln in lns if len(ln) > 7)
        right = ends[int(len(ends) * 0.9)] if ends else 9999
        for _, ln in lns:
            body = [w for w in ln if w[1] >= left - 3 and w[3] <= right + 3]
            if not body:
                continue
            # a side-margin title can reach into the body area: drop words before a section number ("10.")
            for i, w in enumerate(body[:3]):
                if i and re.fullmatch(r"\d{1,3}[A-Z]?\.", w[5]) and w[1] - body[i - 1][3] > 6:
                    body = body[i:]
                    break
            text = " ".join(w[5] for w in body)
            m = re.fullmatch(r"CHAPTER\s+([IVXLC]+)", text.strip())
            if m:
                chapter = "CHAPTER " + m.group(1)
                body_lines.append(("CHAPTER", chapter))
                continue
            body_lines.append(("L", text))
    secs, cur, expect, title_next = {}, None, 1, False
    chapters = {}
    chap = ""
    for kind, text in body_lines:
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
            cur = {"no": num, "chapter": chap, "text": moved}
            secs[num] = cur
            expect = int(re.match(r"\d+", num).group()) + 1
            continue
        if m and expect <= int(re.match(r"\d+", m.group(1)).group()) <= expect + 8:
            num = m.group(1)
            cur = {"no": num, "chapter": chap, "text": text[m.end():].strip()}
            secs[num] = cur
            expect = int(re.match(r"\d+", num).group()) + 1
        elif cur:
            cur["text"] += ("\n" if re.match(r"^\((\d+|[a-z]{1,4})\)|^(Explanation|Illustration|Provided|Exception)", text) else " ") + text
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


def main(texts: Path, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    src = json.loads((texts / "sources.json").read_text())
    secs, chapters = bns_sections(texts / "bns_en.pdf")
    sched = schedule(texts / "bnss_en.pdf")
    imap = ipc_map((texts / "cmp_bns_ipc_up.txt").read_text(encoding="utf-8", errors="replace"))
    titles, change = {}, {}
    for r in imap:
        if r["bns"] not in ("DELETED",) and r["bns_title"] and "(" not in r["bns"]:
            t = r["bns_title"]
            flag = "new" if re.search(r"\(new", t, re.I) else "changed" if re.search(r"\(change", t, re.I) else ""
            titles.setdefault(r["bns"], re.sub(r"\s*\((?:new|change)[^)]*\)\s*", " ", t, flags=re.I).strip(" ."))
            change.setdefault(r["bns"], flag)
    for e in sched:
        e["heading"] = not (e["punishment"] or e["cognizable"] or e["bailable"] or e["court"])
    by_sec = {}
    for e in sched:
        by_sec.setdefault(e["base"], []).append({k: e[k] for k in ("section", "offence", "punishment", "court", "cog", "bail", "heading")})
    # second source: BPR&D table — add mappings the UP table missed, and count disagreements
    have = {(re.match(r"\d+[A-Z]?", r["bns"]).group() if re.match(r"\d", r["bns"]) else r["bns"], r["ipc"]) for r in imap}
    extra = 0
    for b, ipcs in bprd_map((texts / "cmp_bns_ipc.txt").read_text(encoding="utf-8", errors="replace")):
        base = re.match(r"\d+[A-Z]?", b).group()
        for i in ipcs:
            if (base, i) not in have:
                imap.append({"bns": b, "bns_title": "", "ipc": i, "ipc_title": "", "src": "bprd"})
                have.add((base, i)); extra += 1
    print("bprd extra mappings:", extra)
    ipc_of = {}
    for r in imap:
        base = re.match(r"\d+[A-Z]?", r["bns"]).group() if re.match(r"\d", r["bns"]) else None
        if base and r["ipc"] and r["ipc"] != "NEW":
            ipc_of.setdefault(base, [])
            if r["ipc"] not in ipc_of[base]:
                ipc_of[base].append(r["ipc"])
    rows = []
    for no, s in secs.items():
        rows.append({"law": "BNS", "no": no, "title": titles.get(no, ""), "change": change.get(no, ""), "chapter": s["chapter"], "chapter_title": chapters.get(s["chapter"], ""),
                     "text": s["text"], "ipc": ipc_of.get(no, []), "schedule": by_sec.get(no, [])})
    data = {"law": "BNS", "name": "Bharatiya Nyaya Sanhita, 2023", "sources": {k: src.get(k, {}).get("url") for k in ("bns_en", "bnss_en", "cmp_bns_ipc_up")},
            "note": "First Schedule (BNSS) entries indicate the substance of each section; the section text is the law.",
            "sections": rows, "ipc_to_bns": [{k: r[k] for k in ("bns", "ipc", "ipc_title")} for r in imap if r["ipc"] and r["ipc"] != "NEW"]}
    (out / "bns.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(json.dumps({"bns_sections": len(rows), "with_title": sum(1 for r in rows if r["title"]), "schedule_entries": len(sched),
                      "sections_with_schedule": sum(1 for r in rows if r["schedule"]), "ipc_rows": len(imap)}, indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
