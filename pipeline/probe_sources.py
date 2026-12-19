"""Temporary probe (branch only): which Rajasthan High Court judgment pages are readable from GitHub Actions.

Reads public pages only (no login, no captcha solving). Starts from the official site,
follows links whose text or URL mentions judgments/citations (depth 2, max 60 pages),
saves each page to probe_out/ and lists forms (action, fields) found on them.
"""
import json, os, re, ssl, time, urllib.error, urllib.request
from pathlib import Path
from urllib.parse import urljoin, urlsplit

UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Mobile Safari/537.36 KanoonKhoj-probe"
OUT = Path("probe_out")
SEEDS = ["https://hcraj.nic.in/hcraj/translated_jud_rhc.php", "https://hcraj.nic.in/hcraj/translated_jud_rhcb.php"]
WANT = re.compile(r"judg|citation|neutral|order|reportable|afr|cishcraj|escr|translat|hindi|निर्णय|फैसल", re.I)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "hi-IN,en;q=0.8"})
    t = time.time()
    try:
        r = urllib.request.urlopen(req, timeout=40)
        return r.status, r.geturl(), r.headers.get("content-type", ""), r.read(2_000_000), round(time.time() - t, 1), ""
    except urllib.error.HTTPError as e:
        return e.code, url, "", e.read(100_000) if e.fp else b"", round(time.time() - t, 1), ""
    except Exception as e:
        return 0, url, "", b"", round(time.time() - t, 1), type(e).__name__ + ": " + str(e)[:160]


def main():
    tests = ["https://hcraj.nic.in/rhcjodh240618/orders/2024/206800117872024_6_H.pdf",
             "https://hcraj.nic.in/rhcjodh240618/orders/2024/206800117872024_6.pdf",
             "https://hcraj.nic.in/jaipur/orders/2024/205200113632024_8_H.pdf",
             "https://hcraj.nic.in/jaipur/orders/2024/205200113632024_8.pdf",
             "https://hcraj.nic.in/hcraj/js/main.js",
             "https://hcraj.nic.in/cishcraj-jp/js/../assets/pages/scripts/hcraj-script.js"]
    for u in tests:
        code, final, ctype, body, secs, err = fetch(u)
        print("T", code, u, "->", final, ctype, len(body), body[:8], err, flush=True)
        if u.endswith(".js"):
            t = body.decode("utf-8", "replace")
            for m in re.finditer(r"DownloadOrdJud", t):
                print("JS", re.sub(r"\s+", " ", t[max(0, m.start()-200):m.start()+1200]))
                break


if __name__ == "__main__":
    main()
