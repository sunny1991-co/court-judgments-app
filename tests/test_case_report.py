"""Combined case report and bail grounds: checked against the BNSS First Schedule (bns.json)."""
import shutil
import subprocess
from pathlib import Path

import pytest

WWW = Path(__file__).resolve().parents[1] / "android/app/src/main/assets/www"

JS = r"""
const assert = require("node:assert/strict");
const path = require("node:path");
const W = process.argv[1];
const CaseReport = require(path.join(W, "combine.js"));
const BailGrounds = require(path.join(W, "bail.js"));
const bns = require(path.join(W, "bns.json"));
const entries = no => bns.sections.flatMap(s => s.schedule || []).filter(e => e.section === no);
const item = no => ({ label: "BNS " + no, no, entries: entries(no), mapped: false });
const titles = r => r.out.map(o => o.title);

// Only BNS: plain "all sections" statements, arrest notice and summary trial.
let r = CaseReport.build(["115(2)", "352", "351(2)"].map(item), [], {}, "");
assert.ok(titles(r).includes("सभी धाराएँ असंज्ञेय"));
assert.ok(titles(r).includes("सभी धाराएँ जमानतीय"));
assert.ok(titles(r).includes("समझौता: सभी धाराएँ समझौता-योग्य"));
assert.ok(titles(r).includes("सारांश विचारण संभव"));
let g = BailGrounds.grounds(r.rows, false).map(x => x.title);
assert.ok(g.includes("जमानतीय अपराध: जमानत अधिकार है"));

// BNS + NDPS: an NDPS offence is outside the First Schedule, so no unqualified "all sections"
// claim, no BNS-only arrest/summary-trial conclusion and no "bail as of right" ground.
r = CaseReport.build(["318(4)"].map(item), [{ label: "NDPS 20", kind: "special" }], {}, "");
assert.ok(!titles(r).some(t => t === "समझौता: सभी धाराएँ समझौता-योग्य"), titles(r));
assert.ok(titles(r).includes("समझौता: सभी धाराएँ समझौता-योग्य (केवल BNS धाराएँ)"));
assert.ok(titles(r).some(t => t.startsWith("सबसे ऊँचा विचारण न्यायालय") && t.endsWith("(केवल BNS धाराएँ)")));
assert.ok(!titles(r).includes("गिरफ्तारी: धारा 35(1)(b) की शर्तें"));
r = CaseReport.build(["115(2)"].map(item), [{ label: "NDPS 20", kind: "special" }], {}, "");
assert.ok(!titles(r).includes("सारांश विचारण संभव"));
assert.ok(!titles(r).includes("बिना वारंट गिरफ्तारी नहीं"));
g = BailGrounds.grounds(r.rows, true);
assert.ok(!g.some(x => x.title === "जमानतीय अपराध: जमानत अधिकार है"));
assert.match(g.find(x => x.title.startsWith("डिफ़ॉल्ट जमानत")).text, /विशेष कानून/);

// Murder: Court of Session, non-bailable, 90 days default-bail period.
r = CaseReport.build(["103(1)"].map(item), [], {}, "");
assert.ok(titles(r).includes("सबसे ऊँचा विचारण न्यायालय: सत्र न्यायालय"));
g = BailGrounds.grounds(r.rows, false);
assert.match(g.find(x => x.title.startsWith("डिफ़ॉल्ट जमानत")).text, /90 दिन/);

// Every bail judgment record names a Supreme Court Reports PDF in the year folder.
for (const id of Object.keys(BailGrounds.J)) assert.match(BailGrounds.pdf(id), new RegExp(`year=${BailGrounds.J[id].year}/english/.+_EN\\.pdf$`));
assert.equal(BailGrounds.J.sanjay.scr, "[2011] 13 (ADDL.) S.C.R. 309");
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_case_report_and_bail_grounds():
    subprocess.run(["node", "-e", JS, str(WWW)], check=True)


def test_schedule_classification_values():
    import json
    d = json.loads((WWW / "bns.json").read_text(encoding="utf-8"))
    rows = {e["section"]: e for s in d["sections"] for e in s.get("schedule", []) if not e.get("heading")}
    # Checked by hand against the official BNSS First Schedule (Gazette of India, 25 Dec 2023).
    assert (rows["103(1)"]["cog"], rows["103(1)"]["bail"], rows["103(1)"]["court"]) == ("yes", "non", "Court of Session.")
    assert (rows["115(2)"]["cog"], rows["115(2)"]["bail"]) == ("non", "yes")
    assert (rows["318(4)"]["cog"], rows["318(4)"]["bail"], rows["318(4)"]["court"]) == ("yes", "non", "Magistrate of the first class.")
    assert (rows["85"]["cog"], rows["85"]["bail"]) == ("yes", "non")
    assert (rows["351(2)"]["cog"], rows["351(2)"]["bail"]) == ("non", "yes")
