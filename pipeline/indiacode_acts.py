"""Kanoon Khoj act lists from the India Code repository API (DSpace 7, indiacode.gov.in).

Replaces the phone collector's reading of the old indiacode.nic.in browse pages, which now return
nothing ("NOT_FOUND" for every state). Writes <out>/acts/{state}.json in the format
pipeline/acts_review.py reads, so the owner-approval PR flow is unchanged.

Only the jurisdiction's own "Acts" collection is read (verified scope and sort on every page).
PDF links are the item's ORIGINAL-bundle bitstreams; they are looked up for a bounded number of new
or changed items per run and otherwise carried over from the previous run's file.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API = "https://indiacode.gov.in/server/api/"
SITE = "https://indiacode.gov.in/handle/"
COLS = ["id", "state", "no", "year", "date", "title", "pdf_en", "pdf_hi", "url", "amend"]
# India Code "Acts" collections (same UUIDs as pipeline/indiacode_catalogue.py). Priority: MP, RJ, UP.
# Order sets which state's PDF links are looked up first.
ACTS = {
    "mp": "a49dac57-a4c2-4f8c-9f2d-8d97234abd84",
    "rj": "0467f6df-ce14-4899-be3a-3e34af983728",
    "up": "2f024a57-64fd-40c0-b2d0-ec0fa87200d1",
    "central": "69a0c1fb-7b22-4481-b16a-1dc59b5d02e6",
}
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
HANDLE = re.compile(r"^123456789/(\d{1,9})$")
PAGE = 100
PDF_LOOKUPS = 400          # per run, across states; the rest are filled on later runs
HINDI = re.compile(r"[ऀ-ॿ]|hindi|_hi(?:ndi)?[._]", re.I)


def get(path: str, **params):
    url = API + path + ("?" + urlencode(params) if params else "")
    last = None
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers={"User-Agent": "KaagazKit act list/1.0", "Accept": "application/json"}), timeout=60) as r:
                if not r.geturl().startswith(API):
                    raise ValueError("unexpected redirect")
                data = json.loads(r.read(8_000_001))
            if not isinstance(data, dict):
                raise ValueError("invalid API response")
            time.sleep(0.3)
            return data
        except Exception as e:  # network hiccup: retry, then give up for this state
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{path}: {type(last).__name__} {str(last)[:160]}")


def meta(x: dict, key: str) -> str:
    vals = x.get("metadata", {}).get(key) or []
    return str(vals[0].get("value", "")).strip() if vals else ""


def row_of(x: dict, state: str):
    """App row from one India Code item, or None if it is not a valid act record."""
    m = HANDLE.match(str(x.get("handle", "")))
    title = re.sub(r"\s+", " ", meta(x, "dc.title") or str(x.get("name", ""))).strip()
    if x.get("type") != "item" or not UUID.match(str(x.get("uuid", ""))) or not m or len(title) < 6:
        return None
    if x.get("withdrawn") or meta(x, "dc.identifier.repealed").lower() == "true":
        return None
    year = meta(x, "dc.date.act_year")
    return {"id": m[1], "state": state, "no": meta(x, "dc.identifier.act_number")[:60],
            "year": year if re.fullmatch(r"\d{4}", year) else "",
            "date": (meta(x, "dc.date.enact_date") or meta(x, "dc.date.issued"))[:10],
            "title": title[:300], "pdf_en": "", "pdf_hi": "", "url": SITE + x["handle"], "amend": [],
            "_uuid": x["uuid"], "_modified": str(x.get("lastModified", ""))}


def acts_page(uid: str, n: int):
    data = get("discover/search/objects", scope=uid, dsoType="item", size=PAGE, page=n, sort="dc.date.issued,DESC")
    if data.get("scope") != uid or data.get("sort") != {"by": "dc.date.issued", "order": "DESC"}:
        raise ValueError("unverified search scope or sorting")
    res = data["_embedded"]["searchResult"]
    if res["page"]["number"] != n or res["page"]["size"] != PAGE:
        raise ValueError("unexpected pagination")
    items = [o.get("_embedded", {}).get("indexableObject", {}) for o in res.get("_embedded", {}).get("objects", [])]
    return items, int(res["page"]["totalPages"]), int(res["page"]["totalElements"])


def pdfs(uuid: str):
    """(english, hindi) bitstream content URLs from the item's ORIGINAL bundle."""
    en = hi = ""
    for b in get(f"core/items/{uuid}/bundles", size=50).get("_embedded", {}).get("bundles", []):
        if b.get("name") != "ORIGINAL" or not UUID.match(str(b.get("uuid", ""))):
            continue
        for q in get(f"core/bundles/{b['uuid']}/bitstreams", size=50).get("_embedded", {}).get("bitstreams", []):
            name = str(q.get("name", ""))
            if not name.lower().endswith(".pdf") or not UUID.match(str(q.get("uuid", ""))):
                continue
            link = API + "core/bitstreams/" + q["uuid"] + "/content"
            if HINDI.search(name):
                hi = hi or link
            else:
                en = en or link
    return en, hi


def previous_rows(path: Path):
    try:
        t = json.loads(path.read_text(encoding="utf-8"))
        return {str(r[0]): dict(zip(t.get("cols", COLS), r)) for r in t.get("rows", [])}
    except (OSError, ValueError):
        return {}


def collect(out: Path, budget: int = PDF_LOOKUPS):
    (out / "acts").mkdir(parents=True, exist_ok=True)
    report = {}
    for state, uid in ACTS.items():
        path = out / "acts" / f"{state}.json"
        old = previous_rows(path)
        try:
            items, pages, total = acts_page(uid, 0)
            for n in range(1, pages):
                items += acts_page(uid, n)[0]
        except Exception as e:
            report[state] = {"state": "ERROR", "error": str(e)[:200], "kept": len(old)}
            print(state, "not collected:", e, flush=True)
            continue                         # keep the previous file untouched
        rows, skipped, looked = {}, 0, 0
        for x in items:
            r = row_of(x, state)
            if not r:
                skipped += 1
                continue
            o = old.get(r["id"])
            if o and o.get("_modified") == r["_modified"] and (o.get("pdf_en") or o.get("pdf_hi") or o.get("_nopdf")):
                r["pdf_en"], r["pdf_hi"] = o.get("pdf_en", ""), o.get("pdf_hi", "")
                if o.get("_nopdf"):
                    r["_nopdf"] = 1
            elif budget > 0:
                try:
                    r["pdf_en"], r["pdf_hi"] = pdfs(r["_uuid"])
                    if not (r["pdf_en"] or r["pdf_hi"]):
                        r["_nopdf"] = 1
                    budget -= 1
                    looked += 1
                except Exception as e:
                    print(state, r["id"], "pdf lookup failed:", str(e)[:120], flush=True)
            rows[r["id"]] = r
        if total and len(rows) < 0.5 * (total - skipped):
            report[state] = {"state": "INCOMPLETE", "total": total, "rows": len(rows), "kept": len(old)}
            continue
        cols = COLS + ["_uuid", "_modified", "_nopdf"]
        table = {"cols": cols, "rows": [[r.get(c, [] if c == "amend" else "") for c in cols] for r in rows.values()],
                 "source": API + "collections/" + uid, "total": total}
        path.write_text(json.dumps(table, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        report[state] = {"state": "OK", "total": total, "acts": len(rows), "skipped_repealed_or_invalid": skipped,
                         "with_pdf": sum(1 for r in rows.values() if r["pdf_en"] or r["pdf_hi"]), "pdf_lookups": looked}
        print(state, json.dumps(report[state]), flush=True)
    (out / "acts" / "indiacode_api_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(collect(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else PDF_LOOKUPS), ensure_ascii=False))
