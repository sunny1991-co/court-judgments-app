"use strict";
const AI = (() => {
  const ls = { get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : v; } catch (e) { return d; } }, set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* full */ } } };
  const wait = {};
  window.NativeCb = (id, d) => { const f = wait[id]; if (f) { delete wait[id]; f(d); } };
  const ncall = (fn, ...a) => new Promise(res => { const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6); wait[id] = res; N[fn](id, ...a); });
  async function pdf(url) {
    if (N.fetchPdf) { const r = await ncall("fetchPdf", url); if (r.error) throw new Error("PDF nahi aayi: " + r.error); return r.b64; }
    const res = await fetch(url); if (!res.ok) throw new Error("PDF nahi aayi");
    const b = new Uint8Array(await res.arrayBuffer()); let s = "";
    for (let i = 0; i < b.length; i += 32768) s += String.fromCharCode.apply(null, b.subarray(i, i + 32768));
    return btoa(s);
  }

  // ---------- screens ----------
  function overlay(html) {
    let o = $("#aio");
    if (!o) { o = document.createElement("div"); o.id = "aio"; o.className = "aio"; document.body.appendChild(o); }
    o.innerHTML = `<div class="aio-in">${html}</div>`;
    o.hidden = false;
    return o;
  }
  function close() { const o = $("#aio"); if (o) { o.hidden = true; o.innerHTML = ""; } if (job) job.stop = true; }
  let job = null;

  function open(item) {
    if (!window.Native || !window.Native.translate) {
      const o = overlay(`<h3>पूरी PDF का हिंदी अनुवाद</h3><p class="meta">अभी पूरा ऑफलाइन अनुवाद Android ऐप में उपलब्ध है। पहले भाषा मॉडल डाउनलोड करना होगा। वेबसाइट पर अभी अनुवाद नहीं चलता।</p><a class="btn primary wide" href="https://github.com/sunny1991-co/court-judgments-app/releases/download/app-latest/CourtJudgments.apk">Android ऐप डाउनलोड करें</a><button class="btn" id="aix">बंद करें</button>`);
      $("#aix").onclick = close;
      return;
    }
    run(item, "Hindi", 3);
  }

  // pdf.js is loaded only when a judgment is translated
  let pdfjs = null;
  function loadPdfJs() {
    if (pdfjs) return pdfjs;
    pdfjs = new Promise((res, rej) => {
      const s = document.createElement("script"); s.src = "lib/pdf.min.js";
      s.onload = () => { window.pdfjsLib.GlobalWorkerOptions.workerSrc = "lib/pdf.worker.min.js"; res(window.pdfjsLib); };
      s.onerror = () => { pdfjs = null; rej(new Error("PDF reader load nahi hua")); };
      document.head.appendChild(s);
    });
    return pdfjs;
  }
  // one page's text, line by line (items on the same line joined, paragraphs where the gap is large)
  async function pageText(page) {
    const tc = await page.getTextContent();
    const lines = [];
    // footnote marks (appellant¹, 1860³) are small digits: written as superscripts and joined to the word before,
    // so they are not mistaken for numbers of the text
    const hs = tc.items.filter(it => it.str && it.str.trim()).map(it => it.height || 0).filter(h => h > 0).sort((a, b) => a - b);
    const mh = hs[Math.floor(hs.length / 2)] || 0;
    const SUP = "⁰¹²³⁴⁵⁶⁷⁸⁹";
    for (const it of tc.items) {
      if (!it.str) continue;
      const last0 = lines[lines.length - 1];
      if (mh && last0 && it.height && it.height < mh * 0.75 && /^\s*\d{1,3}\s*$/.test(it.str)) { last0.t = last0.t.replace(/\s+$/, "") + it.str.trim().replace(/\d/g, d => SUP[d]); continue; }
      const y = Math.round(it.transform[5]);
      const last = lines[lines.length - 1];
      if (last && Math.abs(last.y - y) < 3) last.t += (it.str.startsWith(" ") || last.t.endsWith(" ") ? "" : " ") + it.str;
      else lines.push({ y, t: it.str, gap: last ? last.y - y : 0 });
    }
    const gaps = lines.map(l => l.gap).filter(g => g > 0).sort((a, b) => a - b);
    const normal = gaps[Math.floor(gaps.length / 2)] || 12;
    let out = "";
    for (const l of lines) out += (out ? (l.gap > normal * 1.6 ? "\n" : " ") : "") + l.t.trim();
    // a line that ends with a hyphen continues the word
    return out.replace(/(\w)- (\w)/g, "$1$2").replace(/[ \t]+/g, " ").trim();
  }

  async function run(item, lang, mode) {
    if (job) job.stop = true;
    const ck = "ai:" + (mode === 3 ? "3c" : mode) + ":" + lang + ":" + item.id;   // 3b: offline translation with inline originals
    const title = (mode === 1 ? "📝 Saransh" : "📄 Anuvaad") + " — " + (mode === 3 ? "हिंदी (ऑफ़लाइन)" : lang);
    const o = overlay(`<div class="row" style="justify-content:space-between"><b>${title}</b><button class="btn" id="aix">✕</button></div>
      <p class="meta">${esc(item.title)}</p>
      <div id="aiprog" class="meta"></div><div id="aiout" class="aiout"></div>
      <div class="row" style="margin-top:10px;flex-wrap:wrap"><button class="btn" id="aistop">⏹ रोकें</button><button class="btn primary" id="aipdf" hidden>⬇️ हिंदी PDF सेव करें</button><button class="btn" id="aisave" hidden>टेक्स्ट सेव करें</button><button class="btn" id="aish" hidden>↗️ शेयर करें</button><button class="btn" id="aire" hidden>🔁 फिर से अनुवाद करें</button></div>`);
    let text = "";
    const show = (t, prog) => { if (!$("#aiout")) return; $("#aiout").innerHTML = MD.render(t); if (prog != null) $("#aiprog").innerHTML = prog; };
    const finish = (note, complete = false) => {
      if (!$("#aipdf")) return;
      $("#aipdf").hidden = !complete || !text || !N.printDraft;
      $("#aistop").hidden = true; ["#aisave", "#aish", "#aire"].forEach(s => { $(s).hidden = !text; });
      $("#aiprog").textContent = note || "";
    };
    $("#aix").onclick = close;
    $("#aistop").onclick = () => { if (job) job.stop = true; finish("अनुवाद रोक दिया गया — ऊपर केवल अब तक का पाठ है।", false); };
    $("#aipdf").onclick = () => N.printDraft("हिंदी अनुवाद - " + item.title, item.title + "\n" + [item.court, item.date].join(" · ") + "\nमशीन अनुवाद — मूल फैसले से मिलान करें।\n\n" + text);
    $("#aish").onclick = () => N.share(item.title + "\n" + title + "\n\n" + text);
    $("#aisave").onclick = async () => {
      const name = (item.fileName || "judgment") + "_" + (mode === 1 ? "saransh" : "anuvaad") + "_" + lang.split(" ")[0] + ".txt";
      const body = item.title + "\n" + [item.court, item.date].join(" · ") + "\n" + title + "\n(AI se bana — asli judgment se milaan karein)\n\n" + text;
      if (N.saveText) { const r = await ncall("saveText", name, body); status(r.ok ? "✅ Save: Downloads/Judgments/" + name : "Save nahi hua"); $("#aiprog").textContent = r.ok ? "✅ Save: Downloads/Judgments/" + name : "Save nahi hua"; }
      else { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([body], { type: "text/plain" })); a.download = name; a.click(); }
    };
    $("#aire").onclick = () => { ls.set(ck, ""); run(item, lang, mode); };
    const cached = ls.get(ck, "");
    if (cached) { text = cached; show(text); finish("पहले से सहेजा गया पूरा अनुवाद", true); return; }

    job = { stop: false };
    const my = job;
    const dots = m => `<span class="dots"><i></i><i></i><i></i></span> ${m}`;
    try {
      show("", dots("PDF खुल रही है…"));
      const b64 = await pdf(item.pdf);
      if (mode === 3) {
        if (typeof Tr === "undefined" || !Tr.available()) throw new Error("यह सुविधा Android ऐप में है");
        if (!(await Tr.ready())) { show("", dots("पहली बार: हिंदी भाषा-मॉडल डाउनलोड हो रहा है (~30 MB)…")); await Tr.download(); }
        const lib = await loadPdfJs();
        const bin = atob(b64), bytes = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
        const doc = await lib.getDocument({ data: bytes, isEvalSupported: false }).promise;
        const warn = [];
        let any = false;
        const missing = [];
        for (let n = 1; n <= doc.numPages; n++) {
          if (my.stop || job !== my) return;
          show(text, dots(`पृष्ठ ${n}/${doc.numPages} का अनुवाद…`));
          const src = await pageText(await doc.getPage(n));
          if (!src) { missing.push(n); text += "\n\n### पृष्ठ " + n + "\n\n[पाठ नहीं मिला — स्कैन या खाली पृष्ठ; मूल PDF जाँचें।]"; continue; }
          any = true;
          const r = await Tr.translate(src, "en-hi", { inlineSource: true });
          if (my.stop || job !== my) return;
          if (!r.text.trim()) throw new Error("पृष्ठ " + n + " का अनुवाद खाली मिला।");
          text += (text ? "\n\n" : "") + `### पृष्ठ ${n}\n\n` + r.text.replace(/\n/g, "\n\n");
          if (r.marked) warn.push(`पृष्ठ ${n}: ${r.marked} वाक्य`);
          show(text);
        }
        if (!any) throw new Error("इस PDF में टेक्स्ट नहीं है (स्कैन की हुई है) — ऑफ़लाइन अनुवाद संभव नहीं");
        if (warn.length) text += "\n\n---\n❗ **इन वाक्यों में अंक/तारीख मूल से अलग आए** — उनके ठीक बाद ❗[मूल: …] में अंग्रेज़ी मूल दिया है, वही मानें: " + warn.slice(0, 40).join(" · ");
        text += "\n\n---\n*मशीन अनुवाद (फोन पर, ऑफ़लाइन)। कोर्ट में असली English judgment ही मान्य है।*";
        show(text);
        if (missing.length) { finish("अधूरा अनुवाद: पृष्ठ " + missing.join(", ") + " का पाठ नहीं मिला।", false); return; }
        if (text.length <= 400000) ls.set(ck, text);
        finish("सभी " + doc.numPages + " पृष्ठों का पाठ अनुवादित — मूल से जाँचें।", true);
        return;
      }
    } catch (e) {
      if (my.stop || job !== my) return;
      finish("⚠️ " + (e.message || "Gadbad hui") + (text ? " — ab tak ka upar hai" : ""));
    }
  }

  // Android back button closes this popup first
  window.aiBack = () => { const o = $("#aio"); if (o && !o.hidden) { close(); return true; } return false; };
  const hiDigits=t=>String(t||"").replace(/[०-९]/g,d=>String("०१२३४५६७८९".indexOf(d)));
  // section numbers / case names in the AI answer that were NOT in what we sent: shown as a warning, never hidden
  function checks(answer,sent){
    const a=hiDigits(answer),warn=[];
    const nums=[...new Set([...a.matchAll(/(?:धारा|धाराओं|धाराएँ|उपधारा|section|sections|sec\.|u\/s|(?<![A-Za-z])s\.)\s*(\d{1,3}[A-Z]?)/gi)].map(m=>m[1]))];
    const bad=nums.filter(n=>!new RegExp("(^|[^0-9])"+n+"([^0-9]|$)").test(sent));
    if(bad.length)warn.push("❗ AI ने धारा "+bad.join(", ")+" लिखी, जो भेजे गए सरकारी पाठ में नहीं है — इसे न मानें / जाँचें।");
    if(/\sबनाम\s|\sv(?:s)?\.\s|\bSCC\b|\bAIR\s*\d|\bSCR\b|\bCrLJ\b/i.test(a))warn.push("❗ AI ने किसी फैसले का नाम/हवाला लिखा — हमने कोई फैसला नहीं भेजा था; बिना सत्यापन इस्तेमाल न करें।");
    return warn;
  }
  return { open, close, ncall, checks, loadPdfJs, pageText };
})();
