from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    pg.on("response", lambda r: print("RESP", r.status, r.url[:160]) if ("pdf" in r.url.lower() or r.status >= 400) else None)
    for u in ["https://mphc.gov.in/ilr/flip.html?url=assets/pdf_docs/2025/ILR_January_2025.pdf",
              "https://mphc.gov.in/ilr/flip.html?url=assets/pdf_docs/2010/ILR_January_2010.pdf",
              "https://mphc.gov.in/ilr/docs/Yearly%20Digest%202024%20Final.pdf"]:
        try:
            pg.goto(u, timeout=90000, wait_until="load"); pg.wait_for_timeout(15000)
            print("PAGE", u, pg.title(), pg.inner_text("body")[:300].replace("\n", " "))
        except Exception as e: print("PAGE", u, "ERR", str(e)[:200])
    b.close()
