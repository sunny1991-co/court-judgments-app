import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import acts_review as ar

IC = "https://indiacode.gov.in/handle/123456789/"


def row(i, title, amend=None, state="up", url=None):
    return [str(i), state, "1", "2020", "1-Jan-2020", title, IC.replace("handle", "bitstream") + f"{i}/1/a.pdf", "", url or IC + str(i), amend or []]


def put(p, rows):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"cols": ar.COLS, "rows": rows}))


def test_first_load_then_changes(tmp_path):
    col, main = tmp_path / "c", tmp_path / "m"
    put(col / "acts/up.json", [row(1, "The UP Alpha Act, 2020"), row(2, "The UP Beta Act, 2021"), row(3, "Bad link Act", url="https://evil.example/x")])
    put(col / "acts/central.json", [row(9, "The Central Gamma Act, 1999", state="central")])
    r1 = ar.review(col, main, "2026-12-05")
    assert r1["rows"] == 3 and r1["changes"] == 0  # first load is not "new laws"; bad link dropped
    data = json.loads((main / "data/acts.json").read_text())
    assert {x[0] for x in data["rows"]} == {"1", "2", "9"}
    # next run: one new act, one amendment, central missing (kept)
    put(col / "acts/up.json", [row(1, "The UP Alpha Act, 2020", amend=[["UP Alpha (Amendment) Act, 2026", "https://indiacode.gov.in/x.pdf"]]),
                               row(2, "The UP Beta Act, 2021"), row(4, "The UP Delta Act, 2026")])
    (col / "acts/central.json").unlink()
    r2 = ar.review(col, main, "2026-12-06")
    ch = json.loads((main / "data/acts_changes.json").read_text())["changes"]
    kinds = {(c["id"], c["type"]) for c in ch}
    assert ("4", "new") in kinds and ("1", "amend") in kinds
    assert r2["rows"] == 4  # central kept from before
    assert "नए कानून / संशोधन: 2" in (main / "review.md").read_text()


def test_shrink_guard_keeps_old(tmp_path):
    col, main = tmp_path / "c", tmp_path / "m"
    put(col / "acts/up.json", [row(i, f"The UP Act number {i}, 2020") for i in range(10)])
    ar.review(col, main, "2026-12-05")
    put(col / "acts/up.json", [row(1, "The UP Act number 1, 2020")])
    r = ar.review(col, main, "2026-12-06")
    assert r["rows"] == 10 and r["changes"] == 0
    assert any("पुरानी रखी" in n for n in r["notes"])


def test_non_official_amend_link_dropped():
    r = ar.clean_row(dict(zip(ar.COLS, row(5, "The UP Epsilon Act, 2020", amend=[["x amendment", "https://bad.example/a"], ["ok", "https://egazette.gov.in/a"]]))), "up")
    assert r["amend"] == [["ok", "https://egazette.gov.in/a"]]


def test_both_official_india_code_hosts_accepted():
    for host in ("https://www.indiacode.nic.in/", "https://indiacode.gov.in/"):
        r = ar.clean_row({"id": "7", "title": "The Test Act, 2020", "url": host + "handle/123456789/7",
                          "pdf_en": host + "bitstream/123456789/7/1/a.pdf"}, "central")
        assert r and r["pdf_en"].startswith(host)
    assert ar.clean_row({"id": "7", "title": "The Test Act, 2020", "url": "https://indiacode.gov.in.evil.com/x"}, "up") is None
