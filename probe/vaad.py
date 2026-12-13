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
d = hidden(p); d.update({"__EVENTTARGET": pre + "ddlMember", pre + "ddlBoardType": "R", pre + "ddlMember": "Current"})
p = go(d); ms = opts(p, "ddlMembers"); print("members", ms[:12])
for mv, mn, f, t2 in [("R000134","x",a,b) for a,b in (("01-11-2026","30-11-2026"),("11/01/2026","11/30/2026"),("01/11/2026","30/11/2026"))]:
    d = hidden(p); d.update({pre + "ddlBoardType": "R", pre + "ddlMember": "Current", pre + "ddlMembers": mv, pre + "txt_dt_from": f, pre + "txt_dt_to": t2, pre + "btn_submit": "आदेश देखें"})
    d.pop("__EVENTTARGET",None); d["__EVENTTARGET"]=""; d["__EVENTARGUMENT"]=""; q = go(d); print("==", f, len(q), "captcha" in q.lower())
    print("A", sorted(set(re.findall(r'<a [^>]*href="([^"]+)"', q)))[:20])
    print("OC", sorted(set(re.findall(r"onclick=\"([^\"]{0,200})", q)))[:8])
    tb = re.search(r"(?s)<table[^>]*(?:GridView|grd|gv)[^>]*>.*?</table>", q)
    print("TB", re.sub(r"\s+"," ",html.unescape(re.sub(r"<[^>]+>"," | ",tb.group(0))))[:1500] if tb else None)
    print("MSG", re.findall(r'<span id="[^"]*(?:lbl|msg)[^"]*"[^>]*>([^<]+)', q)[:5])
    body = re.sub(r"(?s)<script.*?</script>|<option.*?</option>", "", q); body = body[body.find("btn_submit"):]
    print("BODY", re.sub(r"\s+"," ",html.unescape(re.sub(r"<[^>]+>"," ",body)))[:1500])
    print("INPUTS", re.findall(r'<input type="(?:submit|image)"[^>]*name="([^"]+)"[^>]*value="([^"]*)"', q)[:20])
