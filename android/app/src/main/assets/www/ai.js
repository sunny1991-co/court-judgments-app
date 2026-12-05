// 🈯 Judgment ka saransh ya poora anuvaad — Hindi / dusri bhashaon mein.
// AI with the user's OWN free key, kept only on this phone: Google Gemini, Groq or OpenRouter (open models).
// AI galti kar sakta hai: court mein asli English judgment hi maanya hai.
"use strict";
const AI = (() => {
  const API = "https://generativelanguage.googleapis.com/v1beta/";
  const LANGS = ["Hindi", "English (aasaan)", "Marathi", "Gujarati", "Punjabi", "Bengali", "Odia", "Assamese", "Urdu", "Tamil", "Telugu", "Kannada", "Malayalam"];
  const ls = { get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : v; } catch (e) { return d; } }, set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* full */ } } };
  // providers: Gemini (default, also reads PDFs) and two OpenAI-style hosts serving open models
  const PROV = {
    gemini: { name: "Google Gemini", base: API, keyName: "aiKey", url: "https://aistudio.google.com/apikey", hint: "AIza…" },
    groq: { name: "Groq (open-source मॉडल)", base: "https://api.groq.com/openai/v1/", keyName: "aiKey.groq", url: "https://console.groq.com/keys", hint: "gsk_…" },
    openrouter: { name: "OpenRouter (मुफ्त open-source मॉडल)", base: "https://openrouter.ai/api/v1/", keyName: "aiKey.openrouter", url: "https://openrouter.ai/keys", hint: "sk-or-…" }
  };
  const prov = () => { const p = ls.get("aiProv", "gemini"); return PROV[p] ? p : "gemini"; };
  const key = () => ls.get(PROV[prov()].keyName, "");

  const wait = {};
  window.NativeCb = (id, d) => { const f = wait[id]; if (f) { delete wait[id]; f(d); } };
  const ncall = (fn, ...a) => new Promise(res => { const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6); wait[id] = res; N[fn](id, ...a); });
  const sleep = ms => new Promise(r => setTimeout(r, ms));

  async function http(path, body) {
    const p = prov(), url = PROV[p].base + path;
    if (N.aiPost) { const r = await ncall("aiPost", url, key(), body ? JSON.stringify(body) : ""); return r; }
    try {
      const h = { "Content-Type": "application/json" };
      if (p === "gemini") h["x-goog-api-key"] = key(); else h.Authorization = "Bearer " + key();
      const res = await fetch(url, { method: body ? "POST" : "GET", headers: h, body: body ? JSON.stringify(body) : undefined });
      return { status: res.status, text: await res.text() };
    } catch (e) { return { status: 0, text: "" }; }
  }
  function friendly(st, raw) {
    if (st === 0) return "Internet nahi mila";
    if (/API_KEY_INVALID|API key not valid|invalid_api_key|Invalid API Key/i.test(raw) || st === 401) return "AI key galat hai — 🔑 dobara daalo";
    if (st === 413 || /too large|context_length|maximum context/i.test(raw)) return "Bheji gayi jaankari is free model ki seema se lambi hai — kam dharayein / chhote tathya likho, ya Gemini chuno";
    if (st === 402) return "OpenRouter: is model ke liye credit chahiye — koi ':free' model hi chalega";
    if (st === 429) return /PerDay|per day|per-day|RPD|free-models-per-day/i.test(raw) ? "Aaj ki free AI limit khatam — kal try karo" : "Free limit thodi der ke liye poori — 1 minute baad";
    if (st >= 500) return PROV[prov()].name + " ka server busy hai — thodi der baad";
    return "AI se jawab nahi aaya (" + st + ")";
  }

  const mkey = () => prov() === "gemini" ? "aiModels" : "aiModels." + prov();
  async function models() {
    try { const c = JSON.parse(ls.get(mkey(), "null")); if (c && Date.now() - c.at < 3 * 86400000) return c.list; } catch (e) { /* refresh */ }
    if (prov() !== "gemini") return openModels();
    const r = await http("models?pageSize=200");
    if (r.status !== 200) throw new Error(friendly(r.status, r.text));
    const names = (JSON.parse(r.text).models || []).filter(m => (m.supportedGenerationMethods || []).includes("generateContent")).map(m => m.name.replace(/^models\//, ""));
    const bad = /(preview|exp|tts|image|live|audio|embed|robotic|computer|native|-\d{3}$)/i;
    const ver = n => parseFloat((n.match(/^gemini-([\d.]+)-flash/) || [0, -1])[1]);
    const flash = names.filter(n => !bad.test(n) && /^gemini-[\d.]+-flash$/.test(n)).sort((a, b) => ver(b) - ver(a));
    const lite = names.filter(n => !bad.test(n) && /^gemini-[\d.]+-flash-lite$/.test(n)).sort((a, b) => ver(b) - ver(a));
    const list = [...new Set([...flash, ...lite, ...(names.includes("gemini-flash-latest") ? ["gemini-flash-latest"] : [])])].slice(0, 5);
    if (!list.length) throw new Error("Is key pe koi Gemini model nahi mila");
    ls.set("aiModels", JSON.stringify({ at: Date.now(), list }));
    return list;
  }
  // Groq / OpenRouter: the live model list, best first (from each host's own /models; nothing assumed to exist)
  const GROQ_PREF = [/^openai\/gpt-oss-120b$/, /^qwen\/qwen3/, /^openai\/gpt-oss-20b$/];
  const OR_PREF = [/gemma-4-31b/, /nemotron-3-ultra/, /gemma/, /nemotron-3\.5-super/, /deepseek|qwen|llama|gpt-oss|mistral/];
  const NOT_CHAT = /(whisper|orpheus|guard|safeguard|tts|playai|distil|compound|embed|ocr|vision-only)/i;
  function rank(ids, prefs) {
    const out = [];
    for (const re of prefs) ids.filter(i => re.test(i)).forEach(i => { if (!out.includes(i)) out.push(i); });
    return out;
  }
  async function openModels() {
    const p = prov();
    const r = await http("models");
    if (r.status !== 200) throw new Error(friendly(r.status, r.text));
    let ids;
    if (p === "groq") {
      ids = (JSON.parse(r.text).data || []).filter(m => m.active !== false && !NOT_CHAT.test(m.id)).map(m => m.id);
    } else {
      ids = (JSON.parse(r.text).data || []).filter(m => /:free$/.test(m.id) && ((m.architecture || {}).input_modalities || ["text"]).includes("text") && ((m.architecture || {}).output_modalities || ["text"]).includes("text") && !NOT_CHAT.test(m.id)).map(m => m.id);
    }
    let list = rank(ids, p === "groq" ? GROQ_PREF : OR_PREF);
    if (!list.length) list = ids;
    list = list.slice(0, 4);
    if (!list.length) throw new Error("Is key pe koi muft chat model nahi mila");
    ls.set(mkey(), JSON.stringify({ at: Date.now(), list }));
    return list;
  }
  const stripThink = t => String(t || "").replace(/<think>[\s\S]*?<\/think>/gi, "").replace(/^[\s\S]*<\/think>/i, "").trim();
  async function openGenerate(parts, system, stop) {
    if (parts.some(x => !x.text)) throw new Error("PDF padhne wala kaam sirf Google Gemini key se hota hai — 🔑 mein Gemini chuno");
    const list = await models(), p = prov();
    let last = "";
    for (const m of list) {
      for (let attempt = 0; attempt < 2; attempt++) {
        if (stop && stop.stop) throw new Error("⏹ Roka gaya");
        const body = { model: m, temperature: 0.2, messages: [{ role: "system", content: system }, { role: "user", content: parts.map(x => x.text).join("\n\n") }] };
        if (p === "groq" && !ls.get("noFast." + m, "")) { if (/gpt-oss/.test(m)) { body.reasoning_effort = "low"; body.include_reasoning = false; } else if (/qwen3/.test(m)) body.reasoning_effort = "none"; }
        const r = await http("chat/completions", body);
        if (r.status === 200) {
          const c = (JSON.parse(r.text).choices || [])[0] || {};
          const t = stripThink((c.message || {}).content);
          if (t) { ls.set("aiLastModel", m); return t; }
          last = "AI ne khaali jawab diya" + (c.finish_reason ? " (" + c.finish_reason + ")" : "");
          break;
        }
        if (r.status === 400 && (body.reasoning_effort || body.include_reasoning === false) && /reasoning/i.test(r.text)) { ls.set("noFast." + m, "1"); continue; }
        last = friendly(r.status, r.text);
        if (r.status === 0 || r.status === 401) throw new Error(last);
        if (r.status === 413) throw new Error(last);
        if (r.status >= 500 && attempt === 0) { await sleep(1500); continue; }
        if (r.status === 404) ls.set(mkey(), "");
        break; // 429 / other: next model
      }
    }
    throw new Error(last || "AI se jawab nahi aaya");
  }

  // one answer (not streamed); busy -> retry, then next model
  async function generate(parts, system, stop) {
    if (prov() !== "gemini") return openGenerate(parts, system, stop);
    const list = await models();
    let last = "";
    for (const m of list) {
      for (let attempt = 0; attempt < 2; attempt++) {
        if (stop && stop.stop) throw new Error("⏹ Roka gaya");
        const gc = { temperature: 0.3 };
        if (!ls.get("noFast." + m, "")) { if (/^gemini-2\.5-flash/.test(m)) gc.thinkingConfig = { thinkingBudget: 0 }; else if (/^gemini-[3-9]/.test(m)) gc.thinkingConfig = { thinkingLevel: "low" }; }
        const r = await http("models/" + m + ":generateContent", { system_instruction: { parts: [{ text: system }] }, contents: [{ role: "user", parts }], generationConfig: gc });
        if (r.status === 200) {
          const j = JSON.parse(r.text);
          const c = (j.candidates || [])[0] || {};
          const t = ((c.content || {}).parts || []).filter(p => p.text && !p.thought).map(p => p.text).join("");
          if (t) { ls.set("aiLastModel", m); return t; }
          last = "AI ne khaali jawab diya" + (c.finishReason ? " (" + c.finishReason + ")" : "");
          break;
        }
        if (r.status === 400 && /thinking/i.test(r.text)) { ls.set("noFast." + m, "1"); continue; }
        last = friendly(r.status, r.text);
        if (r.status === 0 || /API_KEY_INVALID/.test(r.text)) throw new Error(last);
        if (r.status >= 500 && attempt === 0) { await sleep(1500); continue; }
        if (r.status === 404) ls.set("aiModels", "");
        break; // 429 / other: next model
      }
    }
    throw new Error(last || "AI se jawab nahi aaya");
  }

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

  const STEPS = {
    gemini: ["Gmail se login", "<b>Create API key</b> → copy"],
    groq: ["Gmail / email se login (muft account)", "<b>Create API Key</b> → copy (gsk_ se shuru)"],
    openrouter: ["Gmail / email se login (muft account)", "<b>Create</b> → key copy (sk-or- se shuru). Muft models ki seema lagbhag 50 sawaal / din"]
  };
  function keyScreen(then) {
    const cur = prov();
    const o = overlay(`<h3>🔑 AI key (free) — ek baar</h3>
      <p class="meta">AI kaun sa ho? (teeno muft; key aapki apni)</p>
      <select id="aip" class="search">${Object.entries(PROV).map(([k, v]) => `<option value="${k}"${k === cur ? " selected" : ""}>${esc(v.name)}</option>`).join("")}</select>
      <div id="aisteps"></div>
      <p class="meta">Key sirf is phone mein rehti hai — kisi ko mat bhejna. AI se bheji jaankari us company ke server par jaati hai.</p>
      <input id="aik" class="search" type="password" autocomplete="off">
      <div class="row" style="margin-top:8px"><button class="btn primary" id="aiks">💾 Save</button><button class="btn" id="aix">Band</button></div>
      <p class="meta" id="aikm"></p>`);
    const paint = () => {
      const k = $("#aip").value, v = PROV[k];
      $("#aisteps").innerHTML = `<ol class="meta"><li><a href="${v.url}">${v.url.replace("https://", "")}</a> kholo, ${STEPS[k][0]}</li><li>${STEPS[k][1]}</li><li>Yahan paste karke Save</li></ol>` +
        (k === "gemini" ? `<p class="meta">Sahayak app wali key bhi yahan chal jayegi. Judgment PDF ka AI saransh sirf Gemini se hota hai.</p>` : `<p class="meta">Open-source models (jaise GPT-OSS, Qwen, Gemma). Kanooni Hindi mein galti ho sakti hai — har jawab mool paath se milaayein.</p>`);
      $("#aik").placeholder = v.hint; $("#aik").value = ls.get(v.keyName, "") ? "••••••••" : "";
    };
    $("#aip").onchange = paint; paint();
    $("#aix").onclick = close;
    $("#aiks").onclick = async () => {
      const k = $("#aip").value, raw = $("#aik").value;
      const v = raw.replace(/[\s"'`]/g, "");
      const before = { p: ls.get("aiProv", "gemini"), key: ls.get(PROV[k].keyName, "") };
      if (raw === "••••••••" && before.key) { ls.set("aiProv", k); then(); return; }
      if (v.length < 20) { $("#aikm").textContent = "Poori key paste karo"; return; }
      ls.set("aiProv", k); ls.set(PROV[k].keyName, v); ls.set(mkey(), "");
      $("#aikm").textContent = "⏳ Check ho rahi hai…";
      try {
        if (k === "openrouter") { const r = await http("key"); if (r.status !== 200) throw new Error(friendly(r.status, r.text)); }
        await models(); then();
      } catch (e) { ls.set("aiProv", before.p); ls.set(PROV[k].keyName, before.key); $("#aikm").textContent = "❌ " + e.message; }
    };
  }

  // Judgments: full Hindi translation on the phone (free, offline, no key). The summary is premium.
  function open(item) {
    const o = overlay(`<h3>🈯 ${esc(item.title)}</h3><p class="meta">${esc([item.court, item.date].filter(Boolean).join(" · "))}</p>
      <div class="row" style="margin-top:10px;flex-wrap:wrap"><button class="btn primary" id="ai2">📄 पूरे फैसले का हिंदी अनुवाद</button><button class="btn" id="ai1">📝 पूरा सारांश 🔒</button></div>
      <p class="meta" id="aiprem" hidden>⭐ <b>यह सुविधा प्रीमियम सदस्यता के लिए है।</b></p>
      <p class="meta">अनुवाद फोन पर ही, मुफ्त और बिना इंटरनेट (पहली बार ~30 MB भाषा-मॉडल)। पेज-दर-पेज होता है — लंबे फैसले में कुछ मिनट। मशीन अनुवाद है; कोर्ट में असली English judgment ही मान्य है।</p>
      <div class="row"><button class="btn" id="aix">Band</button></div>`);
    $("#aix").onclick = close;
    $("#ai1").onclick = () => { $("#aiprem").hidden = false; };
    $("#ai2").onclick = () => run(item, "Hindi", 3);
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
    const ck = "ai:" + (mode === 3 ? "3b" : mode) + ":" + lang + ":" + item.id;   // 3b: offline translation with inline originals
    const title = (mode === 1 ? "📝 Saransh" : "📄 Anuvaad") + " — " + (mode === 3 ? "हिंदी (ऑफ़लाइन)" : lang);
    const o = overlay(`<div class="row" style="justify-content:space-between"><b>${title}</b><button class="btn" id="aix">✕</button></div>
      <p class="meta">${esc(item.title)}</p>
      <div id="aiprog" class="meta"></div><div id="aiout" class="aiout"></div>
      <div class="row" style="margin-top:10px;flex-wrap:wrap"><button class="btn" id="aistop">⏹ Roko</button><button class="btn primary" id="aisave" hidden>⬇️ Save</button><button class="btn" id="aish" hidden>↗️ Share</button><button class="btn" id="aire" hidden>🔁 Dobara banao</button></div>`);
    let text = "";
    const show = (t, prog) => { $("#aiout").innerHTML = MD.render(t); if (prog != null) $("#aiprog").innerHTML = prog; };
    const finish = note => {
      $("#aistop").hidden = true; ["#aisave", "#aish", "#aire"].forEach(s => { $(s).hidden = !text; });
      $("#aiprog").textContent = note || "";
    };
    $("#aix").onclick = close;
    $("#aistop").onclick = () => { if (job) job.stop = true; };
    $("#aish").onclick = () => N.share(item.title + "\n" + title + "\n\n" + text);
    $("#aisave").onclick = async () => {
      const name = (item.fileName || "judgment") + "_" + (mode === 1 ? "saransh" : "anuvaad") + "_" + lang.split(" ")[0] + ".txt";
      const body = item.title + "\n" + [item.court, item.date].join(" · ") + "\n" + title + "\n(AI se bana — asli judgment se milaan karein)\n\n" + text;
      if (N.saveText) { const r = await ncall("saveText", name, body); status(r.ok ? "✅ Save: Downloads/Judgments/" + name : "Save nahi hua"); $("#aiprog").textContent = r.ok ? "✅ Save: Downloads/Judgments/" + name : "Save nahi hua"; }
      else { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([body], { type: "text/plain" })); a.download = name; a.click(); }
    };
    $("#aire").onclick = () => { ls.set(ck, ""); run(item, lang, mode); };
    const cached = ls.get(ck, "");
    if (cached) { text = cached; show(text); finish("📦 Pehle bana hua (phone mein save)"); return; }

    job = { stop: false };
    const my = job;
    const dots = m => `<span class="dots"><i></i><i></i><i></i></span> ${m}`;
    try {
      show("", dots("PDF aa rahi hai…"));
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
        for (let n = 1; n <= doc.numPages; n++) {
          if (my.stop) throw new Error("⏹ Roka gaya — ab tak ka anuvaad upar hai");
          show(text, dots(`पृष्ठ ${n}/${doc.numPages} का अनुवाद…`));
          const src = await pageText(await doc.getPage(n));
          if (!src) continue;
          any = true;
          const r = await Tr.translate(src, "en-hi", { inlineSource: true });
          text += (text ? "\n\n" : "") + `### पृष्ठ ${n}\n\n` + r.text.replace(/\n/g, "\n\n");
          if (r.marked) warn.push(`पृष्ठ ${n}: ${r.marked} वाक्य`);
          show(text);
        }
        if (!any) throw new Error("इस PDF में टेक्स्ट नहीं है (स्कैन की हुई है) — ऑफ़लाइन अनुवाद संभव नहीं");
        if (warn.length) text += "\n\n---\n❗ **इन वाक्यों में अंक/तारीख मूल से अलग आए** — उनके ठीक बाद ❗[मूल: …] में अंग्रेज़ी मूल दिया है, वही मानें: " + warn.slice(0, 40).join(" · ");
        text += "\n\n---\n_मशीन अनुवाद (फोन पर, ऑफ़लाइन)। कोर्ट में असली English judgment ही मान्य है।_";
        show(text);
        ls.set(ck, text.slice(0, 400000));
        finish("✅ हो गया");
        return;
      }
      const file = { inline_data: { mime_type: "application/pdf", data: b64 } };
      if (mode === 1) {
        show("", dots("Saransh ban raha hai…"));
        text = await generate([file, { text: `Ye court judgment hai. Iska POORA saransh ${lang} mein do, aasaan bhasha mein, in headings ke saath:\n1. Case: naam, court, tareekh, judge\n2. Paksh: kaun kiske khilaaf\n3. Mamla kya tha (tathya)\n4. Mukhya kanooni sawaal\n5. Dono paksh ki daleel\n6. Court ka tark\n7. Faisla — kya hua (final order)\n8. Dharayein aur purane faisle jinka zikr hai\n9. Ek line mein: is faisle ka matlab\nJo judgment mein nahi likha, wo apni taraf se mat jodo. Kanooni shabd ke saath bracket mein English term likho.` }],
          "Tum ek anubhavi kanooni sahayak ho. Sirf judgment mein likhi baat ka saar dete ho.", my);
        show(text);
      } else {
        const STEP = 3, END = "[[KHATAM]]";
        for (let i = 0; i < 100; i++) {
          if (my.stop) throw new Error("⏹ Roka gaya — ab tak ka anuvaad upar hai");
          const a = i * STEP + 1, z = a + STEP - 1;
          show(text, dots(`Page ${a}–${z} ka anuvaad…`));
          const t = (await generate([file, { text: `Is PDF ke page ${a} se ${z} tak ka POORA, line-by-line ${lang} anuvaad karo — saransh nahi, poora text. Naam, case number, dharayein (sections), tareekhein aur rakam jaisi hain waisi rakho; kanooni shabd ke saath bracket mein English shabd likho. Sirf anuvaad likho, koi bhoomika nahi. Har page se pehle "### Page N" likho. Agar page ${a} PDF mein hai hi nahi, to sirf ${END} likho. Agar PDF ka aakhri page in pages mein aa gaya, to ant mein ${END} likho.` }],
            "Tum ek kushal kanooni anuvaadak ho. Sirf diye gaye pages ka sahi anuvaad karte ho, apni taraf se kuch nahi jodte.", my)).trim();
          const clean = t.replace(END, "").trim();
          if (clean) { text += (text ? "\n\n" : "") + clean; show(text); }
          if (t.includes(END) || !clean) break;
          await sleep(1200);
        }
      }
      if (text) ls.set(ck, text.slice(0, 400000));
      finish(text ? "✅ Ho gaya" : "Kuch nahi bana");
    } catch (e) {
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
  // which AI answered (shown under every AI answer)
  const label = () => PROV[prov()].name + (ls.get("aiLastModel", "") ? " · " + ls.get("aiLastModel", "") : "");
  return { open, generate, keyScreen, close, hasKey: () => !!key(), ncall, label, checks, provName: () => PROV[prov()].name };
})();
