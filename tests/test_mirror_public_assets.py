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
