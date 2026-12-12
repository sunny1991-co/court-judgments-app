import json
import pytest
from pipeline import indiacode_catalogue as ic

ITEM="95650a67-8092-471b-a5e3-2e1e169afe46"
BUNDLE="44ecc3ac-ca36-41f0-b545-c3d3f783536a"
BIT="08007a5a-ce69-4c14-88a1-5fcc402a15ed"
COL=ic.COLLECTIONS["mp"]["Acts"]

def test_scoped_page(monkeypatch):
    x={"type":"item","uuid":ITEM,"name":"Example Act","metadata":{"dc.date.issued":[{"value":"1958"}]}}
    result={"scope":COL,"sort":{"by":"dc.date.issued","order":"DESC"},"_embedded":{"searchResult":{"page":{"number":0,"size":20,"totalPages":1,"totalElements":1},"_embedded":{"objects":[{"_embedded":{"indexableObject":x}}]}}}}
    monkeypatch.setattr(ic,"request",lambda *a,**k:result)
    rows,pages,total=ic.page(None,"mp","Acts",COL,0)
    assert rows[0]["india_collection"]==COL and total==1 and pages==1
    result["scope"]="wrong"
    with pytest.raises(ValueError,match="scope"):
        ic.page(None,"mp","Acts",COL,0)

def test_resolve_rejects_wrong_collection(monkeypatch):
    item={"india_item":ITEM,"india_collection":COL,"state":"mp","india_category":"Acts"}
    monkeypatch.setattr(ic,"request",lambda *a,**k:{"uuid":"wrong","name":"Section"})
    with pytest.raises(ValueError,match="not owned"):
        ic.resolve(None,item,1000)

def test_resolve_only_original_pdf(monkeypatch):
    item={"india_item":ITEM,"india_collection":COL,"state":"mp","india_category":"Acts"}
    def req(fetch,path,**params):
        if path.endswith("owningCollection"): return {"uuid":COL,"name":"Acts"}
        if path.endswith("/bundles"): return {"_embedded":{"bundles":[{"name":"ORIGINAL","uuid":BUNDLE}]}}
        return {"_embedded":{"bitstreams":[{"uuid":BIT,"name":"act.pdf","sizeBytes":100},{"uuid":ITEM,"name":"metadata.txt","sizeBytes":20}]}}
    monkeypatch.setattr(ic,"request",req)
    assert ic.resolve(None,item,1000)==[ic.API+"core/bitstreams/"+BIT+"/content"]
