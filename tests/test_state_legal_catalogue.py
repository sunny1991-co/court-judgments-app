import json
import ssl
from urllib.error import URLError

import pytest

from pipeline import state_legal_catalogue as slc


@pytest.mark.parametrize("state", ["mp", "rj", "up"])
def test_seed_is_valid_and_consistent(state):
    data = json.loads(slc.SEEDS[state].read_text())
    assert data["state"] == state
    assert all(s["state"] == state for s in data["sources"])
    assert len({s["id"] for s in data["sources"]}) == len(data["sources"])
    assert all(s["mode"] in ("rules", "portal", "existing", "elegalix_rss", "uprera_judgments") for s in data["sources"])
    # Every state must declare at least one page the pipeline can scrape for rules.
    assert any(s["mode"] == "rules" for s in data["sources"])


@pytest.mark.parametrize("state", ["mp", "rj", "up"])
def test_unknown_state_rejected(state):
    with pytest.raises(ValueError):
        slc.main("xx", "/tmp/doesnotmatter")


def test_safe_links_rejects_off_host_and_private_pdfs():
    hosts = {"mphc.gov.in"}
    parser = slc.Links("https://mphc.gov.in/rules", hosts)
    parser.feed('<a href="/docs/one.pdf">MP Court Rules</a><a href="https://example.com/x.pdf">Rules</a><a href="/docs/private.pdf">Case record</a>')
    assert len(parser.rows) == 1
    assert not slc.allowed("https://mphc.gov.in.evil.test/a.pdf", hosts)
    assert not slc.allowed("http://mphc.gov.in/a.pdf", hosts)


def test_rule_table_generic_view_link():
    hosts = {"hcraj.nic.in"}
    parser = slc.Links("https://hcraj.nic.in/hcraj/rules.php", hosts)
    parser.feed('<table><tr><td>Rajasthan High Court Rules 2026</td><td><a href="/rules/new.pdf">View</a></td></tr><tr><td>Private case record</td><td><a href="/private.pdf">View</a></td></tr></table>')
    assert len(parser.rows) == 1
    assert "Rajasthan High Court Rules 2026" in parser.rows[0]["title"]


@pytest.mark.parametrize("state", ["mp", "rj", "up"])
def test_verifies_pdf_and_preserves_previous(monkeypatch, tmp_path, state):
    def fake_read(url, hosts, limit=slc.MAX, check=True, post=None):
        if url.endswith("rssfeed.do"):
            return RSS
        if url.endswith("loadjudgement"):
            return RERA
        if url.rstrip("/").endswith(("rules", "rules.php", "publications.html")):
            return b'<a href="/docs/one.pdf">Court Rules</a>'
        return b"%PDF-1.7 test"
    monkeypatch.setattr(slc, "read", fake_read)
    monkeypatch.setattr(slc.time, "sleep", lambda n: None)
    slc.main(state, tmp_path)
    data = json.loads((tmp_path / (state + "_legal.json")).read_text())
    assert data["state"] == state and len(data["documents"]) >= 1
    assert all(d["status"] == "verified_pdf" and d["sha256"] for d in data["documents"])
    assert not list(tmp_path.glob("*.pdf"))


def test_read_repairs_ssl_chain_once_then_succeeds(monkeypatch):
    calls = []

    class FakeResp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n): return b"ok"

    class FakeOpener:
        def __init__(self, handlers): self.handlers = handlers
        def open(self, req, timeout):
            calls.append(len(self.handlers))
            if len(self.handlers) == 1:
                raise URLError(ssl.SSLCertVerificationError("unable to get local issuer certificate"))
            return FakeResp()

    slc._repaired.clear()
    slc.robots["https://example.gov.in"] = type("R", (), {"can_fetch": lambda *a: True})()
    monkeypatch.setattr(slc, "build_opener", lambda *h: FakeOpener(h))
    monkeypatch.setattr(slc, "repaired_context", lambda host: object())
    out = slc.read("https://example.gov.in/x.pdf", {"example.gov.in"}, check=False)
    assert out == b"ok"
    assert calls == [1, 2]
    assert "example.gov.in" in slc._repaired


def test_read_retries_transient_failure_then_succeeds(monkeypatch):
    calls = []

    class FakeResp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n): return b"ok"

    class FakeOpener:
        def __init__(self, handlers): pass
        def open(self, req, timeout):
            calls.append(1)
            if len(calls) < 2:
                raise URLError("timed out")
            return FakeResp()

    slc._repaired.clear()
    monkeypatch.setattr(slc, "build_opener", lambda *h: FakeOpener(h))
    monkeypatch.setattr(slc.time, "sleep", lambda n: None)
    out = slc.read("https://example.gov.in/x.pdf", {"example.gov.in"}, check=False)
    assert out == b"ok"
    assert len(calls) == 2


def test_read_gives_up_after_max_transient_retries(monkeypatch):
    class FakeOpener:
        def __init__(self, handlers): pass
        def open(self, req, timeout):
            raise URLError("timed out")

    slc._repaired.clear()
    monkeypatch.setattr(slc, "build_opener", lambda *h: FakeOpener(h))
    monkeypatch.setattr(slc.time, "sleep", lambda n: None)
    with pytest.raises(URLError):
        slc.read("https://example.gov.in/x.pdf", {"example.gov.in"}, check=False)


# Shapes copied from the live sources (eLegalix RSS, UP-RERA web service), December 2026.
RSS = """<?xml version="1.0" encoding="UTF-8"?><rss xmlns:dc="http://purl.org/dc/elements/1.1/" version="2.0"><channel>
<item><title>UP Act 16/2021-S.35 (1)-Appeal Lies Against an Order of Rent Authority.</title>
<link>http://elegalix.allahabadhighcourt.in/elegalix/WebShowJudgment.do?method=R&amp;judgmentID=13946226</link>
<description>&lt;b&gt;UP Act 16/2021&lt;/b&gt;&lt;br&gt;Case: WRIT - A No. 17183 2026 at Allahabad Judgment/Order dated-1/12/2026</description>
<dc:date>2026-12-04T09:43:05Z</dc:date></item>
<item><title>Off-site</title><link>http://example.com/WebShowJudgment.do?judgmentID=1</link></item>
</channel></rss>""".encode()
RERA = json.dumps({"d": "<thead><tr><th>S.no.</th><th>Complaint Number</th></tr></thead><tbody>"
    "<tr><td>1</td><td>320188133</td><td>Flat owners of Lion Enclave</td><td>KBN INFRATECH PRIVATE LIMITED</td>"
    "<td>LION ENCLAVE</td><td>Divisonal  Lucknow</td><td>27-01-2026</td><td ><a href='ViewDocument?Param=813327012026141326169KBN.pdf' target='_blank'>View</a></td></tr>"
    "<tr><td>2</td><td>x</td><td>a</td><td>b</td><td>c</td><td>d</td><td>05-09-2025</td><td><a href='https://evil.test/x.pdf'>View</a></td></tr></tbody>"}).encode()


def test_elegalix_rss_items():
    items = slc.elegalix_items(RSS)
    assert items == [{"id": "elegalix-13946226", "title": "UP Act 16/2021-S.35 (1)-Appeal Lies Against an Order of Rent Authority.",
                      "case": "WRIT - A No. 17183 2026 at Allahabad", "date": "2026-12-01",
                      "url": "https://elegalix.allahabadhighcourt.in/elegalix/WebShowJudgment.do?method=R&judgmentID=13946226",
                      "source": "afr", "court": "इलाहाबाद उच्च न्यायालय", "status": "security_code"}]


def test_uprera_items_only_official_order_links():
    items = slc.uprera_items(RERA, "https://www.up-rera.in/")
    assert len(items) == 1
    x = items[0]
    assert x["url"] == "https://www.up-rera.in/ViewDocument?Param=813327012026141326169KBN.pdf"
    assert x["date"] == "2026-01-27" and x["title"] == "Flat owners of Lion Enclave बनाम KBN INFRATECH PRIVATE LIMITED"
    assert x["bench"] == "Divisonal Lucknow" and x["case"] == "शिकायत 320188133"


def test_up_judgments_collected_verified_and_kept(monkeypatch, tmp_path):
    def fake_read(url, hosts, limit=slc.MAX, check=True, post=None):
        if url.endswith("rssfeed.do"):
            return RSS
        if url.endswith("loadjudgement"):
            assert post == b"{}"
            return RERA
        if "ViewDocument" in url:
            return b"%PDF-1.4 order"
        if url.endswith("publications.html"):
            return b""
        return b"%PDF-1.7"
    monkeypatch.setattr(slc, "read", fake_read)
    monkeypatch.setattr(slc.time, "sleep", lambda n: None)
    prev = tmp_path / "prev.json"
    old = {"url": "https://www.up-rera.in/ViewDocument?Param=old.pdf", "source": "rera", "date": "2024-01-01", "title": "old"}
    prev.write_text(json.dumps({"state": "up", "documents": [], "judgments": [old]}))
    slc.main("up", tmp_path, prev)
    j = json.loads((tmp_path / "up_legal.json").read_text())["judgments"]
    assert [x["source"] for x in j] == ["afr", "rera", "rera"]  # newest first; old order kept
    assert j[1]["status"] == "verified_pdf" and j[0]["status"] == "security_code"
