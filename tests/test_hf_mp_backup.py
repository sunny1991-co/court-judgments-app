import gzip
import io
import json
import tarfile

from pipeline import hf_mp_backup as B

OWN = "https://mphc.gov.in/storage/upload/jabalpur/MPHCJB/{y}/WP/{n}/WP_{n}_{y}_FinalOrder_{d}.pdf"


def data_dir(tmp_path, n_recent=1100):
    cols = ["citation", "case", "date", "pet", "res", "pet_adv", "res_adv", "pdf", "hi_pdf", "afr", "judge"]
    rows = [["", "WP 1/2013", "2026-12-15", "", "", "", "", OWN.format(y=2013, n=1, d="15-12-2026"), "", 1, ""],
            ["", "WP 2/2013", "2019-01-02", "", "", "", "", OWN.format(y=2013, n=2, d="02-01-2019"), "", 1, ""],
            ["", "WP 3/2013", "2023-05-05", "", "", "", "", OWN.format(y=2013, n=3, d="05-05-2023"), "", 0, ""],
            ["", "WP 4/2013", "2024-01-01", "", "", "", "", "https://evil.example/x.pdf", "", 1, ""]]
    rows += [["", f"WP {n}/2024", "", "", "", "", "", OWN.format(y=2024, n=n, d=f"{1 + n % 28:02d}-0{1 + n % 9}-2025"),
              "", 0, ""] for n in range(10, 10 + n_recent)]
    ec = {"cols": ["title", "judge", "cnr", "date", "disposal", "desc", "bench", "file", "year", "citation"],
          "rows": [["WP/2/2013 of A Vs B", "", "MPHC010000022013", "2019-01-02", "", "", "mphc_db_jbp",
                    "MPHC010000022013_1_2019-01-02.pdf", 2019, ""]]}
    d = tmp_path / "data"
    d.mkdir()
    (d / "mphc_cit_2026.json.gz").write_bytes(gzip.compress(json.dumps({"cols": cols, "rows": rows}).encode()))
    (d / "hc_23_23_2019_1.json.gz").write_bytes(gzip.compress(json.dumps(ec).encode()))
    return d


def test_order_afr_first_then_newest_with_ecourts_copy_when_certain(tmp_path):
    c = B.candidates(data_dir(tmp_path))
    assert [m["kind"] for _, m in c[:2]] == ["afr", "afr"] and c[0][1]["date"] == "2026-12-15"
    assert c[1][0].startswith("https://indian-high-court-judgments.s3.ap-south-1.amazonaws.com/data/pdf/year=2019/")
    assert c[1][1]["for"] == OWN.format(y=2013, n=2, d="02-01-2019")
    assert all(m["kind"] == "recent" and m["date"] >= "2024" for _, m in c[2:])     # 2023 non-AFR left out
    assert [m["date"] for _, m in c[2:]] == sorted((m["date"] for _, m in c[2:]), reverse=True)
    assert not any("evil" in u for u, _ in c) and len(c) == 2 + 1100


def test_bundles_can_be_read_back_by_offset_and_runs_continue(tmp_path, monkeypatch):
    cands = B.candidates(data_dir(tmp_path, 30))
    pdf = {u: b"%PDF-1.4 " + u.encode() + b" %%EOF" for u, _ in cands}
    index = {"schema": 1, "files": {}, "parts": {}, "failed": {}}
    monkeypatch.setattr(B, "MAX_FILES", 20)
    tars, rows, stats = B.run(index, cands, fetcher=lambda u: pdf[u])
    assert stats["saved"] == 20 and stats["pending"] == 12
    for key, (bundle, off, size, sha, date, kind, src) in rows.items():
        assert tars[bundle][off:off + size] == pdf[src] and key == dict(cands)[src]["for"]
        assert bundle.startswith(f"pdfs/{date[:4]}/{date[:7]}-") and tarfile.open(fileobj=io.BytesIO(tars[bundle]))
    tars2, rows2, stats2 = B.run(index, cands, fetcher=lambda u: pdf[u])
    assert stats2["saved"] == 12 and stats2["pending"] == 0 and not set(rows) & set(rows2)
    assert not set(tars) & set(tars2)                                   # earlier bundles are never rewritten


def test_bad_pdf_is_remembered_and_storage_cap_holds(tmp_path, monkeypatch):
    cands = B.candidates(data_dir(tmp_path, 10))
    index = {"schema": 1, "files": {}, "parts": {}, "failed": {}}

    def fetch(u):
        if u == cands[0][0]:
            raise ValueError("invalid PDF header")
        return b"%PDF-" + b"x" * 1000 + b"%%EOF"
    monkeypatch.setattr(B, "MAX_BYTES", 5000)
    _, rows, stats = B.run(index, cands, fetcher=fetch)
    assert cands[0][0] in index["failed"] and stats["storage_full"] and len(rows) == 4


def test_a_site_that_keeps_failing_is_skipped_and_copies_still_saved(tmp_path, monkeypatch):
    cands = B.candidates(data_dir(tmp_path, 40))
    index = {"schema": 1, "files": {}, "parts": {}, "failed": {}}
    asked = []

    def fetch(u):
        asked.append(u)
        if u.startswith("https://mphc.gov.in/"):
            raise TimeoutError("timed out")
        return b"%PDF-1.4 x %%EOF"
    _, rows, stats = B.run(index, cands, fetcher=fetch, workers=1)
    assert stats["sources_down"] == ["mphc.gov.in"] and len(rows) == 1 and not index["failed"]
    assert sum(u.startswith("https://mphc.gov.in/") for u in asked) < 40
