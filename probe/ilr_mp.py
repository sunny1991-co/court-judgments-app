import re, json, io
from urllib.parse import quote, unquote
from pipeline import mp_legal_catalogue as M
import fitz
base = "https://mphc.gov.in/ilr/"
h = M.read(base + "ilr_monthly_issue.php", 3*1024*1024).decode("utf-8", "replace")
items = re.findall(r'flip\.html\?url=([^"\']+\.pdf)', h, re.I)
items = list(dict.fromkeys(unquote(x) for x in items))
print("ITEMS", len(items))
yrs = {}
for x in items:
    m = re.search(r"/((?:19|20)\d{2})/", x); yrs[m.group(1) if m else "?"] = yrs.get(m.group(1) if m else "?", 0) + 1
print("YEARS", json.dumps(yrs, sort_keys=True))
for x in items[:5] + items[-25:]: print("ITEM", x)
# context of last items (labels)
for x in items[-3:]:
    i = h.find(x); print("CTX", re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h[max(0, i-600):i+200]))[-500:])
for x in [items[0], items[len(items)//2], items[-1], items[-2]]:
    u = base + quote(x)
    try:
        b = M._fetch(u, 200*1024*1024)
        d = fitz.open(stream=b, filetype="pdf")
        t = "".join(d[p].get_text() for p in range(min(d.page_count, 12)))
        print("PDF", x, len(b), "pages", d.page_count, "chars12", len(t)); print("TEXT", re.sub(r"\s+", " ", t)[:1500])
    except Exception as e: print("PDF", x, "ERR", str(e)[:200])
