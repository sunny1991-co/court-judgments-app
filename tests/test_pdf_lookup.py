import gzip
import json
import subprocess
from pathlib import Path

import pytest

from pipeline import pdf_lookup as L

S3 = "https://indian-high-court-judgments.s3.ap-south-1.amazonaws.com/data/pdf/year=2012/court=23_23/bench=mphc_db_ind/MPHC020105972011_1_2012-05-09.pdf"
MP = "https://mphc.gov.in/storage/upload/indore/MPHCIND/2013/WP/5607/WP_5607_2013_FinalOrder_15-12-2026.pdf"
SHA = "a" * 64


def test_shard_matches_the_app():
    app = Path("android/app/src/main/assets/www/app.js").read_text()
    fn = app[app.index("function pdflShard"):app.index("async function ownCopy")]
    urls = [S3, MP, "अ"]
    out = subprocess.run(["node", "-e", fn + "console.log(JSON.stringify(" + json.dumps(urls) + ".map(pdflShard)))"],
                         capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == [L.shard(u) for u in urls]


def test_build_lists_court_and_ecourts_links_and_refuses_odd_rows():
    hf = {"schema": 1, "files": {
        MP: ["pdfs/2026/2026-12-001.tar", 512, 1000, SHA, "2026-12-15", "afr", MP],
        "https://mphc.gov.in/b.pdf": ["pdfs/2012/2012-05-001.tar", 1536, 900, SHA, "2012-05-09", "recent", S3],
        "https://mphc.gov.in/bad.pdf": ["../x.tar", 0, 10, SHA, "", "", ""],
        "https://mphc.gov.in/big.pdf": ["pdfs/2026/2026-12-001.tar", 0, 10 ** 9, SHA, "", "", ""]}}
    gh = {"schema": 1, "files": {"https://evil.example/x.pdf": [L.GH + "rj-pdfs-2026/2026-12-001.tar", 0, 5, SHA, "", "", ""],
                                 S3.replace("2012-05-09", "2012-05-10"): [L.GH + "mp-pdfs-2012/2012-05-001.tar", 0, 5, SHA, "", "", ""]}}
    shards = L.build([("hf", hf), ("gh", gh)])
    rows = {k: (s["bundles"][r[0]], r[1:]) for s in shards.values() for k, r in s["rows"].items()}
    assert rows[MP] == (L.HF + "pdfs/2026/2026-12-001.tar", [512, 1000, SHA])
    assert rows[S3] == rows["https://mphc.gov.in/b.pdf"] == (L.HF + "pdfs/2012/2012-05-001.tar", [1536, 900, SHA])
    assert S3.replace("2012-05-09", "2012-05-10") in rows
    assert not {"https://mphc.gov.in/bad.pdf", "https://mphc.gov.in/big.pdf", "https://evil.example/x.pdf"} & set(rows)
    assert all(k in shards[L.shard(k)]["rows"] for k in rows)
    with pytest.raises(ValueError):
        L.build([("hf", {"schema": 2, "files": {}})])


def test_app_checks_the_bytes_and_only_reads_our_bundles():
    app = Path("android/app/src/main/assets/www/app.js").read_text()
    assert 'crypto.subtle.digest("SHA-256", bytes)' in app and "sha !== c.sha" in app
    assert "OWN_BUNDLE.test(bundle" in app
    java = Path("android/app/src/main/java/in/courtjudgments/app/MainActivity.java").read_text()
    assert "public void fetchRange(" in java and "bundleUrl(url)" in java and 'code != 206' in java


def test_lookup_is_one_release_asset_and_a_gap_does_not_stop_the_website():
    wf = Path(".github/workflows/pdf-lookup.yml").read_text()
    assert "gh release upload pdf-lookup pdf_lookup.tar --clobber" in wf and "out/pdfl_*.json.gz" not in wf
    web = Path(".github/workflows/web-data.yml").read_text()
    assert "tar -C web -xf lookup/pdf_lookup.tar" in web and "unexpected file in pdf_lookup.tar" in web
    assert 'test "$(ls web/pdfl_*.json.gz | wc -l)" -eq 256' not in web and "::warning::PDF lookup" in web
