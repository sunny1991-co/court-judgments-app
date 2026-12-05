// Pure section search helpers; shared by Android UI and Node regression tests.
"use strict";
const SectionSearch = (() => {
  const aliases = {
    BNS:["BNS","बीएनएस","भारतीय न्याय संहिता","Bharatiya Nyaya Sanhita"],
    BNSS:["BNSS","बीएनएसएस","भारतीय नागरिक सुरक्षा संहिता","Bharatiya Nagarik Suraksha Sanhita"],
    BSA:["BSA","बीएसए","भारतीय साक्ष्य अधिनियम","Bharatiya Sakshya Adhiniyam"],
    IPC:["IPC","आईपीसी","भारतीय दंड संहिता","भारतीय दण्ड संहिता","Indian Penal Code"],
    CRPC:["CRPC","CR.P.C.","सीआरपीसी","दंड प्रक्रिया संहिता","दण्ड प्रक्रिया संहिता","Code of Criminal Procedure"],
    IEA:["IEA","Evidence Act","Indian Evidence Act","साक्ष्य अधिनियम"]
  };
  const oldToNew={IPC:"BNS",CRPC:"BNSS",IEA:"BSA"};
  const digits=s=>String(s??"").replace(/[०-९]/g,d=>String("०१२३४५६७८९".indexOf(d))).trim();
  const key=s=>digits(s).replace(/\s+/g,"").toUpperCase();
  const base=s=>(key(s).match(/^\d{1,3}[A-Z]{0,2}/)||[])[0]||"";
  const escape=s=>s.replace(/[.*+?^$\{\}()|[\]\\]/g,"\\$&");
  const all=Object.entries(aliases).flatMap(([id,arr])=>arr.map(a=>[id,a])).sort((a,b)=>b[1].length-a[1].length);
  const marker="(?:धारा|section|sec\\.?|dhara|u/s|s\\.)";
  const number="(\\d{1,3}[A-Z]{0,2}(?:\\s*\\(\\s*[A-Z0-9]+\\s*\\))*)";
  function parse(raw, selected="BNS", mode="new") {
    let q=digits(raw).replace(/\s+/g," ").trim(), id="";
    for(const [k,a] of all){
      const p=escape(a);
      let m=q.match(new RegExp("^"+p+"(?=\\s|\\d|$)\\s*(.*)$","i"));
      if(m){id=k;q=m[1].trim();break;}
      m=q.match(new RegExp("^(.*?)\\s+(?:of\\s+(?:the\\s+)?)?"+p+"$","i"));
      if(m){id=k;q=m[1].trim();break;}
    }
    const law=id?(oldToNew[id]||id):selected;
    const old=id?Boolean(oldToNew[id]):mode==="old";
    const m=q.match(new RegExp("^(?:"+marker+"\\s*)?"+number+"\\s*\\.?$","i"));
    return {law,mode:old?"old":"new",number:m?key(m[1]):"",base:m?base(m[1]):"",keyword:q,explicit:!!id,invalidNumber:!m&&(/^\d/.test(q)||new RegExp("^"+marker,"i").test(q))};
  }
  function index(d) {
    const byNo=Object.create(null), oldIdx=Object.create(null);
    for(const s of d.sections)byNo[key(s.no)]=s;
    for(const r of d.old_to_new||[]){
      const k=base(r.old); if(k&&base(r.new))(oldIdx[k]??=[]).push(r);
    }
    return {byNo,oldIdx};
  }
  function numeric(d,p) {
    if(!p.number)return [];
    if(p.mode==="new"){const s=d.byNo[p.base];return s?[{section:s,refs:[],parent:p.number!==p.base}]:[];}
    const groups=new Map();
    for(const r of d.oldIdx[p.base]||[]){
      const n=base(r.new),s=d.byNo[n];if(!s)continue;
      if(!groups.has(n))groups.set(n,{section:s,refs:[],parent:p.number!==p.base});
      const a=groups.get(n).refs,v=key(r.new);if(!a.includes(v))a.push(v);
    }
    return [...groups.values()];
  }
  return {parse,index,numeric,key,base};
})();
if(typeof module!=="undefined")module.exports=SectionSearch;
