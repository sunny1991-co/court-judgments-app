"""Browser translation with IndicTrans2: numbers are locked before translation and put back exactly."""
import shutil
import subprocess
from pathlib import Path

import pytest

WWW = Path(__file__).resolve().parents[1] / "android/app/src/main/assets/www"

JS = r"""
const assert = require("node:assert/strict");
const path = require("node:path");
const www = process.argv[1];
global.window = {};
const IT2 = require(path.join(www, "it2.js"));
global.IT2 = IT2;
const Tr = require(path.join(www, "translate.js"));

// placeholders: sections with letters/sub-sections, dates, case numbers, amounts
const p = IT2.protect("Section 498-A and 438(2), Crime No 245/2021 on 15.06.2021, bond of ₹50,000 under Section 302.");
assert.deepEqual(p.values, ["498-A", "438(2)", "245/2021", "15.06.2021", "₹50,000", "302"]);
assert.match(p.text, /^Section <ID1> and <ID2>, Crime No <ID3> on <ID4>, bond of <ID5> under Section <ID6>\.$/);

// the model's ways of writing a placeholder are all put back
assert.equal(IT2.restore("भारतीय दंड संहिता की धारा <ID1 हत्या के लिए सजा प्रदान करती है।", ["302"]),
  "भारतीय दंड संहिता की धारा 302 हत्या के लिए सजा प्रदान करती है।");
assert.equal(IT2.restore("धारा < आई. डी. 1 < आई. डी. 2 और <ID3′ के तहत", ["302", "307", "34"]), "धारा 302 307 और 34 के तहत");
assert.equal(IT2.restore("याचिका <ID1>मार्च में", ["3"]), "याचिका 3 मार्च में");
// a citation is one piece; a comma the model dropped between two numbers comes back
const c = IT2.protect("(2014) 8 SCC 273 and AIR 1980 SC 1579, Sections 302, 307 and 34.");
assert.deepEqual(c.values, ["(2014) 8 SCC 273", "AIR 1980 SC 1579", "302", "307", "34"]);
assert.equal(IT2.restore("<ID1 और <ID2, धारा <ID3 <ID4 और <ID5", c.values, c.text), "(2014) 8 SCC 273 और AIR 1980 SC 1579, धारा 302, 307 और 34");
assert.equal(Tr.repair("arrested on 15.06.2021.", "15.06.2021 पर गिरफ्तार किया गया।", "en-hi"), "15.06.2021 को गिरफ्तार किया गया।");
assert.equal(Tr.repair("The impugned order is set aside.", "आक्षेपित आदेश को अलग रखा गया है।", "en-hi"), "आक्षेपित आदेश को अपास्त किया गया है।");
assert.equal(Tr.repair("In Arnesh Kumar, (2014) 8 SCC 273, the guidelines.", "अर्नेश कुमार ( 2014 - 8 एस. सी. सी. 273 ) मामले में दिशा - निर्देश", "en-hi"), "अर्नेश कुमार (2014) 8 SCC 273 मामले में दिशा-निर्देश");
// a lost placeholder makes the result unusable (never a sentence with a number missing)
assert.equal(IT2.restore("धारा <ID1 के तहत", ["302", "307"]), null);
assert.equal(IT2.restore("धारा <ID9 के तहत", ["302"]), null);

// Hindi repairs for IndicTrans2's spellings and the official glossary terms
assert.equal(Tr.repair("charged under Section 376 IPC.", "आई. पी. सी. की धारा 376 के तहत", "en-hi"), "IPC की धारा 376 के तहत");
assert.equal(Tr.repair("Anticipatory bail cannot be granted.", "पूर्व जमानत नहीं दी जा सकती।", "en-hi"), "अग्रिम जमानत नहीं दी जा सकती।");
assert.equal(Tr.repair("Notice to the respondents.", "उत्तरदाताओं को नोटिस।", "en-hi"), "प्रत्यर्थियों को नोटिस।");
assert.equal(Tr.repair("The order is set aside.", "आदेश को दरकिनार कर दिया जाता है।", "en-hi"), "आदेश को अपास्त कर दिया जाता है।");

// engine choice: no Android bridge, no Chrome Translator -> IndicTrans2 for English -> Hindi only
(async () => {
  assert.equal(await Tr.engine("en-hi"), "it2");
  assert.equal(await Tr.engine("hi-en"), null);
  await assert.rejects(Tr.translate("यह परीक्षण है।", "hi-en"), /हिंदी → English/);
  assert.equal(Tr.available(), true);
})().catch(e => { console.error(e); process.exit(1); });
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_it2_numbers_and_engine_choice():
    subprocess.run(["node", "--check", str(WWW / "it2.js")], check=True)
    subprocess.run(["node", "-e", JS, str(WWW)], check=True)
