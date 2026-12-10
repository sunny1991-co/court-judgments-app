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

def main():
    probes=[("core/communities/search/top",{"size":50}),("core/collections",{"size":50}),("discover/search/objects",{"query":"Rajasthan","dsoType":"collection","size":5}),("discover/search/objects",{"query":"Central","dsoType":"collection","size":5}),("discover/search/objects",{"query":"Delhi Rent Control Act","dsoType":"item","size":3})]
    ok=0
    for path,params in probes:
        try:
            d=get(path,**params)
            print(json.dumps({"path":path,"params":params,"response":describe(d)},ensure_ascii=True),flush=True)
            ok+=1
        except Exception as e:
            print(json.dumps({"path":path,"params":params,"error":str(e)[:200]}),flush=True)
    if not ok:
        raise RuntimeError("No public API response verified")
if __name__=="__main__":
    main()
