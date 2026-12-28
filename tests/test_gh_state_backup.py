import gzip
import json

import pytest

from pipeline import gh_state_backup as S
from pipeline import hc_pdf_archive as H

COLS = H.EC_COLS


def shard(d, court, label, part, rows):
    (d / f"hc_{court}_{label}_{part}.json.gz").write_bytes(gzip.compress(json.dumps({"cols": COLS, "rows": rows}).encode()))


def data(tmp_path):
    d = tmp_path / "data"
    d.mkdir()
    rj = lambda n, day, bench="jaipur", y=2026: ["T", "", "", f"{y}-12-{day:02d}", "", "", bench,
                                                 f"RJHC0211{n:08d}_1_{y}-12-{day:02d}.pdf", y, ""]
    shard(d, "8_9", "2026", 1, [rj(1, 5), rj(2, 20, "rhcjodh240618"), rj(3, 9, "evilbench"),
                                ["T", "", "", "2026-12-01", "", "", "jaipur", "../../x.pdf", 2026, ""]])
    shard(d, "8_9", "2025", 1, [rj(4, 3, y=2025)])
    shard(d, "8_9", "1990s", 1, [rj(5, 3, y=1995)])
    up = ["T", "", "", "2026-11-02", "", "", "cishclko", "orders_2026_123456789012345_1.pdf", 2026, ""]
    shard(d, "9_13", "2026", 1, [up, ["T", "", "", "2026-11-03", "", "", "cisdb_16012018",
                                      "UPHC010000012026_1_2026-11-03.pdf", 2026, ""]])
    return d


def test_newest_first_only_valid_links_and_stops_reading_when_enough(tmp_path):
    d = data(tmp_path)
    got = S.candidates(d, "rj", set(), 10)
    assert [m["date"] for _, m in got] == ["2026-12-20", "2026-12-05", "2025-12-03"]   # 1995 / bad bench / bad name out
    assert all(H.allowed(u) and u == m["for"] and "/court=8_9/" in u for u, m in got)
    assert len(S.candidates(d, "rj", set(), 2)) == 2                                    # 2026 shard was enough
    assert S.candidates(d, "rj", {got[0][0]}, 10)[0][1]["date"] == "2026-12-05"        # held ones skipped
    up = S.candidates(d, "up", set(), 10)
    assert [m["date"] for _, m in up] == ["2026-11-03", "2026-11-02"] and all("/court=9_13/" in u for u, _ in up)


def test_rajasthan_links_are_restricted():
    ok = "https://indian-high-court-judgments.s3.ap-south-1.amazonaws.com/data/pdf/year=2026/court=8_9/bench=jaipur/RJHC021112692026_1_2026-12-19.pdf"
    assert H.allowed(ok)
    assert not H.allowed(ok.replace("bench=jaipur", "bench=other"))
    assert not H.allowed(ok.replace("year=2026", "year=1996"))
    assert not H.allowed(ok.replace("RJHC0211", "XXHC0211"))


def test_backup_uploads_bundles_then_index_and_never_starts_over(tmp_path, monkeypatch):
    d = data(tmp_path)
    monkeypatch.setattr(S.G, "gh", lambda *a, check=True: type("R", (), {"returncode": 1, "stdout": "", "stderr": ""})())
    with pytest.raises(RuntimeError):                       # no index and no first-run flag
        S.backup(tmp_path / "w", d, "rj")
    monkeypatch.setenv("GH_FIRST_RUN_RJ", "1")
    order = []

    def upload(work, tars, asset_of, title, notes):
        order.append("bundles")
        assert {asset_of(p)[0] for p in tars} == {"rj-pdfs-2026", "rj-pdfs-2025"} and title == "Rajasthan High Court PDFs"
        return {p: "https://github.com/x/releases/download/" + "/".join(asset_of(p)) for p in tars}
    published = []
    stats = S.backup(tmp_path / "w", d, "rj", fetcher=lambda u: b"%PDF-1.4 " + u.encode() + b" %%EOF", upload=upload,
                     publish=lambda p: (order.append("index"), published.append(p)))
    assert stats["saved"] == 3 and order == ["bundles", "index"]
    index = json.loads(gzip.decompress(published[0].read_bytes()))
    assert published[0].name == "rj_pdfs_index.json.gz" and len(index["files"]) == 3
    assert all(r[0].startswith("https://github.com/x/releases/download/rj-pdfs-") for r in index["files"].values())
