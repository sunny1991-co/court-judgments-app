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
    OUT.mkdir(exist_ok=True)
    queue, seen, found = [(u, 0) for u in SEEDS], set(), {}
    while queue and len(seen) < len(SEEDS):
        url, depth = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        code, final, ctype, body, secs, err = fetch(url)
        html = body.decode("utf-8", "replace")
        name = re.sub(r"[^A-Za-z0-9]+", "_", url)[:120]
        (OUT / f"{len(seen):02d}_{name}.html").write_text(html, encoding="utf-8")
        title = re.sub(r"\s+", " ", (re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I) or [None, ""])[1]).strip()[:100]
        forms = [dict(action=a, fields=sorted(set(re.findall(r"name=[\"']([^\"']+)", f)))[:40])
                 for a, f in re.findall(r"<form[^>]*action=[\"']?([^\"' >]*)[^>]*>(.*?)</form>", html, re.S | re.I)]
        links = []
        for href, text in re.findall(r"<a[^>]+href=[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", html, re.S | re.I):
            text = re.sub(r"<[^>]+>|\s+", " ", text).strip()
            u = urljoin(final, href.strip())
            if WANT.search(u + " " + text):
                links.append((u, text[:80]))
        scripts = sorted(set(re.findall(r"(?:url|ajax|fetch)\s*[:(]\s*[\"']([^\"']+)", html, re.I)))[:40]
        found[url] = dict(status=code, final=final, ctype=ctype, seconds=secs, error=err, title=title, bytes=len(body),
                          captcha=bool(re.search(r"captcha", html, re.I)), forms=forms[:10], links=links[:80], ajax=scripts)
        pdfs = re.findall(r"href=[\"']([^\"']+\\.pdf)", html, re.I)
        print("=" * 20, url, "pdf links:", len(pdfs), "rows:", html.lower().count("<tr"))
        print("FORMS", json.dumps(forms[:6], ensure_ascii=False))
        print("AJAX", scripts)
        print("JS", sorted(set(re.findall(r"<script[^>]+src=[\"']([^\"']+)", html, re.I)))[:20])
        for u in pdfs[:12]: print("PDF", urljoin(final, u))
        for u, t in links[:25]: print("LINK", u, "|", t)
        txt = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S | re.I)
        txt = re.sub(r"<[^>]+>", " ", txt); txt = re.sub(r"\s+", " ", txt)
        trs = re.findall(r"<tr.*?</tr>", html, re.S | re.I)
        for t in trs[:6] + trs[-3:]: print("TR", re.sub(r"\s+", " ", t)[:900])
        print("HREFS", sorted(set(re.sub(r"[0-9]+", "N", h) for h in re.findall(r"(?:href|onclick)=[\"']([^\"']+)", html, re.I)))[:60])
        print(code, url, "->", final, secs, "s", title, err, "captcha" if found[url]["captcha"] else "", flush=True)
        if depth < 2 and code and 200 <= code < 400:
            for u, _ in links:
                h = urlsplit(u).hostname or ""
                if h.endswith("hcraj.nic.in") and not u.lower().endswith(".pdf") and u not in seen:
                    queue.append((u, depth + 1))
    (OUT / "probe.json").write_text(json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8")
    md = "## hcraj probe\n\n| status | url | title | captcha | forms |\n|---|---|---|---|---|\n"
    md += "".join(f"| {v['status'] or v['error'][:40]} | {u} | {v['title'][:50]} | {v['captcha']} | {len(v['forms'])} |\n" for u, v in found.items())
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write(md)


if __name__ == "__main__":
    main()
