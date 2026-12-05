"""Kanoon Khoj collector: runs on the owner's phone (Termux, Indian internet).

Many Indian government sites do not open from GitHub's US servers, so this collector
reads the official legal sources from India and sends what it read to GitHub, branch
`collector-data`. Step 1 ("samples"): save the pages exactly as they come, so the parsers
can be written against the real pages. Public pages only: no login, no captcha, no FIR
contents (FIR portals are only checked for "does the page open").

Usage:  python collector/kanoon_collect.py samples      (needs the GitHub token, see install)
        python collector/kanoon_collect.py samples --dry-run   (only prints, sends nothing)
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
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

REPO = "sunny1991-co/court-judgments-app"
BRANCH = "collector-data"
API = "https://api.github.com/repos/" + REPO
TOKEN_FILE = Path.home() / ".config/kanoon/token"
UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Mobile Safari/537.36"
IST = timezone(timedelta(hours=5, minutes=30))
MAX_BYTES = 900_000  # GitHub contents API: keep each file small

SOURCES = [
    # (id, kind, url)   kind "page" = save the page; "status" = only check that it opens (FIR portals)
    ("indiacode_home", "page", "https://www.indiacode.nic.in/"),
    ("indiacode_central", "page", "https://www.indiacode.nic.in/handle/123456789/1362/browse?type=shorttitle&rpp=100"),
    ("indiacode_2510", "page", "https://www.indiacode.nic.in/handle/123456789/2510/browse?type=shorttitle&rpp=100"),
    ("indiacode_2511", "page", "https://www.indiacode.nic.in/handle/123456789/2511/browse?type=shorttitle&rpp=100"),
    ("indiacode_state_list", "page", "https://www.indiacode.nic.in/state-acts-ordinances"),
    ("egazette_central", "page", "https://egazette.gov.in/"),
    ("gazette_up", "page", "https://dpsup.up.gov.in/"),
    ("gazette_rj", "page", "https://egazette.rajasthan.gov.in/"),
    ("gazette_mp", "page", "https://govtpressmp.nic.in/"),
    ("fir_up", "status", "https://uppolice.gov.in/"),
    ("fir_up_cctns", "status", "https://cctnsup.gov.in/cctnsfir/"),
    ("fir_mp", "status", "https://citizen.mppolice.gov.in/"),
    ("fir_rj", "status", "https://police.rajasthan.gov.in/"),
    ("fir_dl", "status", "https://delhipolice.gov.in/viewfir"),
    ("fir_dl_cctns", "status", "https://cctns.delhipolice.gov.in/citizen/firSearch.htm"),
    ("fir_national", "status", "https://digitalpolicecitizenservices.gov.in/"),
]


def fetch(url):
    """Public page fetch. Government sites often ship broken certificate chains: retry
    without verification only for reading, and record that it happened."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "hi-IN,en;q=0.8"})
    for verify in (True, False):
        ctx = None if verify else ssl._create_unverified_context()
        t = time.time()
        try:
            r = urllib.request.urlopen(req, timeout=45, context=ctx)
            return dict(status=r.status, final=r.geturl(), body=r.read(MAX_BYTES), secs=round(time.time() - t, 1), ssl_verified=verify, error="")
        except urllib.error.HTTPError as e:
            return dict(status=e.code, final=url, body=(e.read(50_000) if e.fp else b""), secs=round(time.time() - t, 1), ssl_verified=verify, error="")
        except Exception as e:
            reason = getattr(e, "reason", e)
            if verify and isinstance(reason, ssl.SSLError):
                continue
            return dict(status=0, final=url, body=b"", secs=round(time.time() - t, 1), ssl_verified=verify, error=type(reason).__name__ + ": " + str(reason)[:120])
    return dict(status=0, final=url, body=b"", secs=0, ssl_verified=False, error="SSL")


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
        report["sources"][sid] = {k: r[k] for k in ("status", "final", "secs", "ssl_verified", "error")} | {
            "kind": kind, "url": url, "title": title, "bytes": len(r["body"]),
            "captcha": bool(re.search(r"captcha", html, re.I)), "ok": 200 <= r["status"] < 400 and len(r["body"]) > 500}
        if kind == "page" and r["body"]:
            pages[sid] = r["body"]
        print(("OK " if report["sources"][sid]["ok"] else "XX ") + sid, r["status"] or r["error"], title[:50], flush=True)
    if dry:
        print(json.dumps(report, ensure_ascii=False, indent=1)[:3000])
        return
    tok = token()
    ensure_branch(tok)
    for sid, body in pages.items():
        put_file(f"samples/{day}/{sid}.html", body, f"collector samples {day}: {sid}", tok)
    put_file(f"samples/{day}/report.json", json.dumps(report, ensure_ascii=False, indent=1).encode(), f"collector samples {day}: report", tok)
    put_file("samples/latest.json", json.dumps(report, ensure_ascii=False, indent=1).encode(), f"collector samples {day}: latest", tok)
    ok = sum(1 for v in report["sources"].values() if v["ok"])
    print(f"Bhej diya: {ok}/{len(SOURCES)} sources khule. GitHub branch: {BRANCH}/samples/{day}/")


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args or args[0] != "samples":
        print(__doc__); sys.exit(1)
    samples(dry="--dry-run" in args)
