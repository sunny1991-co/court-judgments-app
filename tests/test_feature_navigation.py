"""Regression tests for the shared Android / web task navigation."""
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
WWW = ROOT / "android/app/src/main/assets/www"
HTML = (WWW / "index.html").read_text()
JS = (WWW / "app.js").read_text()


def test_five_primary_tabs_no_duplicate_dashboard():
    assert re.findall(r'data-tab="([^"]+)"', HTML) == ["fir", "dhara", "sc", "kanoon", "documents"]
    assert 'id="feature-nav"' in HTML
    assert 'id="tpl-home"' not in HTML
    assert 'class="seg"><a href="#sc"' not in HTML
    assert HTML.index('src="draft.js"') < HTML.index('src="app.js"')
    assert HTML.index('id="kchanges"') < HTML.index('id="kresults"')


def test_navigation_group_and_legacy_routes():
    # Parse every script and run the pure grouping helper with Node.
    subprocess.run(["node", "--check", str(WWW / "app.js")], check=True)
    code = JS[JS.index("const FEATURE_GROUPS ="):JS.index("function showFeatureNav(")]
    script = code + """
const assert = require("node:assert/strict");
for (const key of ["dhara","case-analysis","mapping"]) assert.equal(featureGroup(key),"dhara");
for (const key of ["sc","hc","journal","judgment-section","saved"]) assert.equal(featureGroup(key),"sc");
for (const key of ["documents","anuvad","pdf","draft"]) assert.equal(featureGroup(key),"documents");
for (const key of ["fir","kanoon","settings"]) assert.equal(featureGroup(key),key);
const children=Object.values(FEATURE_GROUPS).flat().map(x=>x[0]);
assert.equal(new Set(children).size,children.length);
"""
    subprocess.run(["node", "-e", script], check=True)
    assert 'const raw=(location.hash||"#fir").slice(1);' in JS
    assert 'const tab=raw==="home"?"fir":raw;' in JS
    for route in ["hc","sc","journal","saved","kanoon","fir","dhara","mapping","case-analysis","draft","search","judgment-section","settings","documents","anuvad","pdf"]:
        assert f'tab === "{route}"' in JS or f'tab==="{route}"' in JS


def test_translation_is_not_duplicated_in_pdf_tools():
    assert "PDF / फोटो का हिंदी अनुवाद" in (WWW / "translate.js").read_text()
    assert "PDF / फोटो का हिंदी अनुवाद" not in (WWW / "pdftools.js").read_text()
