import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "collector"))
import indiacode as ic
import kanoon_collect as kc

F = Path(__file__).parent / "fixtures"


def test_parse_browse_rows():
    rows = ic.parse_browse((F / "browse_up.html").read_text())
    assert [r["id"] for r in rows] == ["16570", "15247", "21595"]
    r = rows[0]
    assert r["date"] == "7-Aug-2019" and r["no"] == "28" and "Ground Water" in r["title"]
    assert r["url"] == "https://indiacode.gov.in/handle/123456789/16570"
    assert rows[1]["no"] == "11 of 1995"
    assert ic.year_of(rows[2]["title"], rows[2]["date"]) == "1896"


def test_discover_and_match():
    found = ic.discover([(F / "home.html").read_text()])
    assert found["central"][0] == "1362" and found["up"][0] == "2510"
    assert found["mp"] == ["2433"] and found["rj"] == ["2490"]
    assert "dl" not in found
    page = (F / "browse_up.html").read_text()
    assert ic.collection_matches(page, "up") and not ic.collection_matches(page, "mp")


def test_parse_act():
    a = ic.parse_act((F / "act_page.html").read_text(), "https://indiacode.gov.in/handle/123456789/16570")
    assert a["pdf_en"].endswith("/bitstream/123456789/16570/1/a2019-28.pdf")
    assert a["pdf_hi"].endswith("a2019-28_hindi.pdf")
    assert any("Amendment" in t for t, _ in a["amend"]) and any("Notification" in t for t, _ in a["amend"])


def test_acts_run_with_shrink_guard(monkeypatch):
    browse = (F / "browse_up.html").read_text()
    act = (F / "act_page.html").read_text()
    home = (F / "home.html").read_text()

    def page(url):
        if "browse" in url:
            if "offset=0" in url and ("/2510/" in url or "/1362/" in url):
                return browse.replace("Uttar Pradesh", "Uttar Pradesh Central Acts")
            return ""
        if "/handle/123456789/" in url:
            return act
        return home
    store = {"acts/up.json": {"rows": [[str(i), "up"] + [""] * 8 for i in range(10)]}}  # last run had 10 UP acts
    sent = {}
    monkeypatch.setattr(kc, "page", page)
    monkeypatch.setattr(kc, "token", lambda: "t")
    monkeypatch.setattr(kc, "ensure_branch", lambda tok: None)
    monkeypatch.setattr(kc, "get_file", lambda path, tok: store.get(path))
    monkeypatch.setattr(kc, "put_file", lambda path, data, msg, tok: sent.__setitem__(path, json.loads(data)))
    rep = kc.acts()
    assert rep["states"]["central"]["state"] == "OK" and rep["states"]["central"]["acts"] == 3
    assert rep["states"]["up"]["state"] == "SHRINK_GUARD_NOT_SENT"  # 3 < 70% of 10
    assert "acts/up.json" not in sent and "acts/central.json" in sent
    row = dict(zip(kc.COLS, sent["acts/central.json"]["rows"][0]))
    assert row["pdf_en"].endswith(".pdf") and row["state"] == "central" and row["year"] == "2019"
    assert rep["states"]["mp"]["state"] == "NOT_FOUND"
    assert "acts/report.json" in sent and "acts/checked.json" in sent


def test_ssl_legacy_retry(monkeypatch):
    import ssl, urllib.error
    calls = []

    class Resp:
        status = 200
        headers = {"Content-Type": "text/html"}
        def geturl(self): return "https://citizen.mppolice.gov.in/"
        def read(self, n): return b"<html>ok</html>"

    def fake_urlopen(req, timeout, context):
        legacy = bool(context.options & getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4))
        calls.append(legacy)
        if not legacy:
            raise urllib.error.URLError(ssl.SSLError(1, "[SSL: UNSAFE_LEGACY_RENEGOTIATION_DISABLED] unsafe legacy renegotiation disabled"))
        return Resp()
    monkeypatch.setattr(kc.urllib.request, "urlopen", fake_urlopen)
    r = kc.fetch("https://citizen.mppolice.gov.in/")
    assert r["status"] == 200 and r["ssl_legacy"] is True and calls == [False, True]
