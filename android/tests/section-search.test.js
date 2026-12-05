const assert=require("node:assert/strict");
const fs=require("node:fs"),path=require("node:path");
const root=path.join(__dirname,"../app/src/main/assets/www");
const S=require(path.join(root,"section-search.js"));
const laws={};for(const [law,n] of Object.entries({BNS:358,BNSS:531,BSA:170})){const d=JSON.parse(fs.readFileSync(path.join(root,law.toLowerCase()+".json"),"utf8"));Object.assign(d,S.index(d));assert.equal(d.sections.length,n);for(let i=1;i<=n;i++)assert.ok(d.byNo[i],law+" "+i);laws[law]=d;}
const cases=[["IPC 302","BNS","old","103"],["IPC 420","BNS","old","318"],["IPC 498A","BNS","old","85"],["CrPC 438","BNSS","old","482"],["Cr.P.C. 154","BNSS","old","173"],["CrPC 482","BNSS","old","528"],["BNSS 35","BNSS","new","35"],["BNS 318(4)","BNS","new","318"],["धारा ३१८(४)","BNS","new","318"],["धारा ४८२ BNSS","BNSS","new","482"],["IPC धारा ४२०","BNS","old","318"],["65B IEA","BSA","old","63"],["भारतीय न्याय संहिता १०३","BNS","new","103"]];
for(const [q,law,mode,target] of cases){const p=S.parse(q,q==="धारा ३१८(४)"?"BNS":"BSA",q==="धारा ३१८(४)"?"new":"old");assert.equal(p.law,law,q);assert.equal(p.mode,mode,q);assert.ok(S.numeric(laws[law],p).some(h=>h.section.no===target),q);}
assert.equal(S.parse("420","BNS","old").mode,"old");assert.equal(S.parse("318(4)","BNS","new").number,"318(4)");assert.equal(S.parse("302, 420","BNS","old").invalidNumber,true);assert.equal(S.numeric(laws.BNS,S.parse("BNS 999")).length,0);console.log("Section search data and regression cases PASS");
