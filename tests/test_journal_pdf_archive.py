from pipeline.journal_pdf_archive import allowed, candidates, has_citation, select_jobs, SC, validate_pdf_bytes

def test_citation_only_and_path():
    assert has_citation("AIR 1962 SC 123")
    assert has_citation("(2008) 1 SCC 1")
    assert not has_citation("IPC 420")
    table={"cols":["citation","year","path","date"],"rows":[["AIR 1962 SC 123",1962,"case1","1962-01-01"],["",1962,"case2","1962-01-01"],["AIR 1962 SC 2",1962,"../unsafe","1962-01-01"]]}
    assert list(dict(candidates(table)))==[SC+"year=1962/english/case1_EN.pdf"]
    assert not allowed("https://aironline.in/file.pdf")
    assert not allowed(SC+"../secret.pdf")

def test_queue_supreme_court_first_new_old_and_retry():
    pending={str(i):{"date":str(i).zfill(4),"court":"SC" if i<20 else "23_23"} for i in range(40)}
    selected=list(dict(select_jobs(pending,{"39":{}},{"38":100000},100010,limit=25)))
    assert len(selected)==25
    assert "39" not in selected and "38" not in selected  # archived / failed within a day
    assert selected[:4]==["19","0","18","1"]  # Supreme Court first, newest and oldest in turn
    assert all(int(u)<20 for u in selected[:20]) and selected[20:22]==["37","20"]


def test_recovered_failure_first_and_healthy_sources_backed_up():
    now=40*86400
    pending={u:{"date":"2020","court":"SC"} for u in ("healthy","failed","new")}
    result=list(dict(select_jobs(pending,{},{"failed":now-86401},now,{"healthy":now-60})))
    assert result[0]=="failed" and set(result)=={"failed","healthy","new"}


def _run_main(monkeypatch, tmp_path, n, clock, max_bytes=None):
    import gzip, json
    import pipeline.journal_pdf_archive as jpa
    sc = {"cols": ["citation", "year", "path", "date"],
          "rows": [[f"AIR 2020 SC {i}", 2020, f"c{i}", f"2020-01-{i+1:02d}"] for i in range(n)]}
    files = {"manifest.json": {"sc": {"file": "sc.json.gz"}, "hc": []}, "sc.json.gz": sc}
    def download(work, item):
        name = item[0]
        raw = json.dumps(files[name]).encode()
        (work / name).write_bytes(gzip.compress(raw) if name.endswith(".gz") else raw)
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("JOURNAL_ARCHIVE_FIRST_RUN", "1")          # these runs start the index
    monkeypatch.setattr(jpa, "inventory", lambda repo: {k: k for k in files})
    monkeypatch.setattr(jpa, "download", download)
    monkeypatch.setattr(jpa, "fetch_pdf", lambda url: (b"%PDF-" + url.encode(), 1))
    monkeypatch.setattr(jpa, "store", lambda raw, work, repo: (str(len(raw)) + raw.decode()[-4:], "https://x/" + raw.decode()[-4:]))
    monkeypatch.setattr(jpa.time, "monotonic", clock)
    if max_bytes is not None:
        monkeypatch.setattr(jpa, "MAX_BYTES", max_bytes)
    jpa.main(tmp_path)
    return json.loads((tmp_path / jpa.INDEX).read_text())["last_run"]


def test_run_stops_at_time_budget(monkeypatch, tmp_path):
    import pipeline.journal_pdf_archive as jpa
    ticks = iter([0] + [i * 60 for i in range(1000)])
    # Each archived PDF "takes" one minute; the run must stop at RUN_MINUTES.
    run = _run_main(monkeypatch, tmp_path, 200, lambda: next(ticks))
    assert int(jpa.RUN_MINUTES) <= run["saved"] <= int(jpa.RUN_MINUTES) + 1 < 200
    assert run["attempted"] == run["saved"]


def test_run_stops_at_storage_cap(monkeypatch, tmp_path):
    run = _run_main(monkeypatch, tmp_path, 50, lambda: 0, max_bytes=500)
    assert run["deferred"] == 1 and run["bytes"] <= 500 and run["attempted"] == run["saved"] + 1


def test_default_cap_allows_full_backup():
    import pipeline.journal_pdf_archive as jpa
    assert jpa.MAX_BYTES >= 20 * 1024**3 and jpa.MAX_ATTEMPTS >= 3000


def test_next_steps_chain_and_publish():
    from pipeline.journal_pdf_archive import next_steps
    run = lambda saved, total, pending=30000, b=10**9, cap=40 * 1024**3: {
        "saved": saved, "total": total, "pending_discovered": pending, "bytes": b, "storage_limit": cap}
    assert next_steps(run(800, 2800)) == (True, False)         # keep going, no deploy
    assert next_steps(run(800, 5300)) == (True, True)          # crossed 5,000: deploy once
    assert next_steps(run(0, 5300)) == (False, False)          # saved nothing (source down): stop
    assert next_steps(run(700, 35700, pending=0)) == (False, True)  # all saved: final deploy
    assert next_steps(run(100, 9000, b=40 * 1024**3)) == (False, True)  # storage cap reached


def test_next_cli_prints_shell_assignments(tmp_path, capsys):
    import json, subprocess, sys
    from pathlib import Path
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"last_run": {"saved": 800, "total": 5300, "pending_discovered": 1,
                                          "bytes": 1, "storage_limit": 2}}))
    root = Path(__file__).resolve().parents[1]
    out = subprocess.run([sys.executable, "-m", "pipeline.journal_pdf_archive", "--next", str(p)],
                         cwd=root, capture_output=True, text=True, check=True).stdout
    assert out.split() == ["chain=1", "publish=1"]



def test_pdf_preflight_reports_size_and_truncation_separately(monkeypatch):
    import pytest
    import pipeline.journal_pdf_archive as jpa

    monkeypatch.setattr(jpa, "MAX_PDF", 8)
    with pytest.raises(ValueError, match="exceeds pilot size limit"):
        jpa.validate_pdf_bytes(b"%PDF-1234")

    monkeypatch.setattr(jpa, "MAX_PDF", 100)
    with pytest.raises(ValueError, match="missing %PDF-"):
        jpa.validate_pdf_bytes(b"not-a-pdf %%EOF")
    with pytest.raises(ValueError, match="missing %%EOF"):
        jpa.validate_pdf_bytes(b"%PDF-1.4 without a trailer")

    good = b"%PDF-1.4\n%%EOF"
    assert jpa.validate_pdf_bytes(good) == good


def test_missing_index_is_not_replaced_by_an_empty_one(monkeypatch, tmp_path):
    import pytest
    import pipeline.journal_pdf_archive as jpa
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.delenv("JOURNAL_ARCHIVE_FIRST_RUN", raising=False)
    monkeypatch.setattr(jpa, "inventory", lambda repo: {"manifest.json": "m"})
    monkeypatch.setattr(jpa, "download", lambda work, item: (work / item[0]).write_text('{"sc": {"file": "sc.json.gz"}, "hc": []}'))
    with pytest.raises(RuntimeError, match="missing from data-latest"):
        jpa.main(tmp_path)
