const assert=require("node:assert/strict");
const fs=require("node:fs"),path=require("node:path");
const root=path.join(__dirname,"../app/src/main/assets/www");
const S=require(path.join(root,"section-search.js"));
const laws={};for(const [law,n] of Object.entries({BNS:358,BNSS:531,BSA:170})){const d=JSON.parse(fs.readFileSync(path.join(root,law.toLowerCase()+".json"),"utf8"));Object.assign(d,S.index(d));assert.equal(d.sections.length,n);for(let i=1;i<=n;i++)assert.ok(d.byNo[i],law+" "+i);laws[law]=d;}
const cases=[["IPC 302","BNS","old","103"],["IPC 420","BNS","old","318"],["IPC 498A","BNS","old","85"],["CrPC 438","BNSS","old","482"],["Cr.P.C. 154","BNSS","old","173"],["CrPC 482","BNSS","old","528"],["BNSS 35","BNSS","new","35"],["BNS 318(4)","BNS","new","318"],["धारा ३१८(४)","BNS","new","318"],["धारा ४८२ BNSS","BNSS","new","482"],["IPC धारा ४२०","BNS","old","318"],["65B IEA","BSA","old","63"],["भारतीय न्याय संहिता १०३","BNS","new","103"],["CrPC 41A","BNSS","old","35"],["IEA 27","BSA","old","23"],["Evidence Act 113B","BSA","old","118"],["IEA 114A","BSA","old","120"]];
for(const [q,law,mode,target] of cases){const p=S.parse(q,q==="धारा ३१८(४)"?"BNS":"BSA",q==="धारा ३१८(४)"?"new":"old");assert.equal(p.law,law,q);assert.equal(p.mode,mode,q);assert.ok(S.numeric(laws[law],p).some(h=>h.section.no===target),q);}
assert.equal(S.parse("420","BNS","old").mode,"old");assert.equal(S.parse("318(4)","BNS","new").number,"318(4)");assert.equal(S.parse("302, 420","BNS","old").invalidNumber,true);assert.equal(S.numeric(laws.BNS,S.parse("BNS 999")).length,0);console.log("Section search data and regression cases PASS");

const vm=require("node:vm");
const app=fs.readFileSync(path.join(root,"app.js"),"utf8");
const from=app.indexOf("const JUDGMENT_LAWS =");
const to=app.indexOf("function openJudgmentSection(",from);
assert.ok(from>=0&&to>from);
const ctx=vm.createContext({});
vm.runInContext(app.slice(from,to),ctx);
assert.equal(vm.runInContext('judgmentQuery("BNS","३१८ (४)","")',ctx),"Section 318(4) Bharatiya Nyaya Sanhita");
assert.equal(vm.runInContext('judgmentQuery("IPC","498a","")',ctx),"Section 498A Indian Penal Code");
assert.equal(vm.runInContext('judgmentQuery("OTHER","66D","Information Technology Act")',ctx),"Section 66D Information Technology Act");
assert.equal(vm.runInContext('judgmentQuery("","302","")',ctx),"");
assert.equal(vm.runInContext('judgmentQuery("BNS","318, 352","")',ctx),"");
assert.equal(vm.runInContext('judgmentSectionInput("BNS 318 (4)").no',ctx),"318(4)");
const home=fs.readFileSync(path.join(root,"index.html"),"utf8");
assert.deepEqual([...home.matchAll(/data-tab="([^"]+)"/g)].map(m=>m[1]),["fir","dhara","sc","kanoon","documents"]);
assert.match(home,/<template id="tpl-fir">/);
assert.match(app,/const raw=\(location.hash\|\|"#fir"\)/);
assert.match(app,/const tab=raw==="home"\?"fir":raw/);
assert.doesNotMatch(home,/<template id="tpl-home">/);
const groupStart=app.indexOf("const FEATURE_GROUPS ="), groupEnd=app.indexOf("function showFeatureNav(");
vm.runInContext(app.slice(groupStart,groupEnd),ctx);
for(const [key,group] of [["mapping","dhara"],["case-analysis","dhara"],["journal","sc"],["saved","sc"],["anuvad","documents"],["pdf","documents"],["draft","documents"]])assert.equal(vm.runInContext("featureGroup("+JSON.stringify(key)+")",ctx),group);
assert.match(home,/Paid Subscription \(पेड सदस्यता\) — अभी उपलब्ध नहीं/);
assert.doesNotMatch(home,/Gemini|API key/i);
console.log("Official court query and home UI regression PASS");
