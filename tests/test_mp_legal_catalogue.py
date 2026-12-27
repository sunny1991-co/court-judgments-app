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


# Real markup from https://mphc.gov.in/rules and /ilr pages (runner probe, 13 Dec 2026).
RULES_2026 = '''<ol class="list-group list-group-flush mb-0" id="rulesList"> <li class="list-group-item px-0 py-2 d-flex rule-item align-items-baseline"> <div class="d-flex"> <span class="rule-index badge">1</span> <div class="flex-grow-1 text-wrap" > <span class="rule-title" title="MP JUDICIAL SERVICE (RECRUITMENT &amp; CONDITIONS OF SERVICE) RULES, 1994 (as amended up to 18.09.2026)">MP JUDICIAL SERVICE (RECRUITMENT &amp; CONDITIONS OF SERVICE) RULES, 1994 (as amended up to 18.09.2026)</span> </div> </div> <div class="text-md-end"> <a href="https://mphc.gov.in/storage/PDF/web_pdf/RR/MP JUDICIAL SERVICE (RECRUITMENT &amp; CONDITIONS OF SERVICE) RULES, 1994 (as amended up to 18.09.2026).pdf" target="_blank" class="btn">View</a> </div> </li>
<li class="list-group-item rule-item"> <span class="rule-title" title="Transfer policy Guidelines 2026">Transfer policy Guidelines 2026</span> <a href="https://mphc.gov.in/storage/PDF/web_pdf/RR/Circular_No_B_5897.pdf">View</a> </li></ol>'''
MONTHLY = '''<a href="docs/FORM OF HC.pdf">ILR Subscription Form</a>
<a href="flip.html?url=assets/pdf_docs/2026/ILR_January_2026.pdf">JANUARY 2026</a>
<a href="flip.html?url=assets/pdf_docs/2026/ILR_September_2026.pdf">September 2026</a>
<a href="flip.html?url=assets/pdf_docs/2025/ILR_Smarch_2026.pdf">bad</a>
<a href="flip.html?url=https://evil.example/x.pdf">x</a>'''
INDEX = '''<a href="docs/Yearly Digest 2024 Final.pdf" target="_blank">Yearly Digest (2024) available @ Rs. 145/- .</a>
<a href="docs/5 Years Digest 2016-2020 Final.pdf">ILR 5 Years' digest (2016 to 2020) available @ Rs. 400/- .</a>
<a href="docs/FORM OF HC.pdf">ILR Subscription Form</a>'''


def test_rules_list_layout_2026():
    p = mp.Links("https://mphc.gov.in/rules")
    p.feed(RULES_2026)
    assert len(p.rows) == 1  # the circular without a rule word is left out
    d = p.rows[0]
    assert d["title"].startswith("MP JUDICIAL SERVICE (RECRUITMENT & CONDITIONS OF SERVICE) RULES, 1994")
    assert d["url"] == ("https://mphc.gov.in/storage/PDF/web_pdf/RR/MP%20JUDICIAL%20SERVICE%20(RECRUITMENT%20&%20"
                        "CONDITIONS%20OF%20SERVICE)%20RULES,%201994%20(as%20amended%20up%20to%2018.09.2026).pdf")
    assert mp.clean_url(d["url"]) == d["url"]  # idempotent


def test_ilr_digests_only():
    docs = mp.ilr_documents(MONTHLY + INDEX)
    urls = [d["url"] for d in docs]
    assert urls == ["https://mphc.gov.in/ilr/docs/Yearly%20Digest%202024%20Final.pdf",
                    "https://mphc.gov.in/ilr/docs/5%20Years%20Digest%202016-2020%20Final.pdf"]
    assert docs[0]["title"] == "ILR (M.P.) डाइजेस्ट — Yearly Digest (2024)" and docs[0]["source"] == "ilr"


def test_dead_link_is_marked_broken(monkeypatch, tmp_path):
    from urllib.error import HTTPError
    def read(url, *args):
        if url.endswith("/rules"):
            return b'<a href="/docs/one.pdf">MP Court Rules</a>'
        if url.endswith("index.html"):
            return INDEX.encode()
        return b"%PDF-1.7 ok"
    def check(url):
        if "one.pdf" in url:
            raise HTTPError(url, 404, "Not Found", {}, None)
        return 10, ""
    monkeypatch.setattr(mp, "read", read)
    monkeypatch.setattr(mp, "check_pdf", check)
    monkeypatch.setattr(mp.time, "sleep", lambda n: None)
    mp.main(tmp_path)
    docs = {d["url"]: d for d in json.loads((tmp_path / "mp_legal.json").read_text())["documents"]}
    assert docs["https://mphc.gov.in/docs/one.pdf"]["status"] == "broken"
    assert sum(d["source"] == "ilr" for d in docs.values()) == 2 and not any("/ilr/assets/" in u for u in docs)


def test_ilr_book_checked_by_header_only(monkeypatch):
    seen = {}
    class Res:
        headers = {"Content-Range": "bytes 0-2047/48123456"}
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n): return b"%PDF-1.5 head"
    class Opener:
        def open(self, req, timeout):
            seen["range"] = req.get_header("Range")
            return Res()
    monkeypatch.setattr(mp, "build_opener", lambda *h: Opener())
    size, digest = mp.check_pdf("https://mphc.gov.in/ilr/docs/Yearly%20Digest%202024%20Final.pdf")
    assert (size, digest) == (48123456, "") and seen["range"] == "bytes=0-2047"


def test_large_rule_book_downloaded_with_raised_limit(monkeypatch):
    seen = {}

    def fake_read(url, limit=mp.MAX, check=True):
        seen["limit"] = limit
        return b"%PDF-1.7 " + b"x" * 10
    monkeypatch.setattr(mp, "read", fake_read)
    url = "https://mphc.gov.in/storage/PDF/web_pdf/RR/Rules%202017.pdf"
    size, digest = mp.check_pdf(url)
    assert seen["limit"] == mp.PDF_MAX >= 20 * 1024 * 1024
    assert size == 19 and len(digest) == 64


def test_timeout_keeps_earlier_verification(monkeypatch, tmp_path):
    from urllib.error import URLError
    def read(url, *args):
        if url.endswith("/rules"):
            return b'<a href="/docs/one.pdf">MP Court Rules</a>'
        if url.endswith("index.html"):
            return INDEX.encode()
        return b"%PDF-1.7 ok"
    state = {"fail": False}
    def check(url):
        if state["fail"]:
            raise URLError("timed out")
        return 10, "a" * 64
    monkeypatch.setattr(mp, "read", read)
    monkeypatch.setattr(mp, "check_pdf", check)
    monkeypatch.setattr(mp.time, "sleep", lambda n: None)
    mp.main(tmp_path / "a")
    state["fail"] = True
    mp.main(tmp_path / "b", tmp_path / "a" / "mp_legal.json")
    docs = {d["url"]: d for d in json.loads((tmp_path / "b" / "mp_legal.json").read_text())["documents"]}
    one = docs["https://mphc.gov.in/docs/one.pdf"]
    assert one["status"] == "verified_pdf" and one["bytes"] == 10 and "timed out" in one["error"]


def test_stops_checking_when_source_is_down(monkeypatch, tmp_path):
    from urllib.error import URLError
    def read(url, *args):
        if url.endswith("/rules"):
            return b"".join(b'<a href="/docs/r%d.pdf">MP Court Rules %d</a>' % (i, i) for i in range(10))
        if url.endswith("index.html"):
            return INDEX.encode()
        return b"%PDF-1.7 ok"
    calls = []
    def check(url):
        calls.append(url)
        raise URLError("timed out")
    monkeypatch.setattr(mp, "read", read)
    monkeypatch.setattr(mp, "check_pdf", check)
    monkeypatch.setattr(mp.time, "sleep", lambda n: None)
    mp.main(tmp_path)
    assert len(calls) == 3                                     # gave up after 3 network failures
    assert (tmp_path / "mp_legal.json").exists()               # and still published the catalogue


def test_non_network_errors_do_not_stop_checking(monkeypatch, tmp_path):
    def read(url, *args):
        if url.endswith("/rules"):
            return b"".join(b'<a href="/docs/r%d.pdf">MP Court Rules %d</a>' % (i, i) for i in range(10))
        if url.endswith("index.html"):
            return INDEX.encode()
        return b"%PDF-1.7 ok"
    calls = []
    def check(url):
        calls.append(url)
        raise ValueError("not a PDF")
    monkeypatch.setattr(mp, "read", read)
    monkeypatch.setattr(mp, "check_pdf", check)
    monkeypatch.setattr(mp.time, "sleep", lambda n: None)
    mp.main(tmp_path)
    assert len(calls) > 3


def test_india_code_rules_are_added_kept_and_verified_without_robots(monkeypatch, tmp_path):
    from pipeline import indiacode_state_rules as ic
    url = ic.API + "core/bitstreams/abc/content"
    found = [{"id": "ic-abc", "title": "MP Rules under BNSS", "source": ic.SOURCE, "url": url,
              "status": "source_link", "act": "The Bharatiya Nagarik Suraksha Sanhita, 2023", "kind": "RULE", "date": "2025-01-01"}]
    calls = []
    def read(url, *args, **kw):
        calls.append((url, kw.get("check", True)))
        if url.endswith("/rules"):
            raise OSError("down")
        return b"%PDF-1.7 test"
    monkeypatch.setattr(mp, "read", read)
    monkeypatch.setattr(mp.time, "sleep", lambda n: None)
    monkeypatch.setattr(ic, "documents", lambda state, fetch: found if state == "mp" else [])
    mp.main(tmp_path)
    data = json.loads((tmp_path / "mp_legal.json").read_text())
    doc = next(d for d in data["documents"] if d["url"] == url)
    assert doc["status"] == "verified_pdf" and (url, False) in calls
    # the next run keeps it even if India Code does not answer
    monkeypatch.setattr(ic, "documents", lambda state, fetch: (_ for _ in ()).throw(OSError("India Code down")))
    out2 = tmp_path / "next"
    mp.main(out2, tmp_path / "mp_legal.json")
    data = json.loads((out2 / "mp_legal.json").read_text())
    assert any(d["url"] == url for d in data["documents"])
    assert any(f["source"] == ic.API for f in data["failures"])


# Real markup from https://mphc.gov.in/ilr/digest.html (runner probe, 27 Dec 2026).
DIGEST_PAGE = '''<div class="member-info"> <h4>5 Years' Digest <img src="assets/img/photos/New.gif" alt="new" /><br /></h4> <span>From 2016 to 2020 </span> <p>Price-400/- Only<br/> <span style="color:green"> AVAILABLE</span> </p> <div class=""> <!-- <a href="docs/5 Years Digest 2016-2020 Final.pdf"><p>Click here to download</p></a> --> <a class= "btn" href="flip.html?url=docs/5 Years Digest 2016-2020 Final.pdf" target="_blank">Flipbook</a> </div> </div>
<div class="member-info"> <h4>त्रि - वर्षीय डाइजेस्ट <br /></h4> <span>From 2008 to 2010 (हिन्दी संस्करण) </span> <p>Price-200/- Only <br/> <span style="color:red"> NOT AVAILABLE</span> </p> <a class= "btn" href="flip.html?url=docs/3_yrs_digest.PDF" target="_blank">Flipbook</a> </div>
<div class="member-info"> <h4>High Court Rule Book</h4> <span>2024</span> <a href="docs/HIGH COURT RULE BOOK 2024 Final.pdf">Click here to download</a> </div>
<div class="member-info"> <h4>Subscription</h4> <a href="docs/FORM OF HC.pdf">ILR Subscription Form</a> </div>
<div class="member-info"> <h4>Bad</h4> <a href="flip.html?url=https://evil.example/x.pdf">x</a> </div>'''


def test_ilr_digest_page_books():
    docs = mp.ilr_digest_page(DIGEST_PAGE)
    assert [(d["title"], d["url"]) for d in docs] == [
        ("ILR (M.P.) डाइजेस्ट — 5 Years' Digest (From 2016 to 2020)",
         "https://mphc.gov.in/ilr/docs/5%20Years%20Digest%202016-2020%20Final.pdf"),
        ("ILR (M.P.) डाइजेस्ट — त्रि - वर्षीय डाइजेस्ट (From 2008 to 2010 (हिन्दी संस्करण))",
         "https://mphc.gov.in/ilr/docs/3_yrs_digest.PDF"),
        ("ILR (M.P.) प्रकाशन — High Court Rule Book (2024)",
         "https://mphc.gov.in/ilr/docs/HIGH%20COURT%20RULE%20BOOK%202024%20Final.pdf")]
    # same id as the index page gives the same book, so the catalogue keeps one entry
    assert docs[0]["id"] == mp.ilr_documents(INDEX)[1]["id"]
