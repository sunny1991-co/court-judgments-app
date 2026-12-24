import hashlib
from pipeline.mirror_public_assets import valid

def test_asset_integrity(tmp_path):
    f=tmp_path/"manifest.json"
    raw=b'{"rows":8}'
    f.write_bytes(raw)
    digest="sha256:"+hashlib.sha256(raw).hexdigest()
    assert valid(f,len(raw),digest)
    assert not valid(f,len(raw)+1,digest)
    assert not valid(f,len(raw),"sha256:"+"0"*64)
    assert not valid(tmp_path/"missing",len(raw),digest)


def test_download_retries_server_errors(tmp_path, monkeypatch):
    # A GitHub 504 on one asset failed the whole mirror on 14-12; curl must
    # retry every error (not only its default list) with a real pause.
    import pipeline.mirror_public_assets as m
    raw=b"data"
    seen={}
    def fake_run(args, check):
        seen["args"]=args
        out=args[args.index("--output")+1]
        open(out,"wb").write(raw)
    monkeypatch.setattr(m.subprocess,"run",fake_run)
    digest="sha256:"+hashlib.sha256(raw).hexdigest()
    m.download(tmp_path,("a.gz",("https://example.invalid/a.gz",len(raw),digest,None)))
    a=seen["args"]
    assert "--retry-all-errors" in a
    assert int(a[a.index("--retry")+1])>=6
    assert int(a[a.index("--retry-delay")+1])>=10
    assert (tmp_path/"a.gz").read_bytes()==raw


def test_main_retries_when_release_changes_during_download(tmp_path, monkeypatch):
    import pipeline.mirror_public_assets as m

    old = {
        "manifest.json": ("https://example.invalid/manifest.json", 1, "", 1),
        "journal_pdf_archive.json": ("https://example.invalid/journal.json", 1, "", 2),
    }
    new = {
        "manifest.json": ("https://example.invalid/manifest.json", 1, "", 1),
        "journal_pdf_archive.json": ("https://example.invalid/journal.json", 1, "", 3),
    }
    snapshots = iter([old, new, new, new])
    monkeypatch.setenv("GITHUB_REPOSITORY", "sunny1991-co/court-judgments-app")
    monkeypatch.setattr(m, "inventory", lambda repo: next(snapshots))
    (tmp_path / "stale-from-rejected-snapshot").write_text("stale")

    def fake_download(directory, pair):
        name, (_, _, _, asset_id) = pair
        if asset_id == 2:
            raise ValueError("asset size or hash mismatch: journal_pdf_archive.json")
        (directory / name).write_text(str(asset_id))

    monkeypatch.setattr(m, "download", fake_download)
    m.main(tmp_path)

    assert not (tmp_path / "stale-from-rejected-snapshot").exists()
    assert (tmp_path / "manifest.json").read_text() == "1"
    assert (tmp_path / "journal_pdf_archive.json").read_text() == "3"


def test_main_does_not_retry_integrity_failure_when_release_is_unchanged(tmp_path, monkeypatch):
    import pipeline.mirror_public_assets as m

    snapshot = {
        "manifest.json": ("https://example.invalid/manifest.json", 1, "", 1),
        "journal_pdf_archive.json": ("https://example.invalid/journal.json", 1, "", 2),
    }
    calls = []
    monkeypatch.setenv("GITHUB_REPOSITORY", "sunny1991-co/court-judgments-app")
    monkeypatch.setattr(m, "inventory", lambda repo: calls.append(repo) or snapshot)
    monkeypatch.setattr(m, "download", lambda directory, pair: (_ for _ in ()).throw(
        ValueError("asset size or hash mismatch: journal_pdf_archive.json")
    ))

    import pytest
    with pytest.raises(ValueError, match="asset size or hash mismatch"):
        m.main(tmp_path)
    assert len(calls) == 2


def _asset(name, i):
    return {"name": name, "browser_download_url": f"https://github.com/o/r/releases/download/data-latest/{name}",
            "state": "uploaded", "size": 1, "id": i}


def _fake_gh(total, short_listing=False):
    import json as _json
    names = ["manifest.json"] + [f"f{i}.json" for i in range(total - 1)]
    def check_output(cmd):
        url = cmd[-1]
        if url.endswith("/releases/tags/data-latest"):
            return _json.dumps({"id": 7, "assets": [{"name": n} for n in names]}).encode()
        n = int(url.rsplit("page=", 1)[1])
        if short_listing and n > 1:
            return b"[]"                         # what a silently stopped listing looks like
        return _json.dumps([_asset(x, i) for i, x in enumerate(names[(n - 1) * 100:n * 100])]).encode()
    return check_output


def test_inventory_reads_every_page(monkeypatch):
    import pipeline.mirror_public_assets as mpa
    monkeypatch.setattr(mpa.subprocess, "check_output", _fake_gh(250))
    assert len(mpa.inventory("o/r")) == 250


def test_inventory_refuses_a_short_listing(monkeypatch):
    import pytest as _pytest
    import pipeline.mirror_public_assets as mpa
    monkeypatch.setattr(mpa.subprocess, "check_output", _fake_gh(250, short_listing=True))
    with _pytest.raises(ValueError, match="incomplete release inventory"):
        mpa.inventory("o/r")
