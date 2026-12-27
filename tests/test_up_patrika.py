import gzip
import hashlib
import json

import fitz
import pytest

from pipeline import hc_pdf_archive as H
from pipeline import up_patrika as U

S3 = "https://indian-high-court-judgments.s3.ap-south-1.amazonaws.com/data/pdf/year=2026/court=9_13/bench=cisdb_16012018/"


def pdf(text):
    doc = fitz.open()
    doc.new_page().insert_textbox(fitz.Rect(40, 40, 560, 800), text, fontsize=9)
    return doc.tobytes()


def setup(tmp_path, n=1100):
    d = tmp_path / "data"
    d.mkdir()
    files = [f"UPHC01{i:010d}_1_2026-12-{1 + i % 28:02d}.pdf" for i in range(n)]
    afr = {"cols": H.AFR_COLS, "rows": [[f.split("_")[0], "2026-01-01", "cisdb_16012018", f, 2026] for f in files]}
    (d / "ahc_afr.json.gz").write_bytes(gzip.compress(json.dumps(afr).encode()))
    (d / "ahc_cit_2026.json.gz").write_bytes(gzip.compress(json.dumps(
        {"cols": ["cnr", "citation", "file"], "rows": [["x", "2026:AHC:1", files[0]]]}).encode()))
    (d / "ahc_cit_checked.json.gz").write_bytes(gzip.compress(json.dumps(["a.pdf", "b.pdf"]).encode()))  # real: a list
    (d / "hc_9_13_2026_1.json.gz").write_bytes(gzip.compress(json.dumps({"cols": H.EC_COLS, "rows": [
        ["CRLR/1/2025 of A Vs STATE OF U.P.", "J ONE", "x", "2026-01-01", "", "", "cisdb_16012018", files[0], 2026, ""],
        ["WRIT/2/2025 of B Vs C", "J TWO", "y", "2026-01-01", "", "", "cisdb_16012018", files[1], 2026, ""]]}).encode()))
    raws, entries = {}, {}
    for i in range(2):
        raw = pdf("Judgment text. " * 20 + "Section 3 of the U.P. Act and Section 376 IPC; see (2023) 12 SCC 401 "
                  "and 2026:AHC:1.")
        sha = hashlib.sha256(raw).hexdigest()
        url = f"https://github.com/sunny1991-co/court-judgments-app/releases/download/journal-pdfs-{sha[:2]}/{sha}.pdf"
        raws[url] = raw
        entries[S3 + files[i]] = {"court": "UP", "kind": "afr", "sha256": sha, "url": url}
    (d / "hc_pdf_archive.json.gz").write_bytes(gzip.compress(json.dumps({"entries": entries}).encode()))
    return d, raws, files


def test_up_patrika_reads_backups_with_titles_and_citations(tmp_path, monkeypatch):
    d, raws, files = setup(tmp_path)
    monkeypatch.setenv("PATRIKA_FIRST_RUN", "1")
    out = U.main(str(tmp_path / "o"), str(d), None, fetcher=lambda u, s: raws[u])
    rows = {r[U.COLS.index("pdf")]: dict(zip(U.COLS, r)) for r in out["rows"]}
    first = rows[S3 + files[0]]
    assert first["title"] == "CRLR/1/2025 of A Vs STATE OF U.P." and first["judge"] == "J ONE"
    assert first["citation"] == "2026:AHC:1" and first["bench"] == "इलाहाबाद" and first["date"] == "2026-12-01"
    assert first["acts"] == [["IPC", ["376"]]]                      # "the U.P. Act" is not a law's name
    assert first["cites"] == ["(2023) 12 SCC 401"]                  # its own citation left out
    assert rows[S3 + files[1]]["cites"] == ["(2023) 12 SCC 401", "2026:AHC:1"]
    assert out["pending"] == 1098
    monkeypatch.delenv("PATRIKA_FIRST_RUN")
    again = U.main(str(tmp_path / "o2"), str(d), str(tmp_path / "o" / U.OUT), fetcher=lambda u, s: pytest.fail("again"))
    assert again["rows"] == out["rows"]


def test_up_patrika_needs_previous(tmp_path, monkeypatch):
    d, _, _ = setup(tmp_path)
    monkeypatch.delenv("PATRIKA_FIRST_RUN", raising=False)
    with pytest.raises(RuntimeError):
        U.main(str(tmp_path / "o"), str(d), str(tmp_path / "none.gz"))


def test_app_up_patrika_links_are_restricted():
    from pathlib import Path
    app = Path("android/app/src/main/assets/www/app.js").read_text()
    assert ("const PATRIKA_UP_PDF=/^https:\\/\\/indian-high-court-judgments\\.s3\\.ap-south-1\\.amazonaws\\.com\\/data\\/pdf"
            "\\/year=20\\d{2}\\/court=9_13\\/bench=(cisdb_16012018|cishclko)\\/[A-Za-z0-9_.-]+\\.pdf$/;") in app
    assert '<option value="PATRIKA_UP">' in Path("android/app/src/main/assets/www/index.html").read_text()
