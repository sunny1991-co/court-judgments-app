import gzip
import json
import shutil

import pytest

from pipeline import keep_dropped as K
from pipeline import check_snapshot as C

COLS = ["title", "judge", "cnr", "date", "disposal", "desc", "bench", "file", "year", "citation"]


def row(i, cnr=True):
    return [f"T{i}", "J", f"CNR{i:05d}" if cnr else "", f"2025-01-{i % 28 + 1:02d}", "", "", "b", f"f{i}.pdf", 2025, ""]


def put(d, name, rows):
    (d / name).write_bytes(gzip.compress(json.dumps({"cols": COLS, "rows": rows}).encode()))


def manifest(count, files, other=5):
    return {"updated_utc": "x", "sc": {"count": 1}, "hc": [
        {"code": "27_1", "name": "B", "shards": [{"label": "2025", "files": files, "count": count, "bytes": 1}]},
        {"code": "9_13", "name": "A", "shards": [{"label": "2025", "files": ["hc_9_13_2025_1.json.gz"], "count": other, "bytes": 1}]}]}


def setup(tmp_path, old_rows, new_rows):
    old_dir, out = tmp_path / "old", tmp_path / "out"
    old_dir.mkdir(); out.mkdir()
    put(old_dir, "hc_27_1_2025_1.json.gz", old_rows)
    put(out, "hc_27_1_2025_1.json.gz", new_rows)
    put(out, "hc_9_13_2025_1.json.gz", [row(0)] * 5)
    old = manifest(len(old_rows), ["hc_27_1_2025_1.json.gz"])
    (out / "manifest.json").write_text(json.dumps(manifest(len(new_rows), ["hc_27_1_2025_1.json.gz"])))
    dl = lambda names, dest: [shutil.copy(old_dir / n, dest / n) for n in names]
    return old, out, dl


def test_dropped_rows_come_back_and_the_check_passes(tmp_path):
    old_rows = [row(i) for i in range(2000)] + [row(9000, cnr=False)]
    new_rows = [row(i) for i in range(2000) if i % 200] + [row(5000)]   # 10 gone, no-CNR row gone, 1 new
    old_rows.append(row(7))   # the same order listed twice in the old build, once in the new one
    old, out, dl = setup(tmp_path, old_rows, new_rows)
    with pytest.raises(SystemExit):
        C.check(old, json.loads((out / "manifest.json").read_text()))
    assert K.keep(old, out, dl) == {"27_1/2025": 12}
    new = json.loads((out / "manifest.json").read_text())
    C.check(old, new)
    rows = json.loads(gzip.decompress((out / "hc_27_1_2025_1.json.gz").read_bytes()))["rows"]
    assert len(rows) == new["hc"][0]["shards"][0]["count"] == 2003
    assert {r[2] for r in rows} >= {r[2] for r in old_rows} and row(5000) in rows and row(9000, cnr=False) in rows
    assert [r[3] for r in rows] == sorted((r[3] for r in rows), reverse=True)
    assert new["hc_count"] == 2003 + 5 and new["kept_from_previous"] == {"27_1/2025": 12}


def test_a_big_drop_is_left_for_a_person(tmp_path):
    old_rows = [row(i) for i in range(300)]
    old, out, dl = setup(tmp_path, old_rows, old_rows[:250])
    assert K.keep(old, out, dl) == {}
    with pytest.raises(SystemExit):
        C.check(old, json.loads((out / "manifest.json").read_text()))


def test_publish_keeps_rows_before_the_check():
    s = open("pipeline/publish.sh").read()
    assert s.index("keep_dropped.py") < s.index("check_snapshot.py")
