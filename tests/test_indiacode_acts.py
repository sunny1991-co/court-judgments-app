import json

from pipeline import indiacode_acts as ia
from pipeline.acts_review import review

MP = ia.ACTS["mp"]


def item(n, title, repealed="false", act_no="22", year="2023"):
    uid = f"55b72a45-1fcf-4ca4-bf98-{n:012d}"
    md = {"dc.title": title, "dc.identifier.act_number": act_no, "dc.date.act_year": year,
          "dc.date.enact_date": f"{year}-08-14", "dc.date.issued": f"{year}-08-14", "dc.identifier.repealed": repealed}
    return {"type": "item", "uuid": uid, "handle": f"123456789/{565000 + n}", "withdrawn": False,
            "lastModified": "2026-08-11T22:32:09Z", "metadata": {k: [{"value": v}] for k, v in md.items()}}


def fake_api(items_by_scope, bitstreams):
    def get(path, **p):
        if path == "discover/search/objects":
            items = items_by_scope.get(p["scope"])
            if items is None:
                raise RuntimeError("down")
            chunk = items[p["page"] * p["size"]:(p["page"] + 1) * p["size"]]
            return {"scope": p["scope"], "sort": {"by": "dc.date.issued", "order": "DESC"},
                    "_embedded": {"searchResult": {"page": {"number": p["page"], "size": p["size"], "totalPages": max(1, -(-len(items) // p["size"])), "totalElements": len(items)},
                                                   "_embedded": {"objects": [{"_embedded": {"indexableObject": x}} for x in chunk]}}}}
        if path.endswith("/bundles"):
            uid = path.split("/")[2]
            return {"_embedded": {"bundles": [{"name": "ORIGINAL", "uuid": "aaaaaaaa-0000-0000-0000-" + uid[-12:]}, {"name": "TEXT", "uuid": "bbbbbbbb-0000-0000-0000-000000000000"}]}}
        if path.endswith("/bitstreams"):
            key = path.split("/")[2][-12:]
            return {"_embedded": {"bitstreams": [{"name": nm, "uuid": f"cccccccc-0000-0000-{i:04d}-{key}"} for i, nm in enumerate(bitstreams.get(key, []))]}}
        raise AssertionError(path)
    return get


def test_rows_pdfs_and_review(tmp_path, monkeypatch):
    items = [item(1, "Madhya Pradesh Municipalities Act, 1961", year="1961"), item(2, "MP Old Act, 1950", repealed="true"),
             item(3, "Madhya Pradesh Investment Facilitation (Amendment) Act, 2023")]
    bits = {f"{1:012d}": ["english.pdf", "hindi.pdf"], f"{3:012d}": ["the_mp_investment_act,_2023.pdf", "notes.txt"]}
    calls = []
    get = fake_api({MP: items}, bits)
    monkeypatch.setattr(ia, "get", lambda path, **p: calls.append(path) or get(path, **p))
    monkeypatch.setattr(ia, "ACTS", {"mp": MP})
    rep = ia.collect(tmp_path)
    assert rep["mp"] == {"state": "OK", "total": 3, "acts": 2, "skipped_repealed_or_invalid": 1, "with_pdf": 2, "pdf_lookups": 2}
    t = json.loads((tmp_path / "acts/mp.json").read_text())
    rows = {r[0]: dict(zip(t["cols"], r)) for r in t["rows"]}
    a = rows["565001"]
    assert a["url"] == "https://indiacode.gov.in/handle/123456789/565001" and a["no"] == "22" and a["year"] == "1961"
    assert a["pdf_en"].endswith("-0000-000000000001/content") and a["pdf_hi"].endswith("-0001-000000000001/content")
    assert rows["565003"]["pdf_hi"] == "" and rows["565003"]["pdf_en"].startswith(ia.API + "core/bitstreams/")
    # second run: unchanged items reuse their PDF links, no new lookups
    calls.clear()
    assert ia.collect(tmp_path)["mp"]["pdf_lookups"] == 0 and not [c for c in calls if "bundles" in c]
    # the owner-approval review accepts these rows unchanged
    main = tmp_path / "main"
    out = review(tmp_path, main, today="2026-12-13")
    table = json.loads((main / "data/acts.json").read_text())
    got = {r[0]: dict(zip(table["cols"], r)) for r in table["rows"]}
    assert out["rows"] == 2 and got["565001"]["pdf_hi"] == a["pdf_hi"] and got["565001"]["state"] == "mp"


def test_unreachable_state_keeps_previous_file(tmp_path, monkeypatch):
    (tmp_path / "acts").mkdir()
    (tmp_path / "acts/mp.json").write_text('{"cols":["id"],"rows":[["1"]]}')
    monkeypatch.setattr(ia, "get", fake_api({}, {}))
    monkeypatch.setattr(ia, "ACTS", {"mp": MP})
    monkeypatch.setattr(ia.time, "sleep", lambda s: None)
    assert ia.collect(tmp_path)["mp"]["state"] == "ERROR"
    assert (tmp_path / "acts/mp.json").read_text() == '{"cols":["id"],"rows":[["1"]]}'


def test_wrong_scope_is_refused(monkeypatch):
    get = fake_api({MP: [item(1, "Madhya Pradesh Municipalities Act, 1961")]}, {})
    monkeypatch.setattr(ia, "get", lambda path, **p: {**get(path, **p), "scope": "other"})
    try:
        ia.acts_page(MP, 0)
    except ValueError as e:
        assert "scope" in str(e)
    else:
        raise AssertionError("accepted a page from another collection")
