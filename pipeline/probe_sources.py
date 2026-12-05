"""Kanoon Khoj source probe: which official legal sources can we read from GitHub Actions?

For each source: HTTP status, final URL, page title, captcha/login hints, and sample links
(India Code handles, state names). Saves each page to probe_out/ (uploaded as an artifact)
and writes a ✅/❌ table to the run summary. Reads public pages only; never logs in or
solves captchas; stores nothing from FIR portals except the page status.
"""
from __future__ import annotations

import json
import os
import re
import ssl
import time
import urllib.error
import urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Mobile Safari/537.36 KanoonKhoj-probe"
OUT = Path("probe_out")
SOURCES = [
    # (id, group, url, note)
    ("indiacode_home", "acts", "https://www.indiacode.nic.in/", "India Code home"),
    ("indiacode_central", "acts", "https://www.indiacode.nic.in/handle/123456789/1362/browse?type=shorttitle&rpp=100", "Central Acts browse"),
    ("indiacode_2510", "acts", "https://www.indiacode.nic.in/handle/123456789/2510/browse?type=shorttitle&rpp=100", "State acts collection 2510 (UP?)"),
    ("indiacode_2511", "acts", "https://www.indiacode.nic.in/handle/123456789/2511/browse?type=shorttitle&rpp=100", "State acts collection 2511"),
    ("indiacode_states", "acts", "https://www.indiacode.nic.in/state-acts-ordinances", "State acts list (guess)"),
    ("egazette_central", "gazette", "https://egazette.gov.in/", "Central eGazette (also Delhi items)"),
    ("gazette_up", "gazette", "https://dpsup.up.gov.in/", "UP Printing & Stationery (gazette, guess)"),
    ("gazette_rj", "gazette", "https://egazette.rajasthan.gov.in/", "Rajasthan eGazette (guess)"),
    ("gazette_mp", "gazette", "https://govtpressmp.nic.in/", "MP Govt Press gazette (guess)"),
    ("fir_up", "fir", "https://uppolice.gov.in/", "UP Police (Citizen Services → View FIR)"),
    ("fir_up_cctns", "fir", "https://cctnsup.gov.in/cctnsfir/", "UP CCTNS FIR (third-party guide)"),
    ("fir_mp", "fir", "https://citizen.mppolice.gov.in/", "MP Police Citizen Portal"),
    ("fir_rj", "fir", "https://police.rajasthan.gov.in/", "Rajasthan Police (CCTNS Citizen → View FIR)"),
    ("fir_dl", "fir", "https://delhipolice.gov.in/viewfir", "Delhi Police View FIR"),
    ("fir_dl_cctns", "fir", "https://cctns.delhipolice.gov.in/citizen/firSearch.htm", "Delhi CCTNS FIR search"),
    ("fir_national", "fir", "https://digitalpolicecitizenservices.gov.in/", "National Digital Police portal"),
]


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "hi-IN,en;q=0.8"})
    t = time.time()
    try:
        r = urllib.request.urlopen(req, timeout=40)
        return r.status, r.geturl(), r.read(3_000_000), time.time() - t, ""
    except urllib.error.HTTPError as e:
        return e.code, url, e.read(200_000) if e.fp else b"", time.time() - t, ""
    except ssl.SSLError as e:
        return 0, url, b"", time.time() - t, "SSL " + type(e).__name__
    except Exception as e:  # network / DNS / timeout
        return 0, url, b"", time.time() - t, type(e).__name__ + ": " + str(e)[:120]


def main():
    OUT.mkdir(exist_ok=True)
    rows, found = [], {}
    for sid, group, url, note in SOURCES:
        code, final, body, secs, err = fetch(url)
        html = body.decode("utf-8", "replace")
        (OUT / f"{sid}.html").write_text(html, encoding="utf-8")
        title = re.sub(r"\s+", " ", (re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I) or [None, ""])[1]).strip()[:80]
        captcha = bool(re.search(r"captcha", html, re.I))
        login = bool(re.search(r"type=[\"']password[\"']", html, re.I))
        handles = sorted(set(re.findall(r"handle/123456789/(\d+)", html)))
        states = sorted(set(re.findall(r"(Uttar Pradesh|Madhya Pradesh|Rajasthan|Delhi)", html)))
        fir_links = sorted(set(m for m in re.findall(r"href=[\"']([^\"']+)[\"']", html, re.I) if re.search(r"fir", m, re.I)))[:15]
        items = re.search(r"Showing items \d+ to \d+ of (\d+)", html)
        found[sid] = dict(group=group, url=url, final=final, status=code, seconds=round(secs, 1), error=err, title=title,
                          captcha=captcha, login=login, handles=handles[:60], states=states, fir_links=fir_links,
                          items=int(items.group(1)) if items else None, bytes=len(body))
        ok = 200 <= code < 400 and len(body) > 500
        rows.append((("✅" if ok else "❌"), group, sid, note, code or err[:40], title[:40],
                     ("captcha " if captcha else "") + ("login " if login else "") + (f"items={found[sid]['items']}" if found[sid]["items"] else "")))
        print(sid, code, final, round(secs, 1), "s", title, err)
    (OUT / "probe.json").write_text(json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8")
    md = "## Kanoon Khoj: source probe\n\n| | group | source | what | status | title | notes |\n|---|---|---|---|---|---|---|\n"
    md += "".join("| " + " | ".join(str(c).replace("|", "/") for c in r) + " |\n" for r in rows)
    md += "\nIndia Code handles seen on the home page: " + ", ".join(found["indiacode_home"]["handles"][:40]) + "\n"
    print(md)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write(md)


if __name__ == "__main__":
    main()
