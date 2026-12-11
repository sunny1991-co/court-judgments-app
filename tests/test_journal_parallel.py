from pipeline.journal_parallel import parse, strict_row, match, SOURCES

def test_exact_and_unsupported_rows():
    assert parse("[1970] 1 SCR 16")==("SCR",1970,1,16)
    assert parse("1970( 1) SCR 16")==("SCR",1970,1,16)
    assert parse("1950 SCR 519")==("SCR",1950,0,519)
    assert parse("1970 Suppl. SCR 16") is None
    assert strict_row("1969(1) SCC 699 = 1970(1) SCR 16 = 1969 AIR 1187")["AIR"]==("AIR",1969,0,1187)
    assert strict_row("1969(1) SCC 699 = 1969 AIR 1187") is None

def test_no_ambiguous_cross_mapping():
    t={"cols":["citation","path","year"],"rows":[["[1970] 1 SCR 16","abc",1969],["1970 SCR 16","other",1970]]}
    scr=parse("1970(1) SCR 16")
    air=parse("1969 AIR 1187")
    facts=[(scr,air,{"source":SOURCES[0],"page":10})]
    assert match(t,facts)["1969:abc"]["citations"][0]["citation"]=="AIR 1969 SC 1187"
    assert "1970:other" not in match(t,facts)
    assert not match(t,facts+[(parse("1970 SCR 16"),air,{"source":SOURCES[0],"page":11})])
    t["rows"].append(["1970(1) SCR 16","dup",1969])
    assert not match(t,facts)
