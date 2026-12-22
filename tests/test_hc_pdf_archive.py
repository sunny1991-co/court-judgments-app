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
