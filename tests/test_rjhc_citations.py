import gzip
import json

from pipeline import rjhc_citations as rc

COLS = ["title", "judge", "cnr", "date", "disposal", "desc", "bench", "file", "year", "citation"]


def test_citation_must_fit_bench_and_year():
    head = "[2024:RJ-JP:26117]\nHIGH COURT OF JUDICATURE FOR RAJASTHAN\nBENCH AT JAIPUR"
    assert rc.citation_of(head, "jaipur", "2024-05-31") == "2024:RJ-JP:26117"
    assert rc.citation_of(head.replace("26117", "026117"), "jaipur", "2024-05-31") == "2024:RJ-JP:26117"
    assert rc.citation_of(head, "rhcjodh240618", "2024-05-31") == ""      # Jaipur citation on a Jodhpur order
    assert rc.citation_of(head, "jaipur", "2025-01-02") == ""             # year does not match the order date
    assert rc.citation_of("no citation here", "jaipur", "2024-05-31") == ""
    assert rc.citation_of(head + " [2024:RJ-JP:11]", "jaipur", "2024-05-31") == ""  # two different: ambiguous
    assert rc.citation_of("x" * 900 + head, "jaipur", "2024-05-31") == ""  # only the top of the first page counts
    assert rc.citation_of("[2024:RJ-JD:16874]", "rhcjodh240618", "2024-04-19") == "2024:RJ-JD:16874"


def _shard(path, rows):
    path.write_bytes(gzip.compress(json.dumps({"cols": COLS, "rows": rows}).encode()))


def row(cnr, date, bench="jaipur", n=1):
    return ["T", "J", cnr, date, "D", "", bench, f"{cnr}_{n}_{date}.pdf", int(date[:4]), ""]


def test_jobs_only_new_valid_orders(tmp_path):
    _shard(tmp_path / "hc_8_9_2024_1.json.gz", [row("RJHC020486682024", "2024-05-31"), row("RJHC020486682024", "2024-06-01", "bad"),
                                                 ["T", "J", "x", "2024-01-01", "D", "", "jaipur", "../x.pdf", 2024, ""]])
    _shard(tmp_path / "hc_8_9_2022_1.json.gz", [row("RJHC020486682022", "2022-05-31")])
    js = rc.jobs(tmp_path)
    assert [j[1] for j in js] == ["RJHC020486682024"]


def test_main_keeps_old_rows_skips_checked_and_retries_failures(tmp_path, monkeypatch):
    data, prev = tmp_path / "data", tmp_path / "prev"; data.mkdir(); prev.mkdir()
    a, b, c = row("RJHC020000000001", "2024-05-03"), row("RJHC020000000002", "2024-05-02"), row("RJHC020000000003", "2024-05-01")
    _shard(data / "hc_8_9_2024_1.json.gz", [a, b, c])
    old = ["RJHC020000000009", "2024:RJ-JP:9", "RJHC020000000009_1_2024-01-01.pdf"]
    (prev / "rjhc_cit_2024.json.gz").write_bytes(gzip.compress(json.dumps({"cols": rc.COLS, "rows": [old]}).encode()))
    (prev / "rjhc_cit_checked.json.gz").write_bytes(gzip.compress(json.dumps([a[7]]).encode()))
    seen = []

    def fake(job):
        seen.append(job[4])
        if job[1].endswith("2"):
            return job, "2024:RJ-JP:2", True
        return job, "", False            # download failed: retry later
    monkeypatch.setattr(rc, "read_pdf", fake)
    rep = rc.main(data, tmp_path / "out", prev)
    assert a[7] not in seen                                       # already read earlier
    rows = json.loads(gzip.decompress((tmp_path / "out" / "rjhc_cit_2024.json.gz").read_bytes()))["rows"]
    assert old in rows and ["RJHC020000000002", "2024:RJ-JP:2", b[7]] in rows
    checked = json.loads(gzip.decompress((tmp_path / "out" / "rjhc_cit_checked.json.gz").read_bytes()))
    assert b[7] in checked and c[7] not in checked                # failed PDF stays pending
    assert rep["failed"] == 1 and rep["pending"] == 1
    idx = json.loads((tmp_path / "out" / "rjhc_cit_index.json").read_text())
    assert idx["years"]["2024"] == {"file": "rjhc_cit_2024.json.gz", "rows": 2}


def test_app_fills_rajasthan_citations_into_every_hc_search():
    from pathlib import Path
    app = (Path(__file__).resolve().parents[1] / "android/app/src/main/assets/www/app.js").read_text(encoding="utf-8")
    assert r"const RJ_CIT = /^20\d{2}:RJ-(JP|JD):\d+$/;" in app
    assert 'getJSON("rjhc_cit_index.json")' in app and r"/^rjhc_cit_\d{4}\.json\.gz$/" in app
    # HC name/date/CNR search, latest list and the journal (citation) search all fill citations first
    assert app.count("fillRjCitations(c, await getJSON(") == 2 and app.count("fillRjCitations(c,await getJSON(") == 2
