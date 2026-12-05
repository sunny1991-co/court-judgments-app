const assert = require("node:assert/strict"), path = require("node:path");
const Tr = require(path.join(__dirname, "../app/src/main/assets/www/translate.js"));

// a fake translator that mangles markers the way real MT can (Hindi digits, brackets)
const fakeMT = s => s.replace(/⟦(\d+)⟧/g, (m, n) => n === "1" ? `[ ${n} ]` : `⟦${"०१२३४५६७८९"[+n] || n}⟧`);

let src = "The accused Ram Kumar was arrested on 05/03/2024 under Section 103(1) of BNS and Rs. 50,000/- was seized in FIR 123/2024.";
let p = Tr.protect(src, "en-hi", { names: ["Ram Kumar"] });
assert.ok(!/\d/.test(p.masked.replace(/⟦\d+⟧/g, "")), "every number is locked: " + p.masked);
assert.ok(p.slots.includes("Ram Kumar"));
assert.ok(p.slots.includes("धारा 103(1)"), JSON.stringify(p.slots));
assert.ok(p.slots.includes("₹ 50,000/-"));
let r = Tr.restore(fakeMT(p.masked), p.slots);
assert.deepEqual(r.lost, []);
for (const v of ["Ram Kumar", "05/03/2024", "धारा 103(1)", "BNS", "₹ 50,000/-", "123/2024"]) assert.ok(r.text.includes(v), v + " in " + r.text);

// Hindi to English: sections, Hindi digits and month names
p = Tr.protect("अभियुक्त को धारा ३१८(४) व 61 BNS में 5 मार्च 2024 को गिरफ्तार किया गया।", "hi-en");
r = Tr.restore(p.masked, p.slots);
assert.ok(r.text.includes("Section 318(4) and 61"), r.text);
assert.ok(r.text.includes("5 March 2024"), r.text);
assert.ok(p.slots.some(s => /^Sections? /.test(s)), JSON.stringify(p.slots));

// a lost marker is reported, not silently dropped
p = Tr.protect("Pay Rs. 500 by 10/10/2025.", "en-hi");
r = Tr.restore(p.masked.replace(/⟦0⟧/, ""), p.slots);
assert.equal(r.lost.length, 1);

// check(): changed numbers and names are flagged
let f = Tr.check("Section 103 and 05/03/2024, Ram Kumar", "धारा 104 और 05/03/2024", "en-hi", { names: ["Ram Kumar"] });
assert.ok(f.some(x => x.includes("103")), f.join("\n"));
assert.ok(f.some(x => x.includes("104")));
assert.ok(f.some(x => x.includes("Ram Kumar")));
f = Tr.check("धारा १०३, 5 मार्च 2024", "Section 103, 5 March 2024", "hi-en");
assert.ok(!f.some(x => x.startsWith("❗")), f.join("\n"));

// glossary lock rows are forced, others are not
p = Tr.protect("The bail application is filed.", "en-hi", { glossary: [{ en: "bail application", hi: "जमानत आवेदन", lock: true }, { en: "filed", hi: "दाखिल", lock: false }] });
assert.ok(p.slots.includes("जमानत आवेदन") && !p.slots.includes("दाखिल"));

// formal English
assert.equal(Tr.formalEnglish("the accused can't flee. honourable court may grant bail ."), "The accused cannot flee. Hon'ble Court may grant bail.");

// long text is split into short pieces, paragraph breaks kept
const parts = Tr.pieces("a\n\n" + "Sentence one. ".repeat(200));
assert.ok(parts.filter(x => x.text).every(x => x.text.length <= 1500));
assert.ok(parts.some(x => x.keep === "\n\n"));
// the real official glossary: fixed noun phrases are locked, verbs and prepositions are not
const G = JSON.parse(require("node:fs").readFileSync(path.join(__dirname, "../app/src/main/assets/www/legal-glossary.json"), "utf8"));
assert.ok(G.terms.length > 2000 && G.source.url.startsWith("https://"));
Tr.useGlossary(G.terms);
p = Tr.protect("It is a punishable offence and he must abide by the order in accordance with law.", "en-hi");
assert.ok(p.slots.includes("दंडनीय अपराध"), JSON.stringify(p.slots));
assert.ok(!p.slots.some(s => /पालन करना|के अनुसार/.test(s)), JSON.stringify(p.slots));
p = Tr.protect("यह दंडनीय अपराध है।", "hi-en");
assert.ok(p.slots.includes("punishable offence"), JSON.stringify(p.slots));
console.log("Translate regression PASS");
