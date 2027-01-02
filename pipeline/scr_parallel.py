"""SCC / AIR numbers of Supreme Court judgments, from the Supreme Court's own reports (SCR).

Each judgment PDF in the official Supreme Court Reports (the eCourts open-data copy, path <year>_<vol>_<page>_..)
lists the judgments it cites, with their report numbers side by side, e.g.
    "Khatri and Others (2) v. State of Bihar [1981] 3 SCR 145 : (1981) 1 SCC 627"
Only that pairing of numbers is kept (a fact, no text of the judgment or of any publisher is stored):
SCR [1981] 3 SCR 145 = SCC (1981) 1 SCC 627. A pairing is published only when
  * at least MIN_SUPPORT different judgments print the same pairing,
  * the SCR number names exactly one judgment in our Supreme Court list (sc.json.gz),
  * that SCR has one SCC (or AIR) number only, and that SCC/AIR number one SCR only, in everything read,
  * the Supreme Court Judges Library table (journal_parallel.json) does not give that number to another
    judgment. Where the table has the same number it is shown from the table; where it has a different one,
    both are listed as a difference for the reader to check ("conflicts"), not as a settled citation.
Reading is incremental (newest judgments first, PER_RUN a run); what each PDF listed is kept in the state.

Usage: python -m pipeline.scr_parallel <work dir>     (GITHUB_REPOSITORY set; publishes nothing itself)
"""
from __future__ import annotations

import collections
import gzip
import json
import os
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

INDEX = "scr_parallel.json"
STATE = "scr_parallel_state.json.gz"
STATE_TAG = "scr-parallel-state"
MIN_SUPPORT = 2
PER_RUN = int(os.environ.get("SCR_PARALLEL_PER_RUN", "4000"))
MAX_PDF = 40 * 1024 ** 2
PDF = "https://indian-supreme-court-judgments.s3.ap-south-1.amazonaws.com/data/pdf/year={year}/english/{path}_EN.pdf"
PATH = re.compile(r"^\d{4}_\d{1,2}_\d{1,5}_\d{1,5}$")

Y = r"(?:19[5-9]\d|20[0-4]\d)"
_SCR = r"\[\s*(?P<sy>" + Y + r")\s*\]\s*(?P<sv>\d{1,2})\s*S\.?\s*C\.?\s*R\.?\s*(?P<sp>\d{1,4})"
_SCC = r"\(\s*(?P<cy>" + Y + r")\s*\)\s*(?P<cv>\d{1,2})\s*S\.?\s*C\.?\s*C\.?\s*(?P<cp>\d{1,4})"
_AIR = r"AIR\s+(?P<ay>" + Y + r")\s+S\.?\s*C\.?\s+(?P<ap>\d{1,4})"
# The two numbers of one cited judgment, joined only by " : " (how the SCR prints them). A page must not
# run on into more digits or a pinpoint ("p. 627", ", 630"): the number is followed by a separator or end.
_END = r"(?=\s*(?:[;:.,)\]]|$)|\s+[A-Za-z])"
PAIR = [re.compile(_SCR + _END + r"\s*:\s*(?:" + _SCC + r"|" + _AIR + r")" + _END),
        re.compile(r"(?:" + _SCC + r"|" + _AIR + r")" + _END + r"\s*:\s*" + _SCR + _END)]


def pairs(text: str) -> set[tuple]:
    """{(scr_year, scr_vol, scr_page, journal, year, vol, page)} printed in one judgment."""
    text = re.sub(r"\s+", " ", text)
    out = set()
    for rx in PAIR:
        for m in rx.finditer(text):
            scr = (int(m["sy"]), int(m["sv"]), int(m["sp"]))
            other = ("SCC", int(m["cy"]), int(m["cv"]), int(m["cp"])) if m["cy"] else ("AIR", int(m["ay"]), 0, int(m["ap"]))
            if min(scr) > 0 and other[3] > 0 and (other[0] == "AIR" or other[2] > 0):
                out.add(scr + other)
    return out


def scr_key(raw) -> tuple | None:
    s = " ".join(str(raw or "").upper().replace("S.C.R.", "SCR").split())
    m = re.fullmatch(r"[\[(]?(" + Y + r")[\]) ]*\s*(\d{1,2})\s+SCR\s+(\d{1,5})", s)
    return (int(m[1]), int(m[2]), int(m[3])) if m else None


def display(j, y, v, p) -> str:
    return f"AIR {y} SC {p}" if j == "AIR" else f"({y}) {v} SCC {p}"


def judgments(sc: dict) -> tuple[dict, list]:
    """SCR number -> our judgment ids, and all readable judgments newest first."""
    ix = {c: i for i, c in enumerate(sc["cols"])}
    by, docs = collections.defaultdict(list), []
    for r in sc["rows"]:
        path, year = str(r[ix["path"]] or ""), r[ix["year"]]
        if not PATH.match(path) or not year:
            continue
        sid = f"{year}:{path}"
        docs.append((str(r[ix["date"]] or ""), sid))
        k = scr_key(r[ix["citation"]])
        if k:
            by[k].append(sid)
    docs.sort(reverse=True)
    return by, [d[1] for d in docs]


def build(state: dict, by_scr: dict, table: dict) -> dict:
    """Pairings read so far -> published entries {sid: {scr, citations: [...]}}."""
    support = collections.defaultdict(set)              # pairing -> judgments printing it
    for doc, found in state["read"].items():
        for p in found:
            support[tuple(p)].add(doc)
    per_scr = collections.defaultdict(set)              # (scr, journal) -> numbers
    per_num = collections.defaultdict(set)              # (journal number) -> scr
    for p in support:
        per_scr[(p[:3], p[3])].add(p[3:])
        per_num[p[3:]].add(p[:3])
    official = collections.defaultdict(dict)            # sid -> journal -> citation (Judges Library)
    official_num = {}                                   # citation -> sid
    for sid, e in (table.get("entries") or {}).items():
        for c in e.get("citations", []):
            official[sid][c["journal"]] = c["citation"]
            official_num[c["citation"]] = sid
    entries = {}
    for p, docs in support.items():
        scr, num = p[:3], p[3:]
        ids = by_scr.get(scr, [])
        if len(docs) < MIN_SUPPORT or len(ids) != 1 or len(per_scr[(scr, num[0])]) != 1 or len(per_num[num]) != 1:
            continue
        sid, cit = ids[0], display(*num)
        if sid in docs:                                  # a judgment citing itself proves nothing
            docs = docs - {sid}
            if len(docs) < MIN_SUPPORT:
                continue
        if official_num.get(cit, sid) != sid:
            continue                                     # the library gives this number to another judgment
        if official[sid].get(num[0]) == cit:
            continue                                     # same as the library: its entry is shown already
        e = entries.setdefault(sid, {"scr": f"[{scr[0]}] {scr[1]} S.C.R. {scr[2]}", "citations": []})
        row = {"citation": cit, "journal": num[0], "support": len(docs), "cited_in": sorted(docs)[:3]}
        if num[0] in official[sid]:
            # The two official sources differ (e.g. Rupa Ashok Hurra: the library has the 1999 order's SCC,
            # the SCR lists print the 2002 judgment's). Neither is shown as settled: the app shows both.
            e.setdefault("conflicts", []).append({**row, "library": official[sid][num[0]]})
            continue
        e["citations"].append(row)
    return entries


def agreement(state: dict, by_scr: dict, table: dict) -> dict:
    """How the pairings that the Judges Library table also has compare with it (the accuracy check)."""
    t = {(sid, c["citation"]) for sid, e in (table.get("entries") or {}).items() for c in e.get("citations", [])}
    tj = {(sid, c["journal"]) for sid, e in (table.get("entries") or {}).items() for c in e.get("citations", [])}
    support = collections.defaultdict(set)
    for doc, found in state["read"].items():
        for p in found:
            support[tuple(p)].add(doc)
    same = differ = 0
    for p, docs in support.items():
        ids = by_scr.get(p[:3], [])
        if len(docs) < MIN_SUPPORT or len(ids) != 1 or (ids[0], p[3]) not in tj:
            continue
        if (ids[0], display(*p[3:])) in t:
            same += 1
        else:
            differ += 1
    return {"same": same, "differ": differ}


def read_pdf(sid: str) -> list:
    import fitz
    year, path = sid.split(":", 1)
    with urllib.request.urlopen(PDF.format(year=year, path=path), timeout=90) as r:
        raw = r.read(MAX_PDF + 1)
    if len(raw) > MAX_PDF or not raw.startswith(b"%PDF-"):
        raise ValueError("not a PDF")
    with fitz.open(stream=raw, filetype="pdf") as doc:
        text = "".join(page.get_text() for page in doc)
    return sorted(pairs(text))


def main(work: Path, fetch=read_pdf) -> dict:
    from pipeline.mirror_public_assets import inventory, download
    repo = os.environ["GITHUB_REPOSITORY"]
    work.mkdir(parents=True, exist_ok=True)
    assets = inventory(repo)
    for name in ("sc.json.gz", "journal_parallel.json"):
        if name in assets:
            download(work, (name, assets[name]))
    # The reading state stays in its own release, so the website mirror (all of data-latest) skips it.
    import subprocess
    subprocess.run(["gh", "release", "download", STATE_TAG, "-p", STATE, "-D", str(work), "--clobber"], check=False)
    sc = json.loads(gzip.decompress((work / "sc.json.gz").read_bytes()))
    table = json.loads((work / "journal_parallel.json").read_text()) if (work / "journal_parallel.json").is_file() else {}
    state = json.loads(gzip.decompress((work / STATE).read_bytes())) if (work / STATE).is_file() else {"schema": 1, "read": {}, "failed": {}}
    by_scr, docs = judgments(sc)
    todo = [d for d in docs if d not in state["read"] and state["failed"].get(d, 0) < 3][:PER_RUN]
    print("judgments", len(docs), "read before", len(state["read"]), "this run", len(todo), flush=True)

    def one(sid):
        try:
            return sid, fetch(sid), None
        except Exception as e:
            return sid, None, f"{type(e).__name__}: {str(e)[:100]}"
    with ThreadPoolExecutor(8) as pool:
        for sid, found, err in pool.map(one, todo):
            if err:
                state["failed"][sid] = state["failed"].get(sid, 0) + 1
            else:
                state["read"][sid] = found
    entries = build(state, by_scr, table)
    check = agreement(state, by_scr, table)
    counts = collections.Counter(c["journal"] for e in entries.values() for c in e["citations"])
    # Accuracy gate: where the court library's table has the number too, the SCR pairings must agree.
    # Where both have a number, differences are shown as differences, never as a settled number; but many of
    # them would mean the reading itself is wrong (first 4,000 judgments, 02-01-2027: 93 same, 3 differ).
    if check["same"] + check["differ"] >= 20 and check["differ"] > 0.05 * (check["same"] + check["differ"]):
        raise ValueError(f"SCR pairings disagree with the Judges Library table too often: {check}")
    result = {"source": "Supreme Court Reports (SCR), official eCourts open-data PDFs: numbers printed side by side "
                        "in the judgments' lists of cases cited", "min_support": MIN_SUPPORT,
              "read": len(state["read"]), "of": len(docs), "check_against_judges_library": check,
              "counts": dict(counts), "entries": entries}
    (work / INDEX).write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (work / STATE).write_bytes(gzip.compress(json.dumps(state, separators=(",", ":")).encode(), mtime=0))
    print("SCR parallel", json.dumps({"entries": len(entries), "counts": counts, "check": check,
                                       "read": len(state["read"]), "failed": len(state["failed"])}), flush=True)
    return result


if __name__ == "__main__":
    main(Path(sys.argv[1]))
