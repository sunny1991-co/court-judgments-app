import ssl
import subprocess

from pipeline import tls_repair as tr


def test_ca_issuer_url_parses_openssl_text(monkeypatch):
    text = "X509v3 Authority Key Identifier\nAuthority Information Access:\nCA Issuers - URI:http://crt.sectigo.com/SectigoPublicServerAuthenticationCADVR36.crt\n"
    monkeypatch.setattr(tr.ssl, "DER_cert_to_PEM_cert", lambda der: "PEM")
    monkeypatch.setattr(tr.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=text))
    assert tr._ca_issuer_url(b"der") == "http://crt.sectigo.com/SectigoPublicServerAuthenticationCADVR36.crt"


def test_ca_issuer_url_missing_returns_none(monkeypatch):
    monkeypatch.setattr(tr.ssl, "DER_cert_to_PEM_cert", lambda der: "PEM")
    monkeypatch.setattr(tr.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="no AIA here"))
    assert tr._ca_issuer_url(b"der") is None


def test_ca_issuer_url_never_raises_on_broken_openssl(monkeypatch):
    monkeypatch.setattr(tr.ssl, "DER_cert_to_PEM_cert", lambda der: "PEM")
    def boom(*a, **k): raise OSError("openssl not found")
    monkeypatch.setattr(tr.subprocess, "run", boom)
    assert tr._ca_issuer_url(b"der") is None


def test_repaired_context_fails_closed_on_connect_error(monkeypatch):
    def boom(*a, **k): raise OSError("connection refused")
    monkeypatch.setattr(tr.socket, "create_connection", boom)
    assert tr.repaired_context("example.gov.in") is None


def test_repaired_context_rejects_unapproved_ca_host(monkeypatch):
    class FakeTLS:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def getpeercert(self, binary_form=False): return b"leaf-der"
    class FakeCtx:
        def set_alpn_protocols(self, protos): pass
        def wrap_socket(self, sock, server_hostname=None): return FakeTLS()
        check_hostname = True
        verify_mode = ssl.CERT_REQUIRED
    class FakeSock:
        def __enter__(self): return self
        def __exit__(self, *a): return False
    monkeypatch.setattr(tr.ssl, "create_default_context", lambda: FakeCtx())
    monkeypatch.setattr(tr.socket, "create_connection", lambda *a, **k: FakeSock())
    monkeypatch.setattr(tr, "_ca_issuer_url", lambda der: "https://attacker.example/intermediate.crt")
    assert tr.repaired_context("example.gov.in") is None
