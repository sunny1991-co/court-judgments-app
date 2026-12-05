import collections
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import build_glossary as b  # noqa: E402

# a tiny font map: glyph ids -> text, as rebuilt from the font
M = {1: "म", 2: "ू", 3: "त", 4: "ि", 5: "र्", 6: "व", 7: "ा", 8: "ष", 9: "क", 10: "ी", 11: "प", 12: "्र", 13: "भ"}
REPH = {5}


def dec(gids):
    return b.decode([(g, "") if g is not None else (None, " ") for g in gids], M, REPH, collections.Counter())


def test_i_matra_moves_after_consonant():
    assert dec([4, 6]) == "वि"


def test_reph_and_i_matra():
    # visual: म ू ि त र्  ->  मूर्ति
    assert dec([1, 2, 4, 3, 5]) == "मूर्ति"
    # visual: व ा ि ष र् क ी -> वार्षिकी
    assert dec([6, 7, 4, 8, 5, 9, 10]) == "वार्षिकी"


def test_tidy_visarga_and_separators():
    assert b.tidy_hi("पुन : समायोजन") == "पुनः समायोजन"
    assert b.tidy_hi("नि : शुल्क") == "निःशुल्क"
    assert b.tidy_hi("संकलन करना : बनाना") == "संकलन करना ; बनाना"
    assert b.tidy_hi("सह - न्यासी") == "सह-न्यासी"
    assert b.tidy_hi("बंदी प्रत्यक्षीकरण (हैबियस कार्पस") == "बंदी प्रत्यक्षीकरण (हैबियस कार्पस)"


def test_lock_only_fixed_noun_phrases():
    assert b.lockable("punishable offence", ["दंडनीय अपराध"])
    assert not b.lockable("abide by", ["पालन करना"])
    assert not b.lockable("in accordance with", ["के अनुसार"])
    assert not b.lockable("bail", ["जमानत"])
    assert not b.lockable("principal seat", ["प्रधान स्थान", "मुख्य स्थान"])


def test_problem_rows_are_caught():
    assert b.problems("")
    assert b.problems("ि गलत")
    assert not b.problems("क्षतिपूर्ति की संविदा")
