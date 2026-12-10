"""Discover Acts from verified jurisdiction-specific India Code collections.
Use only public HTTPS repository APIs, never community-wide mixed documents.
"""
import json
import re
from datetime import date
from urllib.parse import urlencode

API="https://indiacode.gov.in/server/api/"
UUID=re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
COLLECTIONS={
    "central": {"Acts":"69a0c1fb-7b22-4481-b16a-1dc59b5d02e6","Act Amendments":"27f13a58-d595-4aef-9d90-1d1170f1460e","Repeal Acts":"51639377-cbe3-4c6d-91bb-7823ed0ecd14","Acts Not Enforced":"0cd83ff0-bdab-463b-b322-d01f147ad474","Spent Acts":"07be89ff-3dd8-4f89-b48e-474dbeb0d5fe"},
    "up": {"Acts":"2f024a57-64fd-40c0-b2d0-ec0fa87200d1","Act Amendments":"ddf9dbce-199b-4e96-831d-5b9e36523aed","Repeal Acts":"188e5398-d488-40d6-9832-cd104c051f33","Acts Not Enforced":"b41f2de1-e2b8-4ed3-87b6-2dbd0449dd53","Spent Acts":"b56ffe12-a62d-41a7-af2f-0c9d7a90f39a"},
    "mp": {"Acts":"a49dac57-a4c2-4f8c-9f2d-8d97234abd84","Act Amendments":"df743a06-cd77-4bb2-948a-bc0ee74acd11","Repeal Acts":"92e50efb-4bf4-48ce-9177-e4413d7854c3","Acts Not Enforced":"9b2855a5-ff33-403f-9c4c-5c308e3151bf","Spent Acts":"276c164f-ec49-48ed-9487-b1ef8d86bad0"},
    "rj": {"Acts":"0467f6df-ce14-4899-be3a-3e34af983728","Act Amendments":"60f24372-7ec8-4014-b4fc-ebe3379635f8","Repeal Acts":"22e2f12e-825a-497a-98cb-3ea7057a2f9b","Acts Not Enforced":"bb923ca3-8c3f-4ff9-a914-b71e6564c8d1","Spent Acts":"a46b65c2-cb6c-46f8-a008-a2e06ef1f2f4"},
    "dl": {"Acts":"fab45c37-d2d4-4719-818a-b6358754e5a4","Act Amendments":"5b0173b0-63f2-4e06-9c59-b755be91a556","Repeal Acts":"acfae3d2-6c52-43f1-933d-84140e8975d9","Acts Not Enforced":"6b201972-ab72-477e-925f-bbbd1fb1712d","Spent Acts":"1b9ec9c5-7684-4634-863b-ab1460abec5a"}
}
TYPES={"Acts":"act catalogue entry","Act Amendments":"amendment","Repeal Acts":"repeal catalogue entry","Acts Not Enforced":"not-enforced catalogue entry","Spent Acts":"spent catalogue entry"}
PAGE_SIZE=20

def request(fetch,path,**params):
    raw,final=fetch(API+path+("?" + urlencode(params) if params else ""),4_000_000)
    if not final.startswith(API):
        raise ValueError("unexpected API final URL")
    data=json.loads(raw)
    if not isinstance(data,dict):
        raise ValueError("invalid API response")
    return data

def meta(x,key):
    vals=x.get("metadata",{}).get(key,[])
    return str(vals[0].get("value","")) if vals else ""

def page(fetch,state,category,uid,n):
    data=request(fetch,"discover/search/objects",scope=uid,dsoType="item",size=PAGE_SIZE,page=n,sort="dc.date.issued,DESC")
    if data.get("scope")!=uid or data.get("sort")!={"by":"dc.date.issued","order":"DESC"}:
        raise ValueError("unverified search scope or sorting")
    results=data["_embedded"]["searchResult"]
    pg=results["page"]
    if pg["number"]!=n or pg["size"]!=PAGE_SIZE:
        raise ValueError("unexpected pagination")
    rows=[]
    for obj in results.get("_embedded",{}).get("objects",[]):
        x=obj.get("_embedded",{}).get("indexableObject",{})
        item=x.get("uuid","")
        if x.get("type")!="item" or not UUID.fullmatch(item):
            raise ValueError("unexpected item")
        title=meta(x,"dc.title") or x.get("name","")
        if not title or len(title)>600:
            raise ValueError("invalid title")
        issued=meta(x,"dc.date.issued")
        rows.append({"title":title,"hi":meta(x,"dc.title.regional"),"state":state,"date":issued,"type":TYPES[category],"url":API+"core/items/"+item,"pdfs":[],"india_item":item,"india_collection":uid,"india_category":category})
    return rows,int(pg["totalPages"]),int(pg["totalElements"])

def resolve(fetch,item,cap):
    uid=item["india_item"]
    col=item["india_collection"]
    state=item["state"]
    category=item["india_category"]
    if not UUID.fullmatch(uid) or COLLECTIONS.get(state,{}).get(category)!=col:
        raise ValueError("unknown jurisdiction or collection")
    actual=request(fetch,"core/items/"+uid+"/owningCollection")
    if actual.get("uuid")!=col or actual.get("name")!=category:
        raise ValueError("item is not owned by expected legal collection")
    bundles=request(fetch,"core/items/"+uid+"/bundles",size=50)
    links=[]
    for b in bundles.get("_embedded",{}).get("bundles",[]):
        bid=b.get("uuid","")
        if b.get("name")!="ORIGINAL" or not UUID.fullmatch(bid):
            continue
        for n in range(5):
            bits=request(fetch,"core/bundles/"+bid+"/bitstreams",size=50,page=n)
            for q in bits.get("_embedded",{}).get("bitstreams",[]):
                qid=q.get("uuid","")
                if q.get("name","").lower().endswith(".pdf") and UUID.fullmatch(qid) and 0<int(q.get("sizeBytes",0))<=cap:
                    links.append(API+"core/bitstreams/"+qid+"/content")
            if n+1>=int(bits.get("page",{}).get("totalPages",1)):
                break
    if not links:
        raise ValueError("no eligible original PDF")
    return list(dict.fromkeys(links))

def discover(fetch,index):
    """Refresh recent pages; advance historical cursors one page per run.
    Keep source category and progress separate from claims about legal force.
    """
    offsets=index.setdefault("india_offsets",{})
    stats=index.setdefault("india_catalogue",{})
    for state,cols in COLLECTIONS.items():
        for category,uid in cols.items():
            key=state+":"+category
            try:
                recent,pages,total=page(fetch,state,category,uid,0)
                stats[key]={"total_items":total,"total_pages":pages,"checked":date.today().isoformat()}
                yield from recent
                if pages>1:
                    n=max(1,min(int(offsets.get(key,1)),pages-1))
                    older,_,_=page(fetch,state,category,uid,n)
                    yield from older
                    offsets[key]=n+1 if n+1<pages else 1
                else:
                    offsets[key]=1
                print("India Code catalogue",key,total,"items",flush=True)
            except Exception as e:
                stats.setdefault(key,{})["error"]=str(e)[:200]
                print("India Code catalogue unavailable",key,str(e)[:180],flush=True)
