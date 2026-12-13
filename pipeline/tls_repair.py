"""Repair an incomplete TLS certificate chain, the way a browser does.

Some Indian government servers send only their leaf certificate and omit the
intermediate CA certificate, so Python's default verification fails with
"unable to get local issuer certificate" even though the certificate itself
is valid. A browser recovers by reading the leaf's AIA "CA Issuers" URL and
fetching the missing intermediate from the CA. This module does the same,
fetching only from a fixed allowlist of real CA infrastructure hosts, and
never turns off verification: a host we cannot repair just keeps failing.
"""
import re
import socket
import ssl
import subprocess
import sys
from urllib.parse import urlsplit
from urllib.request import urlopen

CA_FETCH_HOSTS = {"crt.sectigo.com", "crt.usertrust.com", "crt.comodoca.com",
                   "cacerts.digicert.com", "secure.globalsign.com"}
# Let's Encrypt serves each intermediate's issuer at <name>.i.lencr.org
# (r10, e5, yr1, ...), so it is allowed by suffix.
CA_FETCH_SUFFIXES = (".i.lencr.org",)


def _approved(url):
    host = (urlsplit(url).hostname or "") if url else ""
    return host in CA_FETCH_HOSTS or host.endswith(CA_FETCH_SUFFIXES)


def _ca_issuer_url(der_cert):
    try:
        pem = ssl.DER_cert_to_PEM_cert(der_cert)
        text = subprocess.run(["openssl", "x509", "-text", "-noout"], input=pem,
                               capture_output=True, text=True, timeout=10).stdout
        m = re.search(r"CA Issuers\s*-\s*URI:\s*(https?://\S+)", text)
        return m[1] if m else None
    except Exception:
        return None


def _pem_certs(data):
    """CA Issuers files come as one DER cert, PEM text, or a PKCS#7 (.p7c)
    bundle. Return the certificates in it as a list of PEM strings."""
    if data.lstrip().startswith(b"-----BEGIN CERTIFICATE"):
        text = data.decode("ascii", "ignore")
    else:
        text = subprocess.run(["openssl", "pkcs7", "-inform", "DER", "-print_certs"], input=data,
                              capture_output=True, timeout=10).stdout.decode("ascii", "ignore")
        if "BEGIN CERTIFICATE" not in text:
            return [ssl.DER_cert_to_PEM_cert(data)]
    return re.findall(r"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----\n?", text, re.S)


def _self_signed(pem):
    out = subprocess.run(["openssl", "x509", "-noout", "-subject", "-issuer", "-nameopt", "RFC2253"],
                         input=pem, capture_output=True, text=True, timeout=10).stdout
    names = dict(l.split("=", 1) for l in out.splitlines() if "=" in l)
    return names.get("subject") == names.get("issuer")


def _verified(host, ctx, timeout, port=443):
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=host):
                return True
    except Exception:
        return False


def _context(pems):
    ctx = ssl.create_default_context()
    # The fetched certificates only help build the chain: trust must still end
    # at a root already in the system store, never at a fetched certificate.
    ctx.verify_flags &= ~getattr(ssl, "VERIFY_X509_PARTIAL_CHAIN", 0)
    ctx.load_verify_locations(cadata="".join(pems))
    return ctx


def repaired_context(host, timeout=20, depth=4, port=443):
    """Return a verifying SSLContext extended with the missing intermediate(s)
    for `host`, or None if the chain could not be repaired (fail-closed).

    Follows the AIA "CA Issuers" links up to `depth` levels, because newer
    chains (e.g. Sectigo R36 -> Root R46) need a cross-signed certificate too.
    Self-signed certificates found on the way are never added."""
    try:
        probe = ssl.create_default_context()
        probe.check_hostname = False
        probe.verify_mode = ssl.CERT_NONE
        probe.set_alpn_protocols(["h2", "http/1.1"])
        with socket.create_connection((host, port), timeout=timeout) as sock:
            with probe.wrap_socket(sock, server_hostname=host) as tls:
                cert = tls.getpeercert(binary_form=True)
        chain = []
        for _ in range(depth):
            issuer_url = _ca_issuer_url(cert)
            if not _approved(issuer_url):
                print(f"tls_repair {host}: no approved CA Issuers URL ({issuer_url})", file=sys.stderr)
                return None
            with urlopen(issuer_url, timeout=timeout) as r:
                found = [p for p in _pem_certs(r.read(1_000_000)) if not _self_signed(p)]
            if not found:
                print(f"tls_repair {host}: {issuer_url} gave only self-signed certificates", file=sys.stderr)
                return None
            chain += found
            fixed = _context(chain)
            if _verified(host, fixed, timeout, port):
                return fixed
            cert = ssl.PEM_cert_to_DER_cert(found[0])
        print(f"tls_repair {host}: chain still unverified after {depth} levels", file=sys.stderr)
        return None
    except Exception as e:
        print(f"tls_repair {host}: {type(e).__name__}: {e}", file=sys.stderr)
        return None
