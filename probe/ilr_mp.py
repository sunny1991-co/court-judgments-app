import re, sys
from pipeline import mp_legal_catalogue as M
from urllib.parse import urljoin
base = "https://mphc.gov.in/ilr/"
h = M.read(base + "index.html", 3*1024*1024).decode("utf-8", "replace")
print("INDEX", len(h))
links = sorted(set(re.findall(r'(?:href|src)="([^"#]+)"', h)))
for l in links: print("LINK", l)
pdfs = [urljoin(base, l) for l in links if l.lower().endswith(".pdf")]
pages = [urljoin(base, l) for l in links if re.search(r"\.(html?|php|aspx?)$", l, re.I) or "/" not in l.strip("./")][:25]
for u in pages:
    try:
        x = M.read(u, 3*1024*1024).decode("utf-8", "replace")
        sub = sorted(set(re.findall(r'href="([^"#]+\.pdf)"', x, re.I)))
        print("PAGE", u, len(x), "pdfs", len(sub)); [print("  SUBPDF", s) for s in sub[:15]]
        pdfs += [urljoin(u, s) for s in sub]
    except Exception as e: print("PAGE", u, "ERR", str(e)[:150])
seen=set()
for u in pdfs:
    if u in seen or len(seen) >= 12: continue
    seen.add(u)
    try:
        b = M._fetch(u, 2*1024*1024) if hasattr(M, "_fetch") else M.read(u, 2*1024*1024, False)
        print("PDF", u, len(b), b[:5])
    except Exception as e: print("PDF", u, "ERR", str(e)[:150])
