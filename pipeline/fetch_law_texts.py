"""Download the official texts for Dhara search and turn them into plain text (for parsing).

Sources (government sites only): MHA 'New Criminal Laws' page (BNS, BNSS, BSA PDFs), BPR&D new
criminal laws page, and the BPR&D comparison summaries (BNS↔IPC, BNSS↔CrPC) as hosted on
government sites. Output: texts/<name>.txt + texts/sources.json (URL, size, pages, sha256).
"""
from __future__ import annotations

import hashlib
import json
import re
import ssl
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "texts")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
INDEX_PAGES = []  # direct official links below (BPR&D page lists them)
DIRECT = {
    "cmp_bns_ipc": ["https://www.keralaprisons.gov.in/userfiles/act-and-rules/comparison_summary_BNS_to_IPC.pdf"],
    "cmp_bsa_iea": ["https://keralaprisons.gov.in/userfiles/act-and-rules/comparison_summary_BSA_to_IEA.pdf"],
    "cmp_bnss_crpc": ["https://keralaprisons.gov.in/userfiles/act-and-rules/comparison_summary_BNSS_to_CrPC.pdf"],
    # BPR&D (bprd.mha.gov.in, MHA) official English and Hindi texts of the three new laws
    "bns_en": ["https://bprd.mha.gov.in/uploads/pdf/1706692028_eeccb6a2701f4c13ac9b.pdf"],
    "bns_hi": ["https://bprd.mha.gov.in/uploads/pdf/H2023-45.pdf"],
    "bnss_en": ["https://bprd.mha.gov.in/uploads/pdf/1706692115_3dc6c3da9f188c3dd856.pdf"],
    "bnss_hi": ["https://bprd.mha.gov.in/uploads/pdf/H2023-46.pdf"],
    "bsa_en": ["https://bprd.mha.gov.in/uploads/pdf/1706692128_8f492ecc039016415853.pdf"],
    "bsa_hi": ["https://bprd.mha.gov.in/uploads/pdf/H2023-47.pdf"],
    "cmp_bns_ipc_up": ["https://uppolice.gov.in/site/writereaddata/siteContent/Three%20New%20Major%20Acts/202406281710564823BNS_IPC_Comparative.pdf"],
}
WANT = [("bns", r"nyaya"), ("bnss", r"nagarik|suraksha"), ("bsa", r"sakshya")]


def get(url, limit=40_000_000):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for verify in (True, False):  # government sites often have broken certificate chains (public read only)
        ctx = ssl.create_default_context() if verify else ssl._create_unverified_context()
        if not verify:
            ctx.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
        try:
            with urllib.request.urlopen(req, timeout=90, context=ctx) as r:
                return r.read(limit), r.geturl()
        except Exception as e:  # noqa: BLE001
            err = e
    print("  fail", url, type(err).__name__, str(err)[:120])
    return None, url


def pdf_links(html, base):
    out = []
    for href, label in re.findall(r"<a\b[^>]*href=[\"']([^\"']+\.pdf[^\"']*)[\"'][^>]*>(.*?)</a>", html, re.S | re.I):
        out.append((urllib.parse.urljoin(base, href), re.sub(r"<[^>]+>|\s+", " ", label).strip()))
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    found = {k: list(v) for k, v in DIRECT.items()}
    for page in INDEX_PAGES:
        body, final = get(page, 5_000_000)
        if not body:
            continue
        links = pdf_links(body.decode("utf-8", "replace"), final)
        print("index", page, len(links), "pdf links")
        for url, label in links:
            hint = (url + " " + label).lower()
            if "hindi" in hint or "हिन्दी" in hint or "हिंदी" in hint:
                continue
            for key, pat in WANT:
                if re.search(pat, hint):
                    found.setdefault(key, []).append(url)
    report = {}
    for key, urls in found.items():
        for url in dict.fromkeys(urls):
            data, final = get(url)
            if not data or not data.startswith(b"%PDF"):
                continue
            pdf = OUT / f"{key}.pdf"
            pdf.write_bytes(data)
            txt = OUT / f"{key}.txt"
            subprocess.run(["pdftotext", "-layout", str(pdf), str(txt)], check=False)
            pages = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
            n = re.search(r"Pages:\s+(\d+)", pages)
            report[key] = {"url": url, "final": final, "bytes": len(data), "pages": int(n.group(1)) if n else None,
                           "sha256": hashlib.sha256(data).hexdigest(), "text_chars": txt.stat().st_size if txt.exists() else 0}
            # keep the PDF too: tables (BNSS First Schedule) are parsed from word positions (pdftotext -bbox)
            print("ok", key, report[key])
            break
    (OUT / "sources.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
