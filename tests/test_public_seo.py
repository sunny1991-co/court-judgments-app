from pathlib import Path
from xml.etree import ElementTree
from pipeline.build_seo import build, BASE, PAGES

def test_public_guides(tmp_path):
    out = tmp_path / "advocate"
    out.mkdir()
    (out/"index.html").write_text("<title>Advocate</title><main id=\"view\"></main>")
    build(out)
    urls = [n.text for n in ElementTree.parse(out/"sitemap.xml").getroot().iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
    assert urls == [BASE] + [BASE+s+"/" for s in PAGES]
    for slug in PAGES:
        html = (out/slug/"index.html").read_text()
        assert f'href="{BASE}{slug}/"' in html and "<h1>" in html
        assert "सरकारी ऐप नहीं" in html
    assert "X-Robots-Tag: noindex" in (tmp_path/"_headers").read_text()
    assert BASE+"sitemap.xml" in (tmp_path/"robots.txt").read_text()
