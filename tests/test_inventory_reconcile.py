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


def test_hc_rows_without_uploaded_pdf_get_no_link(monkeypatch):
    """MP Gwalior 2025-26: metadata names PDFs that were never uploaded; those rows get no link."""
    import types
    monkeypatch.setitem(sys.modules, "duckdb", types.SimpleNamespace(connect=lambda: types.SimpleNamespace(execute=lambda *_: None)))
    spec = importlib.util.spec_from_file_location("test_build_pdfcheck", ROOT / "pipeline/build_index.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    index = {"file_count": 1, "parts": [{"name": "p.tar", "files": ["MPHC030008222020_1_2020-01-10.pdf"]}]}
    def fake_get(url, tries=3):
        if "bench=gwl/data.index.json" in url:
            return json.dumps(index).encode()
        if "bench=broken/" in url:
            raise RuntimeError("timeout")
        return None
    monkeypatch.setattr(mod, "_get", fake_get)
    rows = [("A v B", "J", "MPHC1", "2026-01-10", "Disposed", "d", "s3://x/MPHC030008222020_1_2020-01-10.pdf", "High Court of Madhya Pradesh", ""),
            ("C v D", "J", "MPHC2", "2026-01-11", "Disposed", "d", "s3://x/orders_2026_205200065112026_1.pdf", "High Court of Madhya Pradesh", "")]
    class Con:
        def execute(self, sql):
            return types.SimpleNamespace(fetchall=lambda: [(c,) for c in ["title", "judge", "cnr", "decision_date", "disposal_nature", "description", "pdf_link", "court", "citation"]] if sql.startswith("DESCRIBE") else rows)
    monkeypatch.setattr(mod, "con", Con())
    name, groups = mod.hc_court("23_23", ["s3://b/metadata/parquet/year=2026/court=23_23/bench=gwl/m.parquet",
                                          "s3://b/metadata/parquet/year=2026/court=23_23/bench=broken/m.parquet"])
    files = [r[7] for r in groups["2026"]]
    assert files == ["MPHC030008222020_1_2020-01-10.pdf", "",  # gwl: second PDF does not exist
                     "MPHC030008222020_1_2020-01-10.pdf", "orders_2026_205200065112026_1.pdf"]  # check failed: kept
    assert mod.PDF_STATS["23_23"] == {"checked": 4, "missing": 1, "unverified": 2}
