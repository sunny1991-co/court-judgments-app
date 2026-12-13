from pipeline.gazette_updates import parse
import json
import ssl
from pathlib import Path
from urllib.error import URLError

from pipeline import gazette_updates as gu

def test_gazette_listing_is_not_an_act():
    html = '<table><tr><td>Ministry of Law and Justice</td><td>Example amendment</td><td>09-Dec-2026</td><td>CG-DL-E-09122026-278572</td><td><a href="/WriteReadData/2026/278572.pdf">PDF</a></td></tr></table>'
    # use a fixed historical date to make the test independent of runner date
    html = html.replace("09-Dec-2026", "09-Dec-2025").replace("09122026", "09122025")
    rows = parse(html)
    assert len(rows) == 1
    assert rows[0]["type"] == "gazette_listing"
    assert rows[0]["pdf"].startswith("https://egazette.gov.in/")
    assert "commencement" not in rows[0]
    assert parse("<html>unavailable</html>") == []
    assert parse(html.replace('/WriteReadData/2026/278572.pdf','https://bad.example/a.pdf'))[0]["pdf"] == ""

def test_seed_bill_separate():
    root = Path(__file__).resolve().parents[1]
    seed = json.loads((root/"android/app/src/main/assets/www/law-updates-seed.json").read_text())
    assert len(seed["entries"]) == 5
    assert sum(x["type"]=="bill" for x in seed["entries"]) == 1
    assert all(x["pdf"].startswith("https://egazette.gov.in/") for x in seed["entries"])


def test_main_repairs_ssl_chain_once_then_succeeds(monkeypatch, tmp_path):
    calls = []
    html = ('<table><tr><td>Ministry</td><td>Example</td><td>09-Dec-2025</td>'
            '<td>CG-DL-E-09122025-278572</td><td><a href="/WriteReadData/2025/278572.pdf">PDF</a></td></tr></table>')

    class FakeResp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def geturl(self): return "https://egazette.gov.in/"
        def read(self, n): return html.encode()

    class FakeOpener:
        def __init__(self, handlers): self.handlers = handlers
        def open(self, req, timeout):
            calls.append(len(self.handlers))
            if len(self.handlers) == 1:
                raise URLError(ssl.SSLCertVerificationError("unable to get local issuer certificate"))
            return FakeResp()

    gu._repaired.clear()
    monkeypatch.setattr(gu, "build_opener", lambda *h: FakeOpener(h))
    monkeypatch.setattr(gu, "repaired_context", lambda host: object())
    gu.main(str(tmp_path / "gazette_updates.json"))
    assert calls == [1, 2]
    assert "egazette.gov.in" in gu._repaired


def test_main_gives_up_when_repair_itself_fails(monkeypatch, tmp_path):
    gu._repaired.clear()

    class FakeOpener:
        def __init__(self, handlers): pass
        def open(self, req, timeout):
            raise URLError(ssl.SSLCertVerificationError("unable to get local issuer certificate"))

    monkeypatch.setattr(gu, "build_opener", lambda *h: FakeOpener(h))
    monkeypatch.setattr(gu, "repaired_context", lambda host: None)
    try:
        gu.main(str(tmp_path / "gazette_updates.json"))
        assert False, "expected RuntimeError"
    except RuntimeError as e:
        assert "egazette.gov.in" in str(e)
    assert "egazette.gov.in" not in gu._repaired


def test_official_host_variants():
    from pipeline.gazette_updates import official, parse
    assert official("https://www.egazette.gov.in/")
    assert not official("https://egazette.gov.in.example.com/")
    assert not official("http://egazette.gov.in/")
    html = '<tr><td>Ministry</td><td>Example</td><td>09-Dec-2025</td><td>CG-DL-E-09122025-278572</td><td><a href="/WriteReadData/2025/278572.pdf">PDF</a></td></tr>'
    assert parse(html,"https://www.egazette.gov.in/")[0]["pdf"] == "https://www.egazette.gov.in/WriteReadData/2025/278572.pdf"
