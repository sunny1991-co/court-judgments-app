"""Kanoon Khoj: turn the phone collector's act lists into the app's data, for the owner to approve.

Reads   <collected>/acts/{central,up,mp,rj,dl}.json  (branch collector-data)
        <main>/data/acts.json, <main>/data/acts_changes.json  (what the app has now)
Writes  <main>/data/acts.json, <main>/data/acts_changes.json, and review.md (PR text).
Safety: only official links; a state whose list shrank a lot (or is missing) keeps its old rows;
nothing reaches the app until the owner merges the review PR.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

COLS = ["id", "state", "no", "year", "date", "title", "pdf_en", "pdf_hi", "url", "amend"]
STATES = ["central", "up", "mp", "rj", "dl"]
NAME = {"central": "केंद्र", "up": "उत्तर प्रदेश", "mp": "मध्य प्रदेश", "rj": "राजस्थान", "dl": "दिल्ली"}
SHRINK = 0.7
OFFICIAL = re.compile(r"^https://(?:[a-z0-9-]+\.)*(?:gov\.in|nic\.in)(?:/|$)")
IC = re.compile(r"^https://(?:www\.indiacode\.nic\.in|indiacode\.gov\.in)/")
IST = timezone(timedelta(hours=5, minutes=30))


def load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def clean_row(r: dict, state: str):
    """Validated row or None. Links must be official; text is trimmed."""
    if not re.fullmatch(r"\d{1,9}", str(r.get("id", ""))) or not IC.match(str(r.get("url", ""))):
        return None
    title = re.sub(r"\s+", " ", str(r.get("title", ""))).strip()[:300]
    if len(title) < 6:
        return None
    out = {c: str(r.get(c, "") or "").strip()[:60] for c in ("no", "year", "date")}
    out.update(id=str(r["id"]), state=state, title=title, url=r["url"])
    out["pdf_en"] = r.get("pdf_en", "") if IC.match(str(r.get("pdf_en", ""))) else ""
    out["pdf_hi"] = r.get("pdf_hi", "") if IC.match(str(r.get("pdf_hi", ""))) else ""
    amend = []
    for a in r.get("amend") or []:
        if isinstance(a, list) and len(a) == 2 and OFFICIAL.match(str(a[1])):
            amend.append([str(a[0])[:220], str(a[1])])
    out["amend"] = amend[:25]
    return out


def rows_of(table):
    cols = table.get("cols", COLS)
    return [dict(zip(cols, r)) for r in table.get("rows", []) if isinstance(r, list)]


def review(collected: Path, main: Path, today: str | None = None):
    today = today or datetime.now(IST).strftime("%Y-%m-%d")
    current = {}
    for r in rows_of(load(main / "data/acts.json", {})):
        current.setdefault(r.get("state", ""), {})[str(r.get("id"))] = r
    final, changes, notes = [], [], []
    for st in STATES:
        old = current.get(st, {})
        got = load(collected / f"acts/{st}.json", None)
        new = {}
        if got:
            for r in rows_of(got):
                c = clean_row(r, st)
                if c:
                    new[c["id"]] = c
        if not new:
            notes.append(f"{NAME[st]}: नया डेटा नहीं — पुराने {len(old)} अधिनियम रखे")
            final += [clean_row(r, st) or r for r in old.values()]
            continue
        if old and len(new) < SHRINK * len(old):
            notes.append(f"{NAME[st]}: सूची बहुत छोटी आई ({len(new)} बनाम {len(old)}) — पुरानी रखी")
            final += list(old.values())
            continue
        for i, r in new.items():
            o = old.get(i)
            if not o:
                if old:  # first load of a state is not a list of "new laws"
                    changes.append({"seen": today, "type": "new", "state": st, "id": i, "title": r["title"], "url": r["url"]})
            elif (o.get("title"), o.get("date"), len(o.get("amend") or [])) != (r["title"], r["date"], len(r["amend"])):
                kind = "amend" if len(r["amend"]) > len(o.get("amend") or []) else "changed"
                changes.append({"seen": today, "type": kind, "state": st, "id": i, "title": r["title"], "url": r["url"]})
        for i, o in old.items():
            if i not in new:
                changes.append({"seen": today, "type": "removed", "state": st, "id": i, "title": o.get("title", ""), "url": o.get("url", "")})
        final += list(new.values())
        notes.append(f"{NAME[st]}: {len(new)} अधिनियम")
    final.sort(key=lambda r: (STATES.index(r["state"]) if r["state"] in STATES else 9, r["title"].lower()))
    table = {"cols": COLS, "rows": [[r.get(c, "" if c != "amend" else []) for c in COLS] for r in final], "updated": today}
    old_changes = load(main / "data/acts_changes.json", {}).get("changes", [])
    all_changes = (changes + old_changes)[:300]
    (main / "data").mkdir(parents=True, exist_ok=True)
    (main / "data/acts.json").write_text(json.dumps(table, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (main / "data/acts_changes.json").write_text(json.dumps({"changes": all_changes, "updated": today}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    label = {"new": "🆕 नया", "amend": "✏️ संशोधन", "changed": "🔄 बदला", "removed": "❌ हटा"}
    md = [f"## नए कानून / संशोधन: {len(changes)}", "", "Phone collector (India Code) से आया डेटा। **Merge करने पर ही** ये Kanoon Khoj app में जाएगा।", ""]
    md += [f"- {n}" for n in notes] + [""]
    for c in changes[:80]:
        md.append(f"- {label[c['type']]} · {NAME[c['state']]} · [{c['title']}]({c['url']})")
    if len(changes) > 80:
        md.append(f"- … और {len(changes) - 80}")
    md += ["", "गलत लगे तो merge न करें — PR बंद कर दें।"]
    (main / "review.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return {"rows": len(final), "changes": len(changes), "notes": notes}


if __name__ == "__main__":
    res = review(Path(sys.argv[1]), Path(sys.argv[2]))
    print(json.dumps(res, ensure_ascii=False))
