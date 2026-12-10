"""Read-only bounded diagnostics of the new official repository; no archive mutation."""
import json
import re
from urllib.parse import urlsplit, urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler

API="https://indiacode.gov.in/server/api/"
class OfficialRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        u=urlsplit(newurl)
        if u.scheme!="https" or u.netloc!="indiacode.gov.in":
            raise ValueError("unexpected redirect")
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def get(path,**params):
    url=API+path+("?" + urlencode(params) if params else "")
    with build_opener(OfficialRedirect()).open(Request(url,headers={"Accept":"application/json","User-Agent":"KaagazKit catalogue diagnostic/1.0"}),timeout=20) as r:
        if urlsplit(r.geturl()).netloc!="indiacode.gov.in":
            raise ValueError("unexpected response host")
        raw=r.read(2_000_001)
        if len(raw)>2_000_000:
            raise ValueError("response too large")
        return json.loads(raw)

def describe(data):
    embedded=data.get("_embedded",{})
    result={"keys":list(data),"page":data.get("page"),"embedded":list(embedded)}
    for key in ("communities","collections"):
        if isinstance(embedded.get(key),list):
            result[key]=[{k:x.get(k) for k in ("uuid","name","handle","type")} for x in embedded[key][:50]]
    search=embedded.get("searchResult",{})
    if search:
        result["searchPage"]=search.get("page")
        result["objects"]=[]
        for o in search.get("_embedded",{}).get("objects",[])[:5]:
            x=o.get("_embedded",{}).get("indexableObject",{})
            result["objects"].append({k:x.get(k) for k in ("uuid","name","handle","type")}|{"metadataKeys":list(x.get("metadata",{})),"linkKeys":list(x.get("_links",{}))})
    return result

COMMUNITIES={"central":"f467b316-98f0-4c08-a722-a2627e45bc19","up":"6135e1cc-c0fa-46c4-a7f8-e76901f33e1e","mp":"6122ce0b-a8b9-40ab-b48a-e215839beda2","rj":"1ff54a39-9b71-49f0-baf8-8e76d5a879c0","dl":"3669f28b-fc9d-4d11-8f50-ae6a9040aea6"}

def objects(d):
    return [o.get("_embedded",{}).get("indexableObject",{}) for o in d.get("_embedded",{}).get("searchResult",{}).get("_embedded",{}).get("objects",[])]

def sample_item(x):
    uid=x["uuid"]
    c=get("core/items/"+uid+"/owningCollection")
    print(json.dumps({"owningCollection":{k:c.get(k) for k in ("uuid","name","handle")},"metadata":{k:v for k,v in x.get("metadata",{}).items() if k in ("dc.type","dc.identifier.state_name","dc.identifier.collection","dc.date.issued","dc.date.enact_date","dc.title","dc.identifier.act_number")}},ensure_ascii=True),flush=True)
    bundles=get("core/items/"+uid+"/bundles",size=20)
    for b in bundles.get("_embedded",{}).get("bundles",[]):
        print(json.dumps({"bundle":{k:b.get(k) for k in ("uuid","name","type")}},ensure_ascii=True),flush=True)
        if b.get("name","").upper()=="ORIGINAL":
            bits=get("core/bundles/"+b["uuid"]+"/bitstreams",size=20)
            print(json.dumps({"bitstreams":[{k:q.get(k) for k in ("uuid","name","sizeBytes","bundleName","type")} | {"links":list(q.get("_links",{})),"metadata":q.get("metadata",{})} for q in bits.get("_embedded",{}).get("bitstreams",[])[:5]]},ensure_ascii=True),flush=True)
            return True
    return False

def main():
    ok=0
    for state,uid in COMMUNITIES.items():
        try:
            cols=get("core/communities/"+uid+"/collections",size=50)
            subs=get("core/communities/"+uid+"/subcommunities",size=50)
            print(json.dumps({"state":state,"directCollections":describe(cols),"subcommunities":describe(subs)},ensure_ascii=True),flush=True)
            # Use the verified community scope; inspect ordering and document type.
            d=get("discover/search/objects",scope=uid,dsoType="item",size=3,sort="dc.date.issued,DESC")
            print(json.dumps({"state":state,"returnedScope":d.get("scope"),"sort":d.get("sort"),"scopedSearch":describe(d)},ensure_ascii=True),flush=True)
            for x in objects(d)[:1]:
                if x.get("type")=="item" and sample_item(x):
                    ok+=1
        except Exception as e:
            print(json.dumps({"state":state,"error":str(e)[:300]}),flush=True)
    if not ok:
        raise RuntimeError("No scoped item bundle verified")
if __name__=="__main__":
    main()
