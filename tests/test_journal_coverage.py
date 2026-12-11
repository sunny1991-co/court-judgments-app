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
