import json

from pipeline import indiacode_state_rules as ic

API = ic.API


def item(uuid, title, state, kind, act):
    return {"_embedded": {"indexableObject": {"uuid": uuid, "metadata": {
        "dc.title": [{"value": title}], "dc.identifier.state_name": [{"value": state}],
        "dc.identifier.collection": [{"value": kind}], "dc.identifier.act_name": [{"value": act}],
        "dc.date.issued": [{"value": "2024-01-24"}]}}}}


ITEMS = [
    item("u1", "The Bharatiya Nagrik Suraksha Sanhita (Rajasthan) Rules 2025", "Rajasthan", "RULE", "The Bharatiya Nagarik Suraksha Sanhita, 2023"),
    item("u2", "The Bharatiya Nagarik Suraksha Sanhita, 2023", "Rajasthan", "ACT", ""),                      # the Act itself
    item("u3", "Rajasthan Motor Vehicle Aggregator Scheme Rules, 2025", "Rajasthan", "NOTIFICATION", "The Motor Vehicles Act, 1988"),
    item("u4", "Maharashtra eSakshya Rules", "Maharashtra", "RULE", "The Bharatiya Nagarik Suraksha Sanhita, 2023"),
    item("u5", "UP Suspension of Sentences Rules", "Uttar Pradesh", "RULE", "The Bharatiya Nagarik Suraksha Sanhita, 2023"),
]


def fetch(url, limit):
    if "discover/search" in url:
        body = {"_embedded": {"searchResult": {"_embedded": {"objects": ITEMS}, "page": {"totalPages": 1}}}}
    elif url.endswith("/bundles"):
        u = url.split("/items/")[1].split("/")[0]
        body = {"_embedded": {"bundles": [{"name": "THUMBNAIL", "_links": {"bitstreams": {"href": API + "core/bundles/t/bitstreams"}}},
                                          {"name": "ORIGINAL", "_links": {"bitstreams": {"href": API + f"core/bundles/{u}/bitstreams"}}}]}}
    elif "/bundles/u5/" in url:
        body = {"_embedded": {"bitstreams": [
            {"name": "rules_hindi_version.pdf", "_links": {"content": {"href": API + "core/bitstreams/b5h/content"}}},
            {"name": "rules_english.pdf", "_links": {"content": {"href": API + "core/bitstreams/b5e/content"}}}]}}
    elif "/bundles/" in url:
        u = url.split("/bundles/")[1].split("/")[0]
        body = {"_embedded": {"bitstreams": [{"name": "doc.pdf", "_links": {"content": {"href": API + f"core/bitstreams/b{u}/content"}}},
                                             {"name": "cover.jpg", "_links": {"content": {"href": API + "core/bitstreams/x/content"}}}]}}
    else:
        raise AssertionError(url)
    return json.dumps(body).encode(), url


def test_only_the_states_own_rules_under_the_new_criminal_laws():
    rj = ic.documents("rj", fetch)
    assert [d["title"] for d in rj] == ["The Bharatiya Nagrik Suraksha Sanhita (Rajasthan) Rules 2025"]
    assert rj[0]["url"] == API + "core/bitstreams/bu1/content" and rj[0]["status"] == "source_link"
    assert rj[0]["source"] == ic.SOURCE and rj[0]["kind"] == "RULE"
    assert ic.documents("mp", fetch) == []


def test_hindi_and_english_copies_are_labelled():
    titles = [d["title"] for d in ic.documents("up", fetch)]
    assert titles == ["UP Suspension of Sentences Rules (हिंदी)", "UP Suspension of Sentences Rules (English)"]


def test_merge_skips_documents_already_listed_from_the_court_site():
    docs = {"a": {"title": "The Bharatiya Nagrik Suraksha Sanhita (Rajasthan) Rules 2025", "url": "https://hcraj.nic.in/x.pdf"}}
    found = ic.documents("rj", fetch)
    assert ic.merge(docs, found, lambda u: u) == 0 and len(docs) == 1
    docs = {}
    assert ic.merge(docs, found, lambda u: u) == 1
    found[0]["title"] = "Renamed by India Code"
    assert ic.merge(docs, found, lambda u: u) == 0 and docs[found[0]["url"]]["title"] == "Renamed by India Code"


def test_refuses_addresses_outside_india_code():
    import pytest
    with pytest.raises(ValueError):
        ic._json(fetch, "https://example.com/server/api/x")


def test_same_rules_from_the_court_site_are_not_listed_twice():
    # 26-12-2026: hcraj listed "Rajasthan Electronic Processes (...) Rules, 2024." and India Code
    # "The Rajasthan Electronic Processes (...) Rule 2024"; both appeared.
    court = {"title": "Rajasthan Electronic Processes (Issuance, Service and Execution) Rules, 2024.", "source": "rules", "url": "https://hcraj.nic.in/a.pdf"}
    ic_doc = {"id": "ic-x", "title": "The Rajasthan Electronic Processes (Issuance, Service and Execution) Rule 2024", "source": ic.SOURCE,
              "url": API + "core/bitstreams/x/content", "status": "verified_pdf", "act": "BNSS", "kind": "RULE", "date": "2024-08-16"}
    docs = {court["url"]: court}
    assert ic.merge(docs, [dict(ic_doc)], lambda u: u) == 0 and list(docs) == [court["url"]]
    # a copy kept from an earlier run is removed
    docs = {court["url"]: court, ic_doc["url"]: dict(ic_doc)}
    ic.merge(docs, [], lambda u: u)
    assert list(docs) == [court["url"]]
    assert ic.same_title("THE U.P. Rules (हिंदी)") == ic.same_title("U.P. Rule")
