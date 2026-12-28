from pathlib import Path

WWW = Path("android/app/src/main/assets/www")


def test_home_has_one_search_box_that_opens_khoj():
    html = (WWW / "index.html").read_text()
    home = html.split('<template id="tpl-home">')[1].split("</template>")[0]
    assert 'id="home-khoj"' in home and home.index('href="#fir"') < home.index('id="home-khoj"') < home.index('class="tiles"')
    khoj = html.split('<template id="tpl-khoj">')[1].split("</template>")[0]
    for part in ('id="k-mp"', 'id="results"', 'id="k-up"', 'id="k-ilr"', 'id="khoj-mphc"', 'id="status"'):
        assert part in khoj


def test_khoj_searches_every_source_and_only_reads_published_files():
    app = (WWW / "app.js").read_text()
    body = app.split("async function showKhoj()")[1].split("\nfunction showSearch()")[0]
    assert 'showPatrika($("#k-mp"), "", "", q, "mp", opt)' in body
    assert 'showPatrika($("#k-up"), "", "", q, "up", opt)' in body
    assert "showIlr(" in body and "scItem" in body and "mphcItems(c, [+y], ok)" in body
    assert "delete cache[index.years[y].file]" in body       # one year of the MP list in memory at a time
    assert 'else if(tab === "khoj") showKhoj();' in app
