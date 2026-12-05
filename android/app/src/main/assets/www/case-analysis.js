"use strict";
const CaseAnalysis = (() => {
  const aliases={POCSO:"POCSO",NDPS:"NDPS",IT:"IT","IT ACT":"IT",DOWRY:"DOWRY","DP ACT":"DOWRY","DOWRY ACT":"DOWRY",SCST:"SCST","SC/ST":"SCST","SC ST":"SCST",ARMS:"ARMS","ARMS ACT":"ARMS",MV:"MV","MV ACT":"MV",NI:"NI","NI ACT":"NI",UPG:"UPG","UP GANGSTER":"UPG","GANGSTER ACT":"UPG"};
  const prefixes=Object.keys(aliases).sort((a,b)=>b.length-a.length);
  const primary={IPC:["BNS","old"],CRPC:["BNSS","old"],IEA:["BSA","old"],BNS:["BNS","new"],BNSS:["BNSS","new"],BSA:["BSA","new"]};
  const clean=s=>String(s||"").replace(/[०-९]/g,d=>String("०१२३४५६७८९".indexOf(d))).trim();
  function split(raw,defaultLaw){
    let current=defaultLaw;return clean(raw).split(/[,;\n]+/).map(x=>x.trim()).filter(Boolean).map(x=>{
      const upper=x.toUpperCase();let explicit=false,rest=x;
      for(const a of [...prefixes,...Object.keys(primary)].sort((a,b)=>b.length-a.length)){
        if(upper===a||upper.startsWith(a+" ")||upper.startsWith(a+":")){current=aliases[a]||a;rest=x.slice(a.length).replace(/^[\s:]+/,"");explicit=true;break;}
      }
      const num=rest.replace(/^(?:section|धारा|sec\.?)\s*/i,"").replace(/\s/g,"");
      if(!/^\d{1,3}[A-Z]{0,2}(?:\([A-Z0-9]+\))*$/i.test(num))return {raw:x,error:"एक स्पष्ट कानून और धारा नंबर लिखें"};
      if(!primary[current]&&!Object.values(aliases).includes(current))return {raw:x,error:"कानून नहीं पहचाना गया"};
      return {raw:x,law:current,no:num,explicit};
    });
  }
  function findSpecial(data,law,no){
    const a=data.acts[law];if(!a)return null;
    const k=String(no).toUpperCase(),entry=Object.entries(a.rows).find(([n])=>n.toUpperCase()===k);
    if(entry)return {act:a,key:entry[0],row:entry[1],parent:false};
    const b=k.match(/^\d+[A-Z]*/)?.[0],parent=Object.entries(a.rows).find(([n])=>n.toUpperCase()===b);
    return parent?{act:a,key:parent[0],row:parent[1],parent:true}:{act:a,key:k,row:null,parent:false};
  }
  return {split,findSpecial,primary};
})();
if(typeof module!=="undefined")module.exports=CaseAnalysis;
