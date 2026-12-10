from pipeline.gazette_updates import parse
import json
from pathlib import Path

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


def test_official_host_variants():
    from pipeline.gazette_updates import official, parse
    assert official("https://www.egazette.gov.in/")
    assert not official("https://egazette.gov.in.example.com/")
    assert not official("http://egazette.gov.in/")
    html = '<tr><td>Ministry</td><td>Example</td><td>09-Dec-2025</td><td>CG-DL-E-09122025-278572</td><td><a href="/WriteReadData/2025/278572.pdf">PDF</a></td></tr>'
    assert parse(html,"https://www.egazette.gov.in/")[0]["pdf"] == "https://www.egazette.gov.in/WriteReadData/2025/278572.pdf"
