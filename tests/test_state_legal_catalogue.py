import json
import ssl
from urllib.error import URLError

import pytest

from pipeline import state_legal_catalogue as slc


@pytest.mark.parametrize("state", ["mp", "rj", "up"])
def test_seed_is_valid_and_consistent(state):
    data = json.loads(slc.SEEDS[state].read_text())
    assert data["state"] == state
    assert all(s["state"] == state for s in data["sources"])
    assert len({s["id"] for s in data["sources"]}) == len(data["sources"])
    assert all(s["mode"] in ("rules", "portal", "existing", "uprera_judgments") for s in data["sources"])
    # Every state must declare at least one page the pipeline can scrape for rules.
    assert any(s["mode"] == "rules" for s in data["sources"])


@pytest.mark.parametrize("state", ["mp", "rj", "up"])
def test_unknown_state_rejected(state):
    with pytest.raises(ValueError):
        slc.main("xx", "/tmp/doesnotmatter")


def test_safe_links_rejects_off_host_and_private_pdfs():
    hosts = {"mphc.gov.in"}
    parser = slc.Links("https://mphc.gov.in/rules", hosts)
    parser.feed('<a href="/docs/one.pdf">MP Court Rules</a><a href="https://example.com/x.pdf">Rules</a><a href="/docs/private.pdf">Case record</a>')
    assert len(parser.rows) == 1
    assert not slc.allowed("https://mphc.gov.in.evil.test/a.pdf", hosts)
    assert not slc.allowed("http://mphc.gov.in/a.pdf", hosts)


def test_rule_table_generic_view_link():
    hosts = {"hcraj.nic.in"}
    parser = slc.Links("https://hcraj.nic.in/hcraj/rules.php", hosts)
    parser.feed('<table><tr><td>Rajasthan High Court Rules 2026</td><td><a href="/rules/new.pdf">View</a></td></tr><tr><td>Private case record</td><td><a href="/private.pdf">View</a></td></tr></table>')
    assert len(parser.rows) == 1
    assert "Rajasthan High Court Rules 2026" in parser.rows[0]["title"]


@pytest.mark.parametrize("state", ["mp", "rj", "up"])
def test_verifies_pdf_and_preserves_previous(monkeypatch, tmp_path, state):
    def fake_read(url, hosts, limit=slc.MAX, check=True, post=None):
        if url.endswith("loadjudgement"):
            return RERA
        if url.rstrip("/").endswith(("rules", "rules.php", "publications.html")):
            return b'<a href="/docs/one.pdf">Court Rules</a>'
        return b"%PDF-1.7 test"
    monkeypatch.setattr(slc, "read", fake_read)
    monkeypatch.setattr(slc.time, "sleep", lambda n: None)
    slc.main(state, tmp_path)
    data = json.loads((tmp_path / (state + "_legal.json")).read_text())
    assert data["state"] == state and len(data["documents"]) >= 1
    assert all(d["status"] == "verified_pdf" and d["sha256"] for d in data["documents"])
    assert not list(tmp_path.glob("*.pdf"))


def test_read_repairs_ssl_chain_once_then_succeeds(monkeypatch):
    calls = []

    class FakeResp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n): return b"ok"

    class FakeOpener:
        def __init__(self, handlers): self.handlers = handlers
        def open(self, req, timeout):
            calls.append(len(self.handlers))
            if len(self.handlers) == 1:
                raise URLError(ssl.SSLCertVerificationError("unable to get local issuer certificate"))
            return FakeResp()

    slc._repaired.clear()
    slc.robots["https://example.gov.in"] = type("R", (), {"can_fetch": lambda *a: True})()
    monkeypatch.setattr(slc, "build_opener", lambda *h: FakeOpener(h))
    monkeypatch.setattr(slc, "repaired_context", lambda host: object())
    out = slc.read("https://example.gov.in/x.pdf", {"example.gov.in"}, check=False)
    assert out == b"ok"
    assert calls == [1, 2]
    assert "example.gov.in" in slc._repaired


def test_read_retries_transient_failure_then_succeeds(monkeypatch):
    calls = []

    class FakeResp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n): return b"ok"

    class FakeOpener:
        def __init__(self, handlers): pass
        def open(self, req, timeout):
            calls.append(1)
            if len(calls) < 2:
                raise URLError("timed out")
            return FakeResp()

    slc._repaired.clear()
    monkeypatch.setattr(slc, "build_opener", lambda *h: FakeOpener(h))
    monkeypatch.setattr(slc.time, "sleep", lambda n: None)
    out = slc.read("https://example.gov.in/x.pdf", {"example.gov.in"}, check=False)
    assert out == b"ok"
    assert len(calls) == 2


def test_read_gives_up_after_max_transient_retries(monkeypatch):
    class FakeOpener:
        def __init__(self, handlers): pass
        def open(self, req, timeout):
            raise URLError("timed out")

    slc._repaired.clear()
    monkeypatch.setattr(slc, "build_opener", lambda *h: FakeOpener(h))
    monkeypatch.setattr(slc.time, "sleep", lambda n: None)
    with pytest.raises(URLError):
        slc.read("https://example.gov.in/x.pdf", {"example.gov.in"}, check=False)


# Shape copied from the live UP-RERA web service, December 2026.
RERA = json.dumps({"d": "<thead><tr><th>S.no.</th><th>Complaint Number</th></tr></thead><tbody>"
    "<tr><td>1</td><td>320188133</td><td>Flat owners of Lion Enclave</td><td>KBN INFRATECH PRIVATE LIMITED</td>"
    "<td>LION ENCLAVE</td><td>Divisonal  Lucknow</td><td>27-01-2026</td><td ><a href='ViewDocument?Param=813327012026141326169KBN.pdf' target='_blank'>View</a></td></tr>"
    "<tr><td>2</td><td>x</td><td>a</td><td>b</td><td>c</td><td>d</td><td>05-09-2025</td><td><a href='https://evil.test/x.pdf'>View</a></td></tr></tbody>"}).encode()


def test_uprera_items_only_official_order_links():
    items = slc.uprera_items(RERA, "https://www.up-rera.in/")
    assert len(items) == 1
    x = items[0]
    assert x["url"] == "https://www.up-rera.in/ViewDocument?Param=813327012026141326169KBN.pdf"
    assert x["date"] == "2026-01-27" and x["title"] == "Flat owners of Lion Enclave बनाम KBN INFRATECH PRIVATE LIMITED"
    assert x["bench"] == "Divisonal Lucknow" and x["case"] == "शिकायत 320188133"


def test_up_judgments_collected_verified_and_kept(monkeypatch, tmp_path):
    def fake_read(url, hosts, limit=slc.MAX, check=True, post=None):
        if url.endswith("loadjudgement"):
            assert post == b"{}"
            return RERA
        if "ViewDocument" in url:
            return b"%PDF-1.4 order"
        if url.endswith("publications.html"):
            return b""
        return b"%PDF-1.7"
    monkeypatch.setattr(slc, "read", fake_read)
    monkeypatch.setattr(slc.time, "sleep", lambda n: None)
    prev = tmp_path / "prev.json"
    old = {"url": "https://www.up-rera.in/ViewDocument?Param=old.pdf", "source": "rera", "date": "2024-01-01", "title": "old"}
    prev.write_text(json.dumps({"state": "up", "documents": [], "judgments": [old]}))
    slc.main("up", tmp_path, prev)
    j = json.loads((tmp_path / "up_legal.json").read_text())["judgments"]
    assert [x["date"] for x in j] == ["2026-01-27", "2024-01-01"]  # newest first; old order kept
    assert all(x["status"] == "verified_pdf" for x in j)


def test_doc_limit_allows_declared_large_official_pdf_but_capped():
    assert slc.doc_limit({}) == slc.MAX
    assert slc.doc_limit({"max_bytes": 32 * 1024 * 1024}) == 32 * 1024 * 1024
    assert slc.doc_limit({"max_bytes": 10 ** 12}) == slc.DOC_MAX
    assert slc.doc_limit({"max_bytes": "bad"}) == slc.MAX


def test_up_revenue_code_verified_with_its_declared_limit(monkeypatch, tmp_path):
    limits = {}

    def fake_read(url, hosts, limit=slc.MAX, check=True, post=None):
        limits[url] = limit
        if url.endswith("loadjudgement"):
            return RERA
        if url.endswith("publications.html"):
            return b""
        return b"%PDF-1.7 test"
    monkeypatch.setattr(slc, "read", fake_read)
    monkeypatch.setattr(slc.time, "sleep", lambda n: None)
    slc.main("up", tmp_path)
    data = json.loads((tmp_path / "up_legal.json").read_text())
    code = [d for d in data["documents"] if d["id"] == "up-revenue-code-2006"]
    assert len(code) == 1 and code[0]["status"] == "verified_pdf"
    assert limits[code[0]["url"]] == 32 * 1024 * 1024
    assert code[0]["url"].startswith("https://vaad.up.gov.in/")
    assert any(s["id"] == "revenue" and s["mode"] == "portal" for s in data["sources"])


def test_timeout_keeps_earlier_verification_but_404_drops_it(monkeypatch, tmp_path):
    # 13-12-2026: a timeout on hcraj.nic.in turned a verified RJ rule book into a plain link.
    def fake_read(url, hosts, limit=slc.MAX, check=True, post=None):
        if url.endswith("timeout.pdf"):
            raise URLError("The read operation timed out")
        if url.endswith("gone.pdf"):
            raise slc.HTTPError(url, 404, "Not Found", {}, None)
        if url.endswith(".pdf"):
            return b"%PDF-1.7 test"
        raise URLError("rules page down")
    monkeypatch.setattr(slc, "read", fake_read)
    monkeypatch.setattr(slc.time, "sleep", lambda n: None)
    host = "https://hcraj.nic.in/hcraj/hcraj_admin/uploadfile/rule/"
    prev = {"state": "rj", "documents": [
        {"id": "a", "title": "A", "source": "rules", "url": host + "timeout.pdf", "status": "verified_pdf",
         "bytes": 9, "sha256": "x", "checked_at": "2026-01-01"},
        {"id": "b", "title": "B", "source": "rules", "url": host + "gone.pdf", "status": "verified_pdf",
         "bytes": 9, "sha256": "y", "checked_at": "2026-01-01"}]}
    (tmp_path / "prev.json").write_text(json.dumps(prev))
    slc.main("rj", tmp_path / "out", tmp_path / "prev.json")
    docs = {d["id"]: d for d in json.loads((tmp_path / "out" / "rj_legal.json").read_text())["documents"]}
    assert docs["a"]["status"] == "verified_pdf" and docs["a"]["sha256"] == "x" and "timed out" in docs["a"]["error"]
    assert docs["b"]["status"] == "source_link" and "sha256" not in docs["b"]


def test_unverified_pdfs_are_checked_first(monkeypatch, tmp_path):
    seen = []
    def fake_read(url, hosts, limit=slc.MAX, check=True, post=None):
        if url.endswith(".pdf"):
            seen.append(url)
            return b"%PDF-1.7 test"
        raise URLError("down")
    monkeypatch.setattr(slc, "read", fake_read)
    monkeypatch.setattr(slc.time, "sleep", lambda n: None)
    host = "https://hcraj.nic.in/hcraj/hcraj_admin/uploadfile/rule/"
    docs = [{"id": str(i), "title": str(i), "source": "rules", "url": f"{host}{i:02d}.pdf", "status": "verified_pdf",
             "checked_at": "2026-12-13T10:06:11+00:00"} for i in range(20)]
    docs[19]["status"] = "source_link"
    (tmp_path / "prev.json").write_text(json.dumps({"state": "rj", "documents": docs}))
    slc.main("rj", tmp_path / "out", tmp_path / "prev.json")
    assert seen[0] == host + "19.pdf"


RJ_PAGE = b'''<ul>
<li><a href="view.php?file_path=rule/RHC1952amended2026179767742368.pdf">RULES OF THE HIGH COURT OF JUDICATURE FOR RAJASTHAN,1952 (As amended upto 03 October, 2023)</a></li>
<li><a href="view.php?file_path=rule/Guidelines175308825147.pdf">Guidelines For Recording Of Evidence Of Vulnerable Witnesses, 2024</a></li>
<li><a href="view.php?file_path=rule/jurisdiction-16052016-jaipur171256326895.pdf">Pecuniary Jurisdiction of different Courts</a></li>
<li><a href="Allfiles/AnnualReport2022.pdf">Annual Report 2022</a></li>
</ul>'''


def test_rj_rules_page_documents_kept_once_and_old_editions_marked(monkeypatch, tmp_path):
    def fake_read(url, hosts, limit=slc.MAX, check=True, post=None):
        if url.endswith("rules.php"):
            return RJ_PAGE
        return b"%PDF-1.7 test"
    monkeypatch.setattr(slc, "read", fake_read)
    monkeypatch.setattr(slc.time, "sleep", lambda n: None)
    up = "https://hcraj.nic.in/hcraj/hcraj_admin/uploadfile/rule/"
    view = "https://hcraj.nic.in/hcraj/view.php?file_path=rule/"
    title = "RULES OF THE HIGH COURT OF JUDICATURE FOR RAJASTHAN,1952 (As amended upto 03 October, 2023)"
    prev = [{"id": "a", "title": title, "source": "rules", "url": up + "Rules_of_the_High_Court_Of_Judicature_for_Rajasthan_1952176163387168.pdf",
             "status": "verified_pdf", "sha256": "x", "checked_at": "2026-12-22T00:00:00+00:00"},
            {"id": "b", "title": title, "source": "rules", "url": view + "Rules_of_the_High_Court_Of_Judicature_for_Rajasthan_1952176163387168.pdf",
             "status": "verified_pdf", "sha256": "x", "checked_at": "2026-12-20T00:00:00+00:00"},
            {"id": "c", "title": title, "source": "rules", "url": up + "RHC1952amended2026179767742368.pdf",
             "status": "verified_pdf", "sha256": "y", "checked_at": "2026-12-20T00:00:00+00:00"}]
    (tmp_path / "prev.json").write_text(json.dumps({"state": "rj", "documents": prev}))
    slc.main("rj", tmp_path / "out", tmp_path / "prev.json")
    docs = json.loads((tmp_path / "out" / "rj_legal.json").read_text())["documents"]
    keys = [slc.doc_key(d["url"]) for d in docs]
    assert len(keys) == len(set(keys)) == 4                       # 2 addresses of one file kept once; annual report left out
    listed = [d for d in docs if d["listed"]]
    assert {d["url"].split("/")[-1] for d in listed} == {"RHC1952amended2026179767742368.pdf", "Guidelines175308825147.pdf",
                                                         "jurisdiction-16052016-jaipur171256326895.pdf"}
    assert all(d["url"].startswith(view) for d in listed)        # the page's own address
    old = docs[-1]                                                 # replaced edition kept, last, marked
    assert old["listed"] is False and "1952176163387168" in old["url"]


def test_doc_key_joins_hcraj_addresses_only():
    a = "https://hcraj.nic.in/hcraj/view.php?file_path=rule/x%20y.pdf"
    b = "https://hcraj.nic.in/hcraj/hcraj_admin/uploadfile/rule/x y.pdf"
    assert slc.doc_key(a) == slc.doc_key(b)
    assert slc.doc_key("https://mphc.gov.in/a/x.pdf") != slc.doc_key("https://mphc.gov.in/b/x.pdf")

def test_rules_page_documents_may_be_large_scans():
    assert slc.doc_limit({"source": "rules"}) == slc.DOC_MAX


UP_PAGE = b'''<table><tr>
<td ROWSPAN="2"><H4 CLASS="subheading">Circular Letters / Orders<BR>(upto Mar 31, 2011)</H4></td>
<td><H4 CLASS="subheading" STYLE="cursor: pointer">Volume I</H4></td>
<td><H5 STYLE="cursor: pointer" onClick="location.href='/rules/cl_31-03-2011_volI_index.pdf'"><font>Index</font></H5>
<H5 STYLE="cursor: pointer" onClick="location.href='/rules/cl_31-03-2011_volI_letters.pdf'"><font>Letters/Orders</font></H5></td></tr>
<tr>
<td rowspan="13"><H4 CLASS="subheading">Rules</H4></td>
<td rowspan="3"><h4 CLASS="subheading">The Allahabad High Court Rules, 1952</h4></td>
<td><H5 STYLE="cursor: pointer" onClick="location.href='/rules/hcrulespartI.html'"><font color="#0000FF">Part I</font></H5></td></tr>
<tr><td><H5 STYLE="cursor: pointer" onClick="location.href='/rules/hcrulesvolume2.htm'"><font>Part II</font></H5></td></tr>
<tr><td><H5 STYLE="cursor: pointer" onClick="location.href='/rules/category_code_05-04-23.pdf'"><font>Part III</font></H5></td></tr>
<tr><td colspan="2"><H4 CLASS="subheading">Krishna Atithi Grih, Mathura and Visheshwar Guest House, Varanasi Rules, 2007&nbsp; <a href="/rules/KrishnaAG-VisheshwarGHRules.odt"><B>ODT</a>&nbsp;<a href="/rules/KrishnaAG-VisheshwarGHRules.pdf">PDF</a></H4></td></tr>
<tr><td colspan="2"><H4 CLASS="subheading" STYLE="cursor: pointer" onClick="location.href='/rules/BNSSRules2024_09-07-2026.pdf'" ALIGN="left">BNSS Rules, 2024</H4></td></tr>
<tr><td colspan="2"><H4 CLASS="subheading" onClick="location.href='/rules/general_rules_civil_15-12-2026.pdf '" ALIGN="left">General Rules Civil, 1957</H4></td></tr>
</table>
<a href="/rules/court_manager_10-12-14.pdf">The Guidelines for Recruitment, Conditions of Service &amp; Functions of Court Managers, 2012</a>
<a href="/misc/AHC-Newsletter-2024-25-English.pdf">PDF (English)</a>
<a href="/event/event_1.pdf">Publication of Revised Rules 2026</a>'''


def test_up_rule_books_opened_from_headings_are_found():
    hosts = {"www.allahabadhighcourt.in"}
    p = slc.Links("https://www.allahabadhighcourt.in/publications.html", hosts, r"allahabadhighcourt\.in/rules/[^/]+\.pdf")
    p.feed(UP_PAGE.decode())
    got = {r["url"].rsplit("/", 1)[1]: r["title"] for r in p.rows}
    assert "AHC-Newsletter-2024-25-English.pdf" not in got
    for name in ("category_code_05-04-23.pdf", "BNSSRules2024_09-07-2026.pdf", "general_rules_civil_15-12-2026.pdf",
                 "court_manager_10-12-14.pdf", "KrishnaAG-VisheshwarGHRules.pdf"):
        assert name in got
    assert got["category_code_05-04-23.pdf"] == "The Allahabad High Court Rules, 1952 — Part III"
    assert got["general_rules_civil_15-12-2026.pdf"] == "General Rules Civil, 1957"
    assert got["KrishnaAG-VisheshwarGHRules.pdf"] == "Krishna Atithi Grih, Mathura and Visheshwar Guest House, Varanasi Rules, 2007"
    assert got["cl_31-03-2011_volI_index.pdf"] == "Circular Letters / Orders (upto Mar 31, 2011) — Volume I — Index"
    assert got["cl_31-03-2011_volI_letters.pdf"] == "Circular Letters / Orders (upto Mar 31, 2011) — Volume I — Letters/Orders"
