/* Offline legal translation (Hindi <-> English) on the phone with Google ML Kit: free, no key, no limit.
   The text goes to the translator as it is (markers inside the text confuse it: on a real phone it
   repeated some and dropped others). Afterwards fixed rules repair what machine translation is known to
   get wrong in legal text (Section -> "अनुभाग", धारा -> "stream", BNS -> "बीएनएस", Hindi digits), and
   check() compares every number and name with the source. Official glossary terms are suggested. */
const Tr = (() => {
  const HI_DIG = "०१२३४५६७८९";
  const toAscii = s => String(s).replace(/[०-९]/g, d => HI_DIG.indexOf(d));
  const esc = s => String(s).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const NUM = "[0-9०-९]+[A-Za-z]?(?:\\s*\\([0-9०-९a-z]+\\))*";
  // law abbreviations stay in Latin letters in both languages
  const LAW_HI = { "बीएनएसएस": "BNSS", "बी.एन.एस.एस.": "BNSS", "बीएनएस": "BNS", "बी.एन.एस.": "BNS", "बीएसए": "BSA", "आईपीसी": "IPC",
    "आई.पी.सी.": "IPC", "सीआरपीसी": "CrPC", "सी.आर.पी.सी.": "CrPC", "सीपीसी": "CPC", "एनडीपीएस": "NDPS", "पॉक्सो": "POCSO", "पोक्सो": "POCSO",
    "एफआईआर": "FIR", "एफ.आई.आर.": "FIR" };

  // Before translation: abbreviations with a full stop ("Rs.", "No.", "Sec.") look like the end of a sentence
  // to the translator, which then breaks the sentence ("शिकायतकर्ता ने रु। आरोपी के लिए…"). They are written
  // out the same way a person would read them; numbers are not touched.
  function prepare(text, dir) {
    let t = String(text);
    if (dir === "en-hi") {
      t = t.replace(/\b(?:Rs|INR)\.?\s*(?=[0-9])/g, "₹");
      t = t.replace(/\b(?:No|Nos)\.\s*(?=[0-9])/g, "number ");
      t = t.replace(/\b(?:u\/s|U\/S|u\/Ss?\.?)\s*(?=[0-9])/g, "under Section ");
      t = t.replace(/\b(?:Sec|Secs|S)\.\s*(?=[0-9])/g, m => /Secs/.test(m) ? "Sections " : "Section ");
      t = t.replace(/\b(?:Dt|dt|Dated|dated)\.\s*(?=[0-9])/g, "dated ");
      t = t.replace(/\b(vs?|Vs?)\.\s/g, "versus ");
      t = t.replace(/\b(Mr|Mrs|Ms|Smt|Sh|Shri|Dr|Km)\.\s*/g, "$1 ");
      t = t.replace(/\b(Crl|Misc|Appl|Cr|Civ|Ltd|Pvt|Govt|Distt|Dist|Vill|Teh|P\.S)\./g, "$1");
    } else {
      t = t.replace(/(?:रु|रू)\.?\s*(?=[0-9०-९])/g, "₹");
      t = t.replace(/(?:क्र|सं)\.\s*(?=[0-9०-९])/g, "संख्या ");
    }
    return t;
  }

  // repairs after translation; src is the source text, out the translation
  function repair(src, out, dir) {
    let t = String(out);
    if (!/[०-९]/.test(src)) t = toAscii(t);                       // keep the source's digits
    const law = Object.keys(LAW_HI).sort((a, b) => b.length - a.length).map(esc).join("|");
    // section numbers the source itself gives as sections (so "Clause 5" or "Article 21" are left alone)
    const secNos = new Set();
    const SRC_SEC = dir === "en-hi" ? `\\b(?:Sec(?:tion)?s?\\.?|u/s|U/S)\\s*(${NUM}(?:\\s*(?:,|and|&|/)\\s*${NUM})*)` : `(?:धाराओं|धाराएँ|धाराएं|धारा|दफा)\\s*(${NUM}(?:\\s*(?:,|व|और|एवं|/)\\s*${NUM})*)`;
    for (const m of src.matchAll(new RegExp(SRC_SEC, "g")))
      for (const n of m[1].match(new RegExp(NUM, "g")) || []) secNos.add(toAscii(n).replace(/\s+/g, ""));
    const isSec = n => secNos.has(toAscii(n).replace(/\s+/g, ""));
    if (dir === "en-hi") {
      t = t.replace(new RegExp(`(?:${law})`, "g"), m => LAW_HI[m]);
      // "Section 318(4)" comes out as अनुभाग / खंड / सेक्शन 318(4): the law's own word is धारा
      t = t.replace(new RegExp(`(?:अनुभागों|अनुभाग|खंडों|खंड|सेक्शन)\\s*(${NUM})`, "g"), (m, n) => isSec(n) ? "धारा " + n : m);
      t = t.replace(/(?:उप-?अनुभाग|उप-?खंड)\s*(\([0-9a-z]+\))/g, "उपधारा $1");
      t = t.replace(/(^|\s)(?:के|का) (धारा|उपधारा) /g, "$1की $2 ");   // धारा is feminine: "BNS की धारा"
    } else {
      // धारा literally means stream / current / flow
      t = t.replace(new RegExp(`\\b(?:[Ss]tream|[Cc]urrent|[Ff]low)(s?)\\s+(${NUM})`, "g"), (m, pl, n) => isSec(n) ? `Section${pl} ${n}` : m);
      t = t.replace(/\b[Ss]ub-?stream\s*(\([0-9a-z]+\))/g, "sub-section $1");
    }
    t = t.replace(/([0-9०-९])\s*\/\s*-/g, "$1/-").replace(/₹\s+(?=[0-9])/g, "₹");   // "2,50,000 / -" -> "2,50,000/-"
    // quotes the translator wraps around a whole sentence that had none
    if (!/["“”]/.test(src)) t = t.replace(/^\s*["“]([^"“”]*)["”]\s*$/, "$1");
    return t.replace(/[ \t]{2,}/g, " ");
  }

  // glossary rows {en, hi, ref, lock}: "lock" rows (fixed noun phrases) are suggested after translation
  let GLOSSARY = null;
  async function loadGlossary() {
    if (GLOSSARY) return GLOSSARY;
    try { const r = await fetch("legal-glossary.json"); GLOSSARY = r.ok ? (await r.json()).terms || [] : []; } catch (_) { GLOSSARY = []; }
    return GLOSSARY;
  }
  // official terms present in the source whose official equivalent is not in the translation
  function glossaryHints(src, out, dir) {
    const rows = (GLOSSARY || []).filter(r => r.lock && r.en && r.hi);
    const hints = [];
    for (const r of rows) {
      const [from, to] = dir === "en-hi" ? [r.en, r.hi] : [r.hi, r.en];
      const re = dir === "en-hi" ? new RegExp(`\\b${esc(from)}\\b`, "i") : new RegExp(`(?<![\\u0900-\\u097F])${esc(from)}(?![\\u0900-\\u097F])`);
      if (re.test(src) && !out.toLowerCase().includes(to.toLowerCase())) hints.push(`${from} = ${to}`);
      if (hints.length >= 8) break;
    }
    return hints.length ? [`📖 सरकारी शब्दावली के अनुसार (चाहें तो बदलें): ${hints.join(" · ")}`] : [];
  }

  // what must be the same in source and translation: numbers (incl. sections, dates, amounts) and names
  function numbers(s) {
    const out = {};
    // "05" and "5" are the same number (dates come back without the leading zero)
    for (const m of toAscii(s).replace(/(\d),(\d)/g, "$1$2").match(/\d+/g) || []) { const k = m.replace(/^0+(?=\d)/, ""); out[k] = (out[k] || 0) + 1; }
    return out;
  }
  function check(src, out, dir, opts = {}) {
    const flags = [];
    const a = numbers(src), b = numbers(out);
    const missing = Object.keys(a).filter(n => (b[n] || 0) < a[n]);
    const extra = Object.keys(b).filter(n => (a[n] || 0) < b[n]);
    if (missing.length) flags.push(`❗ ये अंक/धारा/तारीख/रकम अनुवाद में नहीं मिले: ${missing.slice(0, 12).join(", ")}`);
    if (extra.length) flags.push(`❗ अनुवाद में नए अंक आ गए जो मूल में नहीं थे: ${extra.slice(0, 12).join(", ")}`);
    for (const n of (opts.names || []).filter(x => x && x.trim().length > 1))
      if (src.includes(n.trim()) && !out.includes(n.trim())) flags.push(`⚠️ नाम लिप्यंतरित/बदला हो सकता है — जाँचें: ${n.trim()}`);
    const laws = s => (s.match(/\b(?:BNSS|BNS|BSA|IPC|CrPC|CPC|NDPS|POCSO)\b/g) || []).sort().join(",");
    if (laws(src) !== laws(out)) flags.push(`❗ कानून के नाम (BNS/IPC…) मूल से मेल नहीं खाते — जाँचें`);
    const latin = (out.match(/[A-Za-z]{3,}/g) || []).filter(w => !/^(?:BNSS|BNS|BSA|IPC|CrPC|CRPC|IEA|CPC|NDPS|POCSO|SCC|AIR|FIR|OnLine|Act|Rs|INR)$/i.test(w));
    if (dir === "en-hi" && latin.length > 8) flags.push(`⚠️ कुछ अंग्रेज़ी शब्द अनुवाद नहीं हुए (${[...new Set(latin)].slice(0, 6).join(", ")}…) — जाँचें`);
    if (dir === "hi-en" && /[ऀ-ॿ]{2,}/.test(out)) flags.push("ℹ️ कुछ हिंदी शब्द (जैसे नाम) मूल लिपि में रखे गए हैं — चाहें तो अंग्रेज़ी में लिखें");
    flags.push("ℹ️ मशीन अनुवाद है: अर्थ, कानूनी शब्द और व्याकरण की अंतिम जाँच वकील करें।");
    return flags;
  }

  // rule-based formal English for court documents (no AI)
  const FORMAL = [
    [/\bcan't\b/gi, "cannot"], [/\bwon't\b/gi, "will not"], [/\bdon't\b/gi, "do not"], [/\bdoesn't\b/gi, "does not"],
    [/\bdidn't\b/gi, "did not"], [/\bisn't\b/gi, "is not"], [/\baren't\b/gi, "are not"], [/\bwasn't\b/gi, "was not"],
    [/\bweren't\b/gi, "were not"], [/\bhasn't\b/gi, "has not"], [/\bhaven't\b/gi, "have not"], [/\bhadn't\b/gi, "had not"],
    [/\bshouldn't\b/gi, "should not"], [/\bcouldn't\b/gi, "could not"], [/\bwouldn't\b/gi, "would not"],
    [/\bit's\b/gi, "it is"], [/\bthat's\b/gi, "that is"], [/\bthere's\b/gi, "there is"], [/\bI'm\b/g, "I am"], [/\bwe're\b/gi, "we are"],
    [/\b(?:honou?rable|hon'?ble|respected)\s+(court|high court|supreme court|magistrate|judge)\b/gi, (m, c) => "Hon'ble " + c.replace(/\b\w/g, x => x.toUpperCase())],
    [/\bpls\b|\bplz\b/gi, "kindly"], [/\bthanks\b/gi, "thank you"], [/\bgonna\b/gi, "going to"], [/\bwanna\b/gi, "want to"],
  ];
  function formalEnglish(text) {
    let t = String(text);
    for (const [re, to] of FORMAL) t = t.replace(re, to);
    t = t.replace(/\bi\b/g, "I").replace(/[ \t]{2,}/g, " ").replace(/ +([,.;:!?])/g, "$1").replace(/([,;:])(?=[A-Za-z])/g, "$1 ");
    t = t.replace(/(^|[.!?]\s+|\n\s*)([a-z])/g, (m, p, c) => p + c.toUpperCase());
    return t;
  }

  const native = () => window.Native && window.Native.translate;
  const ncall = (fn, ...a) => typeof AI !== "undefined" && AI.ncall ? AI.ncall(fn, ...a) : Promise.reject(new Error("bridge"));

  // split into paragraphs; long ones into sentences, so each request stays short
  // a line with numbers but no ordinary words (running header "288 [2026] 11 S.C.R.", a citation line) is kept as it is:
  // the translator drops or garbles such lines
  const numbersOnly = p => /[0-9]/.test(p) && !/[a-z]{2,}/.test(p) && !/[\u0900-\u097F]/.test(p);
  function pieces(text) {
    const out = [];
    for (const para of String(text).split(/(\n+)/)) {
      if (/^\n+$/.test(para) || !para.trim() || numbersOnly(para)) { out.push({ keep: para }); continue; }
      if (para.length <= 1500) { out.push({ text: para }); continue; }
      let buf = "";
      for (const s of para.split(/(?<=[.!?।])\s+/)) {
        if ((buf + " " + s).length > 1500 && buf) { out.push({ text: buf }); buf = s; } else buf = buf ? buf + " " + s : s;
      }
      if (buf) out.push({ text: buf });
    }
    return out;
  }

  async function ready() { if (!native()) return false; try { return !!(await ncall("trStatus")).ready; } catch (_) { return false; } }
  async function download() { const r = await ncall("trDownload", "en", "hi"); if (!r.ok) throw new Error("मॉडल डाउनलोड नहीं हुआ — इंटरनेट जाँचें"); }

  const lawNames = s => (String(s).match(/\b(?:BNSS|BNS|BSA|IPC|CrPC|CPC|NDPS|POCSO)\b/g) || []).sort().join(",");
  const sameNumbers = (a, b) => { const x = numbers(a), y = numbers(b); const k = Object.keys(x); return k.length === Object.keys(y).length && k.every(n => x[n] === y[n]) && lawNames(a) === lawNames(b); };
  async function one(src, tgt, text, dir) {
    const r = await ncall("translate", src, tgt, prepare(text, dir));
    if (r.error) throw new Error("अनुवाद नहीं हुआ: " + r.error);
    return repair(text, r.text, dir);
  }
  // sentences (an abbreviation's full stop is not an end: prepare() has already written those out)
  const ABBR = /\b(?:No|Nos|Sec|Secs|S|Rs|INR|Dt|Dated|Mr|Mrs|Ms|Smt|Sh|Shri|Dr|Km|vs?|Vs?|Crl|Misc|Appl|Cr|Civ|Ltd|Pvt|Govt|Distt|Dist|Vill|Teh|P\.S|Hon'ble|Art|Cl|Ex|para|Para|[A-Z])\.$/;
  function sentences(t) {
    const out = [];
    for (const x of String(t).split(/(?<=[.!?;।])\s+(?=[A-Z0-9("'“\u0900-\u097F])/)) {
      if (out.length && ABBR.test(out[out.length - 1])) out[out.length - 1] += " " + x; else out.push(x);
    }
    return out.filter(x => x.trim());
  }

  // dir: "en-hi" or "hi-en"; opts.names: party names to keep exactly; onProgress(done, total)
  // opts.inlineSource: where a sentence's numbers still differ, its original is written right after it
  // (so the advocate sees the exact place, not just a list of numbers)
  async function translate(text, dir, opts = {}, onProgress) {
    if (!native()) throw new Error("यह सुविधा Android ऐप में है (फोन पर ही ऑफ़लाइन अनुवाद होता है)।");
    await loadGlossary();
    const [src, tgt] = dir.split("-");
    const parts = pieces(text);
    const total = parts.filter(p => p.text).length;
    let done = 0, outText = "", marked = 0;
    for (const p of parts) {
      if (!p.text) { outText += p.keep; continue; }
      let t = await one(src, tgt, p.text, dir);
      // a number dropped or changed: translate the paragraph again sentence by sentence (shorter input = fewer slips)
      if (!sameNumbers(p.text, t)) {
        const ss = sentences(p.text);
        if (ss.length > 1 || opts.inlineSource) {
          const outS = [];
          for (const x of ss) {
            const y = await one(src, tgt, x, dir);
            if (!sameNumbers(x, y) && opts.inlineSource) { marked++; outS.push(y + " ❗[मूल: " + x.trim() + "]"); } else outS.push(y);
          }
          t = outS.join(" ");
        }
      }
      outText += t;
      onProgress && onProgress(++done, total);
    }
    if (tgt === "en") outText = formalEnglish(outText);
    // with inlineSource the original is already beside each doubtful sentence: count those instead of listing numbers
    const flags = opts.inlineSource ? (marked ? [`❗ ${marked} वाक्य में अंक/तारीख मूल से अलग — वहीं ❗[मूल: …] में अंग्रेज़ी मूल दिया है`] : [])
      : check(text, outText, dir, opts);
    return { text: outText, marked, flags: [...flags, ...glossaryHints(text, outText, dir)] };
  }

  const useGlossary = rows => { GLOSSARY = rows; };   // for tests
  return { translate, prepare, repair, glossaryHints, check, formalEnglish, ready, download, available: () => !!native(), loadGlossary, pieces, useGlossary };
})();
// ---- the "अनुवाद" screen: translate, check, edit, copy / PDF / share; and the Legal Dictionary search ----
Tr.render = function () {
  const $ = s => document.querySelector(s);
  const h = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const toast = m => { const p = document.createElement("div"); p.className = "toastmsg"; p.textContent = m; document.body.appendChild(p); setTimeout(() => p.remove(), 2600); };
  const ls = { get: (k, d) => { try { return localStorage.getItem(k) ?? d; } catch (_) { return d; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch (_) { } } };
  $("#view").innerHTML = `<section class="panel">
    <h1>अनुवाद ⇄ Hindi · English</h1>
    <p class="hint">फोन पर ही ऑफ़लाइन अनुवाद — मुफ्त, कोई key नहीं, कोई सीमा नहीं। पहली बार लगभग 30 MB भाषा-मॉडल डाउनलोड होगा। आपका टेक्स्ट किसी सर्वर पर नहीं जाता।</p>
    <div class="seg3" id="tr-dir" style="grid-template-columns:1fr 1fr"><a href="#" data-dir="en-hi">English → हिंदी</a><a href="#" data-dir="hi-en">हिंदी → English</a></div>
    <textarea id="tr-in" class="search" rows="8" placeholder="अनुवाद के लिए टेक्स्ट यहाँ लिखें या पेस्ट करें"></textarea>
    <input id="tr-names" class="search" placeholder="पक्षकारों के नाम, जाँच के लिए (कॉमा से अलग) — जैसे Ram Kumar">
    <button id="tr-go" class="btn primary wide">⇄ अनुवाद करें</button>
    <p id="tr-status" class="hint" role="status"></p>
  </section>
  <div id="tr-out"></div>
  <section class="panel"><b>📖 कानूनी शब्दकोश (Legal Glossary)</b>
    <input id="tr-dq" class="search" placeholder="शब्द खोजें — English या हिंदी" autocomplete="off">
    <div id="tr-dres" class="hint"></div>
    <p class="hint">स्रोत: त्रिभाषी विधि शब्दावली (Tri-lingual Legal Glossary), राजभाषा खंड, विधायी विभाग, विधि और न्याय मंत्रालय। हर शब्द के साथ वह कानून/धारा दी है जिसमें वह प्रयुक्त है — अर्थ संदर्भ के अनुसार बदल सकता है।</p>
  </section>`;
  let dir = ls.get("trDir", "en-hi");
  const setDir = d => { dir = d; ls.set("trDir", d); document.querySelectorAll("#tr-dir a").forEach(a => a.classList.toggle("on", a.dataset.dir === d)); };
  document.querySelectorAll("#tr-dir a").forEach(a => a.onclick = e => { e.preventDefault(); setDir(a.dataset.dir); });
  setDir(dir);
  const pre = sessionStorage.getItem("trText"); if (pre) { sessionStorage.removeItem("trText"); $("#tr-in").value = pre; }
  const status = $("#tr-status");
  if (!Tr.available()) status.textContent = "ℹ️ यह सुविधा Android ऐप में है (फोन पर ही ऑफ़लाइन अनुवाद होता है)।";

  $("#tr-go").onclick = async () => {
    const text = $("#tr-in").value.trim();
    if (!text) { $("#tr-in").focus(); return; }
    if (!Tr.available()) { toast("यह सुविधा Android ऐप में है"); return; }
    const btn = $("#tr-go"); btn.disabled = true;
    try {
      if (!(await Tr.ready())) { status.textContent = "⏳ पहली बार: भाषा-मॉडल डाउनलोड हो रहा है (~30 MB)…"; await Tr.download(); }
      status.textContent = "⏳ अनुवाद हो रहा है…";
      const names = $("#tr-names").value.split(",").map(x => x.trim()).filter(Boolean);
      const r = await Tr.translate(text, dir, { names }, (d, t) => { status.textContent = `⏳ अनुवाद: ${d}/${t}`; });
      status.textContent = "";
      show(r);
    } catch (e) { status.textContent = "❌ " + (e.message || e); }
    finally { btn.disabled = false; }
  };

  function show(r) {
    $("#tr-out").innerHTML = `<section class="panel">
      <b>📝 अनुवाद (यहीं सुधार सकते हैं)</b>
      <div class="warnbox">${r.flags.map(f => `<div>${h(f)}</div>`).join("")}</div>
      <textarea id="tr-res" class="search" rows="12">${h(r.text)}</textarea>
      <div class="section-actions"><button class="btn" id="tr-copy">📋 Copy</button><button class="btn" id="tr-pdf">🖨️ PDF</button><button class="btn" id="tr-share">📤 Share</button>${dir === "en-hi" ? "" : '<button class="btn" id="tr-formal">✨ Formal English</button>'}</div>
      <p class="hint">⚖️ <b>वकील की अंतिम समीक्षा आवश्यक</b> — मशीन अनुवाद में अर्थ या कानूनी शब्द बदल सकते हैं। कोर्ट में देने से पहले मूल से मिलान करें।</p>
    </section>`;
    const res = () => $("#tr-res").value;
    $("#tr-copy").onclick = async () => { try { await navigator.clipboard.writeText(res()); toast("📋 Copy हो गया"); } catch (_) { $("#tr-res").select(); toast("टेक्स्ट चुनकर Copy दबाएँ"); } };
    $("#tr-pdf").onclick = () => { if (window.Native && Native.printDraft) Native.printDraft("Advocate Translation", res()); else toast("PDF के लिए Android ऐप चाहिए"); };
    $("#tr-share").onclick = () => { if (window.Native && Native.share) Native.share(res()); else toast("Share के लिए Android ऐप चाहिए"); };
    const f = $("#tr-formal"); if (f) f.onclick = () => { $("#tr-res").value = Tr.formalEnglish(res()); toast("✨ औपचारिक अंग्रेज़ी नियम लगाए — जाँच लें"); };
  }

  // Legal Dictionary: search both languages
  const dres = $("#tr-dres");
  Tr.loadGlossary().then(rows => {
    if (!rows.length) { dres.textContent = "शब्दकोश का सरकारी डेटा अभी जोड़ा जा रहा है।"; return; }
    dres.textContent = `${rows.length} शब्द उपलब्ध`;
    let timer;
    $("#tr-dq").oninput = e => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        const q = e.target.value.trim().toLowerCase();
        if (q.length < 2) { dres.textContent = `${rows.length} शब्द उपलब्ध`; return; }
        const hit = rows.filter(r => r.en.toLowerCase().includes(q) || r.hi.includes(q))
          .sort((a, b) => (a.en.toLowerCase() === q || a.hi === q ? -1 : 0) - (b.en.toLowerCase() === q || b.hi === q ? -1 : 0) || a.en.length - b.en.length).slice(0, 40);
        dres.innerHTML = hit.length ? hit.map(r => `<div class="dict-row"><b>${h(r.en)}</b> — ${h(r.hi)}${r.ref ? `<br><small>${h(r.ref)}</small>` : ""}</div>`).join("") : "कोई शब्द नहीं मिला।";
      }, 150);
    };
  });
};
if (typeof module !== "undefined") module.exports = Tr;
