"""Create a browser edition from the shared Android UI without pretending native features work."""
from pathlib import Path
import shutil
import sys

src = Path("android/app/src/main/assets/www")
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
for p in src.iterdir():
    if p.is_file() and p.suffix in {".js", ".html", ".css", ".json"}:
        shutil.copy2(p, out / p.name)
# PDF.js (Apache-2.0) reads PDF text in the browser for translation; nothing is uploaded.
(out / "lib").mkdir(exist_ok=True)
for name in ("pdf.min.js", "pdf.worker.min.js", "pdfjs-LICENSE.txt"):
    shutil.copy2(src / "lib" / name, out / "lib" / name)
html = (out / "index.html").read_text()
html = html.replace('<summary>ⓘ ऐप की जानकारी</summary>', '<summary>ⓘ ऐप की जानकारी</summary><p class="hint">लैपटॉप संस्करण · अंग्रेज़ी → हिंदी अनुवाद Chrome, Firefox और फोन के browser में चलता है; PDF टूल्स और ड्राफ्ट अभी Android ऐप में हैं।</p>')
html = html.replace('<script src="app.js"></script>', '').replace('</body>', '<script src="app.js"></script>\n</body>')
# Optional web-only analytics; never transmit legal inputs or document contents.
import os
import re
measurement_id = os.environ.get("ADVOCATE_GA_ID", "G-P1TCY15RB4").strip()
if measurement_id and not re.fullmatch(r"G-[A-Z0-9]+", measurement_id):
    raise ValueError("Invalid ADVOCATE_GA_ID")
if measurement_id:
    analytics = r"""<script>
(() => {
  const id = "__GA_ID__";
  const routes = new Set(["home","fir","dhara","mapping","case-analysis","sc","hc","search","kanoon","draft","anuvad","pdf","saved","settings","judgment-section"]);
  const base = location.origin + "/advocate/";
  let enabled = false;
  const send = () => {
    if (!enabled) return;
    const raw = location.hash.slice(1);
    const feature = routes.has(raw) ? raw : "other";
    window.gtag("event","feature_open",{feature_name:feature,page_location:base,page_title:"Advocate",page_referrer:""});
  };
  const button = document.createElement("button");
  button.type = "button"; button.className = "link";
  const start = () => {
    if (enabled) return;
    enabled = true;
    window.dataLayer = window.dataLayer || [];
    window.gtag = function(){window.dataLayer.push(arguments);};
    window.gtag("js",new Date());
    window.gtag("config",id,{send_page_view:false,allow_google_signals:false,allow_ad_personalization_signals:false,page_location:base,page_title:"Advocate",page_referrer:""});
    const script = document.createElement("script");
    script.async = true; script.referrerPolicy = "no-referrer";
    script.src = "https://www.googletagmanager.com/gtag/js?id=" + id;
    document.head.appendChild(script);
    send();
  };
  const update = () => {button.textContent = enabled ? "उपयोग आँकड़े बंद करें" : "अनाम उपयोग आँकड़े साझा करें";};
  button.onclick = () => {
    if (enabled) {window["ga-disable-"+id]=true;localStorage.removeItem("advocate_analytics");location.reload();return;}
    localStorage.setItem("advocate_analytics","yes");start();update();
  };
  document.querySelector("footer").appendChild(button);
  if (localStorage.getItem("advocate_analytics")==="yes") start();
  update();window.addEventListener("hashchange",send);
})();
</script>""".replace("__GA_ID__", measurement_id)
    html = html.replace("</body>", analytics + "\n</body>")
(out / "index.html").write_text(html)
app = (out / "app.js").read_text()
old = '  if (cache[name] && !fresh) return cache[name];'
assert old in app
app = app.replace(old, old + '''
  // Browser edition: published files are next to /advocate/, not behind Android /data.
  if (!/^[a-zA-Z0-9_.-]+$/.test(name)) throw Error("Invalid data filename");
  const response = await fetch("../" + name, {cache: fresh ? "reload" : "default"});
  if (!response.ok) throw Error("Data HTTP " + response.status);
  let bytes = new Uint8Array(await response.arrayBuffer());
  if (bytes[0] === 31 && bytes[1] === 139) {
    if (typeof DecompressionStream === "undefined") throw Error("नया Chrome या Edge इस्तेमाल करें।");
    bytes = new Uint8Array(await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer());
  }
  const data = JSON.parse(new TextDecoder().decode(bytes));
  if (data.error) throw Error(data.error);
  cache[name] = data;
  return data;
''', 1)
# Judgment translation and separate paid summary use the shared UI; unsupported browsers show Android fallback.
old_route = '  if (tab === "hc") showHC();'
assert old_route in app
app = app.replace(old_route, '''  // Translation works in the browser; PDF tools and drafts are Android only.
  if (["draft","pdf"].includes(tab)) {
    const what = tab === "pdf" ? ["📑 PDF टूल्स", "JPG / Word / Excel से PDF, PDF छोटी करना, PDF से Word / Excel / JPG — ये फोन पर Android ऐप में चलते हैं।"]
      : ["✍️ ड्राफ्ट", "हिंदी और अंग्रेज़ी ड्राफ्ट लिखना, सेव करना और PDF बनाना — Android ऐप में। AI ड्राफ्ट की पेड सदस्यता अभी बंद है।"];
    $("#view").innerHTML = '<section class="panel"><h1>' + what[0] + ' — Android ऐप में</h1><p>' + what[1] + '</p><a class="btn primary wide fir-action" href="https://github.com/sunny1991-co/court-judgments-app/releases/download/app-latest/CourtJudgments.apk">Android ऐप डाउनलोड करें</a><a class="btn wide fir-action" href="#home">होम</a></section>';
    return;
  }
''' + old_route)
app = app.replace('share: () => {}', 'share: t => { if (navigator.share) navigator.share({text:t}).catch(()=>{}); else if (navigator.clipboard) navigator.clipboard.writeText(t).then(()=>alert("कॉपी हो गया")).catch(()=>alert("कॉपी नहीं हुआ")); }')
(out / "app.js").write_text(app)
with (out / "style.css").open("a") as f:
    f.write("\n.web-notice{margin:12px auto;max-width:960px;padding:0 12px} @media(min-width:800px){#view,.foot{max-width:960px;margin-inline:auto}#view .tiles{grid-template-columns:repeat(3,minmax(0,1fr))}}\n")
