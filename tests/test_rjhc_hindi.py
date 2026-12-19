import gzip
import json

from pipeline import rjhc_hindi as rj

# Rows copied from the real hcraj.nic.in pages (probe run, 19 Dec 2026).
ROW = ('<tr> <td style="text-align:center;">1</td> <td style="text-align:left;">CW / 11787 / 2024</td> '
       '<td style="text-align:left;">Sharda Devi Chhajer Vs. The Income Tax Officer</td> '
       '<td style="text-align:center;">26.10.2026</td> <td style="text-align:center;">'
       '<a href="/rhcjodh240618/orders/2024/206800117872024_6_H.pdf" download class="btn"><i></i></a></td> '
       '<td><a href="javascript:void(0);" onclick="DownloadOrdJud(this,\'V\');" data-filename="206800117872024_6.pdf"></a></td> </tr>')
JAIPUR = ('<tr><td>1</td><td>SAW / 682 / 2020</td><td>Jitendra Rathore S/o Shri Bhawani Singh Rathore Vs. The State Of Rajasthan</td>'
          '<td>20.09.2021</td><td><a href="/jaipur/orders/2020/207600006822020_4_H.pdf" download></a></td><td></td></tr>')
HEAD = '<tr><th>S.No.</th><th>Case Details</th><th>Case Title</th><th>Date of Disposal</th><th colspan="2">Judgment</th></tr>'


def test_parse_real_rows():
    rows, bad = rj.parse(HEAD + ROW, "rhcjodh240618")
    assert bad == 0 and rows == [["CW/11787/2024", "Sharda Devi Chhajer", "The Income Tax Officer", "2026-10-26",
                                  "rhcjodh240618", "https://hcraj.nic.in/rhcjodh240618/orders/2024/206800117872024_6_H.pdf"]]
    rows, _ = rj.parse(JAIPUR, "jaipur")
    assert rows[0][:5] == ["SAW/682/2020", "Jitendra Rathore S/o Shri Bhawani Singh Rathore", "The State Of Rajasthan", "2021-09-20", "jaipur"]


def test_parse_rejects_bad_rows():
    bad_rows = [
        ROW.replace("/rhcjodh240618/", "/jaipur/"),                       # PDF of the other bench
        ROW.replace("26.10.2026", "31.02.2026"),                          # impossible date
        ROW.replace("CW / 11787 / 2024", "CW / 11787"),                   # no year
        ROW.replace("CW / 11787 / 2024", "CW / 11787 / 2027"),            # filed after decision
        ROW.replace("/rhcjodh240618/orders", "https://evil.example/rhcjodh240618/orders"),
        ROW.replace("_6_H.pdf", "_6_H.pdf?x=1"),
        ROW.replace("/orders/2024/", "/orders/../2024/"),
    ]
    for r in bad_rows:
        rows, bad = rj.parse(r, "rhcjodh240618")
        assert rows == [] and bad == 1, r


def _write(path, rows):
    path.write_bytes(gzip.compress(json.dumps({"cols": rj.COLS, "rows": rows}).encode()))


def test_main_keeps_previous_rows_when_a_page_fails(tmp_path, monkeypatch):
    prev = tmp_path / "prev"; prev.mkdir()
    old_j = ["CW/1/2020", "A", "B", "2021-01-01", "jaipur", "https://hcraj.nic.in/jaipur/orders/2020/1_1_H.pdf"]
    old_r = ["CW/2/2020", "A", "B", "2021-01-02", "rhcjodh240618", "https://hcraj.nic.in/rhcjodh240618/orders/2020/2_1_H.pdf"]
    _write(prev / rj.FILE, [old_j, old_r])

    def fake(url):
        if url.endswith("rhcb.php"):
            raise RuntimeError("timeout")
        return HEAD + ROW
    monkeypatch.setattr(rj, "fetch", fake)
    rep = rj.main(tmp_path / "out", prev)
    rows = json.loads(gzip.decompress((tmp_path / "out" / rj.FILE).read_bytes()))["rows"]
    assert old_j in rows and old_r in rows and len(rows) == 3          # nothing old dropped, new row added
    assert "error" in rep["jaipur"] and rep["rhcjodh240618"]["rows"] == 1


def test_main_rejects_a_cut_off_page(tmp_path, monkeypatch):
    prev = tmp_path / "prev"; prev.mkdir()
    old = [["CW/%d/2020" % i, "A", "B", "2021-01-01", "rhcjodh240618",
            "https://hcraj.nic.in/rhcjodh240618/orders/2020/%d_1_H.pdf" % i] for i in range(10)]
    _write(prev / rj.FILE, old)
    monkeypatch.setattr(rj, "fetch", lambda url: HEAD + ROW)
    rep = rj.main(tmp_path / "out", prev)
    assert "only 1 rows" in rep["rhcjodh240618"]["error"]
    rows = json.loads(gzip.decompress((tmp_path / "out" / rj.FILE).read_bytes()))["rows"]
    assert sorted(rows) == sorted(old)                                   # previous 10 kept; cut-off page ignored


def test_app_matches_rajasthan_hindi_by_bench_case_and_date():
    from pathlib import Path
    app = (Path(__file__).resolve().parents[1] / "android/app/src/main/assets/www/app.js").read_text(encoding="utf-8")
    # only hcraj.nic.in "_H.pdf" links of the two benches; Jodhpur and Jaipur reuse case numbers
    assert r"hcraj\.nic\.in\/(rhcjodh240618|jaipur)\/orders\/\d{4}\/\d+_\d+_H\.pdf$" in app
    assert 'a.bench + "|" + caseKeyOf(a.case) + "@" + a.date' in app
    assert 'it.bench + "|" + caseKeyOf(it.title) + "@" + String(it.date).slice(0, 10)' in app
    assert 'getJSON("rjhc_hindi.json.gz")' in app
