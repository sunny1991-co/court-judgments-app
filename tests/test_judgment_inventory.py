import pytest
from pipeline.source_inventory import BUCKETS, fingerprint
from pipeline.check_snapshot import check

def inventory():
    return {b:[{"Key":"metadata/parquet/a.parquet","ETag":"etag1","Size":12,"LastModified":"2026-12-01"}] for b in BUCKETS}

def test_inventory_change_same_size():
    a=inventory()
    b=inventory()
    b[BUCKETS[0]][0]["ETag"]="etag2"
    assert fingerprint(a)!=fingerprint(b)
    assert fingerprint(a)==fingerprint(dict(reversed(list(a.items()))))

def test_empty_inventory_fails_closed():
    a=inventory()
    a[BUCKETS[0]]=[]
    with pytest.raises(ValueError):
        fingerprint(a)

def snap(sc=10, hc=20):
    return {"updated_utc":"2026-12-05","sc":{"count":sc},"hc":[{"code":"1","shards":[{"label":"2026","count":hc}]}]}

def test_guard():
    check(snap(),snap(11,21))
    with pytest.raises(SystemExit):
        check(snap(),snap(10,19))
