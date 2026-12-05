const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const dir = path.join(__dirname, "../app/src/main/assets/www");
const nodes = {};
const ctx = vm.createContext({
  window: {}, esc: String, sessionStorage: { removeItem() {} },
  localStorage: { getItem(k) { return k === "drafts" ? '[{"type":"सहेजा ड्राफ्ट"}]' : "legacy-key"; } },
  $: id => nodes[id] ||= { querySelectorAll: () => [] },
  fetch() { throw Error("Unexpected network request"); }
});
for (const file of ["ai.js", "draft.js"]) vm.runInContext(fs.readFileSync(path.join(dir,file),"utf8"),ctx);
vm.runInContext("Draft.render()",ctx);
assert.match(nodes["#view"].innerHTML,/पेड सदस्यता अभी उपलब्ध नहीं/);
assert.match(nodes["#dsaved"].innerHTML,/सहेजा ड्राफ्ट/);
const AI = vm.runInContext("AI",ctx);
assert.equal(AI.keyScreen, undefined);
assert.equal(AI.generate, undefined);
assert.equal(typeof AI.ncall,"function");
    const sent = "LAW: BNS section 351(2)\nOFFICIAL TEXT: ... sub-section (2) ... section 351 ...";
    assert.equal(AI.checks("धारा 351(2) में दो वर्ष तक", sent).length, 0);
    assert.equal(AI.checks("धारा ५०६ IPC भी लगेगी", sent).length, 1);
    assert.match(AI.checks("Section 115 also applies", sent)[0], /115/);
    assert.match(AI.checks("देखें राम बनाम राज्य, (2020) 3 SCC 1", sent).join(), /फैसले/);
    assert.equal(AI.checks("ये facts. 2 बातें", sent).length, 0);

console.log("Inactive subscription and saved drafts: OK");
