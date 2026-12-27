import re, time
from pipeline import mp_legal_catalogue as M
for k in range(6):
    try:
        h = M.read("https://mphc.gov.in/ilr/digest.html", 3*1024*1024).decode("utf-8", "replace"); break
    except Exception as e: print("RETRY", e); time.sleep(60)
for m in re.finditer(r'<a[^>]*href="([^"]*\.pdf)"[^>]*>(.*?)</a>', h, re.I | re.S):
    print("A", m.group(1), "|", re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(2))).strip()[:150])
i = h.find("3_yrs_digest"); print("CTX", re.sub(r"\s+", " ", h[i-1500:i+300]))
