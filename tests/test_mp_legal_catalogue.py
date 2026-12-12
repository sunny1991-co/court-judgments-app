import importlib.util
import json
import socket
import ssl
from pathlib import Path
from urllib.error import URLError

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("mp_legal_catalogue", ROOT / "pipeline/mp_legal_catalogue.py")
mp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mp)


def _cert_error(message):
    err = ssl.SSLCertVerificationError(message)
    return URLError(err)


def test_mp_seed_and_safe_links():
    data = json.loads(mp.SEED.read_text())
    assert data["state"] == "mp"
    assert all(s["state"] == "mp" for s in data["sources"])
    assert len({s["id"] for s in data["sources"]}) == len(data["sources"])
    parser = mp.Links("https://mphc.gov.in/rules")
    parser.feed('<a href="/docs/one.pdf">MP Court Rules</a><a href="https://example.com/x.pdf">Rules</a><a href="/docs/private.pdf">Case record</a>')
    assert len(parser.rows) == 1
    assert not mp.allowed("https://mphc.gov.in.evil.test/a.pdf")
    assert not mp.allowed("http://mphc.gov.in/a.pdf")


def test_verifies_pdf_and_preserves_previous(monkeypatch, tmp_path):
    def read(url, *args):
        if url.endswith("/rules"):
            return b'<a href="/docs/one.pdf">MP Court Rules</a>'
        return b"%PDF-1.7 test"
    monkeypatch.setattr(mp, "read", read)
    monkeypatch.setattr(mp.time, "sleep", lambda n: None)
    mp.main(tmp_path)
    data = json.loads((tmp_path / "mp_legal.json").read_text())
    assert data["state"] == "mp" and len(data["documents"]) >= 3
    assert all(d["status"] == "verified_pdf" and d["sha256"] for d in data["documents"])
    assert not list(tmp_path.glob("*.pdf"))


def test_rule_table_generic_view_link():
    parser = mp.Links("https://www.mphc.gov.in/rules")
    parser.feed('<table><tr><td>MP Court Rules 2026</td><td><a href="/rules/new.pdf">View</a></td></tr><tr><td>Private case record</td><td><a href="/private.pdf">View</a></td></tr></table>')
    assert len(parser.rows) == 1
    assert "MP Court Rules 2026" in parser.rows[0]["title"]


def test_ca_issuer_url_parses_openssl_text(monkeypatch):
    class FakeCompleted:
        stdout = (
            b"            Authority Information Access: \n"
            b"                CA Issuers - URI:http://crt.sectigo.com/Foo.crt\n"
            b"                OCSP - URI:http://ocsp.sectigo.com\n"
        )
    monkeypatch.setattr(mp.subprocess, "run", lambda *a, **k: FakeCompleted())
    monkeypatch.setattr(mp.ssl, "DER_cert_to_PEM_cert", lambda der: "PEM")
    assert mp._ca_issuer_url(b"irrelevant-der-bytes") == "http://crt.sectigo.com/Foo.crt"


def test_ca_issuer_url_missing_returns_none(monkeypatch):
    class FakeCompleted:
        stdout = b"Certificate:\n    no AIA extension here\n"
    monkeypatch.setattr(mp.subprocess, "run", lambda *a, **k: FakeCompleted())
    monkeypatch.setattr(mp.ssl, "DER_cert_to_PEM_cert", lambda der: "PEM")
    assert mp._ca_issuer_url(b"x") is None


def test_ca_issuer_url_never_raises_on_broken_openssl(monkeypatch):
    def boom(*a, **k):
        raise FileNotFoundError("no openssl")
    monkeypatch.setattr(mp.subprocess, "run", boom)
    assert mp._ca_issuer_url(b"x") is None


def test_repaired_context_fails_closed_on_connect_error(monkeypatch):
    def boom(*a, **k):
        raise OSError("no route to host")
    monkeypatch.setattr(mp.socket, "create_connection", boom)
    assert mp._repaired_context("www.mphc.gov.in") is None


def test_repaired_context_rejects_unapproved_ca_host(monkeypatch):
    class FakeTLS:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def getpeercert(self, binary_form=False):
            return b"der-bytes"

    class FakeCtx:
        def wrap_socket(self, sock, server_hostname=None):
            return FakeTLS()

    class FakeSock:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(mp.ssl, "create_default_context", lambda: FakeCtx())
    monkeypatch.setattr(mp.socket, "create_connection", lambda *a, **k: FakeSock())
    # A certificate could point anywhere; only a fixed allowlist of real CA
    # infrastructure hosts may ever be fetched from for this repair.
    monkeypatch.setattr(mp, "_ca_issuer_url", lambda der: "http://attacker.example/evil.crt")
    assert mp._repaired_context("www.mphc.gov.in") is None


def test_read_retries_transient_timeout_then_succeeds(monkeypatch):
    calls = {"n": 0}

    def fake_fetch(url, limit):
        calls["n"] += 1
        if calls["n"] < 3:
            raise URLError(TimeoutError("timed out"))
        return b"ok"

    sleeps = []
    monkeypatch.setattr(mp, "_fetch", fake_fetch)
    monkeypatch.setattr(mp.time, "sleep", lambda n: sleeps.append(n))
    assert mp.read("https://www.mphc.gov.in/rules", check=False) == b"ok"
    assert calls["n"] == 3
    assert sleeps == [3, 6]


def test_read_gives_up_after_max_retries(monkeypatch):
    def always_timeout(url, limit):
        raise URLError(TimeoutError("timed out"))
    monkeypatch.setattr(mp, "_fetch", always_timeout)
    monkeypatch.setattr(mp.time, "sleep", lambda n: None)
    with pytest.raises(URLError):
        mp.read("https://www.mphc.gov.in/rules", check=False)


def test_read_repairs_ssl_chain_once_then_succeeds(monkeypatch):
    host = "www.mphc.gov.in"
    mp._repaired.pop(host, None)
    calls = {"n": 0}

    def fake_fetch(url, limit):
        calls["n"] += 1
        if calls["n"] == 1:
            raise _cert_error("unable to get local issuer certificate")
        return b"ok"

    monkeypatch.setattr(mp, "_fetch", fake_fetch)
    monkeypatch.setattr(mp, "_repaired_context", lambda h: object())
    try:
        assert mp.read(f"https://{host}/rules", check=False) == b"ok"
        assert host in mp._repaired
    finally:
        mp._repaired.pop(host, None)


def test_read_does_not_repair_an_already_repaired_host_again(monkeypatch):
    host = "www.mphc.gov.in"
    mp._repaired[host] = object()

    def always_cert_error(url, limit):
        raise _cert_error("still broken")

    monkeypatch.setattr(mp, "_fetch", always_cert_error)
    monkeypatch.setattr(mp.time, "sleep", lambda n: None)
    called = {"n": 0}

    def spy(h):
        called["n"] += 1
        return object()

    monkeypatch.setattr(mp, "_repaired_context", spy)
    try:
        with pytest.raises(URLError):
            mp.read(f"https://{host}/rules", check=False)
        # A second cert failure against an already-repaired host is a real
        # failure, not a reason to fetch yet another "intermediate".
        assert called["n"] == 0
    finally:
        mp._repaired.pop(host, None)
