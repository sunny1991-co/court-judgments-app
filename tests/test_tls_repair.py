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


def _ca(tmp, name, issuer=None, ext="", aia=None, san=None):
    """Make a key + cert with the openssl CLI; issuer=(name) signs it, else self-signed."""
    import subprocess as sp
    key, crt, cnf = tmp / f"{name}.key", tmp / f"{name}.crt", tmp / f"{name}.cnf"
    lines = ["[req]", "distinguished_name=dn", "[dn]", "[v3]", ext or "basicConstraints=critical,CA:TRUE",
             "keyUsage=critical,keyCertSign,cRLSign,digitalSignature" if not san else "keyUsage=critical,digitalSignature,keyEncipherment",
             "subjectKeyIdentifier=hash"]
    if issuer: lines.append("authorityKeyIdentifier=keyid")
    if aia: lines.append(f"authorityInfoAccess=caIssuers;URI:{aia}")
    if san: lines.append(f"subjectAltName=DNS:{san}")
    cnf.write_text("\n".join(lines) + "\n")
    sp.run(["openssl", "req", "-new", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-subj", f"/CN={name}",
            "-out", tmp / f"{name}.csr", "-config", cnf], check=True, capture_output=True)
    sign = ["-signkey", key] if not issuer else ["-CA", tmp / f"{issuer}.crt", "-CAkey", tmp / f"{issuer}.key", "-CAcreateserial"]
    sp.run(["openssl", "x509", "-req", "-in", tmp / f"{name}.csr", "-days", "30", "-out", crt,
            "-extfile", cnf, "-extensions", "v3", *sign], check=True, capture_output=True)
    return crt


def test_repairs_two_missing_levels_with_p7c_cross_sign(tmp_path, monkeypatch):
    """Leaf -> Intermediate -> NewRoot(cross-signed by TrustedRoot), like Sectigo
    DV R36 -> Root R46 -> USERTrust. Server sends only the leaf; the
    intermediate's AIA is a .p7c holding the self-signed and the cross-signed
    NewRoot. Only the cross-signed one may be used."""
    import http.server, subprocess as sp, threading
    _ca(tmp_path, "TrustedRoot")
    _ca(tmp_path, "NewRoot")                       # self-signed copy
    newroot_self = (tmp_path / "NewRoot.crt").read_bytes()
    sp.run(["openssl", "x509", "-req", "-in", tmp_path / "NewRoot.csr", "-days", "30", "-out", tmp_path / "NewRootX.crt",
            "-CA", tmp_path / "TrustedRoot.crt", "-CAkey", tmp_path / "TrustedRoot.key", "-CAcreateserial",
            "-extfile", tmp_path / "NewRoot.cnf", "-extensions", "v3"], check=True, capture_output=True)
    (tmp_path / "both.pem").write_bytes(newroot_self + (tmp_path / "NewRootX.crt").read_bytes())
    (tmp_path / "web").mkdir()
    sp.run(["openssl", "crl2pkcs7", "-nocrl", "-certfile", tmp_path / "both.pem", "-outform", "DER",
            "-out", tmp_path / "web" / "NewRoot.p7c"], check=True)
    http_srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0),
        lambda *a: http.server.SimpleHTTPRequestHandler(*a, directory=str(tmp_path / "web")))
    base = f"http://127.0.0.1:{http_srv.server_port}"
    _ca(tmp_path, "Inter", issuer="NewRoot", aia=f"{base}/NewRoot.p7c")
    sp.run(["openssl", "x509", "-in", tmp_path / "Inter.crt", "-outform", "DER", "-out", tmp_path / "web" / "Inter.crt"], check=True)
    _ca(tmp_path, "localhost", issuer="Inter", ext="basicConstraints=CA:FALSE", aia=f"{base}/Inter.crt", san="localhost")
    srv_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    srv_ctx.load_cert_chain(tmp_path / "localhost.crt", tmp_path / "localhost.key")   # leaf only
    import socket as so
    lsock = so.socket(); lsock.bind(("127.0.0.1", 0)); lsock.listen(8); port = lsock.getsockname()[1]
    def serve():
        while True:
            try: c, _ = lsock.accept()
            except OSError: return
            try:
                with srv_ctx.wrap_socket(c, server_side=True) as t: t.recv(1)
            except Exception: pass
    threading.Thread(target=serve, daemon=True).start()
    threading.Thread(target=http_srv.serve_forever, daemon=True).start()
    real = ssl.create_default_context
    def only_test_root():
        return real(cafile=str(tmp_path / "TrustedRoot.crt"))
    monkeypatch.setattr(tr.ssl, "create_default_context", only_test_root)
    monkeypatch.setattr(tr, "CA_FETCH_HOSTS", {"127.0.0.1"})
    try:
        assert not tr._verified("localhost", only_test_root(), 5, port)          # broken chain as served
        fixed = tr.repaired_context("localhost", timeout=5, port=port)
        assert fixed is not None and tr._verified("localhost", fixed, 5, port)
        # without the cross-signed copy (self-signed NewRoot only) it must stay broken
        sp.run(["openssl", "crl2pkcs7", "-nocrl", "-certfile", tmp_path / "NewRoot.crt", "-outform", "DER",
                "-out", tmp_path / "web" / "NewRoot.p7c"], check=True)
        assert tr.repaired_context("localhost", timeout=5, port=port) is None
    finally:
        lsock.close(); http_srv.shutdown()


def test_approved_ca_hosts():
    assert tr._approved("http://yr1.i.lencr.org/")
    assert tr._approved("http://r10.i.lencr.org/")
    assert tr._approved("http://crt.sectigo.com/X.crt")
    assert not tr._approved("http://i.lencr.org.attacker.example/")
    assert not tr._approved("http://evil-i.lencr.org/")
    assert not tr._approved(None)
