import gzip
import hashlib
import json

import fitz
import pytest

from pipeline import mp_patrika as P


def test_laws_take_only_full_names_or_fixed_short_names():
    t = ("under Section 482 of Cr.P.C. and Sections 302, 307 and 34 of IPC; Section 438 of the Code of Criminal "
         "Procedure, 1973 and Article 226 of the Constitution of India; Section 3 of the Act; u/s 138 of N.I. Act; "
         "Section 11(6) of the Arbitration and Conciliation Act, 1996; Section 4 of the said Act; "
         "Section 2 of the Code of Criminal Procedure, 1898; Section 13 of the Hindu Marriage Act and "
         "Section 16 of the Hindu Marriage Act, 1955")
    got = dict((n, s) for n, s in P.laws(t))
    assert got == {"CrPC": ["438", "482"], "IPC": ["302", "307", "34"], "Constitution of India": ["226"],
                   "NI Act": ["138"], "Arbitration and Conciliation Act, 1996": ["11(6)"],
                   "Code of Criminal Procedure, 1898": ["2"], "Hindu Marriage Act, 1955": ["16", "13"]}


def test_cites_are_exact_and_skip_the_judgments_own_citation():
    t = ("relied on (2004)12 SCC 360 and (2004) 12 SCC 360, AIR 1961 SC 564, 2024 INSC 435, "
         "2025 SCC OnLine MP 977, 2019 (3) MPLJ 309, 2023: MPHC-JBP :1234 and this is 2026:MPHC-IND:35074")
    assert P.cites(t, "2026:MPHC-IND:35074") == ["(2004) 12 SCC 360", "AIR 1961 SC 564", "2024 INSC 435",
                                                "2025 SCC OnLine MP 977", "2019 (3) MPLJ 309", "2023:MPHC-JBP:1234"]


def pdf_bytes(text):
    doc = fitz.open()
    doc.new_page().insert_textbox(fitz.Rect(40, 40, 560, 800), text, fontsize=9)
    return doc.tobytes()


def setup(tmp_path, n=1200):
    cols = ["citation", "case", "date", "pet", "res", "pet_adv", "res_adv", "pdf", "hi_pdf", "afr", "judge"]
    pdf = lambda i: f"https://mphc.gov.in/storage/upload/jabalpur/MPHCJB/2020/WP/{i}/WP_{i}_2020_FinalOrder_01-02-2026.pdf"
    rows = [[f"2026:MPHC-JBP:{i}", f"WP {i}/2020", "2026-02-01", f"P{i}", f"R{i}", "", "", pdf(i), "", 1, "J"]
            for i in range(n)]
    data = tmp_path / "data"
    data.mkdir()
    (data / "mphc_cit_2026.json.gz").write_bytes(gzip.compress(json.dumps({"cols": cols, "rows": rows}).encode()))
    raws = {}
    entries = {}
    for i in range(3):
        raw = pdf_bytes(f"Order in WP {i}/2020. " * 8 + "Section 482 of Cr.P.C. relied on (2017) 9 SCC 1.")
        sha = hashlib.sha256(raw).hexdigest()
        url = f"https://github.com/sunny1991-co/court-judgments-app/releases/download/journal-pdfs-{sha[:2]}/{sha}.pdf"
        raws[url] = raw
        if i == 1:   # kept from the eCourts copy
            entries["https://indian-high-court-judgments.s3.ap-south-1.amazonaws.com/data/pdf/year=2026/court=23_23/"
                    "bench=mphc_db_jbp/MPHC010000012020_1_2026-02-01.pdf"] = {
                "court": "MP", "kind": "afr", "date": "2026-02-01", "sha256": sha, "url": url, "for": pdf(i)}
        else:
            entries[pdf(i)] = {"court": "MP", "kind": "afr", "sha256": sha, "url": url}
    entries["https://evil.example/x.pdf"] = {"court": "MP", "kind": "afr", "sha256": "0" * 64,
                                             "url": "https://evil.example/x.pdf", "for": pdf(5)}
    (data / "hc_pdf_archive.json.gz").write_bytes(gzip.compress(json.dumps({"entries": entries}).encode()))
    return data, raws


def test_builds_from_our_backups_only_and_keeps_rows(tmp_path, monkeypatch):
    data, raws = setup(tmp_path)
    fetched = []

    def fetcher(url, sha):
        fetched.append(url)
        return raws[url]
    monkeypatch.setenv("PATRIKA_FIRST_RUN", "1")
    out = P.main(str(tmp_path / "o1"), str(data), None, fetcher=fetcher)
    assert len(out["rows"]) == 3 and out["pending"] == 1197 and len(fetched) == 3
    r = dict(zip(P.COLS, out["rows"][0]))
    assert r["acts"] == [["CrPC", ["482"]]] and r["cites"] == ["(2017) 9 SCC 1"]
    assert {x[P.COLS.index("case")] for x in out["rows"]} == {"WP 0/2020", "WP 1/2020", "WP 2/2020"}
    # Second run: nothing new to read, same bytes published.
    monkeypatch.delenv("PATRIKA_FIRST_RUN")
    prev = tmp_path / "o1" / P.OUT
    again = P.main(str(tmp_path / "o2"), str(data), str(prev), fetcher=lambda u, s: pytest.fail("read again"))
    assert again["rows"] == out["rows"] and (tmp_path / "o2" / P.OUT).read_bytes() == prev.read_bytes()


def test_needs_previous_unless_first_run(tmp_path, monkeypatch):
    data, _ = setup(tmp_path)
    monkeypatch.delenv("PATRIKA_FIRST_RUN", raising=False)
    with pytest.raises(RuntimeError):
        P.main(str(tmp_path / "o"), str(data), str(tmp_path / "missing.gz"))


def test_fetch_refuses_other_links_and_wrong_bytes():
    with pytest.raises(ValueError):
        P.fetch("https://evil.example/" + "a" * 64 + ".pdf", "a" * 64)
    url = "https://github.com/sunny1991-co/court-judgments-app/releases/download/journal-pdfs-aa/" + "a" * 64 + ".pdf"
    with pytest.raises(ValueError):
        P.fetch(url, "b" * 64)


def test_unreadable_backups_are_not_published(tmp_path, monkeypatch):
    data, _ = setup(tmp_path)
    monkeypatch.setenv("PATRIKA_FIRST_RUN", "1")

    def broken(url, sha):
        raise OSError("down")
    out = P.main(str(tmp_path / "o"), str(data), None, fetcher=broken)   # nothing read, nothing lost
    assert out["rows"] == []


def test_app_patrika_links_are_restricted():
    from pathlib import Path
    app = Path("android/app/src/main/assets/www/app.js").read_text()
    assert r'const PATRIKA_PDF=/^https:\/\/mphc\.gov\.in\/(?:storage\/upload|upload)\/[^?#\s]+\.pdf$/;' in app
    assert 'PATRIKA_BACKUP.test(r.backup||"")' in app and '"mp_patrika.json.gz": "patrika-data"' in app
    assert '<option value="PATRIKA">' in Path("android/app/src/main/assets/www/index.html").read_text()


def test_app_patrika_search_handles_hindi_and_whole_citations():
    from pathlib import Path
    app = Path("android/app/src/main/assets/www/app.js").read_text()
    assert 'q.replace(/धारा|दफ़ा|दफा/g," section ")' in app
    assert "patrikaCite(x.r.citation)===cq||(x.r.cites||[]).some(c=>patrikaCite(c)===cq)" in app


def test_wrongly_matched_copy_is_not_used_and_own_pdf_wins():
    src = "https://mphc.gov.in/storage/upload/indore/MPHCIND/2013/WP/5607/WP_5607_2013_FinalOrder_15-12-2026.pdf"
    b = lambda c: f"https://github.com/sunny1991-co/court-judgments-app/releases/download/journal-pdfs-{c * 2}/{c * 64}.pdf"
    ec = "https://indian-high-court-judgments.s3.ap-south-1.amazonaws.com/data/pdf/year=2026/court=23_23/bench=mphc_db_ind/"
    arch = {"entries": {
        ec + "MPHC020130762013_1_2023-06-12.pdf": {"court": "MP", "kind": "afr", "date": "2026-12-15", "for": src, "url": b("a")}}}
    assert P.backups(arch) == {}
    arch["entries"][ec + "MPHC020130762013_2_2026-12-15.pdf"] = {"court": "MP", "kind": "afr", "date": "2026-12-15",
                                                                 "for": src, "url": b("b")}
    assert P.backups(arch)[src]["url"] == b("b")
    arch["entries"][src] = {"court": "MP", "kind": "afr", "url": b("c")}
    assert P.backups(arch)[src]["url"] == b("c")


# Sentences as printed in real judgments of our backups (28-12-2026 sample of 1,800).
TREAT_MARKED = [
    ("To that extent, the law laid down in Re: Vinay Chandra Mishra, (1995) 2 SCC 584 is not good law and we "
     "overrule it.", "(1995) 2 SCC 584", "not_good_law"),
    ("State of Maharashtra, (2011) 1 SCC 694 (and other similar judgments) that no restrictive conditions at all "
     "can be imposed, while granting anticipatory bail are hereby overruled.", "(2011) 1 SCC 694", "overruled"),
    ("State of West Bengal and Ors. (2009) 9 SCC 129 also stand overruled.", "(2009) 9 SCC 129", "overruled"),
    ("Case [AIR 2011 MP 205] is overruled.", "AIR 2011 MP 205", "overruled"),
    ("M.P. SEB, (2011) 13 SCC 261 : (2012) 3 SCC (Civ) 468] was per incuriam.", "(2011) 13 SCC 261", "per_incuriam"),
]
TREAT_NOT_MARKED = [
    "Chhabi Nath [(2015) 5 SCC 423] had only partly overruled Surya Dev Rai in terms below.",          # it overruled
    "The decision which has been overruled by the High Court was affirmed by this court in Diploma Engineers "
    "Sangh V. State of U.P [(2007) 13 SCC 300].",                                                       # affirmed
    "Shantilal Mangaldas, (1969) 1 SCC 509 : AIR 1969 SC 634] had not been overruled.",                # negation
    "but it would not be a reason to say that the (2003) 5 SCC 448 decision was rendered per incuriam.",
    "Balleshwar Greens (P) Ltd., (2015) 10 SCC 94 has already considered both of these judgments and while "
    "explaining Navalkha it held that Divya is not a good law.",                                       # another one
    "(2014) 16 SCC 623 observed that the discipline demanded by a precedent or the per incuriam rule is of great "
    "importance.",                                                                                      # the doctrine
    "Mar Poulose Athanasius, AIR 1954 SC 526 to mean a reason. A repetition of old and overruled argument is not "
    "enough.",
    "NEUTRAL CITATION NO. 2024:MPHC-JBP:56995 the view is overruled.",                                  # page header
]


def test_treatments_only_when_the_courts_words_follow_the_citation():
    for text, cite, kind in TREAT_MARKED:
        t = P.treatments(text)
        assert [x[:2] for x in t] == [[cite, kind]], text
        assert t[0][2] in P.tidy(text) and len(t[0][2]) <= 361
    for text in TREAT_NOT_MARKED:
        assert P.treatments(text) == [], text
    assert P.treatments("Case [AIR 2011 MP 205] is overruled.", own="AIR 2011 MP 205") == []


def test_old_rows_get_treat_by_one_more_reading(tmp_path, monkeypatch):
    data, raws = setup(tmp_path)
    monkeypatch.setenv("PATRIKA_FIRST_RUN", "1")
    out = P.main(str(tmp_path / "o1"), str(data), None, fetcher=lambda u, s: raws[u])
    old = dict(out, cols=P.COLS[:-1], rows=[r[:-1] for r in out["rows"]])         # a file from before "treat"
    prev = tmp_path / "old.gz"
    prev.write_bytes(gzip.compress(json.dumps(old).encode()))
    monkeypatch.delenv("PATRIKA_FIRST_RUN")
    read = []
    again = P.main(str(tmp_path / "o2"), str(data), str(prev), fetcher=lambda u, s: read.append(u) or raws[u])
    assert len(read) == 3 and again["cols"] == P.COLS and again["rows"] == out["rows"]
    assert all(r[P.COLS.index("treat")] == [] for r in again["rows"])
    bad = dict(old, cols=["x"] + P.COLS[1:-1])
    prev.write_bytes(gzip.compress(json.dumps(bad).encode()))
    with pytest.raises(ValueError):
        P.main(str(tmp_path / "o3"), str(data), str(prev))


def test_app_shows_the_courts_own_words_about_a_citation():
    from pathlib import Path
    app = Path("android/app/src/main/assets/www/app.js").read_text()
    assert 'TREAT_LABEL={overruled:"Overruled (पलटा गया)"' in app
    assert "ये अदालत के अपने शब्द हैं; किस फ़ैसले के बारे में कहा गया, वाक्य पढ़कर और मूल PDF से पुष्टि करें।" in app
    assert "esc(t.words)" in app and "esc(t[2])" in app             # shown escaped, never as HTML
