import re
from pipeline import mp_legal_catalogue as M
base = "https://mphc.gov.in/ilr/"
import time
for k in range(6):
    try:
        h = M.read(base + "flip.html?url=assets/pdf_docs/2025/ILR_January_2025.pdf", 3*1024*1024, False).decode("utf-8", "replace"); break
    except Exception as e:
        print("RETRY", k, str(e)[:80]); time.sleep(60)
print("FLIP", h)
for js in re.findall(r'src="([^"]+\.js)"', h):
    if "jquery" in js: continue
    u = js if js.startswith("http") else base + js
    try:
        t = M._fetch(u, 3*1024*1024).decode("utf-8", "replace")
        print("JS", u, len(t))
        for m in re.finditer(r"url|pdf|location|source", t):
            pass
        print("JSHEAD", "\n".join(l for l in t.splitlines() if re.search(r"url|\.pdf|getParam|search", l))[:2500])
    except Exception as e: print("JS", u, "ERR", e)
for c in ["assets/pdf_docs/2025/ILR_January_2025.pdf", "pdf_docs/2025/ILR_January_2025.pdf", "../ilr/assets/pdf_docs/2025/ILR_January_2025.pdf"]:
    for b in [base, "https://mphc.gov.in/", "https://www.mphc.gov.in/ilr/", "https://portal.mphc.gov.in/ilr/"]:
        try:
            x = M._fetch(b + c, 1024*1024*200); print("TRY", b + c, len(x), x[:5])
        except Exception as e: print("TRY", b + c, "ERR", str(e)[:80])
