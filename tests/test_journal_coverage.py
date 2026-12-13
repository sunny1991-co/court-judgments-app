import gzip
import json
import subprocess
from pathlib import Path

def test_journal_coverage_real_parser(tmp_path):
    def shard(name,cols,rows):
        (tmp_path/name).write_bytes(gzip.compress(json.dumps({"cols":cols,"rows":rows}).encode()))
    shard("sc.json.gz",["citation"],[["AIR 1962 SC 123"],["(2008) 1 SCC 1"],["IPC 420"]])
    shard("hc_test.json.gz",["citation"],[["2024:AHC:123"],[""],["AIR 1962 ALL 12"]])
    m={"citation_schema":1,"sc":{"file":"sc.json.gz","count":3},"hc":[{"code":"test","shards":[{"files":["hc_test.json.gz"],"count":3}]}]}
    (tmp_path/"manifest.json").write_text(json.dumps(m))
    root=Path(__file__).resolve().parents[1]
    subprocess.run(["node","pipeline/journal_coverage.cjs",str(tmp_path)],cwd=root,check=True)
    result=json.loads((tmp_path/"journal_coverage.json").read_text())
    assert result["courts"]["SC"]["matched"]==2
    assert result["courts"]["test"]["counts"]["AIR"]==1
    assert result["courts"]["test"]["counts"]["NEUTRAL"]==1
    shard("hc_test.json.gz",["title"],[["a"],["b"],["c"]])
    failed=subprocess.run(["node","pipeline/journal_coverage.cjs",str(tmp_path)],cwd=root,capture_output=True)
    assert failed.returncode!=0
    m.pop("citation_schema")
    (tmp_path/"manifest.json").write_text(json.dumps(m))
    subprocess.run(["node","pipeline/journal_coverage.cjs",str(tmp_path)],cwd=root,check=True)
    assert json.loads((tmp_path/"journal_coverage.json").read_text())["courts"]["test"]["matched"]==0

def test_parallel_citations_exact_source_key(tmp_path):
    table={"cols":["citation","path","year"],"rows":[["[1970] 1 SCR 16","abc",1969],["[1970] 1 SCR 17","other",1969],["[1970] 1 SCR 18","stale",1969]]}
    (tmp_path/"sc.json.gz").write_bytes(gzip.compress(json.dumps(table).encode()))
    (tmp_path/"manifest.json").write_text(json.dumps({"sc":{"file":"sc.json.gz","count":3},"hc":[]}))
    entry={"scr":"(1970) 1 SCR 16","citations":[{"citation":"AIR 1969 SC 1187","journal":"AIR","page":4,"source":"https://thc.nic.in/library/SCC%20to%20SCR%20and%20Other%20%28Link%20No.3%20of5%29.pdf"}]}
    (tmp_path/"journal_parallel.json").write_text(json.dumps({"entries":{"1969:abc":entry,"1969:stale":entry}}))
    root=Path(__file__).resolve().parents[1]
    subprocess.run(["node","pipeline/journal_coverage.cjs",str(tmp_path)],cwd=root,check=True)
    result=json.loads((tmp_path/"journal_coverage.json").read_text())
    assert result["courts"]["SC"]["counts"]["AIR"]==1
    assert result["courts"]["SC"]["counts"]["SCR"]==3



def test_official_mphc_database_coverage(tmp_path):
    import gzip
    def shard(name, cols, rows):
        (tmp_path/name).write_bytes(gzip.compress(json.dumps({"cols":cols,"rows":rows}).encode()))
    shard("sc.json.gz", ["citation"], [["AIR 1962 SC 123"]])
    shard("hc_23_23_2026_1.json.gz", ["citation"], [[""]])
    cols=["citation","case","date","pet","res","pet_adv","res_adv","pdf","hi_pdf","afr","judge"]
    rows=[["2026:MPHC-JBP:123","WP 1/2026","2026-01-02","A","B","","",
           "https://mphc.gov.in/storage/upload/jabalpur/a.pdf",
           "https://mphc.gov.in/hindi-orders/2026/CRR%20850%20Order.pdf",1,"Judge"]]
    shard("mphc_cit_2026.json.gz",cols,rows)
    manifest={"citation_schema":1,"sc":{"file":"sc.json.gz","count":1},
              "hc":[{"code":"23_23","name":"High Court of Madhya Pradesh",
                     "shards":[{"label":"2026","files":["hc_23_23_2026_1.json.gz"],"count":1}]}]}
    (tmp_path/"manifest.json").write_text(json.dumps(manifest))
    (tmp_path/"mphc_cit_index.json").write_text(json.dumps({
        "years":{"2026":{"file":"mphc_cit_2026.json.gz","rows":1,"citations":1,"afr":1,"hindi":1}},
        "citation_days_read":1,"oldest_day_read":"2026-01-01"}))
    root=Path(__file__).resolve().parents[1]
    subprocess.run(["node","pipeline/journal_coverage.cjs",str(tmp_path)],cwd=root,check=True)
    report=json.loads((tmp_path/"journal_coverage.json").read_text())["official_mphc_database"]
    assert report["published"] is True
    assert report["rows"]==1 and report["neutral_citation_rows"]==1
    assert report["afr_rows"]==1 and report["hindi_pdf_rows"]==1
    assert report["years"]["2026"]["pdf"]==1

    # Official Hindi PDFs may live outside the three English-order directories
    # and may use percent-encoded spaces in their filenames.
    for bad_url in (
        "http://mphc.gov.in/hindi.pdf",
        "https://mphc.gov.in.evil.example/hindi.pdf",
        "https://mphc.gov.in/hindi/../case.pdf",
        "https://mphc.gov.in/hindi.pdf?download=1",
    ):
        rows[0][8]=bad_url
        shard("mphc_cit_2026.json.gz",cols,rows)
        failed=subprocess.run(["node","pipeline/journal_coverage.cjs",str(tmp_path)],
                              cwd=root,capture_output=True)
        assert failed.returncode!=0, bad_url


def test_official_mphc_cross_year_copy_counted_once(tmp_path):
    def shard(name, cols, rows):
        (tmp_path/name).write_bytes(gzip.compress(json.dumps({"cols":cols,"rows":rows}).encode()))
    shard("sc.json.gz", ["citation"], [["AIR 1962 SC 123"]])
    cols=["citation","case","date","pet","res","pet_adv","res_adv","pdf","hi_pdf","afr","judge"]
    pdf="https://mphc.gov.in/storage/upload/indore/a.pdf"
    late=["2026:MPHC-IND:9","WP 9/2025","2025-12-31","A","B","","",pdf,"",0,""]
    early=["2024:MPHC-GWL:992","WP 1/2023","2023-12-30","A","B","","",pdf,"",0,""]
    shard("mphc_cit_2023.json.gz",cols,[early])
    shard("mphc_cit_2025.json.gz",cols,[late])
    shard("mphc_cit_2026.json.gz",cols,[late])
    (tmp_path/"manifest.json").write_text(json.dumps({"citation_schema":1,"sc":{"file":"sc.json.gz","count":1},"hc":[]}))
    years={"2023":{"file":"mphc_cit_2023.json.gz","rows":1,"citations":1,"afr":0,"hindi":0,"copies":0},
           "2025":{"file":"mphc_cit_2025.json.gz","rows":1,"citations":1,"afr":0,"hindi":0,"copies":0},
           "2026":{"file":"mphc_cit_2026.json.gz","rows":1,"citations":1,"afr":0,"hindi":0,"copies":1}}
    (tmp_path/"mphc_cit_index.json").write_text(json.dumps({"years":years}))
    root=Path(__file__).resolve().parents[1]
    subprocess.run(["node","pipeline/journal_coverage.cjs",str(tmp_path)],cwd=root,check=True)
    report=json.loads((tmp_path/"journal_coverage.json").read_text())["official_mphc_database"]
    assert report["rows"]==2 and report["neutral_citation_rows"]==2
    assert report["years"]["2026"]["rows"]==0 and report["years"]["2025"]["rows"]==1
    # A row in a year file that is neither its listing year nor its citation year is rejected.
    shard("mphc_cit_2026.json.gz",cols,[early])
    failed=subprocess.run(["node","pipeline/journal_coverage.cjs",str(tmp_path)],cwd=root,capture_output=True)
    assert failed.returncode!=0

def test_official_mphc_citation_year_may_differ_from_order_year(tmp_path):
    def shard(name, cols, rows):
        (tmp_path/name).write_bytes(gzip.compress(json.dumps({"cols":cols,"rows":rows}).encode()))

    shard("sc.json.gz", ["citation"], [["AIR 1962 SC 123"]])
    cols=["citation","case","date","pet","res","pet_adv","res_adv","pdf","hi_pdf","afr","judge"]
    rows=[
        ["2026:MPHC-JBP:98069","WP 3891/2011","2025-12-10","A","B","","",
         "https://mphc.gov.in/storage/upload/jabalpur/MPHCJB/2025/WP/3891/a.pdf","",0,""],
        ["2024:MPHC-IND:123","WP 40230/2025","2025-12-11","C","D","","",
         "https://mphc.gov.in/storage/upload/indore/MPHCIND/2025/WP/40230/b.pdf","",0,""],
    ]
    shard("mphc_cit_2025.json.gz",cols,rows)
    manifest={
        "citation_schema":1,
        "sc":{"file":"sc.json.gz","count":1},
        "hc":[{"code":"23_23","name":"High Court of Madhya Pradesh",
               "shards":[{"label":"2025","files":["hc_23_23_2025_1.json.gz"],"count":1}]}],
    }
    shard("hc_23_23_2025_1.json.gz",["citation"],[[""]])
    (tmp_path/"manifest.json").write_text(json.dumps(manifest))
    (tmp_path/"mphc_cit_index.json").write_text(json.dumps({
        "years":{"2025":{"file":"mphc_cit_2025.json.gz","rows":2,"citations":2,"afr":0,"hindi":0}},
        "citation_days_read":1,"oldest_day_read":"2025-01-01",
    }))
    root=Path(__file__).resolve().parents[1]
    subprocess.run(["node","pipeline/journal_coverage.cjs",str(tmp_path)],cwd=root,check=True)
    report=json.loads((tmp_path/"journal_coverage.json").read_text())
    assert report["official_mphc_database"]["rows"]==2
    assert report["official_mphc_database"]["neutral_citation_rows"]==2
    assert report["official_mphc_database"]["years"]["2025"]["citations"]==2
