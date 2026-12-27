import pytest
import time

from pipeline import hc_pdf_archive as h

MP_COLS = ["citation", "case", "date", "pet", "res", "pet_adv", "res_adv", "pdf", "hi_pdf", "afr", "judge"]
MP_PDF = "https://mphc.gov.in/storage/upload/jabalpur/MPHCJB/2024/WA/680/WA_680_2024_FinalOrder_14-02-2025.pdf"
MP_HI = "https://mphc.gov.in/storage/upload/hindi/WA_680_2024_H.pdf"
RJ_HI = "https://hcraj.nic.in/jaipur/orders/2025/205200098042025_11_H.pdf"
UP = "https://indian-high-court-judgments.s3.ap-south-1.amazonaws.com/data/pdf/year=2024/court=9_13/bench=cisdb_16012018/UPHC016780772024_1_2024-12-24.pdf"


def mp_row(pdf, hi="", afr=0, date="2025-02-14"):
    return ["2025:MPHC-JBP:1", "WA 680/2024", date, "", "", "", "", pdf, hi, afr, ""]


def test_only_official_sources_are_allowed():
    assert h.allowed(MP_PDF) and h.allowed(RJ_HI) and h.allowed(UP)
    assert not h.allowed("http://mphc.gov.in/x.pdf")                      # not https
    assert not h.allowed(MP_PDF + "?a=1") and not h.allowed("https://evil.example/x.pdf")
    assert not h.allowed("https://hcraj.nic.in/jaipur/orders/2025/205200098042025_11.pdf")   # not a Hindi file
    assert not h.allowed(UP.replace("court=9_13", "court=8_9"))           # only the UP court from the bucket
    assert not h.allowed(UP.replace("cisdb_16012018", "other"))


def test_mp_takes_afr_and_every_hindi_translation():
    t = {"cols": MP_COLS, "rows": [mp_row(MP_PDF, afr=1), mp_row(MP_PDF.replace("680", "681"), MP_HI),
                                    mp_row(MP_PDF.replace("680", "682")), mp_row(MP_PDF.replace("680", "683"), afr=1, date="bad")]}
    got = dict(h.mp_candidates(t, hindi=True))
    assert got == {MP_PDF: {"court": "MP", "kind": "afr", "date": "2025-02-14"},
                   MP_HI: {"court": "MP", "kind": "hindi", "date": "2025-02-14"}}   # plain non-AFR English is skipped
    assert dict(h.mp_candidates(t)) == {MP_PDF: got[MP_PDF]}   # Hindi links 404 from GitHub (22-12-2026): off by default


def test_rj_and_up_candidates():
    rj = {"cols": ["case", "pet", "res", "date", "bench", "hi_pdf"],
          "rows": [["CW/1", "a", "b", "2026-12-11", "jaipur", RJ_HI], ["CW/2", "a", "b", "2026-12-11", "jaipur", "https://x.example/a.pdf"]]}
    assert dict(h.rj_candidates(rj)) == {RJ_HI: {"court": "RJ", "kind": "hindi", "date": "2026-12-11"}}
    up = {"cols": h.AFR_COLS, "rows": [["UPHC016780772024", "2024-12-24", "cisdb_16012018", "UPHC016780772024_1_2024-12-24.pdf", 2024],
                                        ["UPHC0", "2024-12-24", "cisdb_16012018", "../x.pdf", 2024]]}
    assert dict(h.up_candidates(up)) == {UP: {"court": "UP", "kind": "afr", "date": "2024-12-24"}}


def test_courts_take_turns_newest_first_and_failures_wait():
    p = {"m1": {"court": "MP", "date": "2025-01-01"}, "m2": {"court": "MP", "date": "2026-01-01"},
         "r1": {"court": "RJ", "date": "2024-01-01"}, "u1": {"court": "UP", "date": "2023-01-01"},
         "done": {"court": "MP", "date": "2026-02-01"}, "bad": {"court": "RJ", "date": "2026-02-01"}}
    now = 10**6
    jobs = h.select_jobs(p, {"done": {}}, {"bad": now - 10}, now)
    assert [u for u, _ in jobs] == ["m2", "r1", "u1", "m1"]
    assert "bad" in [u for u, _ in h.select_jobs(p, {}, {"bad": now - h.RETRY_AFTER}, now)]


def test_run_saves_keeps_old_entries_and_stops_at_cap(monkeypatch):
    state = {"entries": {"old": {"court": "MP", "kind": "afr", "date": "2020-01-01", "bytes": 10, "sha256": "x", "pages": 1, "url": "u"}},
             "failures": {}}
    pending = {MP_PDF: {"court": "MP", "kind": "afr", "date": "2025-02-14"},
               RJ_HI: {"court": "RJ", "kind": "hindi", "date": "2026-12-11"},
               UP: {"court": "UP", "kind": "afr", "date": "2024-12-24"}}

    def fetch(url):
        if url == RJ_HI:
            raise OSError("timeout")
        return b"%PDF-1.4 x %%EOF", 2
    monkeypatch.setattr(h, "fetch_pdf", fetch)
    saved = []
    last = h.run(state, pending, lambda raw: (saved.append(raw) or "ab" * 32, "https://github.com/r/releases/download/journal-pdfs-ab/x.pdf"),
                 1000, time.monotonic() + 60, workers=2)
    assert "old" in state["entries"] and MP_PDF in state["entries"] and UP in state["entries"]
    assert state["entries"][UP]["court"] == "UP" and state["entries"][UP]["pages"] == 2
    assert state["failures"] == {RJ_HI: 1000} and last["saved"] == 2 and last["deferred"] == 1 and last["pending"] == 1
    assert last["by_court"] == {"MP_afr": 2, "UP_afr": 1}

    monkeypatch.setattr(h, "MAX_BYTES", 10)                  # storage cap reached: nothing more is stored
    state2 = {"entries": dict(state["entries"]), "failures": {}}
    last2 = h.run(state2, {RJ_HI: pending[RJ_HI]}, lambda raw: ("cd" * 32, "u"), 10**6, time.monotonic() + 60)
    monkeypatch.setattr(h, "fetch_pdf", lambda url: (b"%PDF-1.4 x %%EOF", 1))
    last2 = h.run(state2, {RJ_HI: pending[RJ_HI]}, lambda raw: ("cd" * 32, "u"), 10**6, time.monotonic() + 60)
    assert last2["saved"] == 0 and RJ_HI not in state2["entries"]


class FakeGh:
    """Records gh calls; two release pages, one journal release with one asset."""
    def __init__(self):
        self.calls = []

    def __call__(self, *args, check=True):
        import json as j
        import types
        self.calls.append(args)
        out = ""
        if args[0] == "api" and "releases?per_page=100&page=1" in args[1]:
            out = j.dumps([{"tag_name": "journal-pdfs-" + h_digest_prefix, "id": 7,
                            "assets": [{"name": EXISTING + ".pdf", "size": len(EXISTING_RAW)}]}]
                          + [{"tag_name": "law-pdfs-1", "id": 8, "assets": []}] * 99)
        elif args[0] == "api" and "page=2" in args[1]:
            out = "[]"
        elif args[:3] == ("api", "-X", "POST") and args[3].startswith("repos/"):
            out = j.dumps({"id": 99})
        return types.SimpleNamespace(stdout=out)


import hashlib as _hl
EXISTING_RAW = b"%PDF-1.4 existing %%EOF"
EXISTING = _hl.sha256(EXISTING_RAW).hexdigest()
h_digest_prefix = EXISTING[:2]


def test_releases_listed_once_and_one_request_per_new_pdf(tmp_path):
    g = FakeGh()
    r = h.Releases("o/r", tmp_path, runner=g)
    assert len(g.calls) == 2                                     # release list: 2 pages, read once
    d, link = r.save(EXISTING_RAW)                               # already stored: no request
    assert d == EXISTING and link.endswith(f"/journal-pdfs-{EXISTING[:2]}/{EXISTING}.pdf") and len(g.calls) == 2
    new = b"%PDF-1.4 new one %%EOF"
    nd = _hl.sha256(new).hexdigest()
    r.save(new)
    ups = [c for c in g.calls if any("uploads.github.com" in str(x) for x in c)]
    assert len(ups) == 1 and f"assets?name={nd}.pdf" in ups[0][-1]
    assert len(g.calls) == 3 + (0 if nd[:2] == EXISTING[:2] else 1)   # a missing release is created once
    r.save(new)                                                  # same bytes again: nothing more
    assert len([c for c in g.calls if any("uploads.github.com" in str(x) for x in c)]) == 1
    assert not list(tmp_path.iterdir())                          # temporary files removed


def test_run_respects_save_budget_and_stops_on_github_errors(monkeypatch):
    monkeypatch.setattr(h, "fetch_pdf", lambda url: (b"%PDF-1.4 x %%EOF", 1))
    pending = {f"https://hcraj.nic.in/jaipur/orders/2025/2052000984{i:04d}_1_H.pdf": {"court": "RJ", "kind": "hindi", "date": "2026-01-01"}
               for i in range(30)}
    st = {"entries": {}, "failures": {}}
    last = h.run(st, pending, lambda raw: ("ab" * 32, "u"), 10**6, time.monotonic() + 60, workers=2, max_saves=5)
    assert last["saved"] == 5 and len(st["entries"]) == 5

    def boom(raw):
        raise RuntimeError("API rate limit exceeded")
    st2 = {"entries": {}, "failures": {}}
    last2 = h.run(st2, pending, boom, 10**6, time.monotonic() + 60, workers=2)
    assert last2["saved"] == 0 and last2["attempted"] == h.STOP_AFTER_STORE_ERRORS
    assert st2["failures"] == {}                                 # GitHub errors do not mark the court's PDF as failed


def test_source_that_stops_answering_is_skipped_not_marked_failed(monkeypatch):
    mp = {f"https://mphc.gov.in/storage/upload/jabalpur/MPHCJB/2024/WA/{i}/WA_{i}_2024_FinalOrder_14-02-2025.pdf":
          {"court": "MP", "kind": "afr", "date": f"2025-02-{10 + i % 9:02d}"} for i in range(40)}
    rj = {f"https://hcraj.nic.in/jaipur/orders/2025/2052000984{i:04d}_1_H.pdf": {"court": "RJ", "kind": "hindi", "date": "2026-01-01"}
          for i in range(20)}
    calls = []

    def fetch(url):
        calls.append(url)
        if "mphc" in url:
            raise OSError("timed out")
        return b"%PDF-1.4 x %%EOF", 1
    monkeypatch.setattr(h, "fetch_pdf", fetch)
    st = {"entries": {}, "failures": {}}
    last = h.run(st, {**mp, **rj}, lambda raw: ("ab" * 32, "u"), 10**6, time.monotonic() + 60, workers=1)
    assert last["sources_down"] == ["mphc.gov.in"] and len(st["entries"]) == 20       # Rajasthan still saved
    assert len(st["failures"]) == h.HOST_DOWN_AFTER - 1                                 # the rest stay ready for tomorrow's runs
    assert sum(1 for u in calls if "mphc" in u) <= h.HOST_DOWN_AFTER + 4                # at most one batch after it went quiet


def test_missing_index_is_not_replaced_by_an_empty_one(monkeypatch, tmp_path):
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.delenv("HC_ARCHIVE_FIRST_RUN", raising=False)
    monkeypatch.setattr(h, "inventory", lambda repo: {"manifest.json": ("u", 1, "", 1)})
    with pytest.raises(RuntimeError, match="missing from data-latest"):
        h.main(tmp_path)


def test_mp_afr_is_taken_from_the_ecourts_copy_only_when_certain():
    from pipeline import hc_pdf_archive as H
    src = "https://mphc.gov.in/storage/upload/indore/MPHCIND/1997/CRA/1299/CRA_1299_1997_FinalOrder_22-Jan-2013.pdf"
    other = "https://mphc.gov.in/storage/upload/jabalpur/MPHCJB/2020/WA/270/WA_270_2020_FinalOrder_19-09-2024_digi.pdf"
    two = "https://mphc.gov.in/storage/upload/jabalpur/MPHCJB/2011/WP/5/WP_5_2011_FinalOrder_20-Dec-2014.pdf"
    cols = ["citation", "case", "date", "pet", "res", "pet_adv", "res_adv", "pdf", "hi_pdf", "afr", "judge"]
    mp = {"cols": cols, "rows": [
        ["", "CRA 1299/1997", "2013-01-22", "", "", "", "", src, "", 1, ""],
        ["", "WA 270/2020", "2024-09-19", "", "", "", "", other, "", 1, ""],      # no eCourts order that day
        ["", "WP 5/2011", "2014-12-20", "", "", "", "", two, "", 1, ""],          # two orders that day: unsure
        ["", "CRA 1/2013", "2013-01-22", "", "", "", "", src.replace("1299", "1"), "", 0, ""]]}  # not AFR
    ec = {"cols": H.EC_COLS, "rows": [
        ["CRA/1299/1997 of DILIP Vs STATE", "", "MPHC020122271997", "2013-01-22", "", "", "mphc_db_ind",
         "MPHC020122271997_1_2013-01-22.pdf", 2013, ""],
        ["WA/270/2020 of X Vs Y", "", "MPHC010000012020", "2024-09-18", "", "", "mphc_db_jbp",
         "MPHC010000012020_1_2024-09-18.pdf", 2024, ""],
        ["WP/5/2011 of A Vs B", "", "MPHC010000052011", "2014-12-20", "", "", "mphc_db_jbp",
         "MPHC010000052011_1_2014-12-20.pdf", 2014, ""],
        ["WP/5/2011 of A Vs B", "", "MPHC010000052011", "2014-12-20", "", "", "mphc_db_jbp",
         "MPHC010000052011_2_2014-12-20.pdf", 2014, ""],
        ["CRA/1/2013 of bad Vs bench", "", "MPHC0", "2013-01-22", "", "", "evil", "x.pdf", 2013, ""]]}
    assets = {"hc_23_23_2013_1.json.gz": ec, "mphc_cit_2013.json.gz": mp}
    pending = H.gather(lambda n: assets[n], assets)
    eco = "https://indian-high-court-judgments.s3.ap-south-1.amazonaws.com/data/pdf/year=2013/court=23_23/bench=mphc_db_ind/MPHC020122271997_1_2013-01-22.pdf"
    assert pending[eco] == {"court": "MP", "kind": "afr", "date": "2013-01-22", "for": src}
    assert src not in pending                      # kept once, from eCourts
    assert other in pending and two in pending     # no certain eCourts order: the court's own link
    assert len(pending) == 3
    assert not H.allowed(eco.replace("mphc_db_ind", "evil"))
    assert not H.allowed(eco.replace("MPHC020122271997_1", "../x"))
    assert H.order_date(other) == "2024-09-19" and H.order_date(src) == "2013-01-22"


def test_app_offers_the_ecourts_backup_on_the_mphc_card():
    from pathlib import Path
    app = Path("android/app/src/main/assets/www/app.js").read_text()
    assert 'typeof e.for === "string" && /^https:\\/\\/mphc\\.gov\\.in\\//.test(e.for) && !m.has(e.for)' in app


def test_mp_copy_is_matched_on_the_date_in_the_pdf_name():
    from pipeline import hc_pdf_archive as H
    src = "https://mphc.gov.in/storage/upload/indore/MPHCIND/2013/WP/5607/WP_5607_2013_FinalOrder_15-12-2026.pdf"
    cols = ["citation", "case", "date", "pet", "res", "pet_adv", "res_adv", "pdf", "hi_pdf", "afr", "judge"]
    mp = {"cols": cols, "rows": [["", "WP 5607/2013", "2026-12-15", "", "", "", "", src, "", 1, ""]]}
    # Real case (27-12-2026): the row's date is 2026-12-15 but its PDF is the 2023 order.
    ec = {"cols": H.EC_COLS, "rows": [["WP/5607/2013 of X Vs Y", "", "MPHC020130762013", "2026-12-15", "", "",
                                       "mphc_db_ind", "MPHC020130762013_1_2023-06-12.pdf", 2026, ""]]}
    assets = {"hc_23_23_2026_1.json.gz": ec, "mphc_cit_2026.json.gz": mp}
    assert H.gather(lambda n: assets[n], assets) == {src: {"court": "MP", "kind": "afr", "date": "2026-12-15"}}
    wrong = "https://indian-high-court-judgments.s3.ap-south-1.amazonaws.com/data/pdf/year=2026/court=23_23/bench=mphc_db_ind/MPHC020130762013_1_2023-06-12.pdf"
    assert H.wrong_copy(wrong, {"for": src, "date": "2026-12-15"})
    assert not H.wrong_copy(wrong, {"for": src, "date": "2023-06-12"}) and not H.wrong_copy(wrong, {"date": "x"})
