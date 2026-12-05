import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import build_sections as bs


def test_ipc_map_touching_columns_and_new():
    txt = """85. Husband or relative of husband of a woman 498A. Husband or relative of husband of a woman
86. Cruelty Defined                                  498A. Explanation
2(3) ‘child’                                    New Sub-Section
103. Punishment for murder. (Change)            302. Punishment for murder.
Deleted                                         124A. Sedition."""
    m = bs.ipc_map(txt)
    pairs = {(r["bns"], r["ipc"]) for r in m}
    assert ("85", "498A") in pairs and ("86", "498A") in pairs and ("103", "302") in pairs
    assert ("2(3)", "NEW") in pairs and ("DELETED", "124A") in pairs


def test_bprd_map_rows():
    txt = """ 85          Husband or relative of husband of a      498A      No change.
 2(8)        "Document".                         29 and   Words
 303(2)      Theft.                              379 and 380    Merged."""
    got = dict(bs.bprd_map(txt))
    assert got["85"] == ["498A"] and got["303(2)"] == ["379", "380"]


def test_sec_regex():
    assert bs.SEC.match("192.Whoever malignantly").group(1) == "192"
    assert bs.SEC.match("103. (1) Whoever").group(1) == "103"
    assert not bs.SEC.match("1.5 lakh")


def test_bnss_and_bsa_tables():
    bnss = """35   When police may arrest         41 &        A new subsection 7 is added
41   Arrest by Magistrate.                 44 No change.
482   Direction for grant of bail to      438    No change."""
    got = dict(bs.pairs_for(bnss, "BNSS"))
    assert got["35"] == ["41"] and got["41"] == ["44"] and got["482"] == ["438"]
    bsa = """      1         1 Short title, application and         Indian Evidence Act
          2 IEA 3        Definitions.                   Interpretation clauses
2(1)(a)      3, para 1   "Court".                       No change.
63           65B         Admissibility of electronic records."""
    got = dict(bs.pairs_for(bsa, "BSA"))
    assert got["1"] == ["1"] and got["2"] == ["3"] and got["2(1)(a)"] == ["3"] and got["63"] == ["65B"]
