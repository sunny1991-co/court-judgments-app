"""Regression tests for the shared Android / web home page and navigation."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
WWW = ROOT / "android/app/src/main/assets/www"
HTML = (WWW / "index.html").read_text()
JS = (WWW / "app.js").read_text()


def test_home_page_has_a_separate_tile_for_each_feature():
    home = re.search(r'<template id="tpl-home">(.*?)</template>', HTML, re.S).group(1)
    for route in ("fir", "sc", "journal", "dhara", "mapping", "kanoon", "anuvad", "pdf", "draft", "case-analysis", "saved", "settings"):
        assert f'href="#{route}"' in home, route
    assert home.index('href="#fir"') < home.index('href="#sc"')   # FIR download first
    assert "दिल्ली" not in home


def test_bottom_tabs_and_default_route_are_home():
    nav = re.search(r'<nav class="tabs".*?</nav>', HTML, re.S).group(0)
    assert re.findall(r'data-tab="([^"]+)"', nav) == ["home", "search", "fir", "draft", "saved"]
    assert '(location.hash || "#home")' in JS and "else showHome();" in JS


def test_translation_is_not_duplicated_in_pdf_tools():
    assert "PDF / फोटो का हिंदी अनुवाद" in (WWW / "translate.js").read_text()
    assert "PDF / फोटो का हिंदी अनुवाद" not in (WWW / "pdftools.js").read_text()


def test_kanoon_tiles_open_different_sections():
    # the three law tiles share #kanoon; each must put its own section first, not the same books list
    assert 'if(focus==="state"){mp.open=true;$("#view").prepend(mp);' in JS
    assert 'if(focus==="updates"){root.open=true;' in JS and "v.prepend(changes)" in JS


def test_website_runs_pdf_tools_and_drafts_itself():
    # laptops use the same screens; no "Android only" page replaces them
    build = (ROOT / "pipeline/build_web.py").read_text()
    assert "Android ऐप में" not in build and '["draft","pdf"]' not in build


def test_home_is_short_one_footer_line_and_suggestion_tile():
    home = re.search(r'<template id="tpl-home">(.*?)</template>', HTML, re.S).group(1)
    assert "फैसलों का डेटा" not in home and 'id="suggest-tile"' in home
    footer = re.search(r'<footer class="foot">(.*?)</footer>', HTML, re.S).group(1)
    assert footer == "यह ऐप अभ्यास के लिए है, गारंटी नहीं — एक बार खुद जाँच लें।"
    settings = re.search(r'<template id="tpl-settings">(.*?)</template>', HTML, re.S).group(1)
    assert "CC-BY-4.0" in settings and 'id="refresh"' in settings   # attribution kept, in सेटिंग
    # suggestion box is switched off for now: empty link removes the tile, no form link shipped
    assert 'const SUGGEST_FORM = "";' in JS and "docs.google.com/forms" not in JS


def test_website_build_ships_every_library_the_pages_load(tmp_path):
    # PDF tools on the website loaded lib/pdf-lib.min.js etc. that the build had not copied (25-12-2026)
    import subprocess, sys
    out = tmp_path / "advocate"
    subprocess.run([sys.executable, "pipeline/build_web.py", str(out)], cwd=ROOT, check=True, capture_output=True)
    used = set()
    for js in out.glob("*.js"):
        used |= set(re.findall(r'["\'](lib/[A-Za-z0-9_.-]+\.js)["\']', js.read_text()))
    assert {"lib/pdf-lib.min.js", "lib/xlsx.full.min.js", "lib/mammoth.browser.min.js", "lib/pdf.min.js"} <= used
    missing = sorted(u for u in used if not (out / u).is_file())
    assert not missing, missing
