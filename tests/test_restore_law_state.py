import json
import pytest
from pipeline import restore_law_state as r

def test_missing_previous_archive_fails(monkeypatch,tmp_path):
    monkeypatch.setenv("GITHUB_REPOSITORY","example/test")
    monkeypatch.setattr(r,"inventory",lambda repo:{})
    with pytest.raises(RuntimeError,match="index missing"):
        r.restore(tmp_path,"archive")

def test_download_failure_is_not_empty_archive(monkeypatch,tmp_path):
    monkeypatch.setenv("GITHUB_REPOSITORY","example/test")
    monkeypatch.setattr(r,"inventory",lambda repo:{"law_archive.json":("url",123,"",1)})
    def failure(*args):
        raise OSError("network failed")
    monkeypatch.setattr(r,"download",failure)
    with pytest.raises(OSError):
        r.restore(tmp_path,"archive")

def test_valid_prior_archive(monkeypatch,tmp_path):
    monkeypatch.setenv("GITHUB_REPOSITORY","example/test")
    monkeypatch.setattr(r,"inventory",lambda repo:{"law_archive.json":("url",123,"",1)})
    monkeypatch.setattr(r,"download",lambda directory,pair:(directory/pair[0]).write_text(json.dumps({"entries":{"source":{"versions":[{"sha256":"old"}]}}})))
    r.restore(tmp_path,"archive")
    assert json.loads((tmp_path/"law_archive.json").read_text())["entries"]["source"]["versions"][0]["sha256"]=="old"
