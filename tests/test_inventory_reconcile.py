"""A moving source must cause only affected courts to be rebuilt."""
import importlib.util
import json
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_inventory_changes_are_court_local(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(ROOT / "pipeline"))
    import source_inventory as src
    def item(key, etag):
        return {"Key": key, "ETag": etag, "Size": 100, "LastModified": etag}
    sc = [item("metadata/parquet/year=2026/a.parquet", "s")]
    hc = [item(f"metadata/parquet/year=2026/court={i}_{i}/bench=a/a.parquet", "a") for i in range(1, 26)]
    before = dict(zip(src.BUCKETS, [sc, hc]))
    after = dict(zip(src.BUCKETS, [sc, [dict(x, ETag="b") if i == 0 else x for i, x in enumerate(hc)]]))
    assert src.changed_groups(before, after) == {"1_1"}
    assert src.fingerprint(before) != src.fingerprint(after)
    assert src.changed_groups(after, after) == set()
    # Exercise orchestration without network or actual parquet reads.
    monkeypatch.setitem(sys.modules, "duckdb", types.SimpleNamespace(connect=lambda: types.SimpleNamespace(execute=lambda *_: None)))
    spec = importlib.util.spec_from_file_location("test_build_snapshot", ROOT / "pipeline/build_index.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "OUT", tmp_path)
    snapshots = iter([before, after, after])
    monkeypatch.setattr(mod, "live_inventory", lambda: next(snapshots))
    calls = []
    def build_sc(files):
        calls.append("sc")
        return {"count": 1}
    def build_hc(code, files):
        calls.append(code)
        assert files and f"court={code}/" in files[0]
        return {"code": code, "name": code, "shards": [{"count": 1}]}
    monkeypatch.setattr(mod, "sc", build_sc)
    monkeypatch.setattr(mod, "build_court", build_hc)
    assert mod.main() == 0
    assert len(calls) == 27 and calls.count("1_1") == 2 and calls.count("sc") == 1
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["hc_count"] == 25
    assert manifest["source_fingerprint"] == src.fingerprint(after)
