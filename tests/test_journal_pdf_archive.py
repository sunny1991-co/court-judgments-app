from pipeline.journal_pdf_archive import allowed, candidates, has_citation, select_jobs, SC

def test_citation_only_and_path():
    assert has_citation("AIR 1962 SC 123")
    assert has_citation("(2008) 1 SCC 1")
    assert not has_citation("IPC 420")
    table={"cols":["citation","year","path","date"],"rows":[["AIR 1962 SC 123",1962,"case1","1962-01-01"],["",1962,"case2","1962-01-01"],["AIR 1962 SC 2",1962,"../unsafe","1962-01-01"]]}
    assert list(dict(candidates(table)))==[SC+"year=1962/english/case1_EN.pdf"]
    assert not allowed("https://aironline.in/file.pdf")
    assert not allowed(SC+"../secret.pdf")

def test_queue_new_old_and_retry():
    pending={str(i):{"date":str(i).zfill(4)} for i in range(40)}
    selected=dict(select_jobs(pending,{"39":{}},{"38":100000},100010))
    assert len(selected)==25
    assert "37" in selected and "0" in selected
    assert "39" not in selected and "38" not in selected


def test_recently_healthy_sources_not_downloaded_again():
    now=40*86400
    pending={u:{"date":"2020"} for u in ("healthy","failed","new")}
    result=dict(select_jobs(pending,{},{"failed":now-86401},now,{"healthy":now-60}))
    assert list(result)==["failed","new"]
