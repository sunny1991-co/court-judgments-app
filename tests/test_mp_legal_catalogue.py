import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("mp_legal_catalogue", ROOT / "pipeline/mp_legal_catalogue.py")
mp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mp)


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
