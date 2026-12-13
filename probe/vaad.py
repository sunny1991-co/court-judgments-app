import re, urllib.request, urllib.parse, http.cookiejar, html
UA = "AdvocateLegalCatalogue/1.0"
cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
U = "https://vaad.up.gov.in/MemberWise_Judgement_Search.aspx"
def go(data=None):
    r = urllib.request.Request(U, data=urllib.parse.urlencode(data).encode() if data else None, headers={"User-Agent": UA})
    return op.open(r, timeout=40).read().decode("utf-8", "replace")
def hidden(p): return dict(re.findall(r'<input type="hidden" name="([^"]+)" id="[^"]*" value="([^"]*)"', p))
def opts(p, name):
    m = re.search(r'name="[^"]*%s".*?</select>' % name, p, re.S)
    return re.findall(r'<option[^>]*value="([^"]*)"[^>]*>([^<]*)', m.group(0)) if m else []
p = go(); print("boardtype", opts(p, "ddlBoardType")[:10]); print("member", opts(p, "ddlMember")[:10]); print("members", opts(p, "ddlMembers")[:5])
pre = "ctl00$ContentPlaceHolder_revcourt$"
bt = [v for v, _ in opts(p, "ddlBoardType") if v not in ("", "0", "-1")]
d = hidden(p); d.update({"__EVENTTARGET": pre + "ddlBoardType", pre + "ddlBoardType": bt[0] if bt else ""})
p = go(d); mem = [v for v, _ in opts(p, "ddlMember") if v not in ("", "0", "-1")]; print("after bt member", opts(p, "ddlMember")[:8])
d = hidden(p); d.update({pre + "ddlBoardType": bt[0] if bt else "", pre + "ddlMember": mem[0] if mem else "", pre + "txt_dt_from": "01/11/2026", pre + "txt_dt_to": "30/11/2026", pre + "btn_submit": "आदेश देखें"})
p = go(d); t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<script.*?</script>", "", p))))
print("LEN", len(p)); print("CAPTCHA" if "captcha" in p.lower() else "nocaptcha")
print("LINKS", sorted(set(re.findall(r'href="([^"]*(?:pdf|Order|order|View|view)[^"]*)"', p)))[:15])
print("ONCLICK", re.findall(r"window\.open\('([^']+)'", p)[:10])
i = t.find("आदेश"); print("TEXT", t[-2500:])
