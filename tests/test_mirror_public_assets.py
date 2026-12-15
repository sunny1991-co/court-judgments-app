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
