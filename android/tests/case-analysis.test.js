const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const root=path.join(__dirname,"../app/src/main/assets/www"), C=require(path.join(root,"case-analysis.js")), S=require(path.join(root,"section-search.js")), d=JSON.parse(fs.readFileSync(path.join(root,"special-laws.json"),"utf8"));
const rows=C.split("BNS 115(2), 352, 351(2)\nPOCSO 8; IT 66D\nSC/ST 3(1)(r)\nNDPS 21", "BNSS");
assert.deepEqual(rows.map(r=>r.law),["BNS","BNS","BNS","POCSO","IT","SCST","NDPS"]);
assert.ok(C.findSpecial(d,"SCST","3(1)(r)").row);
assert.ok(C.findSpecial(d,"IT","66d").row);
assert.equal(C.findSpecial(d,"POCSO","4(1)").parent,true);
assert.equal(C.findSpecial(d,"NDPS","999").row,null);
assert.ok(C.split("BNS ३१८(४)","BNSS")[0].no==="318(4)");
assert.ok(C.split("unknown 123","BNS")[0].error);
for(const a of Object.values(d.acts)){assert.ok(a.source.startsWith("https://www.indiacode.nic.in/"));assert.ok(a.rule);for(const [k,v] of Object.entries(a.rows)){assert.ok(/^\d/.test(k));assert.equal(v.length,2);assert.ok(v.every(Boolean));}}
console.log("Case analysis regression PASS",Object.values(d.acts).reduce((n,a)=>n+Object.keys(a.rows).length,0));

assert.deepEqual(C.split("BNS 318(4), 352 + IT 66D; पॉक्सो 8","BNSS").map(r=>[r.law,r.no]),[["BNS","318(4)"],["BNS","352"],["IT","66D"],["POCSO","8"]]);
assert.deepEqual(C.split("103 BNS, 66D IT","BNS").map(r=>r.law),["BNS","IT"]);
assert.deepEqual(C.split("बीएनएस १०३ और आईटी एक्ट ६६D","BNSS").map(r=>[r.law,r.no]),[["BNS","103"],["IT","66D"]]);
assert.equal(C.unique(C.split("103, 103, IT 66D","BNS")).length,2);
assert.deepEqual(C.split("BNS 103 352","BNSS").map(r=>r.no),["103","352"]);
