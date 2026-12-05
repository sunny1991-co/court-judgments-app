"""Kanoon Khoj collector: runs on the owner's phone (Termux, Indian internet).

Many Indian government sites do not open from GitHub's US servers, so this collector
reads the official legal sources from India and sends what it read to GitHub, branch
`collector-data`. Step 1 ("samples"): save the pages exactly as they come, so the parsers
can be written against the real pages. Public pages only: no login, no captcha, no FIR
contents (FIR portals are only checked for "does the page open").

Usage:  python collector/kanoon_collect.py samples      (needs the GitHub token, see install)
        python collector/kanoon_collect.py acts         (act lists: Kendra, UP, MP, Rajasthan, Delhi)
        python collector/kanoon_collect.py glossary     (official English-Hindi Legal Glossary PDFs, Law Ministry)
        add --dry-run to only print and send nothing
"""
from __future__ import annotations

import base64
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import indiacode as ic  # noqa: E402

REPO = "sunny1991-co/court-judgments-app"
BRANCH = "collector-data"
API = "https://api.github.com/repos/" + REPO
TOKEN_FILE = Path.home() / ".config/kanoon/token"
UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Mobile Safari/537.36"
IST = timezone(timedelta(hours=5, minutes=30))
MAX_BYTES = 900_000  # GitHub contents API: keep each file small

NEW_IC = "https://indiacode.gov.in/"
SOURCES = [
    # (id, kind, url)   kind "page" = save the page; "status" = only check that it opens (FIR portals)
    # India Code moved to indiacode.gov.in (2026): home, DSpace-7 style REST guesses, old-style browse
    ("indiacode_home", "page", NEW_IC),
    ("indiacode_api", "page", NEW_IC + "server/api"),
    ("indiacode_api_communities", "page", NEW_IC + "server/api/core/communities?size=100"),
    ("indiacode_api_browses", "page", NEW_IC + "server/api/discover/browses"),
    ("indiacode_acts_collection", "page", NEW_IC + "collections/69a0c1fb-7b22-4481-b16a-1dc59b5d02e6?spc.sf=dc.date.issued&spc.sd=DESC"),
    ("indiacode_search_up", "page", NEW_IC + "search?query=Uttar%20Pradesh"),
    ("indiacode_api_collection", "page", NEW_IC + "server/api/core/collections/69a0c1fb-7b22-4481-b16a-1dc59b5d02e6"),
    ("indiacode_api_search_up", "page", NEW_IC + "server/api/discover/search/objects?query=Uttar%20Pradesh&size=20"),
    ("indiacode_old_home", "status", "https://www.indiacode.nic.in/"),
    ("egazette_central", "page", "https://egazette.gov.in/"),
    ("gazette_up", "page", "https://dpsup.up.gov.in/"),
    ("gazette_mp", "page", "https://rajpatra.mp.gov.in/"),
    ("gazette_rj", "page", "https://lawdepartment.rajasthan.gov.in/"),
    ("fir_up", "status", "https://uppolice.gov.in/"),
    ("fir_up_cctns", "status", "https://cctnsup.gov.in/cctnsfir/"),
    ("fir_mp", "status", "https://citizen.mppolice.gov.in/"),
    ("fir_rj", "status", "https://police.rajasthan.gov.in/"),
    ("fir_dl", "status", "https://delhipolice.gov.in/viewfir"),
    ("fir_dl_cctns", "status", "https://cctns.delhipolice.gov.in/citizen/firSearch.htm"),
    ("fir_national", "status", "https://digitalpolice.gov.in/"),
    # the exact FIR pages the app opens (checked daily for broken links)
    ("fir_up_page", "status", "https://www.uppolice.gov.in/article/en/cctns"),
    ("fir_rj_login", "status", "https://police.rajasthan.gov.in/citizen/login.htm"),
    ("fir_mp_login", "status", "https://citizen.mppolice.gov.in/Login.aspx"),
]


def fetch(url):
    """Public page fetch. Government sites often ship broken certificate chains: retry
    without verification only for reading, and record that it happened."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "hi-IN,en;q=0.8",
                                              "Accept": "text/html,application/json;q=0.9,*/*;q=0.8"})
    legacy = False
    for attempt in range(3):
        verify = attempt == 0 and not legacy
        ctx = ssl.create_default_context() if verify else ssl._create_unverified_context()
        if legacy:  # old government servers: OpenSSL 3 refuses their renegotiation unless allowed
            ctx.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
        t = time.time()
        try:
            r = urllib.request.urlopen(req, timeout=45, context=ctx)
            return dict(status=r.status, final=r.geturl(), body=r.read(MAX_BYTES), secs=round(time.time() - t, 1), ssl_verified=verify,
                        ssl_legacy=legacy, ctype=r.headers.get("Content-Type", ""), error="")
        except urllib.error.HTTPError as e:
            return dict(status=e.code, final=url, body=(e.read(50_000) if e.fp else b""), secs=round(time.time() - t, 1), ssl_verified=verify,
                        ssl_legacy=legacy, ctype=e.headers.get("Content-Type", "") if e.headers else "", error="")
        except Exception as e:
            reason = getattr(e, "reason", e)
            if isinstance(reason, ssl.SSLError) and attempt < 2:
                if "LEGACY_RENEGOTIATION" in str(reason).upper():
                    legacy = True
                continue
            return dict(status=0, final=url, body=b"", secs=round(time.time() - t, 1), ssl_verified=verify, ssl_legacy=legacy, ctype="",
                        error=type(reason).__name__ + ": " + str(reason)[:120])
    return dict(status=0, final=url, body=b"", secs=0, ssl_verified=False, ssl_legacy=legacy, ctype="", error="SSL")


def token():
    t = os.environ.get("KANOON_GH_TOKEN") or (TOKEN_FILE.read_text().strip() if TOKEN_FILE.exists() else "")
    if not t:
        sys.exit("GitHub token nahi mila. Pehle: bash collector/termux_install.sh")
    return t


def gh(method, path, body=None, tok=""):
    req = urllib.request.Request(API + path, json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json",
                                          "Content-Type": "application/json", "User-Agent": "kanoon-collector"})
    try:
        r = urllib.request.urlopen(req, timeout=60)
        return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def ensure_branch(tok):
    s, _ = gh("GET", f"/git/ref/heads/{BRANCH}", tok=tok)
    if s == 200:
        return
    s, main = gh("GET", "/git/ref/heads/main", tok=tok)
    if s != 200:
        sys.exit(f"GitHub se judna nahi hua (HTTP {s}). Token mein court-judgments-app ka 'Contents: Read and write' chahiye.")
    s, _ = gh("POST", "/git/refs", {"ref": f"refs/heads/{BRANCH}", "sha": main["object"]["sha"]}, tok=tok)
    if s not in (200, 201, 422):
        sys.exit(f"Branch nahi bani (HTTP {s}).")


def put_file(path, data: bytes, message, tok):
    s, cur = gh("GET", f"/contents/{path}?ref={BRANCH}", tok=tok)
    body = {"message": message, "content": base64.b64encode(data).decode(), "branch": BRANCH}
    if s == 200 and isinstance(cur, dict) and cur.get("sha"):
        body["sha"] = cur["sha"]
    s, _ = gh("PUT", f"/contents/{path}", body, tok=tok)
    if s not in (200, 201):
        raise RuntimeError(f"upload {path}: HTTP {s}")


def samples(dry=False):
    day = datetime.now(IST).strftime("%Y-%m-%d")
    report = {"collected_at_ist": datetime.now(IST).isoformat(timespec="seconds"), "sources": {}}
    pages = {}
    for sid, kind, url in SOURCES:
        r = fetch(url)
        html = r["body"].decode("utf-8", "replace")
        title = re.sub(r"\s+", " ", (re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I) or [None, ""])[1]).strip()[:100]
        report["sources"][sid] = {k: r[k] for k in ("status", "final", "secs", "ssl_verified", "ssl_legacy", "ctype", "error")} | {
            "kind": kind, "url": url, "title": title, "bytes": len(r["body"]),
            "captcha": bool(re.search(r"captcha", html, re.I)), "ok": 200 <= r["status"] < 400 and len(r["body"]) > 500}
        if kind == "page" and r["body"]:
            pages[sid + (".json" if "json" in r["ctype"] else ".html")] = r["body"]
        if sid == "indiacode_home" and r["body"]:
            # a JS app keeps its API paths in its script files: save the first three of the site's own
            for k, src in enumerate([u for u in re.findall(r"<script[^>]+src=[\"']([^\"']+)", html, re.I)
                                     if not u.startswith("http") or "indiacode.gov.in" in u][:3]):
                b = fetch(urllib.parse.urljoin(r["final"], src))["body"]
                if b:
                    pages[f"indiacode_bundle_{k}.js"] = b
        print(("OK " if report["sources"][sid]["ok"] else "XX ") + sid, r["status"] or r["error"], title[:50], flush=True)
    if dry:
        print(json.dumps(report, ensure_ascii=False, indent=1)[:3000])
        return
    tok = token()
    ensure_branch(tok)
    for name, body in pages.items():
        put_file(f"samples/{day}/{name}", body, f"collector samples {day}: {name}", tok)
    put_file(f"samples/{day}/report.json", json.dumps(report, ensure_ascii=False, indent=1).encode(), f"collector samples {day}: report", tok)
    put_file("samples/latest.json", json.dumps(report, ensure_ascii=False, indent=1).encode(), f"collector samples {day}: latest", tok)
    ok = sum(1 for v in report["sources"].values() if v["ok"])
    print(f"Bhej diya: {ok}/{len(SOURCES)} sources khule. GitHub branch: {BRANCH}/samples/{day}/")


COLS = ["id", "state", "no", "year", "date", "title", "pdf_en", "pdf_hi", "url", "amend"]
MAX_ACT_PAGES = 150   # act pages opened per run (new/changed first, then the oldest checked)
MAX_LIST_PAGES = 60   # 100 acts per listing page
SHRINK_GUARD = 0.7    # a state whose list shrinks below 70% of the last run is not sent


def get_file(path, tok):
    s, cur = gh("GET", f"/contents/{path}?ref={BRANCH}", tok=tok)
    if s != 200 or not isinstance(cur, dict) or not cur.get("content"):
        return None
    try:
        return json.loads(base64.b64decode(cur["content"]))
    except ValueError:
        return None


def page(url):
    time.sleep(1)  # be gentle with the government server
    r = fetch(url)
    return r["body"].decode("utf-8", "replace") if 200 <= r["status"] < 400 else ""


def list_state(key, handles):
    """First collection handle that really is this state's list → all its rows (paged)."""
    for hid in handles[:6]:
        first = page(ic.browse_url(hid))
        if not first or not ic.collection_matches(first, key):
            continue
        rows = ic.parse_browse(first)
        if not rows:
            continue
        ids = {r["id"] for r in rows}
        for off in range(100, 100 * MAX_LIST_PAGES, 100):
            more = [r for r in ic.parse_browse(page(ic.browse_url(hid, off))) if r["id"] not in ids]
            if not more:
                break
            rows += more
            ids |= {r["id"] for r in more}
        return hid, rows
    return None, []


def acts(dry=False):
    today = datetime.now(IST).strftime("%Y-%m-%d")
    tok = None if dry else token()
    if not dry:
        ensure_branch(tok)
    found = ic.discover([page(ic.BASE), page(ic.BASE + "state-acts-ordinances")])
    checked = (get_file("acts/checked.json", tok) if tok else None) or {}
    report = {"collected_at_ist": datetime.now(IST).isoformat(timespec="seconds"), "states": {}, "handles_found": found}
    budget = MAX_ACT_PAGES
    for key in ic.STATES:
        hid, rows = list_state(key, found[key])
        prev = (get_file(f"acts/{key}.json", tok) if tok else None) or {"rows": []}
        old = {r[0]: dict(zip(COLS, r)) for r in prev.get("rows", [])}
        out = []
        for x in rows:
            o = old.get(x["id"], {})
            out.append({"id": x["id"], "state": key, "no": x["no"], "year": ic.year_of(x["title"], x["date"]), "date": x["date"],
                        "title": x["title"], "pdf_en": o.get("pdf_en", ""), "pdf_hi": o.get("pdf_hi", ""), "url": x["url"],
                        "amend": o.get("amend", []), "_new": not o or o.get("title") != x["title"] or o.get("date") != x["date"]})
        # open act pages: new/changed first, then the ones checked longest ago
        order = sorted(out, key=lambda a: (not a["_new"], checked.get(a["id"], "")))
        for a in order:
            if budget <= 0:
                break
            if not a["_new"] and checked.get(a["id"]) == today:
                continue
            info = ic.parse_act(page(a["url"]), a["url"])
            if info["pdf_en"] or info["pdf_hi"] or info["amend"]:
                a.update(info)
            checked[a["id"]] = today
            budget -= 1
        st = {"collection": hid, "acts": len(out), "before": len(old),
              "new_or_changed": sum(1 for a in out if a["_new"] and old), "with_pdf": sum(1 for a in out if a["pdf_en"] or a["pdf_hi"])}
        if not out:
            st["state"] = "NOT_FOUND"
        elif old and len(out) < SHRINK_GUARD * len(old):
            st["state"] = "SHRINK_GUARD_NOT_SENT"
        else:
            st["state"] = "OK"
            data = {"cols": COLS, "rows": [[a[c] for c in COLS] for a in out], "collected": today}
            if not dry:
                put_file(f"acts/{key}.json", json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(), f"acts {today}: {key} {len(out)}", tok)
        report["states"][key] = st
        print(f"{ic.STATE_NAME[key]}: {st['state']} · {len(out)} adhiniyam · PDF {st['with_pdf']}", flush=True)
    if not dry:
        put_file("acts/checked.json", json.dumps(checked).encode(), f"acts {today}: checked", tok)
        put_file("acts/report.json", json.dumps(report, ensure_ascii=False, indent=1).encode(), f"acts {today}: report", tok)
    print("Ho gaya. GitHub branch:", BRANCH, "/acts/")
    return report


def put_big(path, data: bytes, message, tok):
    """Large files (PDFs of several MB) through the git data API, which takes up to 100 MB per blob."""
    s, blob = gh("POST", "/git/blobs", {"content": base64.b64encode(data).decode(), "encoding": "base64"}, tok=tok)
    if s != 201:
        raise RuntimeError(f"blob {path}: HTTP {s}")
    s, ref = gh("GET", f"/git/ref/heads/{BRANCH}", tok=tok)
    head = ref["object"]["sha"]
    s, com = gh("GET", f"/git/commits/{head}", tok=tok)
    s, tree = gh("POST", "/git/trees", {"base_tree": com["tree"]["sha"], "tree": [
        {"path": path, "mode": "100644", "type": "blob", "sha": blob["sha"]}]}, tok=tok)
    s, new = gh("POST", "/git/commits", {"message": message, "tree": tree["sha"], "parents": [head]}, tok=tok)
    s, _ = gh("PATCH", f"/git/refs/heads/{BRANCH}", {"sha": new["sha"]}, tok=tok)
    if s != 200:
        raise RuntimeError(f"commit {path}: HTTP {s}")


# Official Legal Glossary (Legislative Department, Ministry of Law & Justice). The index page is slow or
# down at times, so the known PDF files are also tried directly, on each official host.
GLOSSARY_PAGES = ["https://lddashboard.legislative.gov.in/legal-glossary",
                  "https://legislative.gov.in/legal-glossary/"]
GLOSSARY_PDFS = [
    # Tri-lingual Legal Glossary (Regional Language Unit, Official Languages Wing): English term, Act reference, Hindi
    "https://cdnbbsr.s3waas.gov.in/s380537a945c7aaa788ccfcdf1b99b5d8f/uploads/2023/01/2023011068.pdf",   # English-Marathi-Hindi
    "https://cdnbbsr.s3waas.gov.in/s380537a945c7aaa788ccfcdf1b99b5d8f/uploads/2023/01/2023011895.pdf",   # English-Tamil-Hindi
    "https://www.legislative.gov.in/static/uploads/2025/06/fe9fbab04f30640ba7ad085a99bd4eae.pdf",        # English-Tamil-Hindi
    # Legal Glossary, Part One (English-Hindi)
    "https://lddashboard.legislative.gov.in/sites/default/files/legal-glossary/T%20to%20Z.pdf",
    "https://lddashboard.legislative.gov.in/sites/default/files/legal-glossary/c.pdf",
]


def glossary(dry=False, save_dir=None):
    """The Legislative Department's official Legal Glossary PDFs, for the app's Legal Dictionary and the
    translator's fixed legal terms. Saved as they come (to GitHub, or to save_dir); parsed on GitHub."""
    global MAX_BYTES
    MAX_BYTES = 60_000_000
    links, files = list(GLOSSARY_PDFS), {}
    for page_url in GLOSSARY_PAGES:
        r = fetch(page_url)
        print("Glossary page:", page_url, r["status"] or r["error"], len(r["body"]), "bytes", flush=True)
        if r["body"]:
            files[re.sub(r"[^A-Za-z0-9]", "_", page_url)[-40:] + ".html"] = r["body"]
            html = r["body"].decode("utf-8", "replace")
            links += [urllib.parse.urljoin(r["final"], h) for h in re.findall(r'href=["\']([^"\']+\.pdf)["\']', html, re.I)]
    links = list(dict.fromkeys(u.replace(" ", "%20") for u in links))
    print(len(links), "PDF links", flush=True)
    for u in links:
        d = fetch(u)
        name = re.sub(r"[^A-Za-z0-9._-]", "_", urllib.parse.unquote(u.rsplit("/", 1)[-1]))
        ok = d["status"] == 200 and d["body"][:4] == b"%PDF"
        print(("OK " if ok else "XX ") + name, d["status"] or d["error"], len(d["body"]), flush=True)
        if ok:
            files[name] = d["body"]
    pdfs = [n for n in files if n.endswith(".pdf")]
    if not pdfs:
        print("Koi PDF nahi mili. Sarkari site abhi nahi khul rahi: thodi der baad ya Wi-Fi/mobile data badal kar dobara chalayein.")
    if dry:
        return files
    if save_dir:
        os.makedirs(save_dir, exist_ok=True)
        for name, body in files.items():
            Path(save_dir, name).write_bytes(body)
        Path(save_dir, "links.json").write_text(json.dumps(links, indent=1))
        return files
    if not pdfs:
        return files
    tok = token()
    ensure_branch(tok)
    for name, body in files.items():
        try:
            put_big(f"glossary/{name}", body, f"collector glossary: {name}", tok)
        except RuntimeError as e:
            print("XX", e, flush=True)
    put_file("glossary/links.json", json.dumps(links, ensure_ascii=False, indent=1).encode(), "collector glossary: links", tok)
    print(f"Ho gaya: {len(pdfs)} PDF bheji. GitHub branch: {BRANCH}/glossary/")
    return files


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args or args[0] not in ("samples", "acts", "glossary"):
        print(__doc__); sys.exit(1)
    if args[0] == "glossary" and "--save-dir" in args:
        glossary(save_dir=args[args.index("--save-dir") + 1])
    else:
        {"samples": samples, "acts": acts, "glossary": glossary}[args[0]](dry="--dry-run" in args)
