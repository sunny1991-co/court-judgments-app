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

// a comma-separated section list ("34,35") is not an Indian-grouped number ("1,50,000") and must not be
// merged into one wrong figure — each number must be checked separately
f = Tr.check("Sections 34,35 and 36 of IPC apply.", "भा.दं.सं. की धारा 34, 35 और 36 लागू होती हैं।", "en-hi");
assert.ok(!f.some(x => x.startsWith("❗") && /34|35|36/.test(x)), f.join("\n"));
f = Tr.check("Sections 34,35 and 36 of IPC apply.", "भा.दं.सं. की धारा 34 और 36 लागू होती हैं।", "en-hi");
assert.ok(f.some(x => x.startsWith("❗") && x.includes("35")), "dropped number 35 must still be caught: " + f.join("\n"));
// a genuinely Indian-grouped amount is still read as one number, not split on its commas
f = Tr.check("The fine is Rs. 1,50,000/-.", "जुर्माना ₹1,50,000/- है।", "en-hi");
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

// ---- translate(): a sentence whose numbers come back wrong is retried alone; if still wrong its original is shown beside it ----
(async () => {
  const replies = {
    "Accused was arrested on 05.01.2025. FIR number 959 was registered under Section 376 IPC.": "अभियुक्त को 5.1.2025 को गिरफ्तार किया गया। प्राथमिकी संख्या 9 95 धारा 3 76 के अंतर्गत दर्ज की गई।",
    "Accused was arrested on 05.01.2025.": "अभियुक्त को 5.1.2025 को गिरफ्तार किया गया।",
    "FIR number 959 was registered under Section 376 IPC.": "प्राथमिकी संख्या 9 95 धारा 376 IPC के अंतर्गत दर्ज की गई।",
    "Bail granted.": "जमानत दी गई।",
  };
  global.window = { Native: { translate() {} } };
  global.AI = { ncall: async (fn, s, t, text) => ({ text: replies[text] ?? ("?? " + text) }) };
  const T = require(path.join(__dirname, "../app/src/main/assets/www/translate.js"));
  T.useGlossary([]);
  const src = "Accused was arrested on 05.01.2025. FIR No. 959 was registered under Section 376 IPC.\nBail granted.";
  const r = await T.translate(src, "en-hi", { inlineSource: true });
  assert.ok(r.text.startsWith("अभियुक्त को 5.1.2025 को गिरफ्तार किया गया। "), r.text);   // leading zeros are not a mismatch
  assert.ok(r.text.includes("❗[मूल: FIR No. 959 was registered under Section 376 IPC.]"), r.text);
  assert.ok(r.text.endsWith("\nजमानत दी गई।"), r.text);
  assert.equal(r.marked, 1);
  assert.match(r.flags[0], /1 वाक्य/);
  // without inlineSource (draft / translate screen): no originals inside the text, the old number list instead
  const r2 = await T.translate(src, "en-hi");
  assert.ok(!r2.text.includes("मूल:"));
  assert.ok(r2.flags.some(f => /नहीं मिले: 959/.test(f)));
  console.log("Translate retry/inline PASS");
})().catch(e => { console.error(e); process.exit(1); });

// running headers / citation-only lines are not sent to the translator
{
  const T = require(path.join(__dirname, "../app/src/main/assets/www/translate.js"));
  const ps = T.pieces("288 [2026] 11 S.C.R.\nSupreme Court Reports\nThe appellant¹ was heard on 5 May.");
  assert.deepEqual(ps.filter(p => p.keep && p.keep.trim()).map(p => p.keep), ["288 [2026] 11 S.C.R."]);
  assert.equal(ps.filter(p => p.text).length, 2);
}


// Hindi corrections are scoped to the source, not unconditional substitutions.
assert.equal(Tr.repair("Application for anticipatory bail.", "पूर्वानुमानित जमानत का आवेदन।", "en-hi"), "अग्रिम जमानत का आवेदन।");
assert.equal(Tr.repair("The accused is in judicial custody.", "अभियुक्त न्यायिक कस्टडी में है।", "en-hi"), "अभियुक्त न्यायिक हिरासत में है।");
assert.equal(Tr.repair("The High Court heard the appeal.", "हाई कोर्ट ने अपील सुनी।", "en-hi"), "उच्च न्यायालय ने अपील सुनी।");
assert.equal(Tr.repair("The police filed a charge sheet.", "पुलिस ने चार्जशीट दाखिल की।", "en-hi"), "पुलिस ने आरोपपत्र दाखिल किया।");
assert.equal(Tr.repair("The word is written here.", "न्यायिक कस्टडी", "en-hi"), "न्यायिक कस्टडी");
assert.ok(Tr.hindiQuality("Bail was not granted.", "जमानत दी गई।"));
assert.ok(!Tr.hindiQuality("Bail was not granted.", "जमानत नहीं दी गई।"));
assert.ok(Tr.hindiQuality("The appeal was heard.", "The appeal was heard."));
assert.ok(Tr.pieces("word ".repeat(2000)).filter(p=>p.text).every(p=>p.text.length<=1500));
