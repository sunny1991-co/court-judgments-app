import fitz
import pytest
from pipeline.law_archive import official,checked_pdf,archive_copy,candidates

def test_source_allowlist():
    assert official("https://egazette.gov.in/WriteReadData/2026/1.pdf")
    assert not official("https://egazette.gov.in.example.com/a.pdf")
    assert not official("http://egazette.gov.in/a.pdf")
    assert not official("https://user@egazette.gov.in/a.pdf")

def test_archive_preserves_source_page():
    with fitz.open() as original:
        original.new_page().insert_text((50,70),"Original law text")
        raw=original.tobytes()
    wrapped=archive_copy(raw,{"title":"Example Act","state":"central"},"https://indiacode.gov.in/a.pdf")
    with checked_pdf(wrapped) as d:
        assert d.page_count==2
        assert "RESEARCH COPY" in d[0].get_text()
        assert "Original law text" in d[1].get_text()
    with pytest.raises(ValueError):
        checked_pdf(b"<html>access denied</html>")

def test_starter_queue(tmp_path):
    rows=list(candidates(tmp_path))
    assert any(x["state"]=="mp" and x["pdfs"] for x in rows)
    assert len(rows)>=16


def test_https_source_variants():
    from pipeline.law_archive import source_variants
    assert source_variants("https://egazette.gov.in/WriteReadData/2026/1.pdf") == ["https://egazette.gov.in/WriteReadData/2026/1.pdf","https://www.egazette.gov.in/WriteReadData/2026/1.pdf"]
    assert source_variants("http://egazette.gov.in/") == []
    assert source_variants("https://egazette.gov.in.example.com/") == []


def test_mha_direct_sources(tmp_path):
    from pipeline.law_archive import MHA_PDFS, candidates, official
    rows = list(candidates(tmp_path))
    for key, url in MHA_PDFS.items():
        assert official(url)
        assert any(url in item["pdfs"] for item in rows), key


def test_state_alternatives(tmp_path):
    from pipeline.law_archive import STATE_PDFS, EXTRA_STATE, candidates, official
    rows=list(candidates(tmp_path))
    for url in STATE_PDFS.values():
        assert official(url)
        assert any(url in x["pdfs"] for x in rows)
    for item in EXTRA_STATE:
        assert official(item["url"])
        assert any(x["url"]==item["url"] for x in rows)


def test_ministry_and_new_india_code_sources(tmp_path):
    from pipeline.law_archive import CENTRAL_PDFS, candidates, official
    rows=list(candidates(tmp_path))
    for url in CENTRAL_PDFS.values():
        assert official(url)
        assert any(url in row["pdfs"] for row in rows)
    assert not official("https://indiacode.gov.in.example.org/server/api/core/bitstreams/1/content")


def test_new_indiacode_bitstreams(tmp_path):
    from pipeline.law_archive import candidates, INDIACODE_ALTERNATIVES, CENTRAL_PDFS, STATE_PDFS
    rows=list(candidates(tmp_path))
    for source, pdf in INDIACODE_ALTERNATIVES.items():
        assert any(x["url"]==source and pdf in x["pdfs"] for x in rows)
    for pdf in [CENTRAL_PDFS["HMA"],STATE_PDFS["RJLRA"]]:
        assert any(pdf in x["pdfs"] for x in rows)


def test_archive_order_skips_recent_checks_and_failures():
    from pipeline.law_archive import archive_order
    rows={"new":{"state":"up","title":"New Act 2026"},
          "same_day":{"attempted":"2026-12-10","title":"Act"},
          "failed_recent":{"attempted":"2026-12-09","error":"timeout"},
          "failed_old":{"attempted":"2026-12-08","error":"timeout"},
          "checked_recent":{"attempted":"2026-11-11"},
          "checked_old":{"attempted":"2026-11-10"}}
    order=archive_order(rows,"2026-12-10")
    assert order==["new","failed_old","checked_old"]

def _cert_error():
    import ssl
    from urllib.error import URLError
    return URLError(ssl.SSLCertVerificationError(1, "unable to get local issuer certificate"))

class _Resp:
    def __init__(self, data, url): self.data, self.url = data, url
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def geturl(self): return self.url
    def read(self, n): return self.data[:n]

def test_fetch_repairs_incomplete_chain_once(monkeypatch):
    import pipeline.law_archive as la
    url = "https://egazette.gov.in/WriteReadData/2026/271439.pdf"
    seen, repairs = [], []
    class Opener:
        def __init__(self, handlers): self.handlers = handlers
        def open(self, req, timeout):
            seen.append(len(self.handlers))
            if len(self.handlers) == 1:
                raise _cert_error()
            return _Resp(b"%PDF-1.4 ok", req.full_url)
    monkeypatch.setattr(la, "_repaired", {})
    monkeypatch.setattr(la.time, "sleep", lambda s: None)
    monkeypatch.setattr(la, "build_opener", lambda *h: Opener(h))
    monkeypatch.setattr(la, "repaired_context", lambda host: repairs.append(host) or la.ssl.create_default_context())
    assert la.fetch(url) == (b"%PDF-1.4 ok", url)
    assert repairs == ["egazette.gov.in"] and seen == [1, 2]
    la.fetch(url)  # repaired context reused, no second repair
    assert repairs == ["egazette.gov.in"]

def test_fetch_stays_failed_when_chain_cannot_be_repaired(monkeypatch):
    import pipeline.law_archive as la
    class Opener:
        def __init__(self, handlers): pass
        def open(self, req, timeout): raise _cert_error()
    monkeypatch.setattr(la, "_repaired", {})
    monkeypatch.setattr(la.time, "sleep", lambda s: None)
    monkeypatch.setattr(la, "build_opener", lambda *h: Opener(h))
    monkeypatch.setattr(la, "repaired_context", lambda host: None)
    with pytest.raises(RuntimeError, match="CERTIFICATE|issuer"):
        la.fetch("https://egazette.gov.in/WriteReadData/2026/271439.pdf")

def test_archive_order_skips_retired_delhi_queue():
    from pipeline.law_archive import archive_order
    rows={"dl_new":{"state":"dl","title":"Delhi Act 2026"},
          "dl_failed":{"state":"dl","attempted":"2026-12-01","error":"x"},
          "mp_new":{"state":"mp","title":"MP Act 2026"},
          "rj_old":{"state":"rj","title":"RJ Act 1955"}}
    order=archive_order(rows,"2026-12-10")
    assert "dl_new" not in order and "dl_failed" not in order
    assert set(order)=={"mp_new","rj_old"}
    assert "dl_new" in rows  # queue row kept in the published index, not deleted
