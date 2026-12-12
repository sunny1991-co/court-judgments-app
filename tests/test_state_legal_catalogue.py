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
    assert all(s["mode"] in ("rules", "portal", "existing") for s in data["sources"])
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
    def fake_read(url, hosts, limit=slc.MAX, check=True):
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
