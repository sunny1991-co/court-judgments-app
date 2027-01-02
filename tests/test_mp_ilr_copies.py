import hashlib
import subprocess
import json
from pathlib import Path

from pipeline import mp_ilr_copies as I

PDF = b"%PDF-1.4 digest"
URL = "https://mphc.gov.in/ilr/docs/5%20Years%20Digest%202016-2020%20Final.pdf"


def cat(**extra):
    return {"documents": [
        {"id": "a", "title": "ILR (M.P.) डाइजेस्ट — 5 Years", "source": "ilr", "url": URL, "status": "verified_pdf", "bytes": len(PDF), **extra},
        {"id": "b", "title": "rules", "source": "rules", "url": "https://mphc.gov.in/upload/x.pdf", "status": "verified_pdf"},
        {"id": "c", "title": "link", "source": "ilr", "url": "https://mphc.gov.in/ilr/docs/y.pdf", "status": "source_link"},
        {"id": "d", "title": "page", "source": "ilr", "url": "https://mphc.gov.in/ilr/index.html", "status": "verified_pdf"}]}


def test_saves_the_exact_bytes_once():
    c, asked, sent = cat(), [], []
    def upload(p):
        sent.append((p.name, p.read_bytes()))
        return "https://github.com/sunny1991-co/court-judgments-app/releases/download/mp-ilr-digests/" + p.name
    assert I.save(c, lambda u: asked.append(u) or PDF, upload) == {"saved": 1, "same": 0, "failed": 0}
    sha = hashlib.sha256(PDF).hexdigest()
    assert asked == [URL] and sent == [(f"5_20Years_20Digest_202016-2020_20Final_{sha[:12]}.pdf", PDF)]
    assert c["documents"][0]["copy"]["sha256"] == sha and c["documents"][0]["copy"]["bytes"] == len(PDF)
    assert "copy" not in c["documents"][1] and "copy" not in c["documents"][2]
    # next run: same reported size -> no download at all
    assert I.save(c, lambda u: 1 / 0, upload) == {"saved": 0, "same": 1, "failed": 0} and len(sent) == 1


def test_a_failing_source_keeps_the_old_copy_and_html_is_not_saved():
    old = {"url": "https://x/old.pdf", "sha256": "0" * 64, "bytes": 5, "saved": "2026-12-01"}
    c = cat(copy=dict(old))
    def down(u): raise OSError("timed out")
    assert I.save(c, down, lambda p: 1 / 0)["failed"] == 1 and c["documents"][0]["copy"] == old
    assert I.save(c, lambda u: b"<html>", lambda p: 1 / 0)["failed"] == 1 and c["documents"][0]["copy"] == old


def test_copies_come_back_after_a_rebuild():
    new, prev = cat(), cat(copy={"url": "u", "sha256": "s", "bytes": 1, "saved": "d"})
    I.carry(new, prev)
    assert new["documents"][0]["copy"]["url"] == "u"


def test_app_shows_only_our_release_copies():
    app = Path("android/app/src/main/assets/www/app.js").read_text()
    fn = app[app.index("const OWN_LEGAL"):app.index("const STATE_CATALOGUE")]
    js = fn + """const esc=s=>String(s);
    const ok={url:'https://github.com/sunny1991-co/court-judgments-app/releases/download/mp-ilr-digests/a_1.pdf',bytes:1048576,saved:'2027-01-02'};
    console.log(JSON.stringify([ownLegalCopy({copy:ok}), ownLegalCopy({copy:{url:'https://evil.example/a.pdf'}}), ownLegalCopy({}), ownLegalCopy({copy:ok,status:'broken'})]));"""
    a, bad, none, broken = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
    assert "हमारी copy खोलें" in a and "1.0 MB" in a and bad == "" and none == ""
    assert "अब यह फ़ाइल नहीं मिलती" in broken
    assert 'x.status!=="broken"||x.copy' in app
