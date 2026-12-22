import datetime as dt
import gzip
import json

import pytest

from pipeline import mphc_citations as mc

# Shapes copied from real mphc.gov.in responses (probe run, 13 Dec 2026).
CIT = {"case_type": "WP", "case_no_part": "03891", "case_year_part": "2011", "pet_name": "PREM NARAYAN SWARNAKAR",
       "res_name": "CHAIRMAN-CUM-MANAGING DIRECTOR", "citation_no": "2026:MPHC-JBP:98069", "disp_dt": "10-12-2026",
       "order_date": "10 Dec 2026",
       "pdf_url": "https://mphc.gov.in/storage/upload/jabalpur/MPHCJB/2011/WP/3891/WP_3891_2011_FinalOrder_10-12-2026_digi.pdf",
       "pet_adv": "MENON ASSOCIATES, RAHUL CHOUBEY", "res_adv": "ANOP NAIR,P.SHANKARAN"}
AFR = {"pet": "SURESH  S/O HAKRU", "res": "UNION OF INDIA", "pet_adv": "A", "res_adv": "B",
       "url": "https://mphc.gov.in/storage/upload/indore/MPHCIND/2026/WP/40230/WP_40230_2026_FinalOrder_11-12-2026.pdf",
       "orderdate": "11 Dec 2026", "branch": "Bench Indore", "judge": "HON\\'BLE SHRI JUSTICE SUBODH ABHYANKAR",
       "case_number": "WP/40230/2026"}
HINDI = {"establishment": "Principal Seat Jabalpur", "judge_name": "HON'BLE SHRI JUSTICE DWARKA DHISH BANSAL",
         "case_type": "CRR", "case_no": "00850", "case_year": "2026", "order_date": "04-05-2026",
         "pdf_url": "https://mphc.gov.in/order_translated/1/2026/CRR/850/CRR_850_2026_Order_04-May-2026.pdf",
         "eng_pdf_url": "https://mphc.gov.in/storage/upload/jabalpur/MPHCJB/2026/CRR/850/CRR_850_2026_FinalOrder_04-05-2026.pdf"}


def test_citation_row_parses_real_record():
    r = mc.citation_row(CIT)
    assert r["citation"] == "2026:MPHC-JBP:98069" and r["case"] == "WP 3891/2011" and r["date"] == "2026-12-10"
    assert r["pdf"].startswith("https://mphc.gov.in/storage/upload/") and r["afr"] == 0


@pytest.mark.parametrize("field,value", [
    ("citation_no", "2026:MPHC-XYZ:1"), ("citation_no", "2026:MPHC-JBP:"), ("citation_no", "MPHC-JBP:98069"),
    ("pdf_url", "http://mphc.gov.in/a.pdf"), ("pdf_url", "https://mphc.gov.in.evil.example/a.pdf"),
    ("pdf_url", "https://mphc.gov.in/a.html"), ("pdf_url", "https://mphc.gov.in/../x.pdf?x=1"),
    ("disp_dt", "31-02-2026"), ("case_year_part", "11"), ("citation_no", "2019:MPHC-JBP:5"),
])
def test_citation_row_rejects_bad_data(field, value):
    bad = dict(CIT, **{field: value})
    if field == "disp_dt":
        bad["order_date"] = ""
    assert mc.citation_row(bad) is None


def test_afr_row_and_judge_unescape():
    a = mc.afr_row(AFR)
    assert a["case"] == "WP 40230/2026" and a["date"] == "2026-12-11" and a["afr"] == 1
    assert a["judge"] == "HON'BLE SHRI JUSTICE SUBODH ABHYANKAR" and a["pet"] == "SURESH S/O HAKRU"


class FakeSrc:
    def __init__(self, pages):
        self.pages, self.calls = pages, 0

    def get(self, path, **p):
        self.calls += 1
        k = (path, p.get("citation_date") or p.get("from_date"), p.get("page", 1))
        v = self.pages.get(k)
        if isinstance(v, Exception):
            raise v
        if v is None:
            if path == "/judgements-afr-between-dates":
                return {"data": []}
            return {"success": True, "result": [], "data": [], "meta": {"total": 0, "has_more": False}}
        return v


def cit(n, day="10-12-2026"):
    return dict(CIT, citation_no=f"2026:MPHC-JBP:{n}", disp_dt=day,
                pdf_url=f"https://mphc.gov.in/storage/upload/jabalpur/MPHCJB/2026/WP/{n}/WP_{n}_2026_FinalOrder_x.pdf",
                case_no_part=str(n), case_year_part="2026")


def test_read_day_pages_and_validates():
    src = FakeSrc({
        ("/search-citation-datewise", "2026-12-10", 1): {"success": True, "result": [cit(1), cit(2)],
                                                         "meta": {"total": 3, "has_more": True, "last_page": 2}},
        ("/search-citation-datewise", "2026-12-10", 2): {"success": True, "result": [cit(3)],
                                                         "meta": {"total": 3, "has_more": False, "last_page": 2}},
    })
    good, total, listed = mc.read_day(src, "2026-12-10")
    assert [r["citation"] for r in good] == ["2026:MPHC-JBP:1", "2026:MPHC-JBP:2", "2026:MPHC-JBP:3"]
    assert total == listed == 3


def test_run_merges_afr_hindi_and_keeps_rows_when_a_day_fails(tmp_path):
    today = dt.date(2026, 12, 13)
    eng = HINDI["eng_pdf_url"]
    pages = {
        ("/search-citation-datewise", "2026-12-10", 1): {"success": True, "meta": {"total": 2, "has_more": False},
            "result": [cit(1), dict(CIT, citation_no="2026:MPHC-JBP:7", pdf_url=eng.replace(".pdf", "_digi.pdf"),
                                    case_type="CRR", case_no_part="850", case_year_part="2026", disp_dt="04-05-2026")]},
        ("/search-citation-datewise", "2026-12-11", 1): RuntimeError("timeout"),
        ("/judgements-afr-between-dates", "2026-01-01", 1): {"data": [AFR, dict(AFR, url=cit(1)["pdf_url"],
                                                              case_number="WP/1/2026", orderdate="10 Dec 2026")]},
        ("/datewise-judgement-search", "2026-12-01", 1): {"success": True, "data": [HINDI], "meta": {"has_more": False}},
    }
    prev = mc.Archive([mc.citation_row(cit(9, "11-12-2026"))])
    report = mc.run(FakeSrc(pages), prev, today, budget=1e9)
    rows = prev.rows
    assert "2026:MPHC-JBP:9|WP 9/2026" in rows                          # failed day kept its old row
    assert "2026-12-11" not in prev.state["days"]
    assert prev.state["days"]["2026-12-10"]["complete"] is True
    assert rows["2026:MPHC-JBP:1|WP 1/2026"]["afr"] == 1                # AFR matched by PDF
    assert rows["2026:MPHC-JBP:7|CRR 850/2026"]["hi_pdf"] == HINDI["pdf_url"]  # Hindi matched despite _digi suffix
    assert any(k.startswith("pdf:") and r["afr"] for k, r in rows.items())  # AFR without citation kept
    assert report["error_count"] == 1
    idx = mc.save(prev, tmp_path)
    data = json.load(gzip.open(tmp_path / "mphc_cit_2026.json.gz"))
    assert data["cols"] == mc.COLS and idx["years"]["2026"]["hindi"] == 1 and idx["years"]["2026"]["afr"] >= 2
    again = mc.load(tmp_path)                                # round trip keeps everything
    assert set(again.rows) == set(rows) and again.state["days"].keys() == prev.state["days"].keys()


def test_citation_row_replaces_afr_only_twin():
    a = mc.Archive()
    afr = mc.afr_row(dict(AFR, url=CIT["pdf_url"].replace("_digi", ""), case_number="WP/3891/2011", orderdate="10 Dec 2026"))
    a.mark_afr(afr)
    a.put(mc.citation_row(CIT))
    assert list(a.rows) == ["2026:MPHC-JBP:98069|WP 3891/2011"] and a.rows["2026:MPHC-JBP:98069|WP 3891/2011"]["afr"] == 1


def test_plan_days_recent_first_then_unread_backfill():
    today = dt.date(2026, 12, 13)
    st = {"days": {"2026-11-01": {"complete": True, "checked": "2026-12-01"},
                   "2026-11-02": {"complete": False, "checked": "2026-12-01"},
                   "2026-11-20": {"complete": True, "checked": "2026-11-21"}}}  # read too soon -> again
    plan = mc.plan_days(st, today)
    assert plan[:2] == ["2026-12-13", "2026-12-12"] and len(set(plan)) == len(plan)
    assert "2026-11-01" not in plan and "2026-11-02" in plan and "2026-11-20" in plan
    assert plan[-1] == "2020-01-01"


def test_read_day_stops_before_next_page_when_budget_expires():
    class Clock:
        def __init__(self): self.value = 0
        def __call__(self):
            self.value += 1
            return self.value

    src = FakeSrc({
        ("/search-citation-datewise", "2026-12-10", 1): {
            "success": True, "result": [cit(1)], "meta": {"total": 2, "has_more": True, "last_page": 2}},
        ("/search-citation-datewise", "2026-12-10", 2): {
            "success": True, "result": [cit(2)], "meta": {"total": 2, "has_more": False, "last_page": 2}},
    })
    with pytest.raises(TimeoutError, match="budget"):
        mc.read_day(src, "2026-12-10", deadline=3, clock=Clock())
    assert src.calls == 1


def test_read_hindi_stops_before_next_page_when_budget_expires():
    class Clock:
        def __init__(self): self.value = 0
        def __call__(self):
            self.value += 1
            return self.value

    src = FakeSrc({
        ("/datewise-judgement-search", "2026-12-01", 1): {
            "success": True, "data": [], "meta": {"has_more": True}},
        ("/datewise-judgement-search", "2026-12-01", 2): {
            "success": True, "data": [], "meta": {"has_more": False}},
    })
    with pytest.raises(TimeoutError, match="budget"):
        mc.read_hindi(src, "2026-12-01", "2026-12-31", deadline=3, clock=Clock())
    assert src.calls == 1


def test_run_budget_expiring_mid_day_keeps_previous_rows():
    today = dt.date(2026, 12, 13)
    old = mc.citation_row(cit(9, "13-12-2026"))
    archive = mc.Archive([old])

    class Clock:
        def __init__(self): self.value = 0
        def __call__(self):
            self.value += 1
            return self.value

    src = FakeSrc({
        ("/search-citation-datewise", today.isoformat(), 1): {
            "success": True, "result": [cit(10, "13-12-2026")],
            "meta": {"total": 2, "has_more": True, "last_page": 2}},
    })
    report = mc.run(src, archive, today, budget=3, clock=Clock())
    assert report["days_read"] == 0
    assert src.calls == 1
    assert "2026:MPHC-JBP:9|WP 9/2026" in archive.rows
    assert not any(k.startswith("2026:MPHC-JBP:10|") for k in archive.rows)
    assert today.isoformat() not in archive.state["days"]


def test_budget_stops_early():
    ticks = iter(range(0, 10_000, 100))
    a = mc.Archive()
    report = mc.run(FakeSrc({}), a, dt.date(2026, 12, 13), budget=250, clock=lambda: next(ticks))
    assert report["days_read"] <= 3


def test_connected_cases_under_one_citation_are_all_kept():
    a = mc.Archive()
    a.put(mc.citation_row(CIT))
    a.put(mc.citation_row(dict(CIT, case_no_part="03892",
          pdf_url=CIT["pdf_url"].replace("3891/WP_3891", "3892/WP_3892"))))
    assert len(a.rows) == 2


def test_recent_work_comes_before_backfill():
    calls = []
    class Src(FakeSrc):
        def get(self, path, **p):
            calls.append(path)
            return super().get(path, **p)
    mc.run(Src({}), mc.Archive(), dt.date(2026, 12, 13), budget=1e9)
    first_afr = calls.index("/judgements-afr-between-dates")
    assert calls[:mc.RECENT_DAYS] == ["/search-citation-datewise"] * mc.RECENT_DAYS
    assert first_afr == mc.RECENT_DAYS and calls[first_afr + 1] == "/datewise-judgement-search"


def test_cross_year_citation_copied_to_its_year_file_and_merged_on_reload(tmp_path):
    # Real case: 2026:MPHC-IND:9 was listed on 2025-12-31.
    late = mc.citation_row(dict(CIT, citation_no="2026:MPHC-IND:9", disp_dt="31-12-2025"))
    same = mc.citation_row(dict(CIT, citation_no="2026:MPHC-JBP:5", case_no_part="5", disp_dt="02-01-2026",
                                pdf_url=CIT["pdf_url"].replace("3891", "5")))
    arc = mc.Archive([late, same])
    idx = mc.save(arc, tmp_path)
    y25 = json.load(gzip.open(tmp_path / "mphc_cit_2025.json.gz"))["rows"]
    y26 = json.load(gzip.open(tmp_path / "mphc_cit_2026.json.gz"))["rows"]
    assert [r[0] for r in y25] == ["2026:MPHC-IND:9"]
    assert sorted(r[0] for r in y26) == ["2026:MPHC-IND:9", "2026:MPHC-JBP:5"]
    assert idx["years"]["2025"]["copies"] == 0 and idx["years"]["2026"]["copies"] == 1
    again = mc.load(tmp_path)
    assert len(again.rows) == 2                                # the copy merges back into one row


def test_day_with_rejected_rows_is_not_reread_forever():
    # Old state: whole listing read, a few rows failed the official check -> complete=False.
    today = dt.date(2026, 12, 13)
    st = {"days": {"2024-03-07": {"total": 545, "got": 516, "listed": 545, "complete": False, "checked": "2026-12-13"},
                   "2024-03-08": {"total": 545, "got": 300, "listed": 300, "complete": False, "checked": "2026-12-13"},
                   "2024-03-09": {"total": 0, "got": 0, "listed": 0, "complete": False, "checked": "2026-12-13"}}}
    plan = mc.plan_days(st, today)
    assert "2024-03-07" not in plan                # all listed rows were read
    assert "2024-03-08" in plan and "2024-03-09" in plan  # partial listing / empty answer -> read again
    assert "2022-02-01" in plan


def test_main_reports_site_down_but_keeps_previous_data(monkeypatch, capsys):
    class A:
        rows = {"x": 1}
    monkeypatch.setattr(mc, "load", lambda prev: A())
    monkeypatch.setattr(mc, "opener", lambda: None)
    saved = []
    monkeypatch.setattr(mc, "save", lambda archive, out: saved.append(archive) or {"years": {"2026": {"rows": 1}}})
    down = {"days_read": 0, "calls": 13, "errors": ["day 2026-12-22: timed out"], "error_count": 13, "rows_total": 1}
    monkeypatch.setattr(mc, "run", lambda src, archive, today: dict(down))
    mc.main("out", "prev")
    r = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert r["source_down"] is True and saved                     # previous rows still written out
    monkeypatch.setattr(mc, "run", lambda src, archive, today: {**down, "days_read": 3, "error_count": 1})
    mc.main("out", "prev")
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["source_down"] is False
