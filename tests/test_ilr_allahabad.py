import json

import fitz
import pytest

from pipeline import ilr_allahabad as I

ISSUE = {"key": "en:Sep2026.pdf", "url": "https://www.allahabadhighcourt.in/ILR/ilr-2026/Sep2026.pdf",
         "lang": "en", "year": 2026, "month": 9, "label": "Sep"}

INDEX = """9 All.     ALPHABETICAL INDEX I.L.R. SEPTEMBER 2026 (Vol.-IX)
1
Aashi Bhardwaj Vs. Shri Akshay Kaushik                     Page- 1
Babu Lal Vs. Shahabuddin & Ors.                            Page- 2
Chandra Pal Vs. State of U.P.                              Page- 2
"""

FIRST = """1                INDIAN LAW REPORTS ALLAHABAD SERIES
(2026) 9 ILRA 1
ORIGINAL JURISDICTION
CIVIL SIDE
DATED: ALLAHABAD 28.09.2026
BEFORE
THE HON'BLE DR. YOGENDRA KUMAR
SRIVASTAVA, J.
Transfer Application (Civil) No. 371 of 2023
Aashi Bhardwaj                    ...Applicant
Versus
Shri Akshay Kaushik               ...Opposite Party
Counsel for the Applicant:
"""

SECOND = """9 All.            Aashi Bhardwaj Vs. Shri Akshay Kaushik
2
2. The facts are these.
----------
(2026) 9 ILRA 3
APPELLATE JURISDICTION
CIVIL SIDE
DATED: LUCKNOW 03.09.2026
BEFORE
THE HON'BLE ABDUL MOIN, J.
Second Appeal No. 55 of 2001
Babu Lal                          ...Appellant
Versus
Shahabuddin & Ors.                ...Respondents
"""

THIRD = """3                INDIAN LAW REPORTS ALLAHABAD SERIES
The appeal is dismissed.
"""


def make_pdf(path, pages):
    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        page.insert_text((40, 40), text, fontsize=7)
    doc.save(path)


def test_issue_list_reads_only_published_court_pdfs():
    html = ('<a href="ilr-2026/Aug2026.pdf">Aug</a><a href="ilr-2026/Sep2026.pdf">Sep</a>'
            '<!-- <a href="ilr-2026/Oct2026.pdf">Oct</a> -->'
            '<a href="https://example.com/ilr-2026/Nov2026.pdf">Nov</a><a href="ilr-2026/Aug2026.pdf">Aug</a>'
            '<a href="SC_3564_2020_SC_29-Oct-2020.pdf">Order dated 29th October 2020</a>')
    got = I.issues_from_list(html, I.ENGLISH_LIST, "en")
    assert [x["url"] for x in got] == ["https://www.allahabadhighcourt.in/ILR/ilr-2026/Aug2026.pdf",
                                       "https://www.allahabadhighcourt.in/ILR/ilr-2026/Sep2026.pdf"]
    assert got[1]["year"] == 2026 and got[1]["month"] == 9 and got[1]["key"] == "en:Sep2026.pdf"


def test_judgments_are_read_from_their_printed_head(tmp_path):
    pdf = tmp_path / "Sep2026.pdf"
    # The index is on the first PDF page; printed page 1 is PDF page 2.
    make_pdf(str(pdf), [INDEX, FIRST, SECOND, THIRD])
    entries, stats = I.parse_issue(str(pdf), ISSUE)
    assert stats["starts"] == 2 and stats["found"] == 2
    first, second = entries
    assert first == {"title": "Aashi Bhardwaj Vs. Shri Akshay Kaushik", "page": 1, "pdf_page": 2,
                     "date": "2026-09-28", "bench": "Allahabad",
                     "case_no": "Transfer Application (Civil) No. 371 of 2023",
                     "judges": ["THE HON'BLE DR. YOGENDRA KUMAR SRIVASTAVA, J."],
                     "citation": "(2026) 9 ILRA 1"}
    # Babu Lal starts on printed page 2; the citation printed above it names page 3, so it is not used.
    assert second == {"title": "Babu Lal Vs. Shahabuddin & Ors", "page": 2, "pdf_page": 3,
                      "date": "2026-09-03", "bench": "Lucknow", "case_no": "Second Appeal No. 55 of 2001",
                      "judges": ["THE HON'BLE ABDUL MOIN, J."]}


def test_a_judgment_without_a_confirmed_title_is_left_out(tmp_path):
    pdf = tmp_path / "x.pdf"
    # Neither the index nor the following page's running header names "Someone Else".
    make_pdf(str(pdf), [INDEX, FIRST.replace("Aashi Bhardwaj", "Someone Else"), THIRD])
    entries, _ = I.parse_issue(str(pdf), ISSUE)
    assert entries == []


def test_title_from_running_header_when_the_issue_has_no_index(tmp_path):
    pdf = tmp_path / "x.pdf"
    make_pdf(str(pdf), [FIRST, SECOND, THIRD])
    entries, stats = I.parse_issue(str(pdf), ISSUE)
    assert stats["index_rows"] == 0
    assert [(e["title"], e["page"], e["pdf_page"]) for e in entries] == [
        ("Aashi Bhardwaj Vs. Shri Akshay Kaushik", 1, 1)]


def test_a_printed_citation_must_name_the_same_page(tmp_path):
    pdf = tmp_path / "x.pdf"
    make_pdf(str(pdf), [INDEX, FIRST.replace("(2026) 9 ILRA 1", "(2025) 9 ILRA 1"), SECOND, THIRD])
    entries, _ = I.parse_issue(str(pdf), ISSUE)
    assert entries[0]["page"] == 1 and "citation" not in entries[0]  # another year


def test_shifted_font_text_is_decoded():
    raw = ("1All]     Rajeev Kumar Singh V. State of U.P.        127 \n25,*,1$/ -85,6',&7,21\n"
           "'$7('\x1d $//$+$%$' \x15\x1b\x11\x14\x14\x11\x15\x13\x13\x13\n%()25(\n"
           "7+( +21\u2556%/( 9\x110\x11 6$+$,\x0f -\x11\n"
           "&LYLO 0LVF\x11 :ULW 3HWLWLRQ 1R\x11 \x15\x1a\x1c\x1a\x14 RI \x15\x13\x13\x13\n"
           "$PRO 6LQJK\n\u00bd3HWLWLRQHU\n9HUVXV\n6WDWH RI 8\x113\x11 DQG RWKHUV\n")
    text = I.unshift(raw)
    assert "ORIGINAL JURISDICTION\nDATED: ALLAHABAD 28.11.2000\nBEFORE\nTHE HON\u2019BLE V.M. SAHAI, J." in text
    d = I.block_details(text[I.START.search(text).start():])
    assert d["date"] == "2000-11-28" and d["case_no"] == "Civil Misc. Writ Petition No. 27971 of 2000"
    assert d["_parties"] == "Amol Singh Vs. State of U.P. and others"
    # Ordinary pages are left exactly as printed.
    assert I.unshift("BEFORE\nTHE HON'BLE A, J.") == "BEFORE\nTHE HON'BLE A, J."


def test_first_run_needs_explicit_permission(tmp_path, monkeypatch):
    monkeypatch.delenv("ILR_FIRST_RUN", raising=False)
    with pytest.raises(RuntimeError, match="previous ILR index missing"):
        I.main(str(tmp_path / "out"), str(tmp_path / "missing.json"))


def test_known_issues_are_kept_and_not_fetched_again(tmp_path, monkeypatch):
    listed = "".join(f'<a href="ilr-2020/Jan{2000 + n}.pdf">Jan</a>' for n in range(60))
    prev = {"issues": {"en:Jan2000.pdf": {"url": "https://www.allahabadhighcourt.in/ILR/ilr-2020/Jan2000.pdf",
                                          "status": "ok", "entries": [{"title": "A Vs. B", "page": 1}]}}}
    for n in range(1, 60):
        prev["issues"][f"en:Jan{2000 + n}.pdf"] = {
            "url": f"https://www.allahabadhighcourt.in/ILR/ilr-2020/Jan{2000 + n}.pdf", "status": "no_entries",
            "entries": []}
    (tmp_path / "prev.json").write_text(json.dumps(prev))
    fetched = []

    def fake_read(url, limit=0):
        fetched.append(url)
        return listed.encode() if url == I.ENGLISH_LIST else b'<a href="/ilr/pdf/ilr_hindi/jan2023_hindi.pdf">Jan</a>'
    monkeypatch.setattr(I, "read", fake_read)
    I.main(str(tmp_path / "out"), str(tmp_path / "prev.json"))
    out = json.loads((tmp_path / "out" / "ilr_allahabad.json").read_text())
    assert fetched == [I.ENGLISH_LIST, I.HINDI_LIST]
    assert out["issues"]["en:Jan2000.pdf"]["entries"] == [{"title": "A Vs. B", "page": 1}]
    assert out["issues"]["hi:jan2023_hindi.pdf"]["status"] == "listed"
    assert out["last_run"]["entries"] == 1 and out["last_run"]["pending"] == 0


def test_a_short_listing_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("ILR_FIRST_RUN", "1")
    monkeypatch.setattr(I, "read", lambda url, limit=0: b'<a href="ilr-2026/Sep2026.pdf">Sep</a>')
    with pytest.raises(RuntimeError, match="refusing to publish a short index"):
        I.main(str(tmp_path / "out"))


def test_unchanged_index_is_published_byte_for_byte(tmp_path, monkeypatch):
    listed = "".join(f'<a href="ilr-2020/Jan{2000 + n}.pdf">Jan</a>' for n in range(60))
    monkeypatch.setattr(I, "read", lambda url, limit=0: listed.encode() if url == I.ENGLISH_LIST
                        else b"" if url == I.HINDI_LIST else b"%PDF-1.4 x")
    monkeypatch.setattr(I, "parse_issue", lambda path, it: ([], {"pdf_pages": 1, "index_rows": 0, "starts": 0, "found": 0}))
    monkeypatch.setenv("ILR_FIRST_RUN", "1")
    I.main(str(tmp_path / "a"))
    monkeypatch.setattr(I.time, "strftime", lambda *a: "later")
    I.main(str(tmp_path / "b"), str(tmp_path / "a" / "ilr_allahabad.json"))
    assert (tmp_path / "a" / "ilr_allahabad.json").read_bytes() == (tmp_path / "b" / "ilr_allahabad.json").read_bytes()


def test_app_links_only_to_the_courts_own_ilr_pdfs():
    from pathlib import Path
    www = Path("android/app/src/main/assets/www")
    app = (www / "app.js").read_text()
    assert '<option value="ILRA">' in (www / "index.html").read_text()
    assert '"ilr_allahabad.json": "ilr-data"' in app
    assert r'const ILR_PDF=/^https:\/\/www\.allahabadhighcourt\.in\/ILR\/ilr-(?:19|20)\d{2}\/[A-Za-z0-9_-]+\.pdf$/;' in app
    assert 'if(iss.lang!=="en"||!ILR_PDF.test(iss.url||""))continue;' in app
    web = Path(".github/workflows/web-data.yml").read_text()
    assert '"ILR Allahabad index"' in web and "gh release download ilr-data -p ilr_allahabad.json -D web" in web


def test_a_run_where_every_issue_fails_is_not_published(tmp_path, monkeypatch):
    listed = "".join(f'<a href="ilr-2020/Jan{2000 + n}.pdf">Jan</a>' for n in range(60))

    def fake_read(url, limit=0):
        if url in (I.ENGLISH_LIST, I.HINDI_LIST):
            return listed.encode() if url == I.ENGLISH_LIST else b""
        raise OSError("site down")
    monkeypatch.setattr(I, "read", fake_read)
    monkeypatch.setenv("ILR_FIRST_RUN", "1")
    with pytest.raises(RuntimeError, match="refusing to publish"):
        I.main(str(tmp_path / "out"))
    assert not (tmp_path / "out" / "ilr_allahabad.json").exists()


def test_issue_pdfs_are_backed_up_unchanged(tmp_path, monkeypatch):
    listed = "".join(f'<a href="ilr-2020/Jan{2000 + n}.pdf">Jan</a>' for n in range(60))
    pdf = {f"https://www.allahabadhighcourt.in/ILR/ilr-2020/Jan{2000 + n}.pdf": b"%PDF-1.4 issue " + str(n).encode()
           for n in range(60)}
    pdf["https://www2.allahabadhighcourt.in/ilr/pdf/ilr_hindi/jan2023_hindi.pdf"] = b"%PDF-1.4 hindi"
    prev = {"issues": {"en:Jan2000.pdf": {"url": "https://www.allahabadhighcourt.in/ILR/ilr-2020/Jan2000.pdf",
                                          "status": "ok", "entries": [{"title": "A Vs. B", "page": 1}]}}}
    (tmp_path / "prev.json").write_text(json.dumps(prev))
    parsed = []

    def fake_read(url, limit=0):
        if url == I.ENGLISH_LIST:
            return listed.encode()
        if url == I.HINDI_LIST:
            return b'<a href="/ilr/pdf/ilr_hindi/jan2023_hindi.pdf">Jan</a>'
        return pdf[url]

    def fake_parse(path, it):
        parsed.append(it["key"])
        return [], {"found": 0}
    monkeypatch.setattr(I, "read", fake_read)
    monkeypatch.setattr(I, "parse_issue", fake_parse)
    monkeypatch.setenv("ILR_BACKUP_DIR", str(tmp_path / "pdfs"))
    I.main(str(tmp_path / "out"), str(tmp_path / "prev.json"))
    out = json.loads((tmp_path / "out" / "ilr_allahabad.json").read_text())
    old = out["issues"]["en:Jan2000.pdf"]
    assert old["entries"] == [{"title": "A Vs. B", "page": 1}] and "en:Jan2000.pdf" not in parsed
    for key, url in (("en:Jan2000.pdf", "https://www.allahabadhighcourt.in/ILR/ilr-2020/Jan2000.pdf"),
                     ("hi:jan2023_hindi.pdf", "https://www2.allahabadhighcourt.in/ilr/pdf/ilr_hindi/jan2023_hindi.pdf")):
        rec = out["issues"][key]
        assert rec["backup"] == I.BACKUP + rec["sha256"] + ".pdf"
        assert (tmp_path / "pdfs" / (rec["sha256"] + ".pdf")).read_bytes() == pdf[url]
    assert out["last_run"]["pending"] == 0 and len(list((tmp_path / "pdfs").iterdir())) == 61


def test_app_shows_a_backup_only_for_our_own_matching_copy():
    from pathlib import Path
    app = Path("android/app/src/main/assets/www/app.js").read_text()
    assert (r'const ILR_BACKUP=/^https:\/\/github\.com\/sunny1991-co\/court-judgments-app\/releases\/download\/ilr-pdfs\/[0-9a-f]{64}\.pdf$/;'
            in app)
    assert 'iss.backup.slice(-68,-4)===iss.sha256' in app
    wf = Path(".github/workflows/ilr-allahabad.yml").read_text()
    assert wf.index("gh release upload ilr-pdfs") < wf.index("gh release upload ilr-data")
