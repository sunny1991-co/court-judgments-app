import json
import subprocess
from pathlib import Path

from pipeline import scr_parallel as P


def test_pairs_take_only_numbers_printed_side_by_side():
    text = ("Maneka Gandhi v. Union of India [1978] 2 SCR 621 : (1978) 1 SCC 248; "
            "Khatri and Others (2) v. State of Bihar [1981] 3 SCR 145 : (1981) 1 SCC 627; "
            "Kesavananda Bharati [1973] Supp. SCR 1 : (1973) 4 SCC 225; "                 # supplement volume: skipped
            "X v. Y (1990) 3 SCC 100 : [1990] 1 SCR 50 and "
            "A v. B [2001] 2 SCR 10 : AIR 2001 SC 900, referred to. "
            "Pinpoint [2005] 1 SCR 7 : (2005) 2 SCC 3, 31. "
            "Online [2019] 3 SCR 9 : 2019 SCC OnLine SC 12; not a pair [2010] 1 SCR 5 and (2010) 1 SCC 6.")
    assert P.pairs(text) == {(1978, 2, 621, "SCC", 1978, 1, 248), (1981, 3, 145, "SCC", 1981, 1, 627),
                             (1990, 1, 50, "SCC", 1990, 3, 100), (2001, 2, 10, "AIR", 2001, 0, 900),
                             (2005, 1, 7, "SCC", 2005, 2, 3)}


def sc(*rows):
    return {"cols": ["title", "citation", "date", "path", "year"], "rows": [list(r) for r in rows]}


SC = sc(["A", "[1978] 2 S.C.R. 621", "1978-01-25", "1978_2_621_700", 1978],
        ["B", "[1981] 3 S.C.R. 145", "1981-01-01", "1981_3_145_164", 1981],
        ["C", "[1990] 1 S.C.R. 50", "1990-01-01", "1990_1_50_60", 1990],
        ["C2", "[1990] 1 S.C.R. 50", "1990-02-01", "1990_1_50_61", 1990],            # same SCR twice: ambiguous
        ["D", "[2001] 2 S.C.R. 10", "2001-01-01", "2001_2_10_20", 2001],
        ["E", "[2005] 1 S.C.R. 7", "2005-01-01", "2005_1_7_9", 2005])


def test_only_agreed_unique_pairings_are_published():
    by, docs = P.judgments(SC)
    assert docs[0] == "2005:2005_1_7_9"
    maneka, khatri = (1978, 2, 621, "SCC", 1978, 1, 248), (1981, 3, 145, "SCC", 1981, 1, 627)
    state = {"read": {
        "2020:a": [maneka, khatri, (1990, 1, 50, "SCC", 1990, 3, 100), (2001, 2, 10, "AIR", 2001, 0, 900)],
        "2021:b": [maneka, khatri, (1990, 1, 50, "SCC", 1990, 3, 100), (2001, 2, 10, "AIR", 2001, 0, 901)],
        "2022:c": [maneka, (2005, 1, 7, "SCC", 2005, 2, 3)],
        "2005:2005_1_7_9": [(2005, 1, 7, "SCC", 2005, 2, 3)],                          # cites itself
    }}
    table = {"entries": {"1981:1981_3_145_164": {"citations": [{"citation": "(1981) 1 SCC 623", "journal": "SCC"}]}}}
    out = P.build(state, by, table)
    assert sorted(out) == ["1978:1978_2_621_700", "1981:1981_3_145_164"]   # 1990: two judgments; 2001: two AIR
    c = out["1978:1978_2_621_700"]["citations"]                             # numbers; 2005: only one other judgment
    # Khatri: the library has another number -> listed as a difference, never as a settled citation
    assert out["1981:1981_3_145_164"] == {"scr": "[1981] 3 S.C.R. 145", "citations": [], "conflicts": [
        {"citation": "(1981) 1 SCC 627", "journal": "SCC", "support": 2, "cited_in": ["2020:a", "2021:b"], "library": "(1981) 1 SCC 623"}]}
    assert c == [{"citation": "(1978) 1 SCC 248", "journal": "SCC", "support": 3, "cited_in": ["2020:a", "2021:b", "2022:c"]}]
    assert P.agreement(state, by, table) == {"same": 0, "differ": 1}


def test_a_number_claimed_by_two_scr_is_dropped():
    by, _ = P.judgments(SC)
    x = (1978, 2, 621, "SCC", 1978, 1, 248)
    y = (2001, 2, 10, "SCC", 1978, 1, 248)
    state = {"read": {"1": [x, y], "2": [x, y]}}
    assert P.build(state, by, {}) == {}


def test_app_shows_only_pairings_with_two_judgments():
    app = Path("android/app/src/main/assets/www/app.js").read_text()
    fn = app[app.index("function journalCitations"):app.index("function officialParallel")]
    js = fn + """
    const data={cols:["citation","path","year"]};
    const sp={entries:{"1978:1978_2_621_700":{scr:"[1978] 2 S.C.R. 621",citations:[
      {citation:"(1978) 1 SCC 248",journal:"SCC",support:3},{citation:"AIR 1978 SC 597",journal:"AIR",support:1}]}}};
    console.log(JSON.stringify([scrParallel(["[1978] 2 S.C.R. 621","1978_2_621_700",1978],data,sp).map(x=>x.citation),
      scrParallel(["[1979] 2 S.C.R. 621","1978_2_621_700",1978],data,sp).length]));"""
    got = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
    assert got == [["(1978) 1 SCC 248"], 0]
    assert "SCR में छपा समकक्ष Citation" in app and "स्रोतों में अंतर" in app
    assert "!differ.some(d=>d.journal===x.journal)" in app


def test_a_number_the_library_already_has_is_not_repeated():
    by, _ = P.judgments(SC)
    x = (1978, 2, 621, "SCC", 1978, 1, 248)
    table = {"entries": {"1978:1978_2_621_700": {"citations": [{"citation": "(1978) 1 SCC 248", "journal": "SCC"}]}}}
    assert P.build({"read": {"1": [x], "2": [x]}}, by, table) == {}
