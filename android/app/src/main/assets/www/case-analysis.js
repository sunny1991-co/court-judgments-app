"use strict";
const CaseAnalysis = (() => {
  const aliases={POCSO:"POCSO",NDPS:"NDPS",IT:"IT","IT ACT":"IT",DOWRY:"DOWRY","DP ACT":"DOWRY","DOWRY ACT":"DOWRY",SCST:"SCST","SC/ST":"SCST","SC ST":"SCST",ARMS:"ARMS","ARMS ACT":"ARMS",MV:"MV","MV ACT":"MV",NI:"NI","NI ACT":"NI",UPG:"UPG","UP GANGSTER":"UPG","GANGSTER ACT":"UPG"};
  Object.assign(aliases,{"आईटी":"IT","आईटी एक्ट":"IT","सूचना प्रौद्योगिकी अधिनियम":"IT","पॉक्सो":"POCSO","एनडीपीएस":"NDPS","एससी/एसटी":"SCST","बीएनएस":"BNS","बीएनएसएस":"BNSS","बीएसए":"BSA","आईपीसी":"IPC","सीआरपीसी":"CRPC","भारतीय न्याय संहिता":"BNS","भारतीय नागरिक सुरक्षा संहिता":"BNSS","भारतीय साक्ष्य अधिनियम":"BSA"});
  const prefixes=Object.keys(aliases).sort((a,b)=>b.length-a.length);
  const primary={IPC:["BNS","old"],CRPC:["BNSS","old"],IEA:["BSA","old"],BNS:["BNS","new"],BNSS:["BNSS","new"],BSA:["BSA","new"]};
  const clean=s=>String(s||"").replace(/[०-९]/g,d=>String("०१२३४५६७८९".indexOf(d))).trim();
  function split(raw,defaultLaw){
    let current=defaultLaw;
    const keys=[...prefixes,...Object.keys(primary)].sort((a,b)=>b.length-a.length);
    const mark=/^(?:section|धारा|sec\.?|dhara|u\/s)\s*/i;
    const suffixes={"ए":"A","बी":"B","सी":"C","डी":"D","ई":"E","एफ":"F"};
    const normalized=clean(raw).replace(/(\d)\s*(एफ|ए|बी|सी|डी|ई)(?=$|[\s,;+/।(])/g,(_,digit,letter)=>digit+suffixes[letter]);
    // A law followed by a number starts a new group; retain suffix forms like "420 IPC".
    const nextLaw=new RegExp("(\\d[A-Z]{0,2}|\\))\\s+(?=(?:"+keys.join("|")+")\\s*:?\\s*(?:(?:धारा|section|sec\\.?|dhara|u/s)\\s*)?\\d)","gi");
    return normalized.replace(nextLaw,"$1,").split(/[,;+\n।]+|\s+(?:और|एवं|and|&)\s+/i).map(x=>x.trim()).filter(Boolean).flatMap(x=>{
      let rest=x.replace(mark,""),explicit=false;
      for(const k of keys){
        const u=rest.toUpperCase();
        if(u.startsWith(k)&&(!u[k.length]||/[\s:\d]/.test(u[k.length]))){current=aliases[k]||k;rest=rest.slice(k.length).replace(/^[\s:]+/,"").replace(mark,"");explicit=true;break;}
        if(u.endsWith(" "+k)){current=aliases[k]||k;rest=rest.slice(0,-k.length).trim();explicit=true;break;}
      }
      const nums=rest.replace(/\s*\(\s*/g,"(").replace(/\s*\)/g,")").split(/[\s/]+/).filter(Boolean);
      if(!nums.length||nums.some(n=>!/^\d{1,3}[A-Z]{0,2}(?:\([A-Z0-9]+\))*$/i.test(n)))return [{raw:x,error:"एक स्पष्ट कानून और धारा नंबर लिखें"}];
      if(!current)return [{raw:x,error:"इस नंबर का कानून चुनें या नंबर से पहले कानून का नाम लिखें।"}];
      if(!primary[current]&&!Object.values(aliases).includes(current))return [{raw:x,error:"कानून नहीं पहचाना गया"}];
      return nums.map(no=>({raw:x,law:current,no:no.toUpperCase(),explicit}));
    });
  }
  function unique(rows){const seen=new Set();return rows.filter(r=>{if(r.error)return true;const k=r.law+":"+r.no;if(seen.has(k))return false;seen.add(k);return true;});}
  function findSpecial(data,law,no){
    const a=data.acts[law];if(!a)return null;
    const k=String(no).toUpperCase(),entry=Object.entries(a.rows).find(([n])=>n.toUpperCase()===k);
    if(entry)return {act:a,key:entry[0],row:entry[1],parent:false};
    const b=k.match(/^\d+[A-Z]*/)?.[0],parent=Object.entries(a.rows).find(([n])=>n.toUpperCase()===b);
    return parent?{act:a,key:parent[0],row:parent[1],parent:true}:{act:a,key:k,row:null,parent:false};
  }
  return {split,findSpecial,primary,unique};
})();
if(typeof module!=="undefined")module.exports=CaseAnalysis;
