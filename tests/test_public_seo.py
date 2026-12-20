import json
import re
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree
from pipeline.build_seo import build, BASE, BRAND, PAGES


class Head(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title, self.h1, self.meta, self.ld, self._in = "", "", {}, [], None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and (a.get("property") or a.get("name")):
            self.meta[a.get("property") or a.get("name")] = a.get("content")
        self._in = "ld" if tag == "script" and a.get("type") == "application/ld+json" else tag

    def handle_endtag(self, tag):
        self._in = None

    def handle_data(self, data):
        if self._in == "title":
            self.title += data
        elif self._in == "h1":
            self.h1 += data
        elif self._in == "ld":
            self.ld.append(data)


def parse(path):
    p = Head()
    p.feed(path.read_text())
    return p


def test_public_guides(tmp_path):
    out = tmp_path / "advocate"
    out.mkdir()
    (out/"index.html").write_text("<title>KaagazKit Advocate</title><main id=\"view\"></main>")
    build(out)
    urls = [n.text for n in ElementTree.parse(out/"sitemap.xml").getroot().iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
    assert urls == [BASE] + [BASE+s+"/" for s in PAGES]
    assert len(urls) == 13 and BASE + "about/" in urls and BASE + "law-pdf-library/" in urls
    for slug in PAGES:
        html = (out/slug/"index.html").read_text()
        assert f'href="{BASE}{slug}/"' in html and "<h1>" in html
        assert "सरकारी ऐप नहीं" in html
        page = parse(out/slug/"index.html")
        assert BRAND in page.title and page.title.count(BRAND) == 1
        assert page.meta["og:site_name"] == BRAND and page.meta["og:url"] == BASE + slug + "/"
    assert "X-Robots-Tag: noindex" in (tmp_path/"_headers").read_text()
    assert BASE+"sitemap.xml" in (tmp_path/"robots.txt").read_text()


def test_home_names_the_brand_for_search(tmp_path):
    out = tmp_path / "advocate"
    out.mkdir()
    (out/"index.html").write_text("<head><title>KaagazKit Advocate</title></head><main id=\"view\"></main>")
    build(out)
    home = parse(out/"index.html")
    assert home.title.startswith(BRAND + " — ")
    assert home.meta["description"].startswith(BRAND + ":")
    assert home.meta["og:site_name"] == BRAND
    assert BRAND in home.h1
    data = json.loads("".join(home.ld).replace("<\\/", "</"))
    names = {d["@type"]: d for d in data}
    assert names["WebSite"]["name"] == BRAND and "KaagazKit" in names["WebSite"]["alternateName"]
    assert names["WebApplication"]["url"] == BASE
    assert not any("offers" in d or "author" in d or "publisher" in d for d in data)
    assert len(re.findall("<title>", (out/"index.html").read_text())) == 1


def test_about_page_says_what_it_is_not(tmp_path):
    out = tmp_path / "advocate"
    out.mkdir()
    (out/"index.html").write_text("<title>x</title><main id=\"view\"></main>")
    build(out)
    about = (out/"about"/"index.html").read_text()
    for text in ("हमारे बारे में", "सरकारी ऐप या सरकारी सेवा नहीं", "कानूनी सलाह नहीं", "CC BY 4.0", "India Code"):
        assert text in about
    assert "@" not in re.sub(r"<[^>]+>", "", about)  # no email or personal contact


def test_app_shell_uses_brand():
    root = Path(__file__).resolve().parents[1]
    assert "<title>KaagazKit Advocate</title>" in (root/"android/app/src/main/assets/www/index.html").read_text()
    assert 'android:label="KaagazKit Advocate"' in (root/"android/app/src/main/AndroidManifest.xml").read_text()


def test_distinct_legal_tool_screens():
    root = Path(__file__).resolve().parents[1]
    shell = (root/"android/app/src/main/assets/www/index.html").read_text()
    js = (root/"android/app/src/main/assets/www/app.js").read_text()
    assert 'href="#mapping"' in shell and 'id="tpl-mapping"' in shell
    assert 'id="tpl-dhara"' in shell and 'id="tpl-case-analysis"' in shell
    assert 'tab==="mapping") showMapping()' in js
    assert 'id="map-no"' in shell and 'id="case-input"' in shell and 'id="dq"' in shell
    assert 'href="#dhara" data-ipc="1"' not in shell


def test_easy_legal_library_controls():
    root = Path(__file__).resolve().parents[1]
    shell = (root/"android/app/src/main/assets/www/index.html").read_text()
    js = (root/"android/app/src/main/assets/www/app.js").read_text()
    for control in ("kq", "kstate", "kfind", "kreset", "ktopics", "kpopular", "kmore", "kexternal"):
        assert f'id="{control}"' in shell
    for topic in ("crime", "property", "family", "consumer", "cyber", "labour"):
        assert f'data-topic="{topic}"' in shell
    assert "BOOK_NAMES" in js and "हिंदी PDF" in js and "box.isConnected" in js


def test_compact_fir_state_links():
    root = Path(__file__).resolve().parents[1]
    shell = (root/"android/app/src/main/assets/www/index.html").read_text()
    fir = shell.split('<template id="tpl-fir">', 1)[1].split("</template>", 1)[0]
    assert 'fir-quick' in fir and 'fir-favorite' not in fir
    for state in ("mp", "rj"):
        assert fir.count(f'data-state="{state}"') == 1
    assert 'data-state="up"' not in fir and "uttarpradesh.citizen.app" not in fir and "उत्तर प्रदेश" not in fir
    assert fir.count('data-state="dl"') == 0
    for url in ("citizen.mppolice.gov.in/FirView.aspx", "id=com.datainfosys.rajasthanpolice.publicapp"):
        assert url in fir
    assert "cctns.delhipolice.gov.in" not in fir


def test_judgment_translation_and_paid_summary_separate():
    root = Path(__file__).resolve().parents[1]
    www = root/"android/app/src/main/assets/www"
    app = (www/"app.js").read_text()
    ai = (www/"ai.js").read_text()
    assert 'data-act="saar">📄 पूरी PDF हिंदी में' in app
    assert 'data-act="paid-saar">🔒 सारांश · Paid' in app
    assert 'N.printDraft' in ai and 'id="aipdf"' in ai
    assert 'missing.length' in ai and 'text.slice(0, 400000)' not in ai
    assert 'finish("सभी " + doc.numPages' in ai


def test_document_translation_in_existing_translation_screen():
    root = Path(__file__).resolve().parents[1]
    js = (root/"android/app/src/main/assets/www/translate.js").read_text()
    java = (root/"android/app/src/main/java/in/courtjudgments/app/MainActivity.java").read_text()
    assert 'id="tr-document"' in js and 'Tr.bindDocument' in js
    assert 'recognizeEnglish' in js and 'recognizeEnglish' in java
    assert 'doc.numPages' in js and 'missing.length' in js
    assert 'Native.printDraft' in js and 'inlineSource:true' in js


def test_law_library_starter_and_source_layout():
    root = Path(__file__).resolve().parents[1]
    www = root/"android/app/src/main/assets/www"
    js = (www/"app.js").read_text()
    css = (www/"style.css").read_text()
    assert 'BOOK_STARTER' in js and 'acts=BOOK_STARTER.slice()' in js
    assert 'Madhya Pradesh Land Revenue Code, 1959' in js
    assert 'land_revenue.pdf' in js
    assert 'findBtn.onclick=find' in js
    assert '#klinks{display:grid' in css


def test_law_library_search_behaviour():
    import subprocess
    root = Path(__file__).resolve().parents[1]
    js = (root/"android/app/src/main/assets/www/app.js").read_text()
    # Execute the actual catalogue and filter functions, not a copy of their logic.
    state = js[js.index("const STATE_NAME ="):js.index("// Judgment search words")]
    topics = js[js.index("const BOOK_TOPICS="):js.index("function actCard")]
    search = js[js.index("function filterBooks("):js.index("function showKanoon(")]
    norm = next(line for line in js.splitlines() if line.startswith("function norm(s)"))
    assertions = """
const assert = require("node:assert/strict");
(async () => {
  const list = await loadActs();
  assert.equal(list.length, 15);
  assert.equal(filterBooks(list,"","up").length,0);
  assert.ok(filterBooks(list,"","").every(a=>a.state!=="up"));
  assert.equal(filterBooks([{state:"up",title:"Uttar Pradesh Revenue Code, 2006",topic:"property"}],"","").length,0);
  assert.equal(list.starterOnly, true);
  for (const [st,key] of [["mp","MPLRC"],["rj","RJLRA"]]) {
    assert.ok(filterBooks(list,"जमीन / किराया",st).some(a=>a.key===key), st);
    assert.ok(filterBooks(list,"जमीन / किराया",st,"property").every(a=>a.state===st), st);
  }
  const sample = [...list,{state:"central",title:"Unrelated statute"}];
  for(const key of ["BNS","BNSS","BSA","IPC","CRPC","CONSTITUTION"]) {
    assert.deepEqual(filterBooks(sample,key,"central").map(a=>a.key),[key]);
  }
  assert.ok(filterBooks(list,"उपभोक्ता","central").some(a=>a.key==="CPA"));
  assert.equal(filterBooks(list,"BNS","mp").length,0);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
    subprocess.run(["node", "-e", norm + "\n" + "const getJSON = async()=>{throw Error('not published')};" + state + topics + search + assertions], check=True)


def test_law_pdf_library_guide(tmp_path):
    out = tmp_path / "advocate"
    out.mkdir()
    (out / "index.html").write_text('<title>x</title><main id="view"></main>')
    build(out)
    guide = (out / "law-pdf-library" / "index.html").read_text()
    assert f'href="{BASE}#kanoon"' in guide
    assert f'href="{BASE}law-pdf-library/"' in (out / "index.html").read_text()
    assert "उत्तर प्रदेश" not in guide
    for phrase in ("मध्य प्रदेश", "राजस्थान", "India Code", "संशोधन", "पुराने और नए संस्करण", "गारंटी नहीं"):
        assert phrase in guide
    assert "दिल्ली" not in guide
    assert 'href="https://egazette.gov.in/"' in guide
    shell = Path(__file__).resolve().parents[1] / "android/app/src/main/assets/www/index.html"
    assert 'id="tpl-kanoon"' in shell.read_text()


def test_journal_search_metadata_only():
    import subprocess
    root = Path(__file__).resolve().parents[1]
    www = root / "android/app/src/main/assets/www"
    js = (www / "app.js").read_text()
    shell = (www / "index.html").read_text()
    assert 'href="#journal"' in shell and 'id="tpl-journal"' in shell
    assert 'tab === "journal") showJournal()' in js
    assert 'data.cols.indexOf("citation")' in js
    code = js[js.index("function journalCitations("):js.index("async function showJournal(")]
    code = "const norm=s=>String(s).toLowerCase();" + code + js[js.index("const isMPHC ="):js.index("async function showHC(")]
    subprocess.run(["node", "-e", code + """
const assert = require('node:assert/strict');
assert.equal(journalMatches('AIR 1962 SC 123','AIR',1962,'123').length,1);
assert.equal(journalMatches('AIR 1962 SC 123','AIR',1962,'12').length,0);
assert.equal(journalMatches('(2008) 1 SCC 1','SCC',2008,'1').length,1);
assert.equal(journalMatches('[2024] 2 S.C.R. 45','SCR',2024,'45').length,1);
assert.equal(journalMatches('2025 Cri LJ 42','CRILJ',2025,'42').length,1);
assert.equal(journalMatches('2025 INSC 101','NEUTRAL',2025,'101').length,1);
assert.equal(journalMatches('2024:AHC:123','NEUTRAL',2024,'123').length,1);
assert.equal(mpOfficialCitationRows({name:'Madhya Pradesh High Court'},'2025','NEUTRAL',2025,'').length,3);
assert.equal(mpOfficialCitationRows({name:'Madhya Pradesh High Court'},'2024','NEUTRAL',2024,'').length,2);
assert.equal(mpOfficialCitationRows({name:'Madhya Pradesh High Court'},'2025','NEUTRAL',2025,'11909')[0][3], 'https://mphc.gov.in/upload/indore/MPHCIND/2025/WP/14860/WP_14860_2025_FinalOrder_05-05-2025_digi.pdf');
assert.equal(mpOfficialCitationRows({name:'Delhi High Court'},'2025','NEUTRAL',2025,'').length,0);
assert.equal(mpOfficialCitationRows({name:'Madhya Pradesh High Court'},'2025','AIR',2025,'').length,0);
assert.equal(mpOfficialCitationRows({name:'Madhya Pradesh High Court'},'2024','NEUTRAL',2025,'11909').length,0);
assert.equal(journalMatches('2025:MPHC-IND:11909','NEUTRAL',2025,'11909').length,1);
assert.equal(journalMatches('2025:MPHC-GWL:6296','NEUTRAL',2025,'6296').length,1);
assert.equal(journalMatches('2025:MPHC-IND:11909','NEUTRAL',2025,'1190').length,0);
assert.equal(journalMatches('2025:MPHC-:123','NEUTRAL',2025,'123').length,0);
assert.equal(journalMatches('IPC 420; CNR UPHC010012342024','',0,'').length,0);
assert.equal(caseKeyOf('WP/1077/2002 of REGIONAL PROVIDENT FUND Vs EPFO'),'WP 1077/2002');
assert.equal(caseKeyOf('WP 1077/2002 — A बनाम B'),'WP 1077/2002');
assert.equal(caseKeyOf('M.Cr.C. 39742/2023 — A'),'MCrC 39742/2023'.toUpperCase());
assert.equal(caseKeyOf('no case here'),'');
const it=mphcItem({citation:'2026:MPHC-JBP:98069',case:'WP 3891/2011',date:'2026-12-10',pet:'PREM',res:'CMD',pet_adv:'X',res_adv:'Y',
  pdf:'https://mphc.gov.in/storage/upload/jabalpur/MPHCJB/2011/WP/3891/WP_3891_2011_FinalOrder_10-12-2026_digi.pdf',hi_pdf:'https://evil.example/x.pdf',afr:1,judge:''},{name:'High Court of Madhya Pradesh'});
assert.equal(it.title,'WP 3891/2011 — PREM बनाम CMD');
assert.ok(it.pdf.startsWith('https://mphc.gov.in/storage/upload/'));
assert.equal(it.hiPdf,'');  /* only mphc.gov.in links are used */
assert.ok(it.extra.includes('Neutral Citation: 2026:MPHC-JBP:98069') && it.extra.includes('AFR'));
assert.ok(it.text.includes('wp 3891/2011') || it.text.includes('3891'));
const list=[{title:'WP/3891/2011 of PREM Vs CMD',date:'2026-12-10'}];
assert.equal(addMphc(list,[it]),0);  /* same case and date already present from eCourts data */
assert.equal(addMphc(list,[{...it,date:'2026-12-11'}]),1);
assert.equal(journalMatches('', 'AIR', 2024,'').length,0);
"""], check=True)


def test_journal_coverage_separates_official_mp_references(tmp_path):
    import gzip
    import subprocess
    import shutil
    import pytest
    if not shutil.which("node"):
        pytest.skip("Node is required for journal coverage")
    manifest = {"citation_schema": 1, "sc": {"file": "sc.json.gz", "count": 1},
                "hc": [{"code": "mp", "name": "Madhya Pradesh High Court",
                        "shards": [{"label": "2024", "files": ["mp24.json.gz"], "count": 1},
                                   {"label": "2025", "files": ["mp25.json.gz"], "count": 1}]}]}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    for name, citation in [("sc.json.gz", "2024 SCR 1"), ("mp24.json.gz", ""), ("mp25.json.gz", "")]:
        # The Supreme Court parser requires a volume number before SCR.
        if name == "sc.json.gz":
            citation = "[2024] 2 SCR 1"
        (tmp_path / name).write_bytes(gzip.compress(json.dumps({"cols": ["citation"], "rows": [[citation]]}).encode()))
    subprocess.run(["node", "pipeline/journal_coverage.cjs", str(tmp_path)], check=True)
    report = json.loads((tmp_path / "journal_coverage.json").read_text())
    assert report["courts"]["mp"]["matched"] == 0
    assert report["courts"]["SC"]["matched"] == 1
    pilot = report["official_mphc_references"]
    assert pilot["count"] == 5
    assert pilot["courts"]["mp"]["by_year"] == {"2024": 2, "2025": 3}
    assert pilot["pdf_bytes_verified"] is False


def test_domain_root_branding(tmp_path):
    out = tmp_path / "advocate"
    out.mkdir()
    (out / "index.html").write_text('<head><title>x</title></head><main id="view"></main>')
    build(out)
    root = parse(tmp_path / "index.html")
    assert root.title == BRAND and root.h1 == BRAND
    assert root.meta["og:site_name"] == BRAND
    website = next(d for d in json.loads("".join(root.ld)) if d["@type"] == "WebSite")
    assert website["url"] == BASE.removesuffix("advocate/")
    assert "kaagazkit-faisla" in website["alternateName"]
    assert (tmp_path / "favicon.svg").is_file()
    assert 'href="/favicon.svg"' in (out / "index.html").read_text()
    assert f'href="{BASE}"' in (tmp_path / "index.html").read_text()


def test_hindi_law_guides_match_official_bnss_text():
    """Every BNSS claim in the law guides must match the official text we ship."""
    bnss = json.loads(Path("android/app/src/main/assets/www/bnss.json").read_text())
    text = {s["no"]: s["text"] for s in bnss["sections"]}
    old = {m["new"]: m["old"] for m in bnss["old_to_new"]}
    # CrPC mappings named on the pages
    for new, crpc in {"173": "154", "175": "156", "187": "167", "478": "436", "479": "436A",
                      "480": "437", "482": "438", "483": "439"}.items():
        assert old[new] == crpc
    # Facts stated in Hindi, checked against the English source
    assert "irrespective of the area" in text["173"] and "electronic communication" in text["173"]
    assert "signed within three days" in text["173"]
    assert "free of cost" in text["173"] and "fourteen days" in text["173"]
    assert "Deputy Superintendent of Police" in text["173"] and "Superintendent of Police concerned" in text["173"]
    assert "three years or more but less than seven years" in text["173"]
    for s in ("section 64", "section 71", "section 74", "section 79", "section 124"):
        assert s in text["173"]
    assert "one-half" in text["479"] and "one-third" in text["479"]
    assert "ninety days" in text["187"] and "sixty days" in text["187"] and "ten years or more" in text["187"]
    assert "within a week" in text["478"] and "indigent" in text["478"]
    assert "High Court or the Court of Session" in text["482"]
    assert "leave India without the previous permission" in text["482"]
    assert "section 65 and sub-section (2) of section 70" in text["482"]
    assert "sub-section (4) of section 173" in text["175"]
    for slug in ("jamanat-dhara", "agrim-jamanat", "fir-dhara-bnss"):
        assert slug in PAGES
    body = " ".join(t for _, t in PAGES["agrim-jamanat"][2])
    assert "धारा 65" in body and "धारा 70 की उपधारा (2)" in body
    assert "14 दिन" in " ".join(t for _, t in PAGES["fir-dhara-bnss"][2])



def test_web_deploy_sitemap_guard_tracks_public_guides():
    root = Path(__file__).resolve().parents[1]
    workflow = (root / ".github/workflows/web-data.yml").read_text()
    assert "from pipeline.build_seo import PAGES" in workflow
    assert '== len(PAGES) + 1' in workflow


def test_live_sitemap_check_has_no_fixed_page_count():
    # The post-deploy live check also counted pages; a fixed 10 failed the
    # deploy run after three guides were added (15-12).
    workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/web-data.yml").read_text()
    assert "assert len(live) == len(PAGES) + 1" in workflow
    assert not re.search(r"len\((live|E\.parse[^)]*\)\.getroot\(\))\) == \d", workflow)
