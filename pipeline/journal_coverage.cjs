// Count actual searchable citation rows in the same snapshot that is deployed.
const fs=require("node:fs"), path=require("node:path"), zlib=require("node:zlib"), vm=require("node:vm");
const assert=require("node:assert/strict");
const dir=process.argv[2]||"web";
const app=fs.readFileSync("android/app/src/main/assets/www/app.js","utf8");
const start=app.indexOf("function journalCitations("), end=app.indexOf("async function showJournal(");
assert.ok(start>=0&&end>start);
const ctx=vm.createContext({});
vm.runInContext(app.slice(start,end),ctx);
const m=JSON.parse(fs.readFileSync(path.join(dir,"manifest.json")));
const journals=["AIR","SCC","SCR","CRILJ","NEUTRAL"];
const parallelPath=path.join(dir,"journal_parallel.json");
const parallel=fs.existsSync(parallelPath)?JSON.parse(fs.readFileSync(parallelPath)):null;
const report={schema:m.citation_schema||0,courts:{}};
function inspect(key,files){
  const result={rows:0,metadata:0,matched:0,counts:Object.fromEntries(journals.map(j=>[j,0])),samples:{}};
  for(const file of files){
    assert.match(file,/^[a-zA-Z0-9_.-]+\.json\.gz$/);
    const d=JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(dir,file))));
    const ci=d.cols.indexOf("citation");
    result.rows+=d.rows.length;
    if(ci<0){assert.ok(!m.citation_schema||m.citation_schema<1, "missing citation column: "+file);continue;}
    for(const r of d.rows){
      if(!r[ci])continue;
      result.metadata++;
      const matches=ctx.journalCitations(r[ci]);
      if(key==="SC"&&parallel)for(const x of ctx.officialParallel(r,d,parallel))matches.push(...ctx.journalCitations(x.citation));
      if(!matches.length)continue;
      result.matched++;
      for(const j of new Set(matches.map(x=>x.journal))){
        result.counts[j]++;
        if(!result.samples[j]){
          const x=matches.find(v=>v.journal===j);
          assert.ok(ctx.journalMatches(r[ci],j,x.year,x.page).length || (key==="SC"&&ctx.officialParallel(r,d,parallel).some(v=>ctx.journalMatches(v.citation,j,x.year,x.page).length)));
          result.samples[j]={citation:x.citation,file};
        }
      }
    }
  }
  report.courts[key]=result;
}
inspect("SC",[m.sc.file]);
assert.equal(report.courts.SC.rows,m.sc.count);
assert.ok(report.courts.SC.matched>0,"SC has no searchable citations");
for(const c of m.hc){
  inspect(c.code,c.shards.flatMap(s=>s.files));
  assert.equal(report.courts[c.code].rows,c.shards.reduce((n,s)=>n+s.count,0));
}
// Separate official links from the bulk index; no double-counting or PDF availability claim.
const pilot={kind:"official_source_references",count:0,courts:{},pdf_bytes_verified:false};
for(const c of m.hc){
  const entries=new Map();
  for(const shard of c.shards){
    for(const [citation,title,date,pdf] of ctx.mpOfficialCitationRows(c,shard.label,"NEUTRAL",0,"")){
      assert.match(pdf,/^https:\/\/mphc\.gov\.in\/upload\/[a-zA-Z0-9_\/.-]+\.pdf$/);
      assert.equal(ctx.journalMatches(citation,"NEUTRAL",+date.slice(0,4),citation.split(":").pop()).length,1);
      entries.set(citation,{citation,title,date,pdf});
    }
  }
  if(entries.size){
    pilot.courts[c.code]={count:entries.size,by_year:{},samples:[...entries.values()].slice(0,5)};
    for(const entry of entries.values()){
      const y=entry.date.slice(0,4), counts=pilot.courts[c.code].by_year;
      counts[y]=(counts[y]||0)+1;
    }
    pilot.count+=entries.size;
  }
}
// Partial or synthetic manifests may legitimately omit Madhya Pradesh.
if(m.hc.some(c=>/madhya\s+pradesh/i.test(c.name||"") && c.shards.some(s=>["2024","2025"].includes(String(s.label))))) {
  assert.ok(pilot.count>0,"No official MPHC reference reachable through manifest court/year selection");
}
report.official_mphc_references=pilot;
console.log("Journal coverage (actual data rows, not unique judgments):",JSON.stringify(report));
fs.writeFileSync(path.join(dir,"journal_coverage.json"),JSON.stringify(report));
