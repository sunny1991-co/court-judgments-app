const assert = require("node:assert/strict"), path = require("node:path");
const W = path.join(__dirname, "../app/src/main/assets/www/");
const R = require(W + "combine.js"), bns = require(W + "bns.json"), bnss = require(W + "bnss.json"), states = require(W + "state-amendments.json");

// 1. the s.359 tables were copied correctly: every entry is in the right table of the official text
const t359 = bnss.sections.find(s => s.no === "359").text;
const t1 = t359.slice(0, t359.indexOf("(2) The offences punishable")), t2 = t359.slice(t359.indexOf("(2) The offences punishable"), t359.indexOf("(3) When an offence"));
function inTable(tbl, k) {
  const base = k.split("(")[0], sub = k.slice(base.length);
  const esc = x => x.replace(/[()]/g, ch => "\\" + ch);
  const re = new RegExp("(^|[\\s,])" + esc(base) + (sub ? esc(sub) : "(?![\\d(])"));
  return re.test(tbl);
}
for (const k of Object.keys(R.FREE)) assert.ok(inTable(t1, k), "359(1) missing " + k);
for (const k of Object.keys(R.COURT)) assert.ok(inTable(t2, k), "359(2) missing " + k);
// and each is a real BNS schedule row
const rows = new Set(bns.sections.flatMap(s => (s.schedule || []).map(e => e.section.replace(/\s+/g, ""))));
for (const k of [...Object.keys(R.FREE), ...Object.keys(R.COURT)]) assert.ok(rows.has(k) || bns.sections.some(s => s.no === k), "not a BNS row: " + k);
assert.equal(R.compound("318(4)").kind, "court");
assert.equal(R.compound("318(2)").kind, "free");
assert.equal(R.compound("103").kind, "none");
assert.equal(R.compound("351").kind, "depends");

// 2. maximum punishment reading
assert.equal(R.maxOf("Imprisonment for 7 years and fine.").years, 7);
assert.equal(R.maxOf("Imprisonment for not less than 10 years but which may extend to imprisonment for life and fine.").rank, 2);
assert.equal(R.maxOf("Death or imprisonment for life and fine.").rank, 3);
assert.equal(R.maxOf("Simple imprisonment for 24 hours, or fine of 1,000 rupees, or both or with community service.").rank, 1);
assert.ok(R.maxOf("Imprisonment for 6 months, or fine, or both.").years < 1);
assert.equal(R.maxOf("Same as for offence abetted."), null);

// 3. whole-case reports
const sec = n => { const base = n.replace(/\(.*/, ""), s = bns.sections.find(x => x.no === base);
  return { label: "BNS " + n, no: n, entries: (s.schedule || []).filter(e => !e.heading && (n.includes("(") ? e.section === n : true)) }; };
const titles = (list, st, others = []) => R.build(list.map(sec), others, states, st).out.map(o => o.icon + o.title + " " + o.text + " " + o.basis);
let r = titles(["115(2)", "352", "351(2)", "324(4)"], "");
assert.ok(r.some(x => x.includes("सभी धाराएँ असंज्ञेय") && x.includes("2(1)(h)")), r.join("\n"));
assert.ok(r.some(x => x.includes("सभी धाराएँ जमानतीय") && x.includes("478")));
assert.ok(r.some(x => x.includes("बिना वारंट गिरफ्तारी नहीं")));
assert.ok(r.some(x => x.includes("सारांश विचारण संभव")));
assert.ok(r.some(x => x.includes("सभी धाराएँ समझौता-योग्य")));
assert.ok(r.some(x => x.includes("सबसे बड़ी सजा: BNS 352, BNS 351(2), BNS 324(4)")), "ties listed");
r = titles(["115(2)", "352", "351(2)", "324(4)"], "up");
assert.ok(r.some(x => x.includes("मामला संज्ञेय") && x.includes("351(2) (उत्तर प्रदेश)") && x.includes("174(4)")), r.join("\n"));
assert.ok(r.some(x => x.includes("जमानत अधिकार नहीं") && x.includes("351(2) (उत्तर प्रदेश)")));
assert.ok(r.some(x => x.includes("35(1)(b)")));
r = titles(["351(3)"], "up");   // disputed in UP: never a firm answer
assert.ok(r.some(x => x.includes("संज्ञेयता पक्की नहीं")) && !r.some(x => x.includes("मामला संज्ञेय")), r.join("\n"));
r = titles(["103", "3(5)"], "");
assert.ok(r.some(x => x.includes("सत्र न्यायालय")) && r.some(x => x.includes("मृत्यु दंड")));
assert.ok(!r.some(x => x.includes("सारांश विचारण")) && !r.some(x => x.includes("35(1)(b)")));
assert.ok(r.some(x => x.includes("मूल अपराध के अनुसार: BNS 3(5)")), "3(5) follows the main offence (359(3))");
r = titles(["318(4)", "336(3)"], "");
assert.ok(r.some(x => x.includes("अदालत की अनुमति से: BNS 318(4)") && x.includes("समझौता-योग्य नहीं: BNS 336(3)")));
const rep = R.build([sec("318(4)")], [{ label: "NDPS 20", kind: "special" }, { label: "BNSS 35", kind: "procedure" }], states, "");
assert.ok(rep.notes.some(n => n.includes("NDPS 20")) && rep.notes.some(n => n.includes("BNSS 35")));
console.log("combine ok");

// BNSS 359 tables must match the official section text shipped in bnss.json.
{
  const C = require("../app/src/main/assets/www/combine.js");
  const d = JSON.parse(require("node:fs").readFileSync(require("node:path").join(__dirname, "../app/src/main/assets/www/bnss.json"), "utf8"));
  const t = d.sections.find(s => s.no === "359").text.split("\n");
  const ext = p => { const s = new Set(); for (const m of p.replace(/2023/g, "").replace(/section\s+\d+\(\d\)/gi, "").matchAll(/(?:^|[\s,])(\d{2,3}(?:\([0-9a-z]+\))?)(?=[\s,]|$)/g)) s.add(m[1]); return [...s].sort(); };
  const free = ext(t[0]), court = ext(t[1]);
  require("node:assert/strict").deepEqual(free, Object.keys(C.FREE).sort(), "359(1) table");
  // 356(2) is in both tables: ordinary defamation is 359(1); the President/Governor/Minister
  // case on a public-prosecutor complaint is 359(2) — the FREE entry carries that exception.
  require("node:assert/strict").deepEqual(court.filter(x => x !== "356(2)"), Object.keys(C.COURT).sort(), "359(2) table");
  require("node:assert/strict").match(C.FREE["356(2)"], /राष्ट्रपति/);
  console.log("BNSS 359 compounding tables match official text PASS");
}
