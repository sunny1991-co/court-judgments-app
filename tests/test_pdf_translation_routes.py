"""Check every PDF entry point uses the same document translator."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
WWW = ROOT / "android/app/src/main/assets/www"
APP = (WWW / "app.js").read_text()
TR = (WWW / "translate.js").read_text()
JAVA = (ROOT / "android/app/src/main/java/in/courtjudgments/app/MainActivity.java").read_text()


def test_pdf_source_handoff():
    for file in ("app.js", "translate.js"):
        subprocess.run(["node", "--check", str(WWW / file)], check=True)
    code = APP[APP.index("function translationPdfUrl("):APP.index("function actCard(")]
    subprocess.run(["node", "-e", code + """
const assert=require("node:assert/strict");
const esc=s=>String(s).replace(/&/g,"&amp;").replace(/"/g,"&quot;").replace(/</g,"&lt;");
let next;
function handoff(tab,values){next={tab,values};}
assert.equal(translationPdfUrl("javascript:alert(1)"),"");
assert.equal(translationPdfUrl("http://example.com/a.pdf"),"");
assert.equal(translationPdfUrl("https://user:pass@example.com/a.pdf"),"");
assert.equal(translationPdfUrl("https://example.com:444/a.pdf"),"");
const url="https://www.indiacode.nic.in/a.pdf";
const backup="https://kaagazkit.pages.dev/a.pdf";
assert.ok(pdfTranslationButton(url,"<test>").includes("&lt;test>"));
openPdfTranslation(url,"Law",backup);
assert.deepEqual(next,{tab:"anuvad",values:{trPdfUrl:url,trPdfTitle:"Law",trPdfBackup:backup}});
"""], check=True)
    assert 'openPdfTranslation(item.pdf,item.title,item.archivePdf||"",b)' in APP
    assert 'tr.dataset.pdfBackup||"",tr)' in APP
    assert "pdfTranslationButton(a.pdf_en,a.title)" in APP
    assert "pdfTranslationButton(pdf,x.title)" in APP
    assert 'pdfTranslationButton(v.url,"संग्रहित PDF")' in APP


def test_shared_document_translation_and_limits():
    assert 'Tr.bindDocument($("#tr-document"),remote)' in TR
    assert 'input.files[0]' in TR and '40 * 1024 * 1024' in TR
    assert 'AI.ncall("fetchTranslationPdf",url)' in TR
    assert 'source.url,source.backup' in TR
    assert 'AI.pageText(page)' in TR and 'scanPage(page)' in TR
    assert 'for(let n=1;n<=total;n++)' in TR
    assert 'if (complete)' in TR and 'Native.printDraft' in TR
    assert 'translationPdfHost(current, false)' in JAVA
    assert 'translationPdfHost(target, github)' in JAVA
    assert 'setInstanceFollowRedirects(false)' in JAVA
    assert '20 * 1024 * 1024' in JAVA and 'header.contains("%PDF-")' in JAVA


def test_card_pdf_translates_in_place_and_shares_a_pdf():
    """The card's Hindi button translates right there and offers one Hindi PDF to share or save."""
    fn = APP[APP.index("function openPdfTranslation("):APP.index("function actCard(")]
    assert 'Tr.docMarkup(true)' in fn and 'Tr.bindDocument(box,remote)' in fn and 'go.click()' in fn
    assert 'document.querySelectorAll(".inline-tr").forEach(x=>x.remove())' in fn
    assert 'Tr.docMarkup(false)' in TR
    assert 'PdfTools.handOver([{name:pdfName,mime:"application/pdf",bytes}],"share")' in TR
    assert 'PdfTools.save(pdfName,"application/pdf",bytes)' in TR
    assert 'return { render, TOOLS, run, pdflib, save, handOver };' in (WWW / "pdftools.js").read_text()
    # the Android bridge used for sharing already exists
    assert 'public void shareFiles(String id, String json, String mode)' in JAVA
