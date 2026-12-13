const assert = require("node:assert/strict"), path = require("node:path");
const W = path.join(__dirname, "../app/src/main/assets/www/");
global.Saar = require(W + "saar.js");
const R = require(W + "combine.js"), B = require(W + "bail.js");
const bns = require(W + "bns.json"), bnss = require(W + "bnss.json"), states = require(W + "state-amendments.json");
const sec = n => { const s = bns.sections.find(x => x.no === n.replace(/\(.*$/, ""));
  return { label: "BNS " + n, no: n, entries: (s.schedule || []).filter(e => !e.heading && (n.includes("(") ? e.section === n : true)) }; };
const run = (list, special = false) => B.grounds(R.build(list.map(sec), [], states, "").rows, special);
const find = (g, t) => g.find(x => x.title.includes(t));

// 1. statutory text actually contains what each ground relies on
const T = n => bnss.sections.find(s => s.no === n).text;
assert.match(T("478"), /unable to give bail bond within a week/);
assert.match(T("480"), /child or is a woman or is sick or infirm/);
assert.match(T("480"), /beyond the first fifteen days shall not be sufficient ground/);
assert.match(T("187"), /ninety days, where the investigation relates to an offence punishable with death, imprisonment for life or imprisonment for a term of ten years or more/);
assert.match(T("479"), /one-half of the maximum period/); assert.match(T("479"), /one-third/); assert.match(T("479"), /more than one offence or in multiple cases/);
assert.match(T("482"), /section 65 and sub-section \(2\) of section 70/);

// 2. bailable, non-cognizable hurt: 115(2) — 1 year maximum
let g = run(["115(2)"]);
assert.ok(find(g, "जमानतीय अपराध")); assert.ok(!find(g, "अजमानतीय")); assert.ok(!find(g, "7 वर्ष")); assert.ok(!find(g, "अग्रिम"));
assert.match(find(g, "डिफ़ॉल्ट").text, /60 दिन/);
assert.match(find(g, "विचाराधीन").text, /आधी अवधि \(6 माह\)/);

// 3. cheating 318(4): 7 years, cognizable, non-bailable
g = run(["318(4)"]);
assert.deepEqual(find(g, "7 वर्ष").cases, ["arnesh", "antil"]);
assert.ok(find(g, "अजमानतीय")); assert.deepEqual(find(g, "अग्रिम").cases, ["sibbia", "sushila"]);
assert.match(find(g, "डिफ़ॉल्ट").text, /60 दिन/);
assert.match(find(g, "विचाराधीन").text, /3 वर्ष 6 माह/);

// 4. murder 103(1): 90 days, s.479 half-period rule does not apply
g = run(["103(1)"]);
assert.match(find(g, "डिफ़ॉल्ट").text, /90 दिन/); assert.match(find(g, "विचाराधीन").text, /लागू नहीं/); assert.ok(!find(g, "7 वर्ष"));

// 5. 65(1) rape of a woman under sixteen: anticipatory bail barred by 482(4)
g = run(["65(1)"]);
assert.match(find(g, "अग्रिम").text, /482\(4\)/); assert.deepEqual(find(g, "अग्रिम").cases, []);

// 6. two offences: 479(2) warning
g = run(["115(2)", "352"]);
assert.match(find(g, "विचाराधीन").text, /479\(2\)/);

// 7. every judgment is a Supreme Court Reports record whose PDF path matches its citation
for (const [id, j] of Object.entries(B.J)) {
  // "(ADDL.)" volumes (e.g. [2011] 13 (ADDL.) S.C.R. 309) share the volume's PDF path
  const m = j.scr.match(/^\[(\d{4})\] (SUPP\. )?(\d+) (?:\(ADDL\.\) )?S\.C\.R\. (\d+)$/); assert.ok(m, id);
  assert.equal(j.path.replace(/^S_/, ""), `${m[1]}_${m[3]}_${m[4]}_${j.path.split("_").pop()}`, id);
  assert.equal(!!m[2], j.path.startsWith("S_"), id);
  assert.equal(j.year, +m[1], id); assert.ok(j.date.startsWith(m[1]), id); assert.match(j.insc, new RegExp("^" + m[1] + " INSC \\d+$"), id);
  assert.match(B.pdf(id), /^https:\/\/indian-supreme-court-judgments\.s3\.ap-south-1\.amazonaws\.com\/data\/pdf\/year=\d{4}\/english\/.+_EN\.pdf$/);
}
// every case a ground cites exists
for (const list of [["115(2)"], ["318(4)"], ["103(1)"], ["65(1)"], ["115(2)", "352"]]) for (const x of run(list, true)) for (const id of x.cases) assert.ok(B.J[id], id);
console.log("Bail grounds statutory text, scenarios and judgment records PASS");
