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

// The separate official MP High Court collector is published as mphc_cit_index.json
// plus yearly shards. Count its real rows here; the five static pilot links above
// are only a fallback and must not be mistaken for the full official database.
const mphcIndexFile=path.join(dir,"mphc_cit_index.json");
const mphcDb={published:false,rows:0,neutral_citation_rows:0,afr_rows:0,hindi_pdf_rows:0,pdf_rows:0,years:{},citation_days_read:0,oldest_day_read:null};
const isOfficialPdf=value=>{
  // Match the collector's trust boundary: exact HTTPS mphc.gov.in host, no
  // port/query/fragment, and a PDF path. The court uses more than one public
  // directory for English and Hindi orders; do not assume a fixed path prefix
  // or reject percent-encoded spaces in official filenames.
  const raw=String(value||"");
  const match=raw.match(/^https:\/\/mphc\.gov\.in(\/[^?#]*)$/i);
  if(!match)return false;
  let decoded; try{decoded=decodeURIComponent(match[1]);}catch{return false;}
  if(!decoded.toLowerCase().endsWith(".pdf") || decoded.includes("\\") ||
     /[\u0000-\u001f\u007f]/.test(decoded))return false;
  return !decoded.split("/").some(part=>part==="."||part==="..");
};

if(fs.existsSync(mphcIndexFile)){
  const idx=JSON.parse(fs.readFileSync(mphcIndexFile));
  assert.ok(idx.years&&typeof idx.years==="object"&&!Array.isArray(idx.years),"invalid MPHC year index");
  for(const [year,info] of Object.entries(idx.years).sort((a,b)=>a[0].localeCompare(b[0]))){
    if(year.length!==4 || ![...year].every(ch=>ch>="0"&&ch<="9")) throw new Error("invalid MPHC year");
    assert.ok(info && info.file === "mphc_cit_" + year + ".json.gz","invalid MPHC shard name");
    const d=JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(dir,info.file))));
    assert.ok(Array.isArray(d.cols)&&Array.isArray(d.rows));
    const at=Object.fromEntries(["citation","pdf","hi_pdf","afr","date"].map(k=>[k,d.cols.indexOf(k)]));
    for(const k of ["citation","pdf","hi_pdf","afr","date"])assert.ok(at[k]>=0,"MPHC shard missing "+k);
    // A year file holds the judgments listed in that year, plus copies of rows whose
    // neutral citation is of that year but which were listed in the next/previous year.
    // Copies are checked but counted once, in their listing year.
    const all={rows:d.rows.length,citations:0,afr:0,hindi:0,copies:0};
    const n={rows:0,citations:0,afr:0,hindi:0,pdf:0};
    for(const r of d.rows){
      const citation=String(r[at.citation]||""),pdf=String(r[at.pdf]||""),hi=String(r[at.hi_pdf]||"");
      const listed=String(r[at.date]||"").slice(0,4),copy=listed!==year;
      if(copy){assert.ok(citation&&citation.slice(0,4)===year,"MPHC row in wrong year file "+year);all.copies++;}
      if(citation){
        // Rows are stored by listing date; the official citation year may be one year earlier or later.
        const match=citation.match(/^((?:19|20)\d{2}):MPHC-(JBP|IND|GWL):(\d{1,7})$/);
        assert.ok(match,"invalid official MPHC neutral citation");
        const cy=match[1];
        assert.ok(Math.abs(+cy - +listed)<=1,"MPHC citation year differs from judgment year by more than one");
        assert.equal(ctx.journalMatches(citation,"NEUTRAL",+cy,match[3]).length,1,"invalid official MPHC neutral citation");
        all.citations++;
      }
      if(Number(r[at.afr]))all.afr++;
      if(hi)all.hindi++;
      if(pdf)assert.ok(isOfficialPdf(pdf),"invalid official MPHC PDF URL");
      if(hi)assert.ok(isOfficialPdf(hi),"invalid official MPHC Hindi PDF URL");
      if(copy)continue;
      n.rows++;if(citation)n.citations++;if(Number(r[at.afr]))n.afr++;if(hi)n.hindi++;if(pdf)n.pdf++;
    }
    for(const k of ["rows","citations","afr","hindi"])assert.equal(all[k],Number(info[k]),"MPHC index mismatch "+year+" "+k);
    if(info.copies!==undefined)assert.equal(all.copies,Number(info.copies),"MPHC index mismatch "+year+" copies");
    mphcDb.rows+=n.rows;mphcDb.neutral_citation_rows+=n.citations;mphcDb.afr_rows+=n.afr;mphcDb.hindi_pdf_rows+=n.hindi;mphcDb.pdf_rows+=n.pdf;
    mphcDb.years[year]=n;
  }
  mphcDb.published=Object.keys(mphcDb.years).length>0;
  mphcDb.citation_days_read=Number(idx.citation_days_read||0);
  mphcDb.oldest_day_read=idx.oldest_day_read||null;
}
report.official_mphc_database=mphcDb;
console.log("Journal coverage (actual data rows, not unique judgments):",JSON.stringify(report));
fs.writeFileSync(path.join(dir,"journal_coverage.json"),JSON.stringify(report));
