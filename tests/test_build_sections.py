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


def test_wrapped_and_tight_columns_from_official_tables():
    # Layouts copied from the official BNSS-CrPC and BSA-IEA comparison tables.
    bnss = """35   When police may arrest         41 &        A new subsection 7 is added: "No arrest shall be made
     without warrant.               41A         without prior permission of an officer not below the rank of
36   Procedure of arrest and         41B        The words "any other person" is added are clause (c)."""
    got = dict(bs.pairs_for(bnss, "BNSS"))
    assert got["35"] == ["41", "41A"] and got["36"] == ["41B"]
    bsa = """First        28 Confession made after removal        Heading is dropped as section is included as proviso.
proviso         of impression caused by
to              inducement, threat or promise,
section         relevant.
22
Proviso      27 How much of information              Heading is dropped as the section is included as
to              received from accused may be         proviso.
section         proved.
23
118 113B         Presumption as to dowry death.      The words "section 304B of the Indian Penal Code
        48 53A          Evidence of character or              No change.
120 114A         Presumption as to absence of IPC sections are replaced by corresponding BNS"""
    got = bs.pairs_for(bsa, "BSA")
    assert ("22", ["28"]) in got and ("23", ["27"]) in got
    assert ("118", ["113B"]) in got and ("48", ["53A"]) in got and ("120", ["114A"]) in got
    # summary text that merely mentions numbers is not a row
    assert not bs.pairs_for("relevant under section 26 or 27. [", "BSA")
