const assert = require("node:assert/strict"), path = require("node:path"), fs = require("node:fs");
const Tr = require(path.join(__dirname, "../app/src/main/assets/www/translate.js"));

// what ML Kit actually does to legal text: Section -> अनुभाग, BNS -> बीएनएस, Hindi digits, धारा -> stream
let out = Tr.repair("The accused committed an offence under Section 318(4) of BNS on 5 March 2024. Clause 5 applies.",
  "अभियुक्त ने 5 मार्च 2024 को बीएनएस के अनुभाग ३१८(४) के तहत अपराध किया। खंड 5 लागू होता है।", "en-hi");
assert.ok(out.includes("BNS की धारा 318(4)"), out);
assert.equal(Tr.repair("He went.", '"वह गया।"', "en-hi"), "वह गया।");
assert.ok(out.includes("धारा 318(4)"), out);
assert.ok(out.includes("खंड 5"), "clause is not a section: " + out);
assert.ok(!/[०-९]/.test(out), out);
out = Tr.repair("अभियुक्त को धारा 103 BNS में गिरफ्तार किया गया।", "The accused was arrested in stream 103 BNS.", "hi-en");
assert.ok(out.includes("Section 103"), out);
out = Tr.repair("धारा 115, 118 व 352", "streams 115, 118 and 352", "hi-en");
assert.ok(out.startsWith("Sections 115"), out);

// abbreviations with a full stop are written out before translation, numbers unchanged
assert.equal(Tr.prepare("The complainant paid Rs. 2,50,000/- in FIR No. 245/2025 u/s 318(4) dt. 12/08/2025.", "en-hi"),
  "The complainant paid ₹2,50,000/- in FIR number 245/2025 under Section 318(4) dated 12/08/2025.");
assert.equal(Tr.prepare("Ram vs. State; Smt. Sita; Crl. Misc. Appl.", "en-hi"), "Ram versus State; Smt Sita; Crl Misc Appl");
assert.equal(Tr.prepare("रु. 5000 क्र. 12", "hi-en"), "₹5000 संख्या 12");
assert.equal(Tr.repair("Rs. 2,50,000/-", "₹ 2,50,000 / -", "en-hi"), "₹2,50,000/-");

// check(): changed numbers, names and law names are flagged
let f = Tr.check("Section 103 and 05/03/2024, Ram Kumar, BNS", "धारा 104 और 05/03/2024", "en-hi", { names: ["Ram Kumar"] });
assert.ok(f.some(x => x.startsWith("❗") && x.includes("103")), f.join("\n"));
assert.ok(f.some(x => x.includes("104")));
assert.ok(f.some(x => x.includes("Ram Kumar")));
assert.ok(f.some(x => x.includes("BNS/IPC")));
f = Tr.check("धारा १०३ BNS, 5 मार्च 2024", "Section 103 BNS, 5 March 2024", "hi-en");
assert.ok(!f.some(x => x.startsWith("❗")), f.join("\n"));

// the official glossary: a term whose official equivalent is missing is suggested
const G = JSON.parse(fs.readFileSync(path.join(__dirname, "../app/src/main/assets/www/legal-glossary.json"), "utf8"));
assert.ok(G.terms.length > 2000 && G.source.url.startsWith("https://"));
Tr.useGlossary(G.terms);
let h = Tr.glossaryHints("It is a punishable offence.", "यह सज़ा योग्य अपराध है।", "en-hi");
assert.ok(h.length && h[0].includes("दंडनीय अपराध"), JSON.stringify(h));
assert.deepEqual(Tr.glossaryHints("It is a punishable offence.", "यह दंडनीय अपराध है।", "en-hi"), []);

// formal English
assert.equal(Tr.formalEnglish("the accused can't flee. honourable court may grant bail ."), "The accused cannot flee. Hon'ble Court may grant bail.");

// long text is split into short pieces, paragraph breaks kept
const parts = Tr.pieces("a\n\n" + "Sentence one. ".repeat(200));
assert.ok(parts.filter(x => x.text).every(x => x.text.length <= 1500));
assert.ok(parts.some(x => x.keep === "\n\n"));
console.log("Translate regression PASS");
