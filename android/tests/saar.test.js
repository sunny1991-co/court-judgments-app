const assert = require("node:assert/strict"), path = require("node:path");
const W = path.join(__dirname, "../app/src/main/assets/www/");
const S = require(W + "saar.js"), bns = require(W + "bns.json");

const rows = bns.sections.flatMap(s => (s.schedule || []).filter(e => !e.heading));
const puns = [...new Set(rows.map(e => (e.punishment || "").trim()).filter(Boolean))];
const fail = puns.filter(p => S.punishment(p) === null);
// only the garbled/truncated rows of the source table may fall back to English
assert.deepEqual(fail.sort(), [
  "One half of the imprison- ment for life, or imprison- not exceeding one- of the longest term, provided for the offence, or fine, or both.",
  "Simple imprisonment for years, or fine or both, or community service. Simple imprisonment for years, or fine or both, or community service.",
  "for 10 years.",
].sort());
for (const p of puns) { const h = S.punishment(p); if (h) assert.ok(!/[A-Za-z]/.test(h.replace(/\(treating\)|\(seal\)/g, "")), p + " → " + h); }
// every number in the English must survive in the Hindi
for (const p of puns) { const h = S.punishment(p); if (!h) continue;
  const nums = s => (s.match(/\d[\d,]*/g) || []).sort().join("|");
  const en = p.replace(/\bone (month|year)/gi, "1 $1").replace(/section [\dA-Z()]+/i, m => m);
  assert.equal(nums(h), nums(en), p + " → " + h); }

assert.equal(S.punishment("Imprisonment for 7 years and fine."), "7 वर्ष तक का कारावास और जुर्माना");
assert.equal(S.punishment("Imprisonment for 3 years, or fine, or both."), "3 वर्ष तक का कारावास, या जुर्माना, या दोनों");
assert.equal(S.punishment("Death or imprisonment for life and fine."), "मृत्यु दंड या आजीवन कारावास और जुर्माना");
assert.equal(S.punishment("Rigorous imprisonment for not less than 10 years but which may extend to imprisonment for life and fine."),
  "कम से कम 10 वर्ष का कठोर कारावास, जो आजीवन कारावास तक हो सकता है और जुर्माना");
assert.equal(S.punishment("Imprisonment for 7 years, and fine which shall not be less than 10,000 rupees."), "7 वर्ष तक का कारावास, और कम से कम 10,000 रुपये जुर्माना");
assert.equal(S.punishment("Simple imprisonment for 24 hours, or fine of 1,000 rupees, or both or with community service."),
  "24 घंटे तक का साधारण कारावास, या 1,000 रुपये तक जुर्माना, या दोनों, या सामुदायिक सेवा");
assert.ok(S.punishment("Imprisonment for life which shall mean the remainder of that person's natural life and fine.").includes("शेष प्राकृतिक जीवन"));
assert.equal(S.punishment("Some new unknown wording"), null);

for (const c of new Set(rows.map(e => e.court).filter(Boolean))) assert.ok(S.court(c), "court: " + c);
assert.equal(S.court("Court of Session."), "सत्र न्यायालय");
assert.equal(S.court("Magistrate of the first class."), "प्रथम श्रेणी मजिस्ट्रेट");
assert.equal(S.court("Unknown court"), null);

// state amendments: only verified entries for that state/law/section
const data = { amendments: [
  { state: "up", law: "BNS", section: "351(2)", hi: "x", verified: true },
  { state: "up", law: "BNS", section: "352", hi: "y", verified: false },
  { state: "mp", law: "BNS", section: "351", hi: "z", verified: true } ] };
assert.equal(S.amendments(data, "up", "BNS", "351").length, 1);
assert.equal(S.amendments(data, "up", "BNS", "351(2)").length, 1);
assert.equal(S.amendments({ amendments: [{ state: "up", law: "BNS", section: "351(3)", verified: true }] }, "up", "BNS", "351(2)").length, 0, "other sub-section not shown");
assert.equal(S.amendments(data, "up", "BNS", "352").length, 0, "unverified never shown");
assert.equal(S.amendments(data, "rj", "BNS", "351").length, 0);
assert.equal(S.amendments(null, "up", "BNS", "1").length, 0);
assert.deepEqual(require(W + "state-amendments.json").amendments.filter(a => !a.verified || !a.url || !a.notification), [], "every entry needs gazette source");
const real = require(W + "state-amendments.json");
assert.equal(S.amendments(real, "up", "BNS", "351").length, 2);
const s2 = S.amendments(real, "up", "BNS", "351(2)"); assert.equal(s2.length, 1); assert.ok(!s2[0].disputed && s2[0].date === "1989-07-31");
const s3 = S.amendments(real, "up", "BNS", "351(3)"); assert.equal(s3.length, 1); assert.equal(s3[0].disputed, true);
assert.equal(S.amendments(real, "mp", "BNS", "351").length, 0);
const dl = S.amendments(real, "dl", "BNS", "351(2)"); assert.equal(dl.length, 1); assert.equal(dl[0].info, true, "Delhi is a note, not an amendment");
for (const n of ["221", "223(a)", "223(b)", "224"]) { const x = S.amendments(real, "dl", "BNS", n); assert.equal(x.length, 1, n); assert.ok(x[0].info && x[0].hi.startsWith("अनिश्चित"), n); }
assert.equal(S.amendments(real, "up", "BNS", "223(a)").length, 0);
for (const a of real.amendments) assert.ok(a.url && a.notification && /^\d{4}-\d\d-\d\d$/.test(a.date) && a.verified === true, JSON.stringify(a));
console.log("saar ok:", puns.length, "punishments,", fail.length, "fall back to English");
