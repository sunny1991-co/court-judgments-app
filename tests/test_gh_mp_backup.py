import gzip
import io
import json
import tarfile

from pipeline import gh_mp_backup as G
from pipeline import hf_mp_backup as B
from tests.test_hf_mp_backup import ecourts_dir


def test_plan_takes_the_oldest_first_and_skips_what_hugging_face_holds(tmp_path):
    cands = B.candidates(ecourts_dir(tmp_path, n_recent=4, n_ec=5))
    hf = {m["for"]: [] for _, m in cands[:6]}                   # the newest end is on Hugging Face
    own = {cands[-1][1]["for"]: []}                             # the oldest is already here
    todo = G.plan(cands, hf, own)
    assert [m["for"] for _, m in todo] == [m["for"] for _, m in reversed(cands[6:-1])]
    assert not {m["for"] for _, m in todo} & (set(hf) | set(own))


def test_bundles_go_to_year_releases_and_read_back_by_offset(tmp_path, monkeypatch):
    cands = G.plan(B.candidates(ecourts_dir(tmp_path, n_recent=3, n_ec=6)), {}, {})
    pdf = {u: b"%PDF-1.4 " + u.encode() + b" %%EOF" for u, _ in cands}
    index = {"schema": 1, "files": {}, "parts": {}, "failed": {}}
    tars, rows, stats = B.run(index, cands, fetcher=lambda u: pdf[u], max_bytes=10 ** 9, max_files=5)
    assert stats["saved"] == 5 and stats["limit"] == 10 ** 9
    calls = []

    def fake_gh(*args, check=True):
        calls.append(args)
        class R:
            returncode = 1 if args[:2] == ("release", "view") else 0
            stderr = ""
        return R()
    monkeypatch.setattr(G, "gh", fake_gh)
    urls = G.upload(tmp_path, tars)
    for path, url in urls.items():
        tag, name = G.asset(path)
        assert url == f"https://github.com/{G.REPO}/releases/download/{tag}/{name}" and tag == "mp-pdfs-" + path.split("/")[1]
        assert ("release", "create", tag) == calls[[c[:3] for c in calls].index(("release", "create", tag))][:3]
    for key, (bundle, off, size, sha, date, kind, src) in rows.items():
        assert tars[bundle][off:off + size] == pdf[src] and tarfile.open(fileobj=io.BytesIO(tars[bundle]))
    assert not list(tmp_path.glob("*.tar"))                     # local copies removed after upload


def test_refuses_without_the_hugging_face_index_or_previous_index(tmp_path, monkeypatch):
    import pytest

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    small = gzip.compress(json.dumps({"schema": 1, "files": {}}).encode())
    monkeypatch.setattr(G.urllib.request, "urlopen", lambda *a, **k: Resp(small))
    with pytest.raises(RuntimeError, match="Hugging Face index"):
        G.main(tmp_path / "w", tmp_path)
    big = gzip.compress(json.dumps({"schema": 1, "files": {str(i): [] for i in range(1000)}}).encode())
    monkeypatch.setattr(G.urllib.request, "urlopen", lambda *a, **k: Resp(big))
    monkeypatch.setattr(G, "gh", lambda *a, **k: type("R", (), {"returncode": 1, "stderr": ""})())
    monkeypatch.delenv("GH_FIRST_RUN", raising=False)
    with pytest.raises(RuntimeError, match="previous GitHub index missing"):
        G.main(tmp_path / "w", tmp_path)


def test_first_run_never_starts_over_on_an_existing_index(tmp_path, monkeypatch):
    import pytest

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    big = gzip.compress(json.dumps({"schema": 1, "files": {str(i): [] for i in range(1000)}}).encode())
    monkeypatch.setattr(G.urllib.request, "urlopen", lambda *a, **k: Resp(big))

    def gh(*args, check=True):
        ok = args[:2] == ("release", "view")                    # index release exists, holds the index
        return type("R", (), {"returncode": 0 if ok else 1, "stdout": G.INDEX + "\n", "stderr": ""})()
    monkeypatch.setattr(G, "gh", gh)
    monkeypatch.setenv("GH_FIRST_RUN", "1")
    with pytest.raises(RuntimeError, match="refusing to start over"):
        G.main(tmp_path / "w", tmp_path)
