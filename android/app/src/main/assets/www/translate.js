/* Offline legal translation (Hindi <-> English) on the phone with Google ML Kit: free, no key, no limit.
   Machine translation can change numbers, sections and names, so before translating every such part is
   locked behind a marker and put back exactly afterwards; then check() compares source and result.
   Fixed legal terms come only from the official Legal Glossary (legal-glossary.json, when present). */
const Tr = (() => {
  const HI_DIG = "०१२३४५६७८९";
  const toAscii = s => String(s).replace(/[०-९]/g, d => HI_DIG.indexOf(d));
  const esc = s => String(s).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const LAWS = "BNSS|BNS|BSA|IPC|CrPC|CRPC|Cr\\.P\\.C\\.|IEA|CPC|NDPS|POCSO|IT Act|NI Act";
  const MONTHS_EN = ["January","February","March","April","May","June","July","August","September","October","November","December"];
  const MONTHS_HI = ["जनवरी","फरवरी","मार्च","अप्रैल","मई","जून","जुलाई","अगस्त","सितंबर","अक्टूबर","नवंबर","दिसंबर"];
  const NUM = "[0-9०-९]+[A-Za-z]?(?:\\s*\\([0-9०-९a-z]+\\))*";

  // Each rule: regex on the source text, and how the locked part is written in the target language.
  function rules(dir) {
    const toHi = dir === "en-hi";
    const sec = (word, n) => toHi ? `${word === "s" ? "धाराएँ" : "धारा"} ${n}` : `${word === "s" ? "Sections" : "Section"} ${n}`;
    return [
      // case citations: never translated
      [/\(\d{4}\)\s*\d+\s*SCC\s*\d+|AIR\s+\d{4}\s+[A-Z][A-Za-z]*\s+\d+|\d{4}\s+SCC\s+OnLine\s+\w+\s+\d+|\d{4}\s*\(\d+\)\s*[A-Z]{2,}\s*\d+/g, m => m],
      // section references: "Section 103(1)", "Sections 115 and 118", "u/s 498A", "धारा 103(1)"
      [new RegExp(`\\b(?:Sec(?:tion)?s?\\.?|u/s|U/S)\\s*(${NUM}(?:\\s*(?:,|and|&|/)\\s*${NUM})*)`, "g"),
        (m, n) => sec(/^Sections|^Secs/i.test(m) ? "s" : "", toHi ? n.replace(/\band\b/g, "व") : n)],
      [new RegExp(`(?:धाराओं|धाराएँ|धाराएं|धारा|दफा)\\s*(${NUM}(?:\\s*(?:,|व|और|एवं|/)\\s*${NUM})*)`, "g"),
        (m, n) => sec(/धाराओं|धाराएँ|धाराएं/.test(m) ? "s" : "", toHi ? n : n.replace(/\s(?:व|और|एवं)\s/g, " and "))],
      [new RegExp(`\\b(?:sub-section|Sub-Section|Sub-section)\\s*(\\([0-9a-z]+\\))`, "g"), (m, n) => toHi ? `उपधारा ${n}` : `sub-section ${n}`],
      [/उपधारा\s*(\([0-9०-९a-z]+\))/g, (m, n) => toHi ? `उपधारा ${n}` : `sub-section ${n}`],
      // law names as abbreviations stay the same in both languages
      [new RegExp(`\\b(?:${LAWS})\\b`, "g"), m => m],
      // dates: 05/03/2024, 05.03.2024, 05-03-2024, 5 March 2024, 5 मार्च 2024
      [/\b[0-9०-९]{1,2}[./-][0-9०-९]{1,2}[./-][0-9०-९]{2,4}\b/g, m => m],
      [new RegExp(`\\b([0-9]{1,2})(?:st|nd|rd|th)?\\s+(${MONTHS_EN.join("|")}),?\\s+([0-9]{4})`, "g"),
        (m, d, mo, y) => toHi ? `${d} ${MONTHS_HI[MONTHS_EN.indexOf(mo)]} ${y}` : `${d} ${mo} ${y}`],
      [new RegExp(`([0-9०-९]{1,2})\\s+(${MONTHS_HI.join("|")}),?\\s+([0-9०-९]{4})`, "g"),
        (m, d, mo, y) => toHi ? m : `${toAscii(d)} ${MONTHS_EN[MONTHS_HI.indexOf(mo)]} ${toAscii(y)}`],
      // amounts: ₹ 50,000/-, Rs. 5000, रु. 5000, रुपये 5000
      [/(?:₹|Rs\.?|INR|रु\.?|रुपये|रुपए)\s*[0-9०-९][0-9०-९,]*(?:\.\d+)?(?:\s*\/-)?/g,
        m => toHi ? m.replace(/^(?:Rs\.?|INR)\s*/, "₹ ") : m.replace(/^(?:रु\.?|रुपये|रुपए)\s*/, "₹ ")],
      // case / FIR numbers like 123/2024, Crl. Misc. No. 45/2025
      [/\b[0-9०-९]+\s*\/\s*[0-9०-९]{2,4}\b/g, m => m],
      // blanks to be filled by the advocate
      [/\[[^\]\n]{0,40}\]/g, m => m],
      // any other number
      [/[0-9०-९][0-9०-९,.]*/g, m => m],
    ];
  }

  // lock names, glossary terms and the rules above behind ⟦n⟧ markers
  function protect(text, dir, opts = {}) {
    const slots = [];
    // English text uses 0-9, so Hindi digits in locked parts are converted when translating to English
    const put = v => { slots.push(dir === "hi-en" ? toAscii(v) : v); return ` ⟦${slots.length - 1}⟧ `; };
    let t = String(text);
    for (const name of (opts.names || []).filter(n => n && n.trim().length > 1).sort((a, b) => b.length - a.length))
      t = t.replace(new RegExp(esc(name.trim()), "g"), m => put(m));
    // replace only outside the markers already placed
    const outside = (re, fn) => { t = t.split(/(⟦\d+⟧)/).map(seg => /^⟦\d+⟧$/.test(seg) ? seg : seg.replace(re, fn)).join(""); };
    for (const g of glossaryFor(dir, opts.glossary))
      outside(g.re, () => put(g.to));
    for (const [re, fn] of rules(dir))
      outside(re, (...a) => put(fn(...a)));
    return { masked: t, slots };
  }

  // the translator may turn ⟦3⟧ into ⟦ ३ ⟧ or [3]; accept those, then tidy spaces
  function restore(out, slots) {
    const used = new Set();
    let t = String(out).replace(/[⟦\[]\s*([0-9०-९]+)\s*[⟧\]]/g, (m, n) => {
      const i = +toAscii(n);
      if (i < slots.length) { used.add(i); return slots[i]; }
      return m;
    });
    t = t.replace(/[ \t]{2,}/g, " ").replace(/ +([,.;:।)])/g, "$1").replace(/\( +/g, "(").replace(/^ +| +$/gm, "");
    const lost = slots.map((v, i) => used.has(i) ? null : v).filter(Boolean);
    return { text: t, lost };
  }

  // glossary rows {en, hi, lock}: only "lock" rows are forced into the translation
  let GLOSSARY = null;
  async function loadGlossary() {
    if (GLOSSARY) return GLOSSARY;
    try { const r = await fetch("legal-glossary.json"); GLOSSARY = r.ok ? (await r.json()).terms || [] : []; } catch (_) { GLOSSARY = []; }
    return GLOSSARY;
  }
  const glossCache = {};
  function glossaryFor(dir, rows) {
    if (!rows && GLOSSARY && glossCache[dir]) return glossCache[dir];
    const list = buildGloss(dir, rows || GLOSSARY || []);
    if (!rows && GLOSSARY) glossCache[dir] = list;
    return list;
  }
  function buildGloss(dir, rows) {
    return rows.filter(r => r.lock && r.en && r.hi)
      .map(r => dir === "en-hi"
        ? { from: r.en, to: r.hi, re: new RegExp(`\\b${esc(r.en)}\\b`, "gi") }
        : { from: r.hi, to: r.en, re: new RegExp(`(?<![\\u0900-\\u097F])${esc(r.hi)}(?![\\u0900-\\u097F])`, "g") })
      .sort((a, b) => b.from.length - a.from.length);
  }

  // what must be the same in source and translation: numbers (incl. sections, dates, amounts) and names
  function numbers(s) {
    const out = {};
    for (const m of toAscii(s).replace(/(\d),(\d)/g, "$1$2").match(/\d+/g) || []) out[m] = (out[m] || 0) + 1;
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
      if (src.includes(n.trim()) && !out.includes(n.trim())) flags.push(`❗ नाम बदल गया या छूट गया: ${n.trim()}`);
    for (const v of opts.lost || []) flags.push(`❗ यह हिस्सा अनुवाद में नहीं लौटा, हाथ से जोड़ें: ${v}`);
    const latin = (out.match(/[A-Za-z]{3,}/g) || []).filter(w => !/^(?:BNSS|BNS|BSA|IPC|CrPC|CRPC|IEA|CPC|NDPS|POCSO|SCC|AIR|FIR|OnLine|Act|Rs|INR)$/i.test(w));
    if (dir === "en-hi" && latin.length > 8) flags.push(`⚠️ कुछ अंग्रेज़ी शब्द अनुवाद नहीं हुए (${[...new Set(latin)].slice(0, 6).join(", ")}…) — जाँचें`);
    if (dir === "hi-en" && /[ऀ-ॿ]{2,}/.test(out.replace(/⟦\d+⟧/g, ""))) flags.push("ℹ️ कुछ हिंदी शब्द (जैसे नाम) मूल लिपि में रखे गए हैं — चाहें तो अंग्रेज़ी में लिखें");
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
  function pieces(text) {
    const out = [];
    for (const para of String(text).split(/(\n+)/)) {
      if (/^\n+$/.test(para) || !para.trim()) { out.push({ keep: para }); continue; }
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

  // dir: "en-hi" or "hi-en"; opts.names: party names to keep exactly; onProgress(done, total)
  async function translate(text, dir, opts = {}, onProgress) {
    if (!native()) throw new Error("यह सुविधा Android ऐप में है (फोन पर ही ऑफ़लाइन अनुवाद होता है)।");
    await loadGlossary();
    const [src, tgt] = dir.split("-");
    const parts = pieces(text);
    const total = parts.filter(p => p.text).length;
    let done = 0, outText = "", lost = [];
    for (const p of parts) {
      if (!p.text) { outText += p.keep; continue; }
      const { masked, slots } = protect(p.text, dir, opts);
      const r = await ncall("translate", src, tgt, masked);
      if (r.error) throw new Error("अनुवाद नहीं हुआ: " + r.error);
      const back = restore(r.text, slots);
      lost = lost.concat(back.lost);
      outText += back.text;
      onProgress && onProgress(++done, total);
    }
    if (tgt === "en") outText = formalEnglish(outText);
    return { text: outText, flags: check(text, outText, dir, { ...opts, lost }) };
  }

  const useGlossary = rows => { GLOSSARY = rows; };   // for tests
  return { translate, protect, restore, check, formalEnglish, ready, download, available: () => !!native(), loadGlossary, pieces, useGlossary };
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
    <input id="tr-names" class="search" placeholder="नाम जो बिल्कुल न बदलें (कॉमा से अलग) — जैसे Ram Kumar, Sita Devi">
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
