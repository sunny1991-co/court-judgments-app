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
from urllib.parse import urlsplit
from urllib.request import urlopen

CA_FETCH_HOSTS = {"crt.sectigo.com", "crt.usertrust.com", "crt.comodoca.com",
                   "cacerts.digicert.com", "secure.globalsign.com"}


def _ca_issuer_url(der_cert):
    try:
        pem = ssl.DER_cert_to_PEM_cert(der_cert)
        text = subprocess.run(["openssl", "x509", "-text", "-noout"], input=pem,
                               capture_output=True, text=True, timeout=10).stdout
        m = re.search(r"CA Issuers\s*-\s*URI:\s*(https?://\S+)", text)
        return m[1] if m else None
    except Exception:
        return None


def repaired_context(host, timeout=20):
    """Return a verifying SSLContext extended with the missing intermediate
    for `host`, or None if the chain could not be repaired (fail-closed)."""
    try:
        probe = ssl.create_default_context()
        probe.check_hostname = False
        probe.verify_mode = ssl.CERT_NONE
        probe.set_alpn_protocols(["h2", "http/1.1"])
        with socket.create_connection((host, 443), timeout=timeout) as sock:
            with probe.wrap_socket(sock, server_hostname=host) as tls:
                leaf = tls.getpeercert(binary_form=True)
        issuer_url = _ca_issuer_url(leaf)
        if not issuer_url or urlsplit(issuer_url).hostname not in CA_FETCH_HOSTS:
            return None
        with urlopen(issuer_url, timeout=timeout) as r:
            data = r.read(1_000_000)
        pem = data if data.startswith(b"-----BEGIN") else ssl.DER_cert_to_PEM_cert(data)
        fixed = ssl.create_default_context()
        fixed.load_verify_locations(cadata=pem)
        return fixed
    except Exception:
        return None
