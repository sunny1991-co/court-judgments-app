// Court Judgments — search UI. All data comes through the native cache proxy (/data?u=...).
"use strict";
// Data: Cloudflare Pages mirror first (free CDN that copes with many users at once), GitHub release as fallback.
const MIRROR = "https://kaagazkit.pages.dev/";
const DATA = "https://github.com/sunny1991-co/court-judgments-app/releases/download/data-latest/";
const SC_PDF = "https://indian-supreme-court-judgments.s3.ap-south-1.amazonaws.com/data/pdf/";
const HC_PDF = "https://indian-high-court-judgments.s3.ap-south-1.amazonaws.com/data/pdf/";
const PAGE = 60;
const cache = {};
let manifest = null, results = [], shown = 0, fresh = false;
const N = window.Native || { openPdf: u => window.open(u), download: u => window.open(u), share: () => {}, clearCache: () => {} };

const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function getJSON(name) {
  if (cache[name] && !fresh) return cache[name];
  let j = null, last = null;
  const own = { "mp_legal.json": "mp-legal-data", "rj_legal.json": "state-legal-data", "up_legal.json": "state-legal-data", "ilr_allahabad.json": "ilr-data", "mp_patrika.json.gz": "patrika-data", "up_patrika.json.gz": "patrika-data" }[name] || (/^pdfl_[0-9a-f]{2}\.json\.gz$/.test(name) ? "pdf-lookup" : undefined);
  for (const base of [MIRROR, own ? `https://github.com/sunny1991-co/court-judgments-app/releases/download/${own}/` : DATA]) {
    try {
      const r = await fetch("/data?u=" + encodeURIComponent(base + name) + (fresh ? "&fresh=1" : ""));
      const x = await r.json();
      if (!r.ok || x.error) throw new Error(x.error || "download fail " + r.status);
      j = x; break;
    } catch (e) { last = e; }
  }
  if (!j) throw last || new Error("download fail");
  cache[name] = j;
  return j;
}

async function getManifest() {
  if (!manifest || fresh) manifest = await getJSON("manifest.json");
  return manifest;
}

// --- search: every word must appear somewhere in the row (case-insensitive) ---
function norm(s) { return String(s || "").toLowerCase().replace(/[.,/()\-_:]/g, " ").replace(/\s+/g, " "); }
// Search: every word must match. English words: substring. Hindi words: legal
// dictionary (any English synonym) or sound-match of the transliterated word.
function itemSkel(it) {
  if (it.skel === undefined) it.skel = " " + it.text.split(" ").map(HINDI.skel).join(" ") + " ";
  return it.skel;
}
// CNR: 4 letters + 12 digits (e.g. UPHC010012342024); last 4 digits = filing year
function cnrOf(q) { const s = String(q || "").replace(/[\s\-\/]/g, "").toUpperCase(); return /^[A-Z]{4}\d{12}$/.test(s) ? s : ""; }
function inDates(it, d1, d2) { const d = String(it.date || "").slice(0, 10); return (!d1 || d >= d1) && (!d2 || d <= d2); }

function matcher(q) {
  const cnr = cnrOf(q);
  if (cnr) return it => String(it.cnr || "").toUpperCase() === cnr;
  const parts = HINDI.words(q).map(p => {
    if (p.plain !== undefined) { const w = norm(p.plain).trim(); return it => !w || it.text.includes(w); }
    if (p.any) { const alts = p.any.map(norm); return it => alts.some(a => it.text.includes(a)); }
    return it => !p.sk || itemSkel(it).includes(" " + p.sk + " ");
  });
  return it => parts.every(f => f(it));
}
function hlWords(q) {
  const out = [];
  HINDI.words(q).forEach(p => {
    if (p.plain !== undefined) out.push(...norm(p.plain).split(" "));
    else if (p.any) out.push(...p.any);
    else if (p.latin) out.push(p.latin.replace(/aa/g, "a"));
  });
  return out.filter(w => w && w.length > 1);
}
function highlight(text, q) {
  let out = esc(text);
  hlWords(q).forEach(w => {
    out = out.replace(new RegExp("(" + w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")", "ig"), "<mark>$1</mark>");
  });
  return out;
}

function status(msg) { const el = $("#status"); if (el) el.innerHTML = msg; }
function busy(msg) { status("⏳ " + msg); }

// --- saved list (on this phone only) ---
function saved() { try { return JSON.parse(localStorage.getItem("saved") || "[]"); } catch (e) { return []; } }
function setSaved(list) { try { localStorage.setItem("saved", JSON.stringify(list)); } catch (e) {} }
function isSaved(id) { return saved().some(x => x.id === id); }
function toggleSave(item) {
  let list = saved();
  if (list.some(x => x.id === item.id)) list = list.filter(x => x.id !== item.id);
  else list.unshift(item);
  setSaved(list.slice(0, 500));
}

// Backup copies of important MP/RJ/UP High Court PDFs (court-marked AFR, official Hindi translations),
// kept in this project's GitHub releases in case the court's own link stops working. Keyed by source PDF.
const HC_BACKUP_URL = /^https:\/\/github\.com\/sunny1991-co\/court-judgments-app\/releases\/download\/journal-pdfs-[0-9a-f]{2}\/[0-9a-f]{64}\.pdf$/;
let hcBackup = null, hcBackupLoad = null;
function loadHcBackup() {
  if (!hcBackupLoad) hcBackupLoad = getJSON("hc_pdf_archive.json.gz").then(d => {
    const m = new Map();
    for (const [src, e] of Object.entries(d?.entries || {})) if (HC_BACKUP_URL.test(e?.url || "")) {
      m.set(src, e.url);
      // MP AFR judgment kept from the eCourts copy: also offered on the mphc.gov.in card of the same judgment.
      if (typeof e.for === "string" && /^https:\/\/mphc\.gov\.in\//.test(e.for) && !m.has(e.for)) m.set(e.for, e.url);
    }
    hcBackup = m;
  }).catch(() => { hcBackup = new Map(); });
  return hcBackupLoad;
}
const backupOf = item => item.archivePdf || (item.pdf && hcBackup?.get(item.pdf)) || "";
// Since 29-12-2026 eCourts serves High Court PDFs only inside its tar bundles (single PDFs: 403 Access
// Denied). Such a judgment opens from our own copy when we have one; otherwise the card says so.
const ecBlocked = url => String(url || "").startsWith(HC_PDF);
const pdfOf = item => ecBlocked(item.pdf) ? backupOf(item) : (item.pdf || "");
const EC_BLOCKED_NOTE = "eCourts ने 29-12-2026 से High Court की अलग-अलग PDF खोलना बंद कर दिया है; इस फ़ैसले की हमारी copy अभी नहीं है। CNR से आधिकारिक eCourts पर देखें।";
// Our own copies inside tar month bundles (pipeline/pdf_lookup.py): pdfl_<xx>.json.gz says which bundle,
// where and how long; the PDF's bytes are read by an HTTP range and checked against their SHA-256.
const OWN_BUNDLE = /^https:\/\/(github\.com\/sunny1991-co\/court-judgments-app\/releases\/download\/(mp|rj|up)-pdfs-\d{4}|huggingface\.co\/datasets\/ayansh0979\/mp-high-court-judgments\/resolve\/main\/pdfs\/\d{4})\/\d{4}-\d{2}-\d{3}\.tar$/;
function pdflShard(url) {
  let h = 0x811c9dc5;
  for (const b of new TextEncoder().encode(url)) h = Math.imul(h ^ b, 0x01000193) >>> 0;
  return (h & 0xff).toString(16).padStart(2, "0");
}
async function ownCopy(url) {
  if (!url) return null;
  const d = await getJSON("pdfl_" + pdflShard(url) + ".json.gz").catch(() => null);
  const r = d?.schema === 1 && d.rows?.[url];
  const bundle = r && d.bundles?.[r[0]];
  if (!r || !OWN_BUNDLE.test(bundle || "") || !Number.isSafeInteger(r[1]) || !Number.isSafeInteger(r[2]) || r[2] <= 0 || r[2] > 20 * 1024 * 1024 || !/^[0-9a-f]{64}$/.test(r[3] || "")) return null;
  return { bundle, offset: r[1], size: r[2], sha: r[3] };
}
async function ownBytes(c) {
  let bytes;
  if (N.fetchRange) {
    const r = await AI.ncall("fetchRange", c.bundle, c.offset, c.size);
    if (r.error) throw new Error(r.error);
    bytes = Uint8Array.from(atob(r.b64), ch => ch.charCodeAt(0));
  } else if (window.Native) {
    throw new Error("यह PDF खोलने के लिए app का नया संस्करण (APK) डालें।");
  } else {      // browser edition: the Hugging Face copies allow it; GitHub's do not (no CORS)
    const res = await fetch(c.bundle, { headers: { Range: `bytes=${c.offset}-${c.offset + c.size - 1}` } });
    if (res.status !== 206) throw new Error("यह PDF browser में नहीं खुलती; Android app में खोलें।");
    bytes = new Uint8Array(await res.arrayBuffer());
  }
  const sha = [...new Uint8Array(await crypto.subtle.digest("SHA-256", bytes))].map(b => b.toString(16).padStart(2, "0")).join("");
  if (bytes.length !== c.size || sha !== c.sha) throw new Error("PDF की जाँच (SHA-256) नहीं मिली");
  return bytes;
}
async function openOwn(item, mode, btn) {
  const c = await ownCopy(item.pdf);
  if (!c) { alert(EC_BLOCKED_NOTE); return; }
  const old = btn ? btn.textContent : "";
  if (btn) { btn.disabled = true; btn.textContent = "⏳ हमारी copy से ला रहे हैं…"; }
  try {
    const bytes = await ownBytes(c), name = ((item.fileName || item.title || "judgment").replace(/[^A-Za-z0-9._-]+/g, "_").slice(0, 80)) + ".pdf";
    let b64 = "";
    for (let i = 0; i < bytes.length; i += 32768) b64 += String.fromCharCode.apply(null, bytes.subarray(i, i + 32768));
    b64 = btoa(b64);
    if (window.Native && mode === "dl" && N.saveB64) { const r = await AI.ncall("saveB64", name, "application/pdf", b64); alert(r.ok ? "Save: Downloads/Judgments/" + name : "Save नहीं हुआ"); }
    else if (window.Native && N.shareFiles) { await AI.ncall("shareFiles", JSON.stringify([{ name, mime: "application/pdf", b64 }]), "open"); }
    else {
      const u = URL.createObjectURL(new Blob([bytes], { type: "application/pdf" }));
      if (mode === "dl") { const a = document.createElement("a"); a.href = u; a.download = name; a.click(); } else window.open(u, "_blank");
      setTimeout(() => URL.revokeObjectURL(u), 120000);
    }
  } catch (e) { alert("PDF नहीं खुली: " + e.message); }
  finally { if (btn) { btn.disabled = false; btn.textContent = old; } }
}
// After the cards are drawn: blocked eCourts cards whose PDF we hold get their buttons back.
async function markOwnCopies(box) {
  for (const el of box.querySelectorAll(".card[data-blocked]")) {
    const item = results.find(r => r.id === el.dataset.id);
    const c = item && await ownCopy(item.pdf);
    if (!c || !el.isConnected) continue;
    el.removeAttribute("data-blocked");
    const note = el.querySelector(".ec-note");
    // The website can read only the Hugging Face copies (GitHub's downloads do not allow other sites).
    if (!window.Native && !c.bundle.startsWith("https://huggingface.co/")) {
      if (note) note.textContent = "📄 इस फ़ैसले की हमारी copy है — KaagazKit Android app में \"PDF kholo\" से खुलेगी।";
      continue;
    }
    if (note) note.outerHTML = `<button class="btn primary" data-act="own">📄 PDF kholo</button><button class="btn" data-act="own-dl">⬇️ Download</button>`;
  }
}
const hiBackupOf = item => (item.hiPdf && hcBackup?.get(item.hiPdf)) || "";

// --- result rendering ---
function card(item, q) {
  const tags = [item.court, item.date, item.disposal].filter(Boolean).map(t => `<span class="tag">${esc(t)}</span>`).join("") +
    subjectsOf(item).filter(s => s !== "other").slice(0, 2).map(s => `<span class="tag subj-tag">${esc(SUBJECT_NAME[s])}</span>`).join("");
  const star = isSaved(item.id) ? "★ Saved" : "☆ Save";
  const pick = pdfOf(item) ? `<label class="pick"><input type="checkbox" data-pick ${selected.has(item.id) ? "checked" : ""} aria-label="Chuno"></label>` : "";
  return `<article class="card${selected.has(item.id) ? " picked" : ""}" data-id="${esc(item.id)}"${item.pdf && !pdfOf(item) && ecBlocked(item.pdf) ? " data-blocked" : ""}>
    <h3>${pick}${highlight(item.title, q)}</h3>
    <div>${tags}</div>
    ${item.judge ? `<p class="meta">👨‍⚖️ ${highlight(item.judge, q)}</p>` : ""}
    ${item.extra ? `<p class="meta">${highlight(item.extra, q)}</p>` : ""}
    ${item.desc ? `<p class="desc">${highlight(item.desc, q)}</p>` : ""}
    <div class="actions">
      ${item.pdf && !pdfOf(item) ? `<p class="meta ec-note">⚠️ ${esc(EC_BLOCKED_NOTE)}</p>` : ""}
      ${pdfOf(item) ? `<button class="btn primary" data-act="open">📄 PDF kholo</button>
      <button class="btn" data-act="dl">⬇️ Download</button>
      <button class="btn" data-act="saar">📄 पूरी PDF हिंदी में</button>
      <button class="btn" data-act="paid-saar">🔒 सारांश · Paid</button>` : item.hiPdf || item.pdf ? "" : `<span class="meta">PDF uplabdh nahi</span>`}
      ${item.hiPdf ? `<button class="btn" data-act="hipdf">📄 आधिकारिक हिंदी अनुवाद (${esc(item.hiSrc || "MPHC")})</button>` : ""}
      ${backupOf(item) && !ecBlocked(item.pdf) ? `<button class="btn" data-act="archive">⬇️ संग्रहित मूल PDF</button>` : ""}
      ${hiBackupOf(item) ? `<button class="btn" data-act="archive-hi">⬇️ संग्रहित हिंदी PDF</button>` : ""}
      ${item.cnr ? `<button class="btn" data-act="official">✔️ Official check</button>` : ""}
      <button class="btn" data-act="save">${star}</button>
      <button class="btn" data-act="share">↗️</button>
    </div></article>`;
}

// --- bulk select + download (tick the boxes, or "Sab chuno") ---
const selected = new Set();
const BULK_MAX = 1000;
function bulkBar() {
  let bar = $("#bulk");
  const withPdf = results.filter(r => pdfOf(r)).length;
  if (!withPdf) { if (bar) bar.remove(); return; }
  if (!bar) { bar = document.createElement("div"); bar.id = "bulk"; bar.className = "bulkbar"; document.body.appendChild(bar); }
  const n = [...selected].filter(id => results.some(r => r.id === id)).length;
  bar.innerHTML = `<button class="btn" id="ball">☑️ Sab chuno (${withPdf.toLocaleString("en-IN")})</button>
    ${n ? `<button class="btn" id="bnone">✕ Hatao</button><button class="btn primary" id="bdl">⬇️ Download (${n})</button>` : `<span class="meta">Judgment pe ☐ tick karo</span>`}`;
  $("#ball").onclick = () => { results.forEach(r => { if (pdfOf(r)) selected.add(r.id); }); refreshPicks(); };
  const bn = $("#bnone"); if (bn) bn.onclick = () => { selected.clear(); refreshPicks(); };
  const bd = $("#bdl"); if (bd) bd.onclick = () => bulkDownload(bd);
}
function refreshPicks() {
  document.querySelectorAll("#results .card").forEach(c => {
    const on = selected.has(c.dataset.id); c.classList.toggle("picked", on);
    const cb = c.querySelector("[data-pick]"); if (cb) cb.checked = on;
  });
  bulkBar();
}
async function bulkDownload(btn) {
  const items = results.filter(r => pdfOf(r) && selected.has(r.id));
  if (!items.length) return;
  if (items.length > BULK_MAX) { status(`⚠️ Ek baar mein ${BULK_MAX} tak. Abhi ${items.length.toLocaleString("en-IN")} chune hain — search ya saal chhota karo, ya kuch hatao.`); return; }
  const mb = Math.round(items.length * 0.25);
  if (!btn.dataset.sure) { btn.dataset.sure = "1"; btn.textContent = `⚠️ ${items.length} PDF (~${mb} MB) — pakka? Dobara dabao`; setTimeout(() => { delete btn.dataset.sure; bulkBar(); }, 5000); return; }
  btn.disabled = true;
  for (let i = 0; i < items.length; i++) {
    const it = items[i];
    const nm = (it.fileName || it.title).slice(0, 80);
    if (N.downloadQuiet) N.downloadQuiet(pdfOf(it), nm); else N.download(pdfOf(it), nm);
    if (i % 5 === 4 || i === items.length - 1) status(`⬇️ ${i + 1}/${items.length} download queue mein daale — Downloads/Judgments mein aayenge`);
    await new Promise(r => setTimeout(r, 350));
  }
  status(`✅ ${items.length} PDF download shuru — notification mein progress dikhega. Folder: Downloads/Judgments`);
  selected.clear(); refreshPicks();
}

// subject chips: filter the current search results by vishay (no new download)
let baseResults = [], subjectOn = "", lastQ = "";
function subjectBar() {
  if (!baseResults.length) return "";
  const n = {};
  baseResults.forEach(r => subjectsOf(r).forEach(s => { n[s] = (n[s] || 0) + 1; }));
  const keys = Object.keys(n).sort((a, b) => n[b] - n[a]);
  if (keys.length < 2 && !subjectOn) return "";
  return `<div class="subjects"><span class="hint">📚 Vishay:</span>` +
    `<button class="subj${subjectOn ? "" : " on"}" data-subj="">Sab ${baseResults.length.toLocaleString("en-IN")}</button>` +
    keys.map(k => `<button class="subj${subjectOn === k ? " on" : ""}" data-subj="${k}">${SUBJECT_NAME[k]} ${n[k].toLocaleString("en-IN")}</button>`).join("") + `</div>`;
}
function setSubject(k) {
  subjectOn = k;
  results = k ? baseResults.filter(r => subjectsOf(r).includes(k)) : baseResults.slice();
  shown = PAGE;
  render(lastQ, true);
}

function render(q, keepSubject) {
  if (!keepSubject) { baseResults = results.slice(); subjectOn = ""; lastQ = q || ""; }
  const box = $("#results");
  setTimeout(bulkBar, 0);
  // Cards show our own copy of blocked eCourts PDFs: draw again once the list of copies has arrived.
  if (!hcBackup && results.some(r => ecBlocked(r.pdf))) loadHcBackup().then(() => { if (box.isConnected && hcBackup) render(q, true); });
  if (!results.length) { box.innerHTML = subjectBar() + `<p class="empty">Kuch nahi mila. Doosre shabd ya saal try karo.</p>`; box.querySelectorAll("[data-subj]").forEach(b => b.onclick = () => setSubject(b.dataset.subj)); return; }
  box.innerHTML = subjectBar() + results.slice(0, shown).map(r => card(r, q)).join("") +
    (shown < results.length ? `<button class="btn more" id="more">Aur dikhao (${results.length - shown} baaki)</button>` : "");
  const more = $("#more");
  if (more) more.onclick = () => { shown += PAGE; render(q, true); };
  markOwnCopies(box);
  box.querySelectorAll("[data-subj]").forEach(b => b.onclick = () => setSubject(b.dataset.subj));
}

$("#view").addEventListener("change", e => {
  if (!e.target.matches("[data-pick]")) return;
  const id = e.target.closest(".card").dataset.id;
  if (e.target.checked) selected.add(id); else selected.delete(id);
  e.target.closest(".card").classList.toggle("picked", e.target.checked);
  bulkBar();
});

$("#view").addEventListener("click", e => {
  const tr=e.target.closest("button[data-pdf-translate]");
  if(tr){openPdfTranslation(tr.dataset.pdfTranslate,tr.dataset.pdfTitle||"PDF",tr.dataset.pdfBackup||"",tr);return;}
  const b = e.target.closest("button[data-act]");
  if (!b) return;
  const id = b.closest(".card").dataset.id;
  const item = results.find(r => r.id === id) || saved().find(r => r.id === id);
  if (!item) return;
  const act = b.dataset.act;
  if (act === "own" || act === "own-dl") { openOwn(item, act === "own" ? "open" : "dl", b); return; }
  if ((act === "open" || act === "dl" || act === "saar") && !pdfOf(item)) { alert(EC_BLOCKED_NOTE); return; }
  if (act === "open") N.openPdf(pdfOf(item));
  if (act === "hipdf" && item.hiPdf) N.openPdf(item.hiPdf);
  if (act === "dl") N.download(pdfOf(item), (item.fileName || item.title).slice(0, 80));
  if (act === "archive" && backupOf(item)) N.download(backupOf(item), (item.fileName || item.title).slice(0, 80));
  if (act === "archive-hi" && hiBackupOf(item)) N.download(hiBackupOf(item), ((item.fileName || item.title) + "_hindi").slice(0, 80));
  if (act === "official") {
    // Cross-check on the court's own site: CNR is copied, the official search page opens.
    const url = item.id.startsWith("sc:") ? "https://www.sci.gov.in/judgements-case-no/"
      : "https://services.ecourts.gov.in/ecourtindia_v6/";
    if (N.openOfficial) N.openOfficial(url, item.cnr);
  }
  if (act === "saar") openPdfTranslation(pdfOf(item),item.title,backupOf(item),b);
  if (act === "paid-saar") alert("PDF सारांश — Paid Subscription (पेड सदस्यता)। अभी उपलब्ध नहीं है।");
  if (act === "share") N.share(`${item.title}\n${item.court} · ${item.date}\n${pdfOf(item)}`);
  if (act === "save") { toggleSave(item); b.textContent = isSaved(item.id) ? "★ Saved" : "☆ Save"; }
});

// --- Supreme Court ---
function scItem(r) {
  const [title, pet, res, judge, cit, caseId, cnr, date, disp, desc, path, year] = r;
  return {
    id: "sc:" + (cnr || path), court: "Supreme Court", title: title || `${pet} vs ${res}`,
    date, disposal: disp, judge, desc,
    extra: [caseId, cit, cnr].filter(Boolean).join(" · "),
    cnr: cnr || "",
    pdf: path ? `${SC_PDF}year=${year}/english/${path}_EN.pdf` : "",
    fileName: `SC_${date}_${(caseId || cnr || path).replace(/\s+/g, "")}`,
    text: norm([title, pet, res, judge, cit, caseId, cnr, desc, disp].join(" ")),
  };
}

// Journal search uses only the source's citation metadata, never citations inferred from summaries.
function journalCitations(raw) {
  const s=String(raw||"").toUpperCase().replace(/\b([A-Z])\.(?=[A-Z])/g,"$1").replace(/\./g," ").replace(/\s+/g," ");
  const patterns=[
    ["AIR",/\bAIR\s+((?:19|20)\d{2})\s+([A-Z]{2,15}(?:\s+[A-Z]{2,15})?)\s+(\d+)\b/g],
    ["SCC",/\b((?:19|20)\d{2})[\s)\]]+(\d+)\s+SCC\s+(\d+)\b/g],
    ["SCR",/\b((?:19|20)\d{2})[\s)\]]+(\d+)\s+SCR\s+(\d+)\b/g],
    ["CRILJ",/\b((?:19|20)\d{2})[\s)\]]+CRI(?:MINAL)?\s*L(?:AW)?\s*J(?:OURNAL)?\s+(\d+)\b/g],
    ["NEUTRAL",/\b((?:19|20)\d{2})\s+(INSC|IN[A-Z]{2,10})\s+(\d+)\b/g],
    ["NEUTRAL",/\b((?:19|20)\d{2}):([A-Z]{2,12}(?:-[A-Z]{2,12})?):(\d+)\b/g],
  ];
  const out=[];
  for(const [journal,re] of patterns) for(const m of s.matchAll(re)) {
    const citation=m[0].trim(), year=+m[1], page=m[m.length-1];
    if(!out.some(x=>x.journal===journal&&x.citation===citation)) out.push({journal,year,page,citation});
  }
  return out;
}
function journalMatches(raw,journal,year,page) {
  return journalCitations(raw).filter(x=>(!journal||x.journal===journal)&&(!year||x.year===+year)&&(!page||x.page===String(page)));
}
function parallelScrKey(raw) {
  const s=String(raw||"").toUpperCase().replace(/S\.C\.R\./g,"SCR").replace(/\s+/g," ").trim();
  const m=s.match(/^[\[(]?((?:19|20)\d{2})[\]) ]*\s*(?:\(\s*(\d{1,2})\s*\)|(\d{1,2})\s+)?\s*SCR\s+(\d{1,5})$/);
  return m&&+m[4]>0?[+m[1],+(m[2]||m[3]||0),+m[4]].join(":"):"";
}
// SCC/AIR numbers printed beside the SCR number in the Supreme Court Reports' own lists of cases cited
// (pipeline/scr_parallel.py): shown only where at least two judgments print the same pairing.
function scrParallel(row, data, sp) {
  const ci=data.cols.indexOf("citation"),pi=data.cols.indexOf("path"),yi=data.cols.indexOf("year");
  if(ci<0||pi<0||yi<0||!row[pi]||!row[yi])return [];
  const entry=sp?.entries?.[String(row[yi])+":"+String(row[pi])];
  const key=parallelScrKey(row[ci]);
  if(!key||key!==parallelScrKey(entry?.scr)||!Array.isArray(entry?.citations))return [];
  return entry.citations.filter(x=>["AIR","SCC"].includes(x.journal)&&Number.isInteger(x.support)&&x.support>=2&&
    journalMatches(x.citation,x.journal,0,"").length===1);
}
function scrConflicts(row, data, sp) {
  const pi=data.cols.indexOf("path"),yi=data.cols.indexOf("year"),ci=data.cols.indexOf("citation");
  const entry=pi<0||yi<0?null:sp?.entries?.[String(row[yi])+":"+String(row[pi])];
  if(!entry||parallelScrKey(row[ci])!==parallelScrKey(entry.scr)||!Array.isArray(entry.conflicts))return [];
  return entry.conflicts.filter(x=>["AIR","SCC"].includes(x.journal)&&x.support>=2&&journalMatches(x.citation,x.journal,0,"").length===1&&journalMatches(x.library,x.journal,0,"").length===1);
}
function officialParallel(row, data, parallel) {
  const ci=data.cols.indexOf("citation"),pi=data.cols.indexOf("path"),yi=data.cols.indexOf("year");
  if(ci<0||pi<0||yi<0||!row[pi]||!row[yi])return [];
  const entry=parallel?.entries?.[String(row[yi])+":"+String(row[pi])];
  const key=parallelScrKey(row[ci]);
  if(!key||key!==parallelScrKey(entry?.scr)||!Array.isArray(entry?.citations))return [];
  return entry.citations.filter(x=>["AIR","SCC"].includes(x.journal)&&Number.isInteger(x.page)&&x.page>0&&
    /^https:\/\/thc\.nic\.in\/library\/(?:AIR%20to%20SCR%20and%20other%20%28Link%20No\.2%20of%205%29|SCC%20to%20SCR%20and%20Other%20%28Link%20No\.3%20of5%29)\.pdf$/.test(x.source||"")&&
    journalMatches(x.citation,x.journal,0,"").length===1);
}
// Small independent pilot: citations transcribed from the official MPHC first-page headers.
// Not joined to bulk records; only source links, not locally archived PDF bytes.
function mpOfficialCitationRows(court, label, journal, year, page) {
  if(!court || !/madhya\s+pradesh/i.test(court.name||"")) return [];
  const rows=[
  [
    "2024:MPHC-IND:23551",
    "WP 6068/2024",
    "2024-08-16",
    "https://mphc.gov.in/upload/indore/MPHCIND/2024/WP/6068/WP_6068_2024_FinalOrder_16-08-2024_digi.pdf"
  ],
  [
    "2025:MPHC-IND:14895",
    "WA 703/2024",
    "2025-06-23",
    "https://mphc.gov.in/upload/indore/MPHCIND/2024/WA/703/WA_703_2024_FinalOrder_23-06-2025_digi.pdf"
  ],
  [
    "2024:MPHC-IND:31813",
    "MCRC 39742/2023",
    "2024-11-12",
    "https://mphc.gov.in/upload/indore/MPHCIND/2023/MCRC/39742/MCRC_39742_2023_FinalOrder_12-11-2024.pdf"
  ],
  [
    "2025:MPHC-IND:9783",
    "WP 9022/2025",
    "2025-04-09",
    "https://mphc.gov.in/upload/indore/MPHCIND/2025/WP/9022/WP_9022_2025_FinalOrder_09-04-2025.pdf"
  ],
  [
    "2025:MPHC-IND:11909",
    "WP 14860/2025",
    "2025-05-05",
    "https://mphc.gov.in/upload/indore/MPHCIND/2025/WP/14860/WP_14860_2025_FinalOrder_05-05-2025_digi.pdf"
  ]
];
  return rows.filter(([citation, title, date])=>String(label)===date.slice(0,4) &&
    journalMatches(citation,journal,year,page).length===1);
}
async function showJournal() {
  loadHcBackup();
  $("#view").innerHTML=$("#tpl-journal").innerHTML;
  const root=$("#results"), court=$("#jcourt"), shard=$("#jshard"), go=$("#jgo");
  let m;
  try {m=await getManifest();} catch(_) {if(root.isConnected)status("डेटा सूची नहीं मिली।");return;}
  if(!root.isConnected)return;
  court.innerHTML='<option value="sc">Supreme Court</option>'+m.hc.map((c,i)=>'<option value="'+i+'">'+esc(c.name)+'</option>').join("");
  const fill=()=>{
    const c=court.value==="sc"?null:m.hc[+court.value];
    shard.hidden=!c;
    shard.innerHTML=c?c.shards.map((s,i)=>'<option value="'+i+'">'+esc(s.label)+' — निर्णय वर्ष</option>').join(""):"";
  };
  court.onchange=fill;fill();
  go.onclick=async()=>{
    const j=$("#jjournal").value,y=$("#jyear").value.trim(),p=$("#jpage").value.trim(),q=$("#jq").value.trim();
    if((y&&!/^(19|20)\d{2}$/.test(y))||(p&&!/^\d+$/.test(p))){status("सही Citation वर्ष और पृष्ठ/क्रमांक लिखें।");return;}
    if(j==="ILRA"){go.disabled=true;try{await showIlr(root,y,p,q);}finally{go.disabled=false;}return;}
    if(j==="PATRIKA"||j==="PATRIKA_UP"){go.disabled=true;try{await showPatrika(root,y,p,q,j==="PATRIKA_UP"?"up":"mp");}finally{go.disabled=false;}return;}
    const c=court.value==="sc"?null:m.hc[+court.value], files=c?c.shards[+shard.value]?.files||[]:[m.sc.file];
    if(!files.length){status("इस न्यायालय का डेटा उपलब्ध नहीं।");return;}
    const matches=[], seen=new Set(), ok=q?matcher(q):()=>true;
    const archivePromise=getJSON("journal_pdf_archive.json").catch(()=>null);
    const parallelPromise=c?Promise.resolve(null):getJSON("journal_parallel.json").catch(()=>null);
    const scrPromise=c?Promise.resolve(null):getJSON("scr_parallel.json").catch(()=>null);
    let metadataRows=0, loaded=0;
    go.disabled=true;court.disabled=true;shard.disabled=true;root.innerHTML="";results=[];selected.clear();
    try {
      const parallel=await parallelPromise, sp=await scrPromise;
      for(const file of files){
        if(!root.isConnected)return;
        busy("Citation खोज: "+(loaded+1)+"/"+files.length);
        const data=await fillHcCitations(c,await getJSON(file));
        if(!root.isConnected)return;
        const ci=data.cols.indexOf("citation");
        if(ci>=0)for(const r of data.rows){
          if(r[ci])metadataRows++;
          const own=journalMatches(r[ci],j,y,p);
          const official=c?[]:officialParallel(r,data,parallel);
          const differ=c?[]:scrConflicts(r,data,sp);
          // A library number that the SCR lists contradict is shown only inside the warning below.
          const equivalent=official.filter(x=>journalMatches(x.citation,j,y,p).length&&!differ.some(d=>d.journal===x.journal));
          const printed=c?[]:scrParallel(r,data,sp).filter(x=>journalMatches(x.citation,j,y,p).length&&!official.some(o=>o.journal===x.journal));
          const differHit=differ.filter(x=>journalMatches(x.citation,j,y,p).length||journalMatches(x.library,j,y,p).length);
          if(!own.length&&!equivalent.length&&!printed.length&&!differHit.length)continue;
          const it=c?hcItem(r,c):scItem(r);if(!ok(it))continue;
          if(seen.has(it.id))continue;seen.add(it.id);
          it.extra=[it.extra,own.length?"स्रोत Citation: "+own.map(x=>x.citation).join("; "):"",equivalent.length?"न्यायालय पुस्तकालय के समकक्ष Citation: "+equivalent.map(x=>x.citation+" (तालिका PDF पृष्ठ "+x.page+")").join("; "):"",printed.length?"SCR में छपा समकक्ष Citation: "+printed.map(x=>x.citation+" ("+x.support+" फ़ैसलों की सूची में)").join("; "):"",differ.length?"⚠️ स्रोतों में अंतर — न्यायालय पुस्तकालय तालिका: "+differ.map(x=>x.library+"; SCR की सूचियाँ: "+x.citation+" ("+x.support+" फ़ैसले)").join(" · ")+" — मूल रिपोर्ट से जाँचें":""].filter(Boolean).join(" · ");
          matches.push(it);
        }
        loaded++;
        if(c)delete cache[file];
      }
      if(!root.isConnected)return;
      let officialCount=0;
      if(isMPHC(c)&&(!j||j==="NEUTRAL")){
        const label=c.shards[+shard.value]?.label, years=/^\d{4}$/.test(label)?[+label]:[];
        if(y&&!years.includes(+y)&&/^\d{4}$/.test(y))years.push(+y);
        busy("MP हाई कोर्ट Neutral Citation (mphc.gov.in) खोज…");
        const official=await mphcItems(c,years,(it,a)=>!!a.citation&&journalMatches(a.citation,"NEUTRAL",y,p).length>0&&ok(it));
        if(!root.isConnected)return;
        for(const it of official){if(matches.some(x=>x.id===it.id))continue;matches.push(it);officialCount++;}
      }
      for(const [citation,title,date,pdf] of officialCount?[]:mpOfficialCitationRows(c,c?.shards[+shard.value]?.label,j,y,p)){
        const it={id:"mp-official:"+citation,court:c.name,title,date,disposal:"",judge:"",desc:"",
          extra:"आधिकारिक MPHC PDF से Citation: "+citation+" · स्वतंत्र प्रारंभिक संग्रह",cnr:"",
          pdf,fileName:citation.replace(/:/g,"_"),text:norm([title,citation].join(" "))};
        if(!ok(it)||matches.some(x=>String(x.extra||"").includes(citation)))continue;
        matches.push(it);officialCount++;
      }
      const archive=await archivePromise;
      if(!root.isConnected)return;
      for(const it of matches){
        let source="";
        try{source=new URL(it.pdf).href;}catch(_){}
        const entry=archive?.entries?.[source];
        if(entry && /^https:\/\/github\.com\/sunny1991-co\/court-judgments-app\/releases\/download\/journal-pdfs-[0-9a-f]{2}\/[0-9a-f]{64}\.pdf$/.test(entry.url||""))it.archivePdf=entry.url;
      }
      results=matches.sort((a,b)=>String(b.date).localeCompare(String(a.date)));shown=PAGE;

      status(results.length.toLocaleString("en-IN")+" फैसले · "+metadataRows.toLocaleString("en-IN")+" मुख्य संग्रह रिकॉर्ड में स्रोत Citation उपलब्ध। "+officialCount+" अलग आधिकारिक MPHC संदर्भ। "+matches.filter(it=>it.archivePdf).length+" संग्रहित PDF। "+(!metadataRows?"मुख्य संग्रह में Citation metadata नहीं है। ":"")+"पूर्ण Journal कवरेज नहीं; मूल निर्णय से पुष्टि करें।");
      render(q);
    }catch(_){if(root.isConnected)status("खोज पूरी नहीं हुई; इंटरनेट जाँचकर फिर खोजें।");}
    finally{if(root.isConnected){go.disabled=false;court.disabled=false;shard.disabled=false;}}
  };
}

// ILR (Allahabad Series): index of the High Court's own monthly law report, read from each official issue.
// Only what the issue prints (title, page, date, bench, judges, case number, citation); the PDF stays on the court's site.
const ILR_PDF=/^https:\/\/www\.allahabadhighcourt\.in\/ILR\/ilr-(?:19|20)\d{2}\/[A-Za-z0-9_-]+\.pdf$/;
const ILR_HINDI_PDF=/^https:\/\/www2\.allahabadhighcourt\.in\/ilr\/pdf\/ilr_hindi\/[A-Za-z0-9_-]+\.pdf$/;
const ILR_BACKUP=/^https:\/\/github\.com\/sunny1991-co\/court-judgments-app\/releases\/download\/ilr-pdfs\/[0-9a-f]{64}\.pdf$/;
function ilrBackup(iss){return ILR_BACKUP.test(iss.backup||"")&&iss.backup.slice(-68,-4)===iss.sha256?iss.backup:"";}
const HI_MONTHS=["जनवरी","फ़रवरी","मार्च","अप्रैल","मई","जून","जुलाई","अगस्त","सितंबर","अक्टूबर","नवंबर","दिसंबर"];
function ilrIssueName(iss){return (iss.month?HI_MONTHS[iss.month-1]+" ":(iss.label?iss.label+" ":""))+iss.year;}
function ilrItems(data){
  const out=[];
  for(const iss of Object.values(data?.issues||{})){
    if(iss.lang!=="en"||!ILR_PDF.test(iss.url||""))continue;
    for(const e of iss.entries||[]){
      if(!e.title||!Number.isInteger(e.page)||!Number.isInteger(e.pdf_page))continue;
      const judges=(e.judges||[]).join(", ");
      out.push({e,iss,year:iss.year,month:iss.month||0,text:norm([e.title,e.case_no,judges,e.date,e.bench,e.citation].join(" "))});
    }
  }
  return out.sort((a,b)=>b.year-a.year||b.month-a.month||a.e.page-b.e.page);
}
async function showIlr(root,y,p,q,opt={}){
  if(!opt.quiet)busy("ILR (इलाहाबाद) सूचकांक खोल रहे हैं…");
  let data;
  try{data=await getJSON("ilr_allahabad.json");}catch(_){if(root.isConnected)status("ILR सूचकांक नहीं मिला; इंटरनेट जाँचकर फिर खोजें।");return;}
  if(!root.isConnected)return;
  const all=ilrItems(data), ok=q?matcher(q):()=>true;
  const hits=all.filter(x=>(!y||x.year===+y)&&(!p||x.e.page===+p)&&ok(x));
  const issues=Object.values(data.issues||{}), english=issues.filter(x=>x.lang==="en"&&ILR_PDF.test(x.url||""));
  const hindi=issues.filter(x=>x.lang==="hi"&&ILR_HINDI_PDF.test(x.url||"")&&(!y||x.year===+y)).sort((a,b)=>b.year-a.year||(b.month||0)-(a.month||0));
  const shown=hits.slice(0,opt.limit||150);
  if(!opt.quiet)status(hits.length.toLocaleString("en-IN")+" फैसले मिले · ILR (इलाहाबाद) सूचकांक में कुल "+all.length.toLocaleString("en-IN")+" फैसले, "+english.length+" अंग्रेज़ी अंक · स्रोत: इलाहाबाद हाई कोर्ट"+(hits.length>shown.length?" · पहले "+shown.length+" दिखाए":"")+"। मूल PDF से पुष्टि करें।");
  root.innerHTML=shown.map(({e,iss})=>{
    const url=iss.url+"#page="+e.pdf_page;
    const meta=["ILR इलाहाबाद · "+ilrIssueName(iss)+" अंक · पृष्ठ "+e.page,e.date?"निर्णय: "+e.date:"",e.bench||""].filter(Boolean).join(" · ");
    return '<article class="card"><b>'+esc(e.title)+'</b><p class="hint">'+esc(meta)+'</p>'+
      (e.citation?'<p class="hint">छपा Citation: <b>'+esc(e.citation)+'</b></p>':'')+
      (e.case_no?'<p class="hint">'+esc(e.case_no)+'</p>':'')+
      ((e.judges||[]).length?'<p class="hint">'+esc(e.judges.join(", "))+'</p>':'')+
      '<a class="btn" href="'+esc(url)+'" target="_blank" rel="noopener">मूल ILR PDF (PDF पृष्ठ '+e.pdf_page+') ↗</a>'+
      (ilrBackup(iss)?' <a class="btn" href="'+esc(ilrBackup(iss)+"#page="+e.pdf_page)+'" target="_blank" rel="noopener">बैकअप PDF ↗</a>':'')+'</article>';
  }).join("")+(hindi.length&&!opt.quiet?'<article class="card"><b>ILR इलाहाबाद — हिंदी अंक</b><p class="hint">पूरे अंक की मूल PDF (हिंदी अंकों में अलग-अलग फैसलों की सूची नहीं बनाई गई)। "बैकअप" हमारी रखी हुई वही PDF है, कोर्ट की site बंद हो तब काम आती है।</p>'+
    hindi.map(x=>'<a class="btn" href="'+esc(x.url)+'" target="_blank" rel="noopener">'+esc(ilrIssueName(x))+' ↗</a>'+
      (ilrBackup(x)?' <a class="btn" href="'+esc(ilrBackup(x))+'" target="_blank" rel="noopener">'+esc(ilrIssueName(x))+' बैकअप ↗</a>':'')).join(" ")+'</article>':"");
  return hits.length;
}

// KaagazKit फ़ैसला पत्रिका (MP): the High Court's own AFR judgments with the laws, sections and citations
// each judgment prints, read from its PDF by fixed rules (pipeline/mp_patrika.py). No summaries.
const PATRIKA_PDF=/^https:\/\/mphc\.gov\.in\/(?:storage\/upload|upload)\/[^?#\s]+\.pdf$/;
const PATRIKA_BACKUP=/^https:\/\/github\.com\/sunny1991-co\/court-judgments-app\/releases\/download\/journal-pdfs-[0-9a-f]{2}\/[0-9a-f]{64}\.pdf$/;
// UP: Allahabad High Court judgments carrying the court's "A.F.R." mark (eCourts open-data PDFs).
const PATRIKA_UP_PDF=/^https:\/\/indian-high-court-judgments\.s3\.ap-south-1\.amazonaws\.com\/data\/pdf\/year=20\d{2}\/court=9_13\/bench=(cisdb_16012018|cishclko)\/[A-Za-z0-9_.-]+\.pdf$/;
const PATRIKA={mp:{file:"mp_patrika.json.gz",pdf:PATRIKA_PDF,court:"MP हाई कोर्ट (AFR)",src:"MP हाई कोर्ट"},
  up:{file:"up_patrika.json.gz",pdf:PATRIKA_UP_PDF,court:"इलाहाबाद हाई कोर्ट (A.F.R.)",src:"eCourts"}};
// What a court said of a cited judgment, in its own words (pipeline.mp_patrika.treatments).
const TREAT_LABEL={overruled:"Overruled (पलटा गया)",not_good_law:"Not good law (अब मान्य कानून नहीं)",per_incuriam:"Per incuriam"};
function patrikaTreat(r){return (Array.isArray(r.treat)?r.treat:[]).filter(t=>Array.isArray(t)&&typeof t[0]==="string"&&TREAT_LABEL[t[1]]&&typeof t[2]==="string");}
function patrikaItems(data,kind="mp"){
  const c=data?.cols||[], at=k=>c.indexOf(k);
  if(data?.schema!==1||at("citation")!==0||at("cites")<0)return [];
  const cited={};
  const rows=(data.rows||[]).map(r=>Object.fromEntries(c.map((k,i)=>[k,r[i]]))).filter(r=>PATRIKA[kind].pdf.test(r.pdf||""));
  for(const r of rows)for(const x of r.cites||[])cited[x]=(cited[x]||0)+1;
  // Later judgments in this patrika that say a judgment is overruled / not good law / per incuriam.
  const said={};
  for(const r of rows)for(const t of patrikaTreat(r))(said[patrikaCite(t[0])||t[0]]??=[]).push({by:r,kind:t[1],words:t[2],cite:t[0]});
  return rows.map(r=>{
    const acts=(r.acts||[]).filter(a=>Array.isArray(a)&&typeof a[0]==="string");
    const actText=acts.map(([n,s])=>(s||[]).map(x=>n+" "+x+" section "+x+" article "+x).join(" ")+" "+n).join(" ");
    const treat=patrikaTreat(r), later=r.citation?(said[patrikaCite(r.citation)||r.citation]||[]):[];
    return {r,acts,treat,later,said,citedBy:r.citation?cited[r.citation]||0:0,year:+String(r.date).slice(0,4),
      text:norm([r.citation,r.case,r.title,r.bench,r.date,r.pet,r.res,r.judge,r.pet_adv,r.res_adv,actText,(r.cites||[]).join(" "),
        treat.map(t=>t[1].replace("_"," ")+" "+t[1]).join(" ")].join(" "))};
  });
}
function patrikaCite(q){
  const s=String(q||"").toUpperCase().replace(/\s+/g,"");
  return /^(\((19|20)\d{2}\)\d{1,3}SCC\d{1,4}|(19|20)\d{2}SCCONLINE(SC|MP)\d{1,6}|AIR(19|20)\d{2}(SC|MP)\d{1,5}|(19|20)\d{2}:MPHC-(JBP|IND|GWL):\d{1,7}|(19|20)\d{2}:AHC(-LKO)?:\d{1,7}(-DB)?|(19|20)\d{2}INSC\d{1,5}|\((19|20)\d{2}\)\d{1,2}SCR\d{1,4}|(19|20)\d{2}\(\d\)MPLJ\d{1,4})$/.test(s)?s:"";
}
async function showPatrika(root,y,p,q,kind="mp",opt={}){
  if(!opt.quiet)busy("फ़ैसला पत्रिका खोल रहे हैं…");
  const K=PATRIKA[kind];
  let data;
  try{data=await getJSON(K.file);}catch(_){if(root.isConnected)status("पत्रिका नहीं मिली; इंटरनेट जाँचकर फिर खोजें।");return;}
  if(!root.isConnected)return;
  const all=patrikaItems(data,kind), cq=patrikaCite(q);
  // A citation typed whole, e.g. "(2017) 9 SCC 1": only judgments that cite exactly that (or are that) one.
  const qq=q.replace(/धारा|दफ़ा|दफा/g," section ").replace(/अनुच्छेद/g," article ").trim();
  const ok=cq?(x=>patrikaCite(x.r.citation)===cq||(x.r.cites||[]).some(c=>patrikaCite(c)===cq)):qq?matcher(qq):()=>true;
  const hits=all.filter(x=>(!y||x.year===+y||String(x.r.citation).startsWith(y+":"))&&(!p||String(x.r.citation).endsWith(":"+p))&&ok(x));
  const shown=hits.slice(0,opt.limit||150);
  // A citation searched whole: first, what the judgments of this patrika say of it, in their own words.
  // One entry per judgment and sentence: eCourts can hold two PDFs of one judgment.
  const once=a=>{const seen=new Set();return a.filter(t=>{const k=(t.by.citation||t.by.title||t.by.case||"")+"|"+t.words;return !seen.has(k)&&seen.add(k);});};
  const about=cq&&all.length?once(all[0].said[cq]||[]):[];
  const word=(t,by)=>'<p class="hint">⚠️ <b>'+esc(TREAT_LABEL[t.kind]||t.kind)+'</b> — '+esc(by)+' में लिखा है: “'+esc(t.words)+'”</p>';
  const aboutHtml=about.length?'<article class="card"><b>'+esc(q)+' के बारे में पत्रिका के फ़ैसलों में</b>'+
    about.slice(0,20).map(t=>word(t,[t.by.citation,t.by.date].filter(Boolean).join(", ")||"एक फ़ैसले")).join("")+
    '<p class="hint">ये अदालत के अपने शब्द हैं; किस फ़ैसले के बारे में कहा गया, वाक्य पढ़कर और मूल PDF से पुष्टि करें।</p></article>':"";
  if(!opt.quiet)status(hits.length.toLocaleString("en-IN")+" फैसले मिले · पत्रिका में कुल "+all.length.toLocaleString("en-IN")+" फैसले ("+K.court+(data.pending?"; "+Number(data.pending).toLocaleString("en-IN")+" और जुड़ रहे हैं":"")+")"+(hits.length>shown.length?" · पहले "+shown.length+" दिखाए":"")+"। कानून और हवाले फ़ैसले के text से नियमों द्वारा निकाले गए हैं — मूल PDF से पुष्टि करें।");
  root.innerHTML=aboutHtml+shown.map(({r,acts,treat,later,citedBy})=>{
    const meta=["KaagazKit फ़ैसला पत्रिका · "+K.court,r.bench?r.bench+" पीठ":"",r.date?"निर्णय: "+r.date:""].filter(Boolean).join(" · ");
    const law=acts.map(([n,sec])=>'<span class="tag">'+esc(n)+(sec&&sec.length?" — "+esc(sec.join(", ")):"")+'</span>').join(" ");
    const cit=(r.cites||[]).slice(0,25);
    return '<article class="card"><b>'+esc([r.pet,r.res].filter(Boolean).join(" Vs. ")||r.title||r.case)+'</b><p class="hint">'+esc(meta)+'</p>'+
      (r.citation?'<p class="hint">Neutral Citation: <b>'+esc(r.citation)+'</b>'+(citedBy?' · पत्रिका के '+citedBy+' अन्य फ़ैसलों में उल्लेख':'')+'</p>':'')+
      (r.case?'<p class="hint">'+esc(r.case)+'</p>':'')+(r.judge?'<p class="hint">'+esc(r.judge)+'</p>':'')+
      ((r.pet_adv||r.res_adv)?'<p class="hint">अधिवक्ता: '+esc([r.pet_adv,r.res_adv].filter(Boolean).join(" / "))+'</p>':'')+
      (law?'<p class="hint">फ़ैसले में उल्लेखित कानून:</p><div>'+law+'</div>':'')+
      (cit.length?'<p class="hint">फ़ैसले में उद्धृत: '+esc(cit.join("; "))+((r.cites||[]).length>cit.length?" …":"")+'</p>':'')+
      once(later).slice(0,5).map(t=>word(t,"बाद के फ़ैसले "+([t.by.citation,t.by.date].filter(Boolean).join(", ")))).join("")+
      (treat.length?'<p class="hint">इस फ़ैसले में अदालत ने इन हवालों के बारे में लिखा:</p>'+treat.slice(0,8).map(t=>'<p class="hint">• <b>'+esc(t[0])+'</b> — '+esc(TREAT_LABEL[t[1]])+': “'+esc(t[2])+'”</p>').join(""):'')+
      (ecBlocked(r.pdf)?(PATRIKA_BACKUP.test(r.backup||"")?'':'<p class="hint">⚠️ '+esc(EC_BLOCKED_NOTE)+'</p>'):'<a class="btn" href="'+esc(r.pdf)+'" target="_blank" rel="noopener">मूल PDF ('+esc(K.src)+') ↗</a>')+
      (PATRIKA_BACKUP.test(r.backup||"")?' <a class="btn'+(ecBlocked(r.pdf)?' primary':'')+'" href="'+esc(r.backup)+'" target="_blank" rel="noopener">'+(ecBlocked(r.pdf)?'📄 PDF खोलें (हमारी copy)':'बैकअप PDF')+' ↗</a>':'')+'</article>';
  }).join("");
  return hits.length;
}

async function showSC() {
  $("#view").innerHTML = $("#tpl-sc").innerHTML;
  const m = await getManifest().catch(() => null);
  if (!$("#from") || !$("#to")) return;
  const [y0, y1] = (m && m.sc && m.sc.years.length) ? m.sc.years : [1950, new Date().getFullYear()];
  const opts = (sel) => { for (let y = y1; y >= y0; y--) sel.insertAdjacentHTML("beforeend", `<option>${y}</option>`); };
  const from = $("#from"), to = $("#to");
  from.insertAdjacentHTML("beforeend", `<option value="${y0}">Se: ${y0}</option>`); opts(from);
  to.insertAdjacentHTML("beforeend", `<option value="${y1}">Tak: ${y1}</option>`); opts(to);
  if (m) status(`Supreme Court: ${m.sc.count.toLocaleString("en-IN")} judgments · data ${m.updated_utc.slice(0, 10)}`);
  let scMode = "name";
  document.querySelectorAll(".modes button").forEach(bt => bt.onclick = () => {
    scMode = bt.dataset.mode;
    document.querySelectorAll(".modes button").forEach(x => x.classList.toggle("on", x === bt));
    document.querySelectorAll("[data-show]").forEach(e => { e.hidden = e.dataset.show !== scMode; });
    $("#q").placeholder = scMode === "cnr" ? "CNR number (jaise SCIN010012342020)" : scMode === "date" ? "Naam / vishay (khaali chhodo to us tareekh ke sab)" : "पक्षकार / केस नंबर / विषय (धारा के लिए ऊपर का बटन)";
  });
  const run = async () => {
    const q = $("#q").value.trim();
    if(scMode==="name" && judgmentSectionInput(q)){openJudgmentSection(q,"sc");return;}
    busy("Supreme Court data khul raha hai… (pehli baar thoda time)");
    let data;
    try { data = await getJSON(m ? m.sc.file : "sc.json.gz"); } catch (e) { status("❌ Data download nahi hua. Internet check karo."); return; }
    if (!data.items) data.items = data.rows.map(scItem);
    let a = Math.min(+from.value, +to.value), b = Math.max(+from.value, +to.value);
    let d1 = "", d2 = "";
    if (scMode === "date") {
      d1 = $("#d1").value; d2 = $("#d2").value || d1;
      if (!d1) { status("📅 Pehle 'Se' tareekh chuno"); return; }
      if (d2 < d1) [d1, d2] = [d2, d1];
      a = +d1.slice(0, 4); b = +d2.slice(0, 4);
    }
    if (scMode === "cnr") {
      if (!cnrOf(q)) { status("🆔 Sahi CNR likho: 4 akshar + 12 ank (jaise SCIN010012342020)"); return; }
      a = 0; b = 9999;
    }
    const ok = q ? matcher(q) : () => true;
    results = data.items.filter(it => { const y = +it.date.slice(0, 4); return y >= a && y <= b && inDates(it, d1, d2) && ok(it); });
    shown = PAGE;
    status(`${results.length.toLocaleString("en-IN")} judgments mile` + (q ? ` "${esc(q)}" ke liye` : ""));
    render(q);
  };
  $("#go").onclick = run;
  $("#q").addEventListener("keydown", e => { if (e.key === "Enter") run(); });
  $("#latest-judgments").onclick=async()=>{
    const root=$("#results");busy("नवीनतम उपलब्ध फैसले खोल रहे हैं…");
    try{
      const data=await getJSON(m?m.sc.file:"sc.json.gz");
      if(!root.isConnected)return;
      results=data.rows.slice(0,50).map(scItem);shown=PAGE;
      status("नवीनतम "+results.length+" उपलब्ध फैसले · संग्रह, लाइव कोर्ट फीड नहीं");
      render("");
    }catch(_){if(root.isConnected)status("डेटा नहीं खुला। इंटरनेट जाँचें।");}
  };
  const handed = sessionStorage.getItem("scQuery");
  if (handed) { sessionStorage.removeItem("scQuery"); $("#q").value = handed; run(); }
}

// --- High Courts ---
function hcItem(r, court) {
  const [title, judge, cnr, date, disp, desc, bench, file, year, citation] = r;
  return {
    id: "hc:" + (cnr || file) + ":" + date, court: court.name, title, date, disposal: disp, judge, desc,
    extra: [cnr, bench, citation && isPdfCit(citation) ? "Neutral Citation: " + citation : citation].filter(Boolean).join(" · "),
    cnr: cnr || "", bench: bench || "",
    pdf: file ? `${HC_PDF}year=${year}/court=${court.code}/bench=${bench}/${file}` : "",
    fileName: `${court.code}_${date}_${cnr || file}`,
    text: norm([title, judge, cnr, desc, disp, citation].join(" ")),
  };
}

// MP High Court's own records (mphc.gov.in neutral-citation, AFR and Hindi-translation search),
// collected daily into data-latest as mphc_cit_<year>.json.gz. Only links on mphc.gov.in are used.
const isMPHC = c => !!c && /madhya\s+pradesh/i.test(c.name || "");
const MPHC_PDF = /^https:\/\/mphc\.gov\.in\/(?:storage\/upload|upload|order_translated)\/[^?#]+\.pdf$/i;
function mphcItem(a, court) {
  const parties = a.pet && a.res ? a.pet + " बनाम " + a.res : a.pet || a.res || "";
  return {
    id: "mphc:" + (a.citation || a.pdf) + ":" + a.case, court: court?.name || "High Court of Madhya Pradesh",
    title: [a.case, parties].filter(Boolean).join(" — "), date: a.date, disposal: "", judge: a.judge || "", desc: "",
    extra: [a.citation ? "Neutral Citation: " + a.citation : "", a.afr ? "AFR — रिपोर्टिंग हेतु स्वीकृत" : "",
      a.pet_adv ? "याचिकाकर्ता अधिवक्ता: " + a.pet_adv : "", a.res_adv ? "प्रतिवादी अधिवक्ता: " + a.res_adv : "",
      "स्रोत: mphc.gov.in"].filter(Boolean).join(" · "),
    cnr: "", pdf: MPHC_PDF.test(a.pdf) ? a.pdf : "", hiPdf: MPHC_PDF.test(a.hi_pdf || "") ? a.hi_pdf : "",
    fileName: String(a.citation || a.case).replace(/[^A-Za-z0-9_-]+/g, "_"),
    text: norm([a.case, a.case.replace(" ", "/"), parties, a.citation, a.pet_adv, a.res_adv, a.judge].join(" ")),
  };
}
// All official MPHC items of the given years that pass ok(); [] when the files are not published yet.
async function mphcItems(court, years, ok = () => true) {
  if (!isMPHC(court)) return [];
  let index;
  try { index = await getJSON("mphc_cit_index.json"); } catch (_) { return []; }
  const out = [];
  for (const y of years) {
    const f = index?.years?.[String(y)]?.file;
    if (!f || !/^mphc_cit_\d{4}\.json\.gz$/.test(f)) continue;
    let data;
    try { data = await getJSON(f); } catch (_) { continue; }
    if (!Array.isArray(data?.cols) || !Array.isArray(data?.rows)) continue;
    for (const r of data.rows) {
      const a = {}; data.cols.forEach((k, i) => { a[k] = r[i]; });
      if (typeof a.case !== "string" || typeof a.date !== "string") continue;
      const it = mphcItem(a, court);
      if (it.pdf && ok(it, a)) out.push(it);
    }
  }
  return out;
}
// "WP/1077/2002 of X Vs Y" (eCourts open data) and "WP 1077/2002" (MPHC) name the same case.
const caseKeyOf = t => { const m = String(t || "").toUpperCase().match(/^([A-Z][A-Z.()-]*)[\s/]+0*(\d+)\/(\d{4})\b/); return m ? m[1].replace(/[.]/g, "") + " " + m[2] + "/" + m[3] : ""; };
function addMphc(list, extra) {
  const seen = new Set(list.map(it => caseKeyOf(it.title) + "@" + String(it.date).slice(0, 10)));
  let added = 0;
  for (const it of extra) { const k = caseKeyOf(it.title) + "@" + it.date; if (seen.has(k)) continue; seen.add(k); list.push(it); added++; }
  return added;
}

// Rajasthan High Court's own list of Hindi-translated judgments (hcraj.nic.in, Jodhpur and Jaipur),
// collected daily into data-latest as rjhc_hindi.json.gz. Only hcraj.nic.in "_H.pdf" links are used.
const isRJHC = c => !!c && /rajasthan/i.test(c.name || "");
const RJHC_PDF = /^https:\/\/hcraj\.nic\.in\/(rhcjodh240618|jaipur)\/orders\/\d{4}\/\d+_\d+_H\.pdf$/;
const RJ_BENCH = { rhcjodh240618: "जोधपुर", jaipur: "जयपुर" };
async function rjhcRows(court) {
  if (!isRJHC(court)) return [];
  let data;
  try { data = await getJSON("rjhc_hindi.json.gz"); } catch (_) { return []; }
  if (!Array.isArray(data?.cols) || !Array.isArray(data?.rows)) return [];
  const out = [];
  for (const r of data.rows) {
    const a = {}; data.cols.forEach((k, i) => { a[k] = r[i]; });
    if (typeof a.case === "string" && /^\d{4}-\d{2}-\d{2}$/.test(a.date || "") && RJ_BENCH[a.bench] && RJHC_PDF.test(a.hi_pdf || "")
        && RJHC_PDF.exec(a.hi_pdf)[1] === a.bench) out.push(a);
  }
  return out;
}
function rjhcItem(a, court) {
  const parties = a.pet && a.res ? a.pet + " बनाम " + a.res : a.pet || a.res || "";
  return {
    id: "rjhc:" + a.hi_pdf, court: court?.name || "High Court Of Rajasthan",
    title: [a.case, parties].filter(Boolean).join(" — "), date: a.date, disposal: "", judge: "", desc: "",
    extra: ["पीठ: " + RJ_BENCH[a.bench], "आधिकारिक हिंदी अनुवाद", "स्रोत: hcraj.nic.in"].join(" · "),
    cnr: "", bench: a.bench, pdf: "", hiPdf: a.hi_pdf, hiSrc: "राजस्थान HC",
    fileName: String(a.case).replace(/[^A-Za-z0-9_-]+/g, "_") + "_" + a.date + "_hi",
    text: norm([a.case, a.case.replace(/\//, " "), parties].join(" ")),
  };
}
// Attach the official Hindi PDF to the matching eCourts order (same bench, case and date); orders the
// open data lacks are added on their own. Jodhpur and Jaipur reuse case numbers, so the bench must match.
function addRjhc(list, rows, court, ok) {
  const byKey = new Map();
  for (const it of list) { const k = it.bench + "|" + caseKeyOf(it.title) + "@" + String(it.date).slice(0, 10); if (!byKey.has(k)) byKey.set(k, it); }
  let attached = 0, added = 0;
  for (const a of rows) {
    const k = a.bench + "|" + caseKeyOf(a.case) + "@" + a.date, hit = byKey.get(k);
    if (hit) { if (!hit.hiPdf) { hit.hiPdf = a.hi_pdf; hit.hiSrc = "राजस्थान HC"; attached++; } continue; }
    const it = rjhcItem(a, court);
    if (ok(it)) { list.push(it); byKey.set(k, it); added++; }
  }
  return attached + added;
}

// Rajasthan and Allahabad High Court neutral citations, read from the citation each court prints on
// its own judgment PDFs (<prefix>_<year>.json.gz, keyed by PDF file). Filled into the shard's empty citation column.
const RJ_CIT = /^20\d{2}:RJ-(JP|JD):\d+$/;
const AHC_CIT = /^20\d{2}:AHC(-LKO)?:\d+(-DB)?$/;
const PDF_CIT = [
  { is: isRJHC, index: "rjhc_cit_index.json", file: /^rjhc_cit_\d{4}\.json\.gz$/, ok: RJ_CIT },
  { is: c => !!c && c.code === "9_13", index: "ahc_cit_index.json", file: /^ahc_cit_\d{4}\.json\.gz$/, ok: AHC_CIT },
];
const isPdfCit = cit => RJ_CIT.test(cit || "") || AHC_CIT.test(cit || "");
async function fillHcCitations(c, data) {
  const src = PDF_CIT.find(s => s.is(c));
  if (!src || !Array.isArray(data?.rows) || data._pdfCit) return data;
  const ci = data.cols.indexOf("citation"), fi = data.cols.indexOf("file"), yi = data.cols.indexOf("year");
  if (ci < 0 || fi < 0 || yi < 0) return data;
  let index;
  try { index = await getJSON(src.index); } catch (_) { return data; }
  const map = new Map();
  for (const y of new Set(data.rows.map(r => r[yi]))) {
    const f = index?.years?.[String(y)]?.file;
    if (!f || !src.file.test(f)) continue;
    let d;
    try { d = await getJSON(f); } catch (_) { continue; }
    if (Array.isArray(d?.rows)) for (const [, cit, file] of d.rows) if (src.ok.test(cit || "")) map.set(file, cit);
  }
  for (const r of data.rows) if (!r[ci] && map.has(r[fi])) r[ci] = map.get(r[fi]);
  data._pdfCit = true;
  return data;
}

async function showHC() {
  loadHcBackup();
  $("#view").innerHTML = $("#tpl-hc").innerHTML;
  const hcQuery = sessionStorage.getItem("hcQuery"); sessionStorage.removeItem("hcQuery"); if(hcQuery) $("#q").value = hcQuery;
  busy("Courts ki list aa rahi hai…");
  let m;
  try { m = await getManifest(); } catch (e) { status("❌ List download nahi hui. Internet check karo."); return; }
  const court = $("#court"), year = $("#year");
  court.innerHTML = m.hc.map((c, i) => `<option value="${i}">${esc(c.name)} (${c.shards.reduce((s, x) => s + x.count, 0).toLocaleString("en-IN")})</option>`).join("");
  const fillYears = () => {
    const c = m.hc[+court.value];
    year.innerHTML = c.shards.map((s, i) => `<option value="${i}">${esc(s.label)} — ${s.count.toLocaleString("en-IN")} judgments (${(s.bytes / 1e6).toFixed(1)} MB)</option>`).join("");
  };
  const hcCourt = sessionStorage.getItem("hcCourt"); sessionStorage.removeItem("hcCourt");
  if (hcCourt) { const i = m.hc.findIndex(c => new RegExp(hcCourt, "i").test(c.name || "")); if (i >= 0) court.value = i; }
  court.onchange = fillYears; fillYears();
  status(`${m.hc.length} High Courts · ${(m.hc_count || 0).toLocaleString("en-IN")} judgments · data ${m.updated_utc.slice(0, 10)}`);
  // --- modes: name (one year) / date (calendar range) / cnr (exact) ---
  let mode = "name";
  const setMode = md => {
    mode = md;
    document.querySelectorAll(".modes button").forEach(b => b.classList.toggle("on", b.dataset.mode === md));
    document.querySelectorAll("[data-show]").forEach(e => { e.hidden = e.dataset.show !== md; });
    $("#q").placeholder = md === "cnr" ? "CNR number (jaise UPHC010012342024)" : md === "date" ? "Naam / vishay (khaali chhodo to us tareekh ke sab)" : "पक्षकार / केस नंबर / विषय (धारा के लिए ऊपर का बटन)";
  };
  document.querySelectorAll(".modes button").forEach(b => b.onclick = () => setMode(b.dataset.mode));
  const shardYears = s => /^\d{4}$/.test(s.label) ? [+s.label, +s.label] : /^(\d{3})0s$/.test(s.label) ? [+s.label.slice(0, 4), +s.label.slice(0, 4) + 9] : [0, 9999];
  const learn = (c, rows) => { // remember which CNR prefix belongs to which court
    try { const map = JSON.parse(localStorage.getItem("cnrPrefix") || "{}"); const r = rows.find(x => x[2]); if (r) { map[String(r[2]).slice(0, 4).toUpperCase()] = c.code; localStorage.setItem("cnrPrefix", JSON.stringify(map)); } } catch (e) { /* ignore */ }
  };
  // open shards one part at a time; keep matches; stop early when asked
  const scan = async (c, shards, ok, label, stopWhenFound) => {
    results = [];
    for (let i = 0; i < shards.length; i++) {
      const s = shards[i];
      for (let k = 0; k < s.files.length; k++) {
        busy(`${esc(c.name)} — ${esc(label)} · ${esc(s.label)} (${i + 1}/${shards.length})${s.files.length > 1 ? ` hissa ${k + 1}/${s.files.length}` : ""}…`);
        let data;
        try { data = await fillHcCitations(c, await getJSON(s.files[k])); } catch (e) { status("❌ Data download nahi hua. Internet check karo."); return false; }
        learn(c, data.rows);
        for (const r of data.rows) { const it = hcItem(r, c); if (ok(it)) results.push(it); }
        if (s.files.length > 1 || shards.length > 1) delete cache[s.files[k]];
      }
      if (stopWhenFound && results.length) break;
    }
    return true;
  };

  const run = async () => {
    const c = m.hc[+court.value], q = $("#q").value.trim();
    if(mode==="name" && judgmentSectionInput(q)){openJudgmentSection(q,"hc");return;}
    if (mode === "date") {
      const d1 = $("#d1").value, d2 = $("#d2").value || d1;
      if (!d1) { status("📅 Pehle 'Se' tareekh chuno"); return; }
      const lo = +d1.slice(0, 4), hi = +d2.slice(0, 4);
      const shards = c.shards.filter(s => { const [a, b] = shardYears(s); return b >= Math.min(lo, hi) && a <= Math.max(lo, hi); });
      if (!shards.length) { status("Is tareekh ka data is court mein nahi hai"); return; }
      const okq = q ? matcher(q) : () => true;
      const lo2 = d1 <= d2 ? d1 : d2, hi2 = d1 <= d2 ? d2 : d1;
      if (!(await scan(c, shards, it => inDates(it, lo2, hi2) && okq(it), "tareekh", false))) return;
      if (isMPHC(c)) { const ys = []; for (let y = +hi2.slice(0, 4); y >= +lo2.slice(0, 4); y--) ys.push(y); addMphc(results, await mphcItems(c, ys, it => inDates(it, lo2, hi2) && okq(it))); }
      if (isRJHC(c)) addRjhc(results, (await rjhcRows(c)).filter(a => a.date >= lo2 && a.date <= hi2), c, okq);
      results.sort((x, y) => String(y.date).localeCompare(String(x.date)));
      shown = PAGE;
      status(`${results.length.toLocaleString("en-IN")} judgments mile — ${esc(c.name)}, ${d1}${d2 !== d1 ? " se " + d2 : ""}` + (q ? ` · "${esc(q)}"` : ""));
      render(q); return;
    }
    if (mode === "cnr") {
      const cnr = cnrOf(q);
      if (!cnr) { status("🆔 Sahi CNR likho: 4 akshar + 12 ank (jaise UPHC010012342024)"); return; }
      let cc = c;
      try { const map = JSON.parse(localStorage.getItem("cnrPrefix") || "{}"); const code = map[cnr.slice(0, 4)]; const idx = m.hc.findIndex(x => x.code === code); if (idx >= 0) { cc = m.hc[idx]; court.value = idx; fillYears(); } } catch (e) { /* ignore */ }
      const fy = +cnr.slice(-4);
      // decided in the filing year or later: newest data last, oldest first from the filing year
      const shards = cc.shards.filter(s => shardYears(s)[1] >= fy).sort((x, y) => shardYears(x)[0] - shardYears(y)[0]);
      if (!(await scan(cc, shards, it => String(it.cnr || "").toUpperCase() === cnr, "CNR " + cnr, true))) return;
      shown = PAGE;
      status(results.length ? `🆔 ${cnr} — ${results.length} judgment mila (${esc(cc.name)})` : `🆔 ${cnr} — ${esc(cc.name)} mein nahi mila. Court sahi chuna hai? (CNR ke pehle 4 akshar court batate hain)`);
      render(""); return;
    }
    const s = c.shards[+year.value];
    busy(`${esc(c.name)} ${esc(s.label)} ka data khul raha hai… (${(s.bytes / 1e6).toFixed(1)} MB)`);
    const ok = q ? matcher(q) : () => true;
    results = [];
    // Big years come in parts: open one part at a time, keep only matches (saves phone memory).
    for (let k = 0; k < s.files.length; k++) {
      if (s.files.length > 1) busy(`${esc(c.name)} ${esc(s.label)} — hissa ${k + 1}/${s.files.length}…`);
      let data;
      try { data = await fillHcCitations(c, await getJSON(s.files[k])); } catch (e) { status("❌ Data download nahi hua. Internet check karo."); return; }
      for (const r of data.rows) { const it = hcItem(r, c); if (ok(it)) results.push(it); }
      if (s.files.length > 1) delete cache[s.files[k]];
    }
    let official = 0;
    if (isMPHC(c)) {
      busy("MP हाई कोर्ट की आधिकारिक सूची (mphc.gov.in) भी देख रहे हैं…");
      const [a, b] = shardYears(s), ys = []; for (let y = b; y >= a && y >= 2011; y--) ys.push(y);
      official = addMphc(results, await mphcItems(c, ys, ok));
      results.sort((x, y) => String(y.date).localeCompare(String(x.date)));
    }
    if (isRJHC(c)) {
      busy("राजस्थान हाई कोर्ट के आधिकारिक हिंदी अनुवाद (hcraj.nic.in) भी देख रहे हैं…");
      const [a, b] = shardYears(s);
      official = addRjhc(results, (await rjhcRows(c)).filter(r => +r.date.slice(0, 4) >= a && +r.date.slice(0, 4) <= b), c, ok);
      results.sort((x, y) => String(y.date).localeCompare(String(x.date)));
    }
    shown = PAGE;
    status(`${results.length.toLocaleString("en-IN")} judgments mile — ${esc(c.name)}, ${esc(s.label)}` + (q ? ` · "${esc(q)}"` : "") + (official ? ` · इनमें ${official.toLocaleString("en-IN")} सीधे ${isRJHC(c) ? "hcraj.nic.in (हिंदी अनुवाद)" : "mphc.gov.in"} से` : ""));
    render(q);
  };
  $("#latest-judgments").onclick=async()=>{
    const root=$("#results"),c=m.hc[+court.value],s=c?.shards[0];
    if(!s?.files?.length){status("इस कोर्ट का डेटा उपलब्ध नहीं है।");return;}
    busy("नवीनतम उपलब्ध फैसले खोल रहे हैं…");
    try{
      const data=await fillHcCitations(c,await getJSON(s.files[0]));
      if(!root.isConnected)return;
      results=data.rows.slice(0,50).map(r=>hcItem(r,c));
      const now=new Date().getFullYear(), official=await mphcItems(c,[now,now-1]);
      if(!root.isConnected)return;
      if(official.length){addMphc(results,official);results.sort((x,y)=>String(y.date).localeCompare(String(x.date)));results=results.slice(0,50);}
      shown=PAGE;
      status("नवीनतम "+results.length+" उपलब्ध फैसले · "+c.name+(official.length?" · mphc.gov.in की दैनिक सूची सहित":" · संग्रह, लाइव फीड नहीं"));
      render("");
    }catch(_){if(root.isConnected)status("डेटा नहीं खुला। इंटरनेट जाँचें।");}
  };
  $("#go").onclick = run;
  $("#q").addEventListener("keydown", e => { if (e.key === "Enter") run(); });
}

// --- Kanoon (acts) and FIR: official links only ---
const IC = "https://indiacode.gov.in/";  // India Code moved here from www.indiacode.nic.in (2026)
// New India Code (DSpace 7): search page /search?query=…, Acts collection, act pages with sections.
const icSearchUrl = q => IC + "search?query=" + encodeURIComponent(q);
const ACT_LINKS = [
  ["🇮🇳 Kendriya adhiniyam (Acts — naye pehle)", IC + "collections/69a0c1fb-7b22-4481-b16a-1dc59b5d02e6?spc.sf=dc.date.issued&spc.sd=DESC"],
  ["Madhya Pradesh ke adhiniyam", icSearchUrl("Madhya Pradesh")],
  ["Rajasthan ke adhiniyam", icSearchUrl("Rajasthan")],
  ["Uttar Pradesh ke adhiniyam", icSearchUrl("Uttar Pradesh")],
  ["📰 Gazette (Bharat ka Rajpatra) — naye notification", "https://egazette.gov.in/"],
];
function linkList(list) {
  return list.map(([t, u, n]) => `<a class="btn wide" style="text-align:left;text-decoration:none" href="${esc(u)}">${esc(t)} ↗${n ? `<br><small class="hint">${esc(n)}</small>` : ""}</a>`).join("");
}
const STATE_NAME = { central: "Kendra", mp: "Madhya Pradesh", rj: "Rajasthan", up: "Uttar Pradesh" };
// Curated official-source starter catalogue, available even if acts.json is absent.
const BOOK_STARTER = [
  [
    "central",
    "Bharatiya Nyaya Sanhita, 2023",
    "भारतीय न्याय संहिता",
    "BNS",
    "https://www.indiacode.nic.in/indiacode/handle/123456789/20062?col=123456789%2F1362&view_type=search",
    "crime",
    ""
  ],
  [
    "central",
    "Bharatiya Nagarik Suraksha Sanhita, 2023",
    "भारतीय नागरिक सुरक्षा संहिता",
    "BNSS",
    "https://www.indiacode.nic.in/indiacode/handle/123456789/20099?view_type=browse",
    "crime",
    ""
  ],
  [
    "central",
    "Bharatiya Sakshya Adhiniyam, 2023",
    "भारतीय साक्ष्य अधिनियम",
    "BSA",
    "https://www.indiacode.nic.in/indiacode/handle/123456789/20063?col=123456789%2F1362&view_type=search",
    "crime",
    ""
  ],
  [
    "central",
    "Indian Penal Code, 1860",
    "भारतीय दंड संहिता (पुराना कानून)",
    "IPC",
    "https://www.indiacode.nic.in/bitstream/123456789/4219/1/THE-INDIAN-PENAL-CODE-1860.pdf",
    "crime",
    "en"
  ],
  [
    "central",
    "Code of Criminal Procedure, 1973",
    "दंड प्रक्रिया संहिता (पुराना कानून)",
    "CRPC",
    "https://www.indiacode.nic.in/bitstream/123456789/13624/1/the_code_of_criminal_procedure%2C_1973.pdf",
    "crime",
    "en"
  ],
  [
    "central",
    "Constitution of India",
    "भारत का संविधान",
    "CONSTITUTION",
    "https://www.legislative.gov.in/static/uploads/2025/08/b9a933fb88c0a5afba254256bc55a3f0.pdf",
    "",
    "both"
  ],
  [
    "central",
    "Transfer of Property Act, 1882",
    "संपत्ति अंतरण अधिनियम",
    "TPA",
    "https://indiacode.gov.in/server/api/core/bitstreams/df9f8770-4efe-4cf9-85ba-1ea884649679/content",
    "property",
    "en"
  ],
  [
    "central",
    "Hindu Marriage Act, 1955",
    "हिन्दू विवाह अधिनियम",
    "HMA",
    "https://www.indiacode.nic.in/bitstream/123456789/1560/1/A1955-25Eng.pdf",
    "family",
    "en"
  ],
  [
    "central",
    "Consumer Protection Act, 2019",
    "उपभोक्ता संरक्षण अधिनियम",
    "CPA",
    "https://www.indiacode.nic.in/indiacode/handle/123456789/15256?sam_handle=123456789%2F1362&view_type=browse",
    "consumer",
    ""
  ],
  [
    "central",
    "Information Technology Act, 2000",
    "सूचना प्रौद्योगिकी अधिनियम",
    "IT",
    "https://www.indiacode.nic.in/indiacode/handle/123456789/1999?locale=en",
    "cyber",
    ""
  ],
  [
    "central",
    "Code on Wages, 2019",
    "मजदूरी संहिता",
    "WAGES",
    "https://www.indiacode.nic.in/bitstream/123456789/15793/1/aA2019-29.pdf?v=20260519104426",
    "labour",
    "en"
  ],
  [
    "mp",
    "Madhya Pradesh Land Revenue Code, 1959",
    "मध्य प्रदेश भू-राजस्व संहिता, 1959",
    "MPLRC",
    "https://www.indiacode.nic.in/bitstream/123456789/12752/3/land_revenue.pdf",
    "property",
    "en"
  ],
  [
    "rj",
    "Rajasthan Land Revenue Act, 1956",
    "राजस्थान भू-राजस्व अधिनियम, 1956",
    "RJLRA",
    "https://www.indiacode.nic.in/bitstream/123456789/18761/1/the_rajasthan_land_revenue_act._1956.pdf",
    "property",
    "en"
  ],
  [
    "up",
    "Uttar Pradesh Revenue Code, 2006",
    "उत्तर प्रदेश राजस्व संहिता, 2006",
    "UPRC",
    "https://indiacode.gov.in/server/api/core/bitstreams/f50138e5-b801-4ade-b326-73043132a9e5/content",
    "property",
    "en"
  ],
  [
    "up",
    "Uttar Pradesh Regulation of Urban Premises Tenancy Act, 2021",
    "उत्तर प्रदेश नगरीय परिसर किरायेदारी विनियमन अधिनियम, 2021",
    "UPTENANCY",
    "https://www.indiacode.nic.in/bitstream/123456789/21157/1/english_16_of_2021.pdf",
    "property",
    "en"
  ]
].map(([state,title,hi,key,url,topic,lang])=>({state,title,hi,key,url,topic,pdf_hi:lang==="hi"||lang==="both"?url:"",pdf_en:lang==="en"||lang==="both"?url:"",text:norm([title,hi,key,STATE_NAME[state]].join(" "))}));
let acts = null;
async function loadActs() {
  if (acts) return acts;
  try {
    const d = await getJSON("acts.json");
    if (!Array.isArray(d.cols)||!Array.isArray(d.rows)) throw Error("invalid acts");
    const remote=d.rows.map(r=>{const a={};d.cols.forEach((k,i)=>{a[k]=r[i];});a.text=norm([a.title,a.no,a.year,STATE_NAME[a.state]].join(" "));return a;});
    acts=[...BOOK_STARTER,...remote.filter(a=>!BOOK_STARTER.some(b=>b.url===a.url))];acts.updated=d.updated||"";acts.starterOnly=false;
  } catch (_) { acts=BOOK_STARTER.slice();acts.starterOnly=true; }
  return acts;
}
// Judgment search words for an act: drop "The", "(...)", the year and a trailing "Act".
function faisleQuery(t) {
  return String(t).replace(/\([^)]*\)/g, " ").replace(/^\s*the\s+/i, "").replace(/,?\s*\d{4}\s*$/, "").replace(/\s+act\s*$/i, "").replace(/\s+/g, " ").trim();
}
const BOOK_TOPICS={
  crime:{hi:"अपराध / पुलिस",words:["penal","nyaya sanhita","nagarik suraksha","criminal procedure","police","evidence","sakshya","narcotic","protection of children from sexual offences"]},
  property:{hi:"जमीन / किराया",words:["land","tenancy","rent","property","registration","stamp","revenue"]},
  family:{hi:"विवाह / परिवार",words:["marriage","divorce","maintenance","succession","guardians","adoption","domestic violence","family courts"]},
  consumer:{hi:"उपभोक्ता",words:["consumer protection","consumer"]},
  cyber:{hi:"साइबर / IT",words:["information technology","digital personal data","telecommunication"]},
  labour:{hi:"नौकरी / मजदूरी",words:["labour","labor","wages","employment","industrial disputes","factories","social security"]}
};
const BOOK_NAMES={
  BNS:["bharatiya nyaya sanhita","bhartiya nyaya sanhita","भारतीय न्याय संहिता"],
  BNSS:["bharatiya nagarik suraksha sanhita","bhartiya nagarik suraksha sanhita","भारतीय नागरिक सुरक्षा संहिता"],
  BSA:["bharatiya sakshya adhiniyam","bhartiya sakshya adhiniyam","भारतीय साक्ष्य अधिनियम"],
  IPC:["indian penal code","भारतीय दंड संहिता","भारतीय दण्ड संहिता"],
  CRPC:["code of criminal procedure","criminal procedure code","दंड प्रक्रिया संहिता"],
  CONSTITUTION:["constitution of india","भारत का संविधान"],
  IEA:["indian evidence act"]
};
const BOOK_ALIASES={"जमीन":"property","भूमि":"property","किराया":"property","विवाह":"family","शादी":"family","परिवार":"family","तलाक":"family","अपराध":"crime","पुलिस":"crime","उपभोक्ता":"consumer","साइबर":"cyber","आईटी":"cyber","नौकरी":"labour","मजदूरी":"labour","संविधान":"CONSTITUTION","बीएनएस":"BNS","बीएनएसएस":"BNSS","बीएसए":"BSA","आईपीसी":"IPC","सीआरपीसी":"CRPC"};
const ARCHIVE_KIND_HI={"act":"अधिनियम","act catalogue entry":"अधिनियम — लागू स्थिति जाँचें","amendment":"संशोधन","repeal catalogue entry":"निरसन श्रेणी — मूल पाठ जाँचें","not-enforced catalogue entry":"सरकारी सूची में अभी लागू नहीं","spent catalogue entry":"व्यतीत अधिनियम — ऐतिहासिक रिकॉर्ड"};
// Direct PDF links always open the same document translator, never a second engine.
function translationPdfUrl(raw) {
  try {
    const u=new URL(raw);
    if(u.protocol!=="https:"||u.username||u.password||u.port)return "";
    return u.href;
  }catch(_){return "";}
}
function pdfTranslationButton(url,title="PDF",backup="") {
  const u=translationPdfUrl(url);
  return u?'<button type="button" class="btn" data-pdf-translate="'+esc(u)+'" data-pdf-title="'+esc(title)+'" data-pdf-backup="'+esc(translationPdfUrl(backup))+'">हिंदी PDF बनाएँ</button>':"";
}
// Translate a card's PDF right there in the card: the Hindi text, then a Hindi PDF to share or save.
// Without a card (or without the translator) the अनुवाद screen opens with the PDF chosen.
function openPdfTranslation(url,title,backup="",button=null) {
  const u=translationPdfUrl(url);
  if(!u)return;
  const remote={url:u,title:String(title||"PDF").slice(0,250),backup:translationPdfUrl(backup)};
  // the panel opens right below the row of the button that was pressed
  const anchor=button&&(button.closest(".actions,.section-actions,p,div")||button);
  if(!anchor||typeof Tr==="undefined"||!Tr.bindDocument||!Tr.docMarkup){handoff("anuvad",{trPdfUrl:remote.url,trPdfTitle:remote.title,trPdfBackup:remote.backup});return;}
  const open=anchor.nextElementSibling;
  if(open&&open.classList.contains("inline-tr")&&open.dataset.url===u){open.scrollIntoView({block:"nearest"});return;}
  document.querySelectorAll(".inline-tr").forEach(x=>x.remove());
  const box=document.createElement("section");
  box.className="panel inline-tr";box.dataset.url=u;box.innerHTML=Tr.docMarkup(true);
  anchor.after(box);
  box.querySelector("[data-tr-close]").onclick=()=>box.remove();
  Tr.bindDocument(box,remote);
  const go=box.querySelector("#tr-file-go");
  go.click();
  // "फिर से कोशिश करें" only after a run stopped without a finished Hindi PDF
  const retry=()=>{go.hidden=go.disabled||!!box.querySelector("#tr-file-out .section-actions");};
  new MutationObserver(retry).observe(box,{subtree:true,childList:true,attributes:true,attributeFilter:["disabled"]});retry();
  box.scrollIntoView({block:"nearest"});
}
function actCard(a) {
  const btn=(u,t)=>u?`<a class="btn" style="text-decoration:none" href="${esc(u)}">${t} ↗</a>`:"";
  const amend=(a.amend||[]).length?`<details><summary class="hint">संशोधन / अधिसूचना (${a.amend.length})</summary>${a.amend.map(([t,u])=>`<div><a href="${esc(u)}">${esc(t)} ↗</a>${/\.pdf(?:[?#]|$)/i.test(u)?pdfTranslationButton(u,t):""}</div>`).join("")}</details>`:"";
  const name={central:"केंद्र",up:"उत्तर प्रदेश",mp:"मध्य प्रदेश",rj:"राजस्थान"}[a.state]||a.state||"";
  return `<article class="card"><b>${esc(a.hi||a.title)}</b>${a.hi?`<div class="hint">${esc(a.title)}</div>`:""}<div class="hint">${esc(name)}${a.no?" · अधिनियम संख्या "+esc(a.no):""}${a.date?" · "+esc(a.date):""}${a.archiveType?" · "+esc(ARCHIVE_KIND_HI[a.archiveType]||"सरकारी संग्रह"):""}</div>
  <div class="actions">${archivedLawLink(a.url)}${a.pdf_hi&&a.pdf_hi!==a.url?archivedLawLink(a.pdf_hi):""}${a.pdf_en&&a.pdf_en!==a.url&&a.pdf_en!==a.pdf_hi?archivedLawLink(a.pdf_en):""}${btn(a.pdf_hi,"हिंदी PDF")}${btn(a.pdf_en,"अंग्रेजी PDF")}${a.pdf_en?pdfTranslationButton(a.pdf_en,a.title):!a.pdf_hi&&/\.pdf(?:[?#]|$)/i.test(a.url)?pdfTranslationButton(a.url,a.title):""}${!a.pdf_hi&&!a.pdf_en?btn(a.url,"मूल कानून खोलें"):""}</div>
  ${!a.pdf_hi?'<p class="hint">मूल हिंदी PDF उपलब्ध नहीं हो तो अंग्रेजी PDF का मशीन अनुवाद करें।</p>':""}
  <details class="compact-detail"><summary>मूल स्रोत, संशोधन और फैसले</summary>${btn(a.url,"India Code")}${amend}<button class="btn" data-faisle="${esc(faisleQuery(a.title))}">इस कानून पर फैसले</button></details></article>`;
}
function filterBooks(list,q,st,topic="") {
  q=String(q||"").trim();
  const alias=BOOK_ALIASES[q]||q.toUpperCase();
  const selected=topic||BOOK_ALIASES[q]||Object.keys(BOOK_TOPICS).find(k=>BOOK_TOPICS[k].hi===q);
  const words=BOOK_TOPICS[selected]?.words||BOOK_NAMES[alias];
  const ok=words?(a=>(Boolean(BOOK_TOPICS[selected])&&a.topic===selected)||a.key===alias||words.some(w=>norm(a.title||"").includes(norm(w)))):q?matcher(q):()=>true;
  return list.filter(a=>(!st||a.state===st)&&ok(a));
}
let lawArchive={entries:{}};
function archivedLawLink(source,title="संग्रहित PDF डाउनलोड") {
  const rows=Object.values(lawArchive.entries||{}).filter(x=>x.source===source||x.catalogue_url===source);
  const links=rows.flatMap(x=>(x.versions||[]).filter(v=>v.sha256===x.latest_sha256)).filter(v=>/^https:\/\/github\.com\/sunny1991-co\/court-judgments-app\/releases\/download\/law-pdfs-[0-9a-f]{2}\/law-[0-9a-f]{64}\.pdf$/.test(v.url));
  const current=[...new Map(links.map(v=>[v.url,v])).values()];
  const older=[...new Map(rows.flatMap(r=>(r.versions||[]).filter(v=>v.sha256!==r.latest_sha256)).filter(v=>/^https:\/\/github\.com\/sunny1991-co\/court-judgments-app\/releases\/download\/law-pdfs-[0-9a-f]{2}\/law-[0-9a-f]{64}\.pdf$/.test(v.url)).map(v=>[v.url,v])).values()];
  return current.map((v,i)=>`<a class="btn primary" href="${esc(v.url)}">${esc(title)}${current.length>1?" "+(i+1):""} ↗</a>${pdfTranslationButton(v.url,"संग्रहित PDF")}`).join("")+(older.length?`<details class="compact-detail"><summary>पुराने संग्रहित संस्करण (${older.length})</summary>${older.map(v=>`<a class="btn" href="${esc(v.url)}">संग्रह तिथि ${esc(v.archived||"अज्ञात")} ↗</a>${pdfTranslationButton(v.url,"पुराना संग्रहित PDF")}`).join("")}</details>`:"");
}
function showLawUpdates(changes,focus) {
  changes.hidden=false;
  changes.innerHTML=`<details id="law-news"><summary>🆕 नए कानून और संशोधन</summary>
    <p class="hint">सरकारी PDF · प्रकाशन और लागू होने की तारीख अलग हैं।</p>
    <label for="law-news-kind">प्रकार</label><select id="law-news-kind"><option value="">सभी दस्तावेज</option><option value="act">अधिनियम</option><option value="amendment">संशोधन</option><option value="bill">विधेयक</option><option value="gazette_listing">राजपत्र की नई प्रविष्टियाँ</option></select>
    <div id="law-news-status" class="hint" role="status">सूची खोली जा रही है…</div><div id="law-news-list"></div>
    <div id="law-news-sources"><a class="btn wide" href="https://egazette.gov.in/">भारत का ई-राजपत्र ↗</a><a class="btn wide" href="https://indiacode.gov.in/collections/69a0c1fb-7b22-4481-b16a-1dc59b5d02e6?spc.sf=dc.date.issued&amp;spc.sd=DESC">नए केंद्रीय कानून ↗</a></div>
    <p class="hint">राज्यों के स्रोत नीचे सरकारी स्रोतों में हैं। सूची संपूर्ण नहीं है। राजपत्र प्रविष्टि अपने-आप लागू कानून नहीं होती।</p>
    <div id="law-approved-changes"></div></details>`;
  const root=changes.querySelector("#law-news"), list=changes.querySelector("#law-news-list"), status=changes.querySelector("#law-news-status"), kind=changes.querySelector("#law-news-kind");
  // "कानूनी अपडेट" tile: the updates come first on the screen (scrolling alone is undone when the lists load)
  if(focus==="updates"){root.open=true;const v=changes.closest("#view");if(v)v.prepend(changes);window.scrollTo(0,0);}
  const safe=u=>{try{const x=new URL(u);return x.protocol==="https:"&&/(^|\.)(gov\.in|nic\.in)$/.test(x.hostname)?x.href:"";}catch(_){return "";}};
  const labels={act:"अधिनियम",amendment:"संशोधन अधिनियम",bill:"प्रकाशित विधेयक",gazette_listing:"राजपत्र प्रविष्टि — प्रकार अपुष्ट"};
  let entries=[];
  function render(){const records=entries.filter(x=>!kind.value||x.type===kind.value).sort((a,b)=>String(b.published).localeCompare(String(a.published)));list.innerHTML=records.length?records.slice(0,100).map(x=>{const pdf=safe(x.pdf),url=safe(x.url)||"https://egazette.gov.in/",archived=archivedLawLink(x.pdf||x.url);return `<article class="card"><b>${esc(x.title)}</b><p class="hint">${esc(labels[x.type]||"सरकारी दस्तावेज")} · प्रकाशन: ${esc(x.published||"अज्ञात")}${x.number?" · "+esc(x.number):""}${x.id?" · "+esc(x.id):""}</p>${x.assent?`<p class="hint">स्वीकृति: ${esc(x.assent)}</p>`:""}<p class="hint">लागू होने की स्थिति: ${esc(x.commencement||"सत्यापित नहीं")}</p>${archived}<a class="btn wide" href="${esc(pdf||url)}">${pdf?"मूल सरकारी PDF":"राजपत्र ID से खोजें"} ↗</a>${pdf?pdfTranslationButton(pdf,x.title):""}</article>`;}).join(""):"<p class='hint'>इस प्रकार का दस्तावेज अभी सूची में नहीं है।</p>";}
  kind.onchange=render;
  getJSON("law_archive.json").then(d=>{if(changes.isConnected){lawArchive=d;render();}}).catch(()=>{});
  Promise.allSettled([fetch("law-updates-seed.json").then(r=>{if(!r.ok)throw Error("seed");return r.json();}),getJSON("gazette_updates.json")]).then(([seed,feed])=>{
    if(!changes.isConnected)return;entries=[...(seed.value?.entries||[]),...(feed.value?.entries||[])].filter(x=>x&&typeof x.title==="string");render();status.textContent=feed.status==="fulfilled"&&feed.value?.checked_at?"राजपत्र सूची की अंतिम स्वचालित जाँच: "+String(feed.value.checked_at).slice(0,10):"स्वचालित राजपत्र फ़ीड अभी उपलब्ध नहीं; नीचे चुनी हुई सरकारी PDF हैं।";
  });
  getJSON("acts_changes.json").then(d=>{if(!changes.isConnected)return;const ch=(d.changes||[]).filter(x=>x.type!=="removed"&&safe(x.url)).slice(0,25);if(ch.length)changes.querySelector("#law-approved-changes").innerHTML="<h3>समीक्षित सूची में बदलाव</h3>"+ch.map(x=>`<p class="hint">${esc(x.seen||"")} · <a href="${esc(safe(x.url))}">${esc(x.title)} ↗</a></p>`).join("");}).catch(()=>{});
}
// Our unchanged copy of an official book (ILR (M.P.) digests: pipeline/mp_ilr_copies.py).
const OWN_LEGAL = /^https:\/\/github\.com\/sunny1991-co\/court-judgments-app\/releases\/download\/mp-ilr-digests\/[A-Za-z0-9._-]+\.pdf$/;
function ownLegalCopy(x) {
  const c = x.copy;
  if (!c || !OWN_LEGAL.test(c.url || "")) return "";
  const mb = c.bytes ? " · " + (c.bytes / 1048576).toFixed(1) + " MB" : "";
  return '<p class="hint">📥 हमारी copy (' + esc(c.saved || "") + ', मूल PDF जैसी की तैसी' + mb + ')' + (x.status === "broken" ? " · आधिकारिक site पर अब यह फ़ाइल नहीं मिलती" : "") +
    '</p><a class="btn primary" href="' + esc(c.url) + '">📄 हमारी copy खोलें</a>';
}
const STATE_CATALOGUE = { mp: "मध्य प्रदेश", rj: "राजस्थान", up: "उत्तर प्रदेश" };
async function showStateCatalogue(root, st) {
  const status=root.querySelector(".mp-status"),out=root.querySelector(".mp-results"),query=root.querySelector(".mp-query");
  const id=root.dataset.req=String(Number(root.dataset.req||0)+1);
  out.innerHTML="";status.textContent="सूची खुल रही है…";
  let data;
  try {data=await getJSON(st+"_legal.json");}
  catch(_){try{data=await fetch(st+"_legal_seed.json").then(r=>r.json());}catch(e){if(root.dataset.req===id)status.textContent=STATE_CATALOGUE[st]+" सूची उपलब्ध नहीं है।";return;}}
  if(!root.isConnected||root.dataset.req!==id||data.state!==st)return;
  function render(){
    const q=norm(query.value), matches=t=>!q||norm(t).includes(q);
    const live=(data.documents||[]).filter(x=>x.status!=="broken"||x.copy);
    const docs=live.filter(x=>matches(x.title));
    const orders=(data.judgments||[]).filter(x=>x.status!=="broken"&&translationPdfUrl(x.url)&&matches([x.title,x.case,x.project,x.bench].join(" ")));
    const src=(data.sources||[]).filter(x=>x.state===st&&["rules","portal","existing"].includes(x.mode)&&matches(x.title));
    status.textContent=live.length+" दस्तावेज संदर्भ · "+live.filter(x=>x.status==="verified_pdf").length+" मूल PDF सत्यापित"+((data.judgments||[]).length?" · "+(data.judgments||[]).length+" आधिकारिक फैसले/आदेश":"")+(live.some(x=>ownLegalCopy(x))?" · "+live.filter(x=>ownLegalCopy(x)).length+" की हमारी copy भी":"")+" · बाकी PDF मूल स्रोत पर हैं।";
    out.innerHTML=orders.slice(0,60).map(x=>{const url=translationPdfUrl(x.url);
        return '<article class="card"><b>'+esc(x.title)+'</b><p class="hint">'+esc([x.court,x.case,x.project,x.bench,x.date].filter(Boolean).join(" · "))+'</p><p class="hint">'+(x.status==="verified_pdf"?"मूल आदेश PDF जाँची गई":"स्रोत लिंक — सत्यापन बाकी")+'</p><a class="btn" href="'+esc(url)+'">मूल आदेश PDF ↗</a>'+pdfTranslationButton(url,x.title)+'</article>';}).join("")+
      docs.slice(0,100).map(x=>{const url=translationPdfUrl(x.url);return url?'<article class="card"><b>'+esc(x.title)+'</b>'+ownLegalCopy(x)+'<p class="hint">'+(x.status==="verified_pdf"?"मूल PDF जाँची गई":"स्रोत लिंक — सत्यापन बाकी")+(x.listed===false?" · पुराना संस्करण — आधिकारिक नियम पेज पर अब यह फ़ाइल नहीं है":"")+(x.source==="indiacode_criminal"?" · India Code में "+esc(x.act||"")+" से जुड़े राज्य नियम"+(x.date?" · "+esc(x.date):""):"")+'</p><a class="btn" href="'+esc(url)+'">मूल PDF ↗</a>'+pdfTranslationButton(url,x.title)+'</article>':"";}).join("")+
      src.map(x=>{const url=translationPdfUrl(x.url);return url?'<article class="card"><b>'+esc(x.title)+'</b><p class="hint">'+(x.mode==="existing"?"मौजूदा फैसले डेटाबेस":"सरकारी पोर्टल — सामूहिक संग्रह अभी नहीं")+'</p><a class="btn" href="'+esc(url)+'">सरकारी स्रोत ↗</a></article>':"";}).join("")+
      ((data.pending||[]).length?'<p class="hint">अभी संग्रह बाकी: '+esc((data.pending||[]).join(" · "))+'</p>':"");
  }
  query.oninput=render;render();
}
function showKanoon() {
  $("#view").innerHTML=$("#tpl-kanoon").innerHTML;
  const input=$("#kq"),state=$("#kstate"),box=$("#kresults"),stat=$("#kstatus"),findBtn=$("#kfind"),more=$("#kmore"),changes=$("#kchanges"),external=$("#kexternal");
  const links=ACT_LINKS.map((x,i)=>[[ "केंद्रीय अधिनियम","मध्य प्रदेश के कानून","राजस्थान के कानून","उत्तर प्रदेश के कानून","भारत का राजपत्र"][i]||x[0],x[1],x[2]]);
  $("#klinks").innerHTML=linkList(links);
  let seq=0,topic="",visible=20,hits=[];
  const render=()=>{box.innerHTML=hits.length?hits.slice(0,visible).map(actCard).join(""):'<section class="panel"><p class="hint">स्थानीय सूची में कानून नहीं मिला। सरकारी स्रोत से खोजें।</p></section>';more.hidden=visible>=hits.length;};
  const find=async()=>{
    const id=++seq,q=input.value.trim(),st=state.value;
    visible=20;hits=[];box.innerHTML="";more.hidden=true;stat.textContent="कानून खोज रहे हैं…";findBtn.disabled=true;
    try {
      const list=await loadActs();if(!box.isConnected||id!==seq)return;
      hits=filterBooks(list,q,st,topic);
      stat.textContent=hits.length?(list.starterOnly?"प्रमुख सरकारी स्रोतों की सूची: ":"उपलब्ध सूची: ")+hits.length+" कानून मिले।": "इस सूची में कानून नहीं मिला। नीचे सरकारी स्रोत से खोजें।";
      render();if(!hits.length)external.open=true;
    }catch(_){if(box.isConnected&&id===seq){stat.textContent="कानूनों की स्थानीय सूची नहीं खुली। सरकारी India Code से खोज सकते हैं।";external.open=true;}}
    finally{if(box.isConnected&&id===seq)findBtn.disabled=false;}
  };
  const clear=()=>{seq++;topic="";hits=[];input.value="";state.value="";box.innerHTML="";stat.textContent="";more.hidden=true;findBtn.disabled=false;input.focus();};
  $("#kgo").onclick=()=>{
    const st=state.value,raw=input.value.trim(),chosen=topic||BOOK_ALIASES[raw]||Object.keys(BOOK_TOPICS).find(k=>BOOK_TOPICS[k].hi===raw),word=BOOK_TOPICS[chosen]?.words[0]||raw;
    const key=BOOK_ALIASES[word]||word.toUpperCase();
    const q=[BOOK_NAMES[key]?.[0]||word,st&&st!=="central"?STATE_NAME[st]:""].filter(Boolean).join(" ");
    if(!q){location.href=ACT_LINKS[0][1];return;}location.href=icSearchUrl(q);
  };
  findBtn.onclick=find;$("#kreset").onclick=clear;
  input.oninput=()=>{topic="";seq++;findBtn.disabled=false;hits=[];box.innerHTML="";stat.textContent="";more.hidden=true;};
  input.onkeydown=e=>{if(e.key==="Enter"){find();}};
  state.onchange=find;
  more.onclick=()=>{visible+=20;const scroll=window.scrollY;render();window.scrollTo(0,scroll);};
  $("#ktopics").onclick=e=>{const b=e.target.closest("[data-topic]");if(!b)return;topic=b.dataset.topic;input.value=BOOK_TOPICS[topic].hi;find();};
  $("#kpopular").onclick=e=>{const b=e.target.closest("[data-book]");if(!b)return;topic="";state.value="central";input.value=b.dataset.book==="constitution"?"संविधान":b.dataset.book;find();};
  box.onclick=e=>{const b=e.target.closest("[data-faisle]");if(b)handoff("sc",{scQuery:b.dataset.faisle});};
  const handed=sessionStorage.getItem("kQuery"),focus=sessionStorage.getItem("kFocus");
  sessionStorage.removeItem("kQuery");sessionStorage.removeItem("kFocus");
  if(handed){input.value=handed;find();}else find();
  showLawUpdates(changes,focus);
  const mp=document.createElement("details");mp.className="panel";mp.innerHTML='<summary>राज्य — नियम, आदेश और कानूनी डेटा संग्रह</summary><select class="mp-state" aria-label="राज्य">'+Object.entries(STATE_CATALOGUE).map(([k,v])=>'<option value="'+k+'">'+v+'</option>').join("")+'</select><input class="search mp-query" placeholder="दस्तावेज / आदेश / स्रोत खोजें"><p class="hint mp-status">सूची खुल रही है…</p><div class="mp-results"></div>';
  changes.insertAdjacentElement("afterend",mp);const mpState=mp.querySelector(".mp-state");mpState.onchange=()=>showStateCatalogue(mp,mpState.value);mp.addEventListener("toggle",()=>{if(mp.open&&!mp.dataset.loaded){mp.dataset.loaded="1";showStateCatalogue(mp,mpState.value);}});
  // "राज्य के कानून" tile: open the state rules / orders section itself, not the same books list
  if(focus==="state"){mp.open=true;$("#view").prepend(mp);window.scrollTo(0,0);}
  getJSON("law_archive.json").then(async d=>{
    if(!box.isConnected)return;lawArchive=d;
    const base=await loadActs();if(!box.isConnected)return;
    const seen=new Set(base.map(x=>x.url));
    for(const r of Object.values(d.entries||{})){
      if(!Object.hasOwn(ARCHIVE_KIND_HI,r.type)||!r.catalogue_url||seen.has(r.catalogue_url)||!STATE_NAME[r.state])continue;
      if(!archivedLawLink(r.catalogue_url))continue;
      base.push({title:r.title,hi:r.hi,state:r.state,date:r.date,url:r.catalogue_url,archiveType:r.type,text:norm([r.title,r.hi,r.date,STATE_NAME[r.state],ARCHIVE_KIND_HI[r.type]].join(" "))});
      seen.add(r.catalogue_url);
    }
    base.starterOnly=false;
    if(!input.value&&!topic&&!hits.length&&stat.textContent==="")return;
    await find();
    if(box.isConnected)stat.textContent+=" · संग्रहित PDF: "+Number(d.last_run?.saved_sources||0);
  }).catch(()=>{});
}
function showFIR() {
  $("#view").innerHTML = $("#tpl-fir").innerHTML;
}

// --- Saved ---
function showSaved() {
  $("#view").innerHTML = $("#tpl-saved").innerHTML;
  results = saved(); shown = results.length;
  status(results.length ? `⭐ ${results.length} सहेजे गए फैसले (इसी फोन पर)` : "अभी कोई फैसला सेव नहीं है। किसी फैसले पर ☆ सेव दबाएँ।");
  if (results.length) render(""); else $("#results").innerHTML = "";
}

// --- Dhara search: BNS / BNSS / BSA (bundled: official text, BNSS First Schedule, old-law mapping) ---
const LAWS = { BNS: { file: "bns.json", old: "IPC" }, BNSS: { file: "bnss.json", old: "CrPC" }, BSA: { file: "bsa.json", old: "IEA" } };
const lawData = {};
async function loadLaw(law) {
  if (lawData[law]) return lawData[law];
  if(!LAWS[law]) throw new Error("Unknown law");
  const response=await fetch(LAWS[law].file); if(!response.ok) throw new Error("HTTP "+response.status);
  const d=await response.json(); if(!Array.isArray(d.sections)||!Array.isArray(d.old_to_new))throw new Error("Invalid bundled law data");
  d.sections.forEach(s => { s.text = s.text || ""; s.text_n = norm([s.title, s.no, s.chapter_title, (s.schedule || []).map(e => e.offence).join(" "), s.text].join(" ")); });
  Object.assign(d,SectionSearch.index(d));
  lawData[law] = d; return d;
}
const LAW_HI={
"BNS:103":["हत्या का दंड","(1) हत्या करने पर मृत्यु दंड या आजीवन कारावास और जुर्माना। (2) पाँच या अधिक व्यक्तियों का समूह मिलकर नस्ल, जाति, समुदाय, लिंग, जन्मस्थान, भाषा, व्यक्तिगत विश्वास या इसी तरह के आधार पर हत्या करे तो प्रत्येक सदस्य को मृत्यु दंड या आजीवन कारावास और जुर्माना।"],
"BNS:115":["स्वेच्छा से चोट पहुँचाना","जानबूझकर या चोट लगने की संभावना जानते हुए चोट पहुँचाना। उपधारा (2) में धारा 122(1) के अपवाद के अधीन अधिकतम एक वर्ष का कारावास या दस हजार रुपये तक जुर्माना या दोनों।"],
"BNS:318":["छल / धोखाधड़ी","धोखे से बेईमानी या कपटपूर्वक संपत्ति देने या रखने की सहमति दिलाना, या ऐसा कार्य या चूक कराना जिससे हानि हो या होने की संभावना हो। दंड उपधारा के अनुसार अलग है।"],
"BNS:351":["आपराधिक धमकी","व्यक्ति, प्रतिष्ठा या संपत्ति आदि को क्षति की धमकी देकर भय पैदा करना या किसी कार्य या चूक के लिए विवश करना। दंड उपधारा के अनुसार अलग है।"],
"BNS:352":["शांति भंग कराने के आशय से अपमान","जानबूझकर ऐसा अपमान करना जिससे लोक शांति भंग या अन्य अपराध होने की संभावना हो और ऐसा आशय या ज्ञान हो। अधिकतम दो वर्ष का कारावास या जुर्माना या दोनों।"],
"BNS:85":["पति या उसके रिश्तेदार द्वारा क्रूरता","महिला के पति या उसके रिश्तेदार द्वारा क्रूरता करने पर अधिकतम तीन वर्ष का कारावास और जुर्माना। क्रूरता की परिभाषा के लिए धारा 86 देखें।"]
};
function exactSchedule(s,no){const all=(s.schedule||[]).filter(e=>!e.heading);return String(no).includes("(")?all.filter(e=>SectionSearch.key(e.section)===SectionSearch.key(no)):all;}
// --- saar card: rule-based Hindi (saar.js), state box (gazette-verified only), offline ML Kit for the rest; AI is premium ---
let stateData=null;
async function loadStateData(){if(stateData)return stateData;try{const r=await fetch("state-amendments.json");stateData=r.ok?await r.json():{amendments:[]};}catch(_){stateData={amendments:[]};}return stateData;}
function stateBoxHtml(law,no){
  const st=pref("firState",""),opts=`<option value="">राज्य चुनें</option>`+Object.entries(Saar.STATES).map(([k,v])=>`<option value="${k}"${k===st?" selected":""}>${v}</option>`).join("");
  let body;
  if(!st)body="";
  else if(!stateData)body=`<div class="hint">राज्य का रिकॉर्ड खुल रहा है…</div>`;
  else{const hits=Saar.amendments(stateData,st,law,no);
    body=hits.length?hits.map(x=>`<div>${x.info?"ℹ️ <b>जानकारी</b> ·":x.disputed?"⚠️ <b>विवादित</b>"+(x.label?" — "+esc(x.label):"")+" ·":"✅"} <b>${esc(x.section)}</b> — ${esc(x.hi)}<div class="hint">अधिसूचना: ${esc(x.notification)} · ${esc(x.date.split("-").reverse().join("."))}${x.case?" · "+esc(x.case):""} · <a href="${esc(x.url)}">स्रोत ↗</a></div></div>`).join("")
      :`<div class="hint">इस धारा में ${esc(Saar.STATES[st])} का कोई सत्यापित राज्य संशोधन हमारे रिकॉर्ड में नहीं है। अंतिम पुष्टि राज्य के गजट से करें।</div>`;}
  return `<div class="state-box" data-law="${esc(law)}" data-no="${esc(no)}"><div><b>📍 राज्य संशोधन</b> <select class="state-pick" aria-label="राज्य">${opts}</select></div>${body}</div>`;
}
function refreshStateBoxes(root){root.querySelectorAll(".state-box").forEach(b=>{b.outerHTML=stateBoxHtml(b.dataset.law,b.dataset.no);});}
function mtKey(t){let h=0;for(let i=0;i<t.length;i++)h=(h*31+t.charCodeAt(i))|0;return "mt:"+h+":"+t.length;}
async function machineHindi(text){const k=mtKey(text),c=pref(k,"");if(c)return c;const r=await Tr.translate(text,"en-hi");putPref(k,r.text);return r.text;}
// titles/offences: only when the Hindi model is already on the phone (never a silent 30 MB download)
async function fillMachine(root){
  const els=[...root.querySelectorAll("[data-mt]:not(.mt)")];
  if(!els.length||typeof Tr==="undefined"||!Tr.available()||!(await Tr.ready()))return;
  for(const el of els){if(!el.isConnected||!el.dataset.mt)continue;try{const hi=await machineHindi(el.dataset.mt);if(el.isConnected){el.textContent=hi;el.title="मशीन अनुवाद";el.classList.add("mt");}}catch(_){return;}}
}
function attachHindi(out){
  if(!out.dataset.saar){out.dataset.saar="1";out.addEventListener("change",e=>{if(!e.target.matches(".state-pick"))return;putPref("firState",e.target.value);refreshStateBoxes(out);});}
  loadStateData().then(()=>{if(out.isConnected)refreshStateBoxes(out);});
  out.querySelectorAll("[data-full-hi]").forEach(b=>b.onclick=async()=>{
    const box=b.nextElementSibling;
    if(typeof Tr==="undefined"||!Tr.available()){box.textContent="यह सुविधा Android ऐप में है (फोन पर ऑफ़लाइन अनुवाद)।";return;}
    b.disabled=true;
    try{
      if(!(await Tr.ready())){if(window.Native&&!confirm("हिंदी अनुवाद मॉडल (लगभग 30 MB) एक बार डाउनलोड होगा। उसके बाद बिना इंटरनेट चलेगा। डाउनलोड करें?"))return;box.textContent="मॉडल डाउनलोड हो रहा है…";await Tr.download();}
      box.textContent="अनुवाद हो रहा है…";
      const r=await Tr.translate(b.dataset.fullHi,"en-hi",{},(d,t)=>{if(box.isConnected)box.textContent="अनुवाद हो रहा है… "+d+"/"+t;});
      if(box.isConnected){box.innerHTML=`<p class="hint">मशीन अनुवाद — मूल से मिलान करें।</p><div class="lawtext"></div>`;box.lastChild.textContent=r.text;box.lastChild.style.whiteSpace="pre-wrap";fillMachine(out);}
    }catch(e){if(box.isConnected)box.textContent=(e&&e.message)||"अनुवाद नहीं हुआ।";}
    finally{if(b.isConnected)b.disabled=false;}
  });
  fillMachine(out);
}
const COG = { yes: ["🔴 संज्ञेय (Cognizable)"], non: ["🟢 असंज्ञेय (Non-cognizable)"], depends: ["⚪ मूल अपराध के अनुसार"] };
const BAIL = { yes: ["🟢 जमानतीय (Bailable)"], non: ["🔴 अजमानतीय (Non-bailable)"], depends: ["⚪ मूल अपराध के अनुसार"] };
function sectionCard(law, s, why, requested=s.no) {
  const local=LAW_HI[law+":"+s.no];
  const sch=exactSchedule(s,requested);
  const rows = sch.map(e => { if(e.heading) return `<div class="hint"><b>${esc(e.offence)}</b></div>`;
    const pun=Saar.punishment(e.punishment), crt=Saar.court(e.court);
    return `<div class="sch"><div><b>${esc(e.section)}</b> · <span data-mt="${esc(e.offence)}">${esc(e.offence)}</span></div>
      <div>⚖️ <b>सजा:</b> ${pun?esc(pun):`<span class="hint">(मूल अनुसूची)</span> ${esc(e.punishment||"उपलब्ध नहीं")}`}</div>
      <div class="chips"><span class="chip">${esc((COG[e.cog] || ["?"])[0])}</span><span class="chip">${esc((BAIL[e.bail] || ["?"])[0])}</span><span class="chip">🏛️ ${esc(crt||e.court||"न्यायालय उपलब्ध नहीं")}</span></div></div>`; }).join("");
  const oldL = LAWS[law].old;
  const old = (s.old || []).length ? `<div class="hint">⇄ पुरानी ${oldL} धारा: <b>${s.old.map(esc).join(", ")}</b></div>` : `<div class="hint">⇄ ${oldL} का मिलान उपलब्ध तालिका में नहीं मिला</div>`;
  const none = law === "BNS" ? '<div class="hint">इस धारा का दंड / वर्गीकरण उपलब्ध तालिका में नहीं मिला। मूल कानून देखें।</div>' : "";
  return `<article class="card"><div class="hint">${esc(s.chapter)} ${esc(s.chapter_title || "")}${s.change === "new" ? ` · 🆕 नई धारा (${esc(oldL)} में नहीं)` : s.change === "changed" ? ` · ✏️ ${esc(oldL)} की तुलना में बदली` : ""}${why ? " · " + esc(why) : ""}</div>
    <b style="font-size:16px">${law} धारा ${esc(requested)} — ${local?esc(local[0]):`<span data-mt="${esc(s.title||"")}">${esc(s.title||"कानूनी प्रावधान")}</span>`}</b>
    ${local?`<p><b>सरल हिंदी सार:</b> ${esc(local[1])}</p>`:""}
    ${rows?`<div class="hint">केंद्रीय नियम — BNSS प्रथम अनुसूची</div>`+rows:none}
    <details class="compact-detail"><summary>⚖️ मूल पाठ, मिलान और स्रोत</summary>
    ${old}
    ${stateBoxHtml(law,requested)}
    <button class="btn wide" data-full-hi="${esc((s.title?s.title+"\n":"")+(s.text||""))}">📄 पूरी धारा हिंदी में (ऑफ़लाइन)</button><div class="hint" aria-live="polite"></div>
    <p class="hint">🔒 AI व्याख्या · पेड सदस्यता अभी उपलब्ध नहीं है।</p>
    <div class="section-actions"><button class="btn" data-section-action="judgment" data-law-id="${esc(law)}" data-no="${esc(s.no)}" data-title="${esc(s.title || "")}">कोर्ट पोर्टल पर फैसले खोजें ↗</button><button class="btn" data-section-action="draft" data-law-id="${esc(law)}" data-no="${esc(s.no)}">ड्राफ्ट 🔒</button><a class="btn fir-action" href="https://indiacode.gov.in/">आधिकारिक कानून ↗</a></div>
    <details><summary class="hint">📜 मूल धारा और अनुसूची (अंग्रेजी)</summary><div class="lawtext">${esc(s.title)}<br>${esc(s.text).replace(/\n/g, "<br>")}</div>${sch.map(e=>`<p>${esc(e.section)} — ${esc(e.offence)} · ${esc(e.punishment)} · ${esc(e.court)}</p>`).join("")}</details>
    </details>
  </article>`;
}
const HG = { hatya: "murder", qatl: "murder", katl: "murder", chori: "theft", dhokha: "cheating", dhokhadhadi: "cheating", balatkar: "rape",
  dahej: "dowry", marpeet: "hurt", maarpeet: "hurt", apaharan: "kidnapping", jaalsazi: "forgery", jalsazi: "forgery", dhamki: "intimidation",
  lootpaat: "robbery", loot: "robbery", daka: "dacoity", dakaiti: "dacoity", aatmahatya: "suicide", jua: "gambling", ghuskhori: "gratification",
  rishwat: "gratification", chhedkhani: "modesty", gali: "insult", apmaan: "insult", manhani: "defamation", jaali: "counterfeit", nakli: "counterfeit",
  jamanat: "bail", zamanat: "bail", giraftari: "arrest", griftari: "arrest", talashi: "search", hirasat: "custody", saboot: "evidence", gawah: "witness",
  gawahi: "evidence", bayan: "statement", kabooli: "confession", ikbal: "confession", sammaan: "summons", warant: "warrant", kurki: "attachment",
  ashtahar: "proclamation", nyayalay: "court", adalat: "court", appeal: "appeal", nigrani: "revision", chargesheet: "report", aarop: "charge" };
// Bail grounds block of the combined report: statutory ground first, then verified SC judgments.
function bailHtml(list) {
  if (!list.length) return "";
  const J = BailGrounds.J;
  return `<details class="compact-detail"><summary>⚖️ जमानत के आधार और सुप्रीम कोर्ट फैसले</summary>
    ${list.map(g => `<div class="bail-ground"><p><b>${esc(g.title)}</b><br>${esc(g.text)}<br><small>${esc(g.basis)}</small></p>
      ${g.cases.map(id => `<p class="hint">📘 <b>${esc(J[id].name)}</b> · ${esc(J[id].scr)} · ${esc(J[id].insc)}<br>${esc(J[id].held)}<br><small>${esc(J[id].old)}</small>
        <button type="button" class="btn" data-bail-pdf="${esc(BailGrounds.pdf(id))}">मूल फैसला PDF</button>${pdfTranslationButton(BailGrounds.pdf(id),J[id].name)}</p>`).join("")}</div>`).join("")}
    <p class="hint">फैसलों का सार उनकी मूल PDF के headnote से लिया गया है। पुराने फैसले CrPC के समय के हैं; BNSS की समान धारा साथ लिखी है। लागू होना मामले के तथ्यों पर निर्भर है; बहस से पहले पूरा फैसला पढ़ें।</p></details>`;
}
async function showCaseAnalysis() {
  $("#view").innerHTML=$("#tpl-case-analysis").innerHTML;
  const input=$("#case-input"),out=$("#case-results"),stat=$("#case-status"),sel=$("#special-act"),num=$("#special-no"),go=$("#case-go");
  const handed=sessionStorage.getItem("caseQuery"),defaultLaw=sessionStorage.getItem("caseDefault");sessionStorage.removeItem("caseQuery");sessionStorage.removeItem("caseDefault");if(handed)input.value=handed;if(defaultLaw)$("#case-law").value=defaultLaw;
  let data={acts:{}}, specialPromise;
  const specialPanel=sel.closest("details");
  const ensureSpecial=()=>specialPromise||(specialPromise=(async()=>{try{const res=await fetch("special-laws.json");if(!res.ok)throw Error();const loaded=await res.json();if(!loaded.acts)throw Error();data=loaded;if(out.isConnected){sel.innerHTML=Object.entries(data.acts).map(([k,a])=>`<option value="${esc(k)}">${esc(a.hi)} · ${esc(k)}</option>`).join("");examples();}return true;}catch(_){specialPromise=null;return false;}})());
  const examples=()=>{const a=data.acts[sel.value],box=$("#special-examples");box.innerHTML=a?Object.keys(a.rows).slice(0,12).map(n=>`<button class="btn" data-n="${esc(n)}">${esc(n)}</button>`).join(""):"";box.querySelectorAll("button").forEach(b=>b.onclick=()=>{num.value=b.dataset.n;runSpecial();});};
  const specialCard=(law,n)=>{
    const hit=CaseAnalysis.findSpecial(data,law,n);
    if(!hit)return `<article class="card"><b>${esc(law)} ${esc(n)}</b><p>कानून का स्थानीय रिकॉर्ड नहीं मिला।</p></article>`;
    const a=hit.act;
    return `<article class="card"><h3>${esc(a.name)} · धारा ${esc(n)}</h3><p class="hint">${hit.parent?"केवल मूल धारा का सारांश मिला":hit.row?"दर्ज नंबर का स्थानीय सारांश मिला":"इस नंबर का स्थानीय सारांश उपलब्ध नहीं"}</p>${hit.row?`<b>${esc(hit.row[0])}</b><p><b>सजा / प्रावधान:</b> ${esc(hit.row[1])}</p>${hit.parent?'<p class="hint">मूल धारा का सारांश है; उपधारा अलग सत्यापित नहीं है।</p>':""}`:'<p>इस धारा का स्थानीय विश्लेषण नहीं जोड़ा गया है। नीचे मूल कानून देखें।</p>'}<p><b>इस कानून की सामान्य प्रक्रिया:</b> ${esc(a.rule)}</p><a class="btn wide fir-action" href="${esc(a.source)}">मूल सरकारी कानून ↗</a></article>`;
  };
  let token=0;
  const runSpecial=async()=>{const id=++token;go.disabled=false;if(!await ensureSpecial()){if(out.isConnected&&id===token)stat.textContent="विशेष कानून का डेटा नहीं खुला। फिर प्रयास करें।";return;}if(!out.isConnected||id!==token)return;const n=num.value.trim().replace(/[०-९]/g,d=>String("०१२३४५६७८९".indexOf(d)));if(!/^\d{1,3}[A-Z]{0,2}(?:\([A-Z0-9]+\))*$/i.test(n)){stat.textContent="सही धारा नंबर लिखें।";return;}stat.textContent="विशेष कानून";out.innerHTML=specialCard(sel.value,n);out.scrollIntoView({block:"start"});};
  sel.onchange=()=>{num.value="";examples();};$("#special-go").onclick=runSpecial;specialPanel?.addEventListener("toggle",()=>{if(specialPanel.open)ensureSpecial();});
  go.onclick=async()=>{
    const rows=CaseAnalysis.unique(CaseAnalysis.split(input.value,$("#case-law").value));
    if(!rows.length||rows.length>40){stat.textContent="एक बार में 1 से 40 धाराएँ लिखें।";return;}
    const id=++token;go.disabled=true;stat.textContent="विश्लेषण हो रहा है…";out.innerHTML="";
    let parts=[],found=0, sources=[], flags=[], combo=[], others=[];
    try{for(const item of rows){
      if(!out.isConnected||id!==token)return;
      if(item.error){parts.push(`<article class="card"><b>${esc(item.raw)}</b><p>${esc(item.error)}</p></article>`);continue;}
      const p=CaseAnalysis.primary[item.law];
      if(!p){const available=await ensureSpecial();if(!out.isConnected||id!==token)return;if(!available){parts.push(`<article class="card">${esc(item.law)} ${esc(item.no)} — विशेष कानून का डेटा नहीं खुला। फिर प्रयास करें।</article>`);continue;}const hit=CaseAnalysis.findSpecial(data,item.law,item.no);if(hit?.row){found++;sources.push({law:item.law,no:item.no,parent:hit.parent,summary:hit.row,rule:hit.act.rule,source:hit.act.source});}others.push({label:item.law+" "+item.no,kind:"special"});flags.push({label:item.law+" "+item.no,note:"विशेष कानून की शर्तें अलग से जाँचें"});parts.push(specialCard(item.law,item.no));continue;}
      try{const d=await loadLaw(p[0]), parsed=SectionSearch.parse(item.no,p[0],p[1]),hits=SectionSearch.numeric(d,parsed);
      if(!hits.length){parts.push(`<article class="card"><b>${esc(item.law)} ${esc(item.no)}</b><p>उपलब्ध डेटा में रिकॉर्ड/मिलान नहीं मिला।</p><a href="https://indiacode.gov.in/">आधिकारिक स्रोत ↗</a></article>`);continue;}
      found++;if(p[0]!=="BNS")others.push({label:item.law+" "+item.no,kind:"procedure"});for(const h of hits){const sch=exactSchedule(h.section,p[1]==="old"?h.section.no:item.no);if(p[0]==="BNS")combo.push({label:p[1]==="old"?item.law+" "+item.no+" → BNS "+h.section.no:"BNS "+item.no,no:p[1]==="old"?h.section.no:item.no,entries:sch,mapped:p[1]==="old"});sources.push({law:item.law,no:item.no,mapped:p[1]==="old",newLaw:p[0],newNo:h.section.no,text:h.section.text,schedule:sch});flags.push({label:item.law+" "+item.no,note:p[1]==="old"?"केवल पुरानी-नई धारा का मिलान":sch.length?Array.from(new Set(sch.map(e=>(COG[e.cog]||["अज्ञात"])[0]+" · "+(BAIL[e.bail]||["अज्ञात"])[0]))).join(" / "):"वर्गीकरण की पुष्टि जरूरी"});}parts.push(`<div class="case-section"><h3>${esc(item.law)} ${esc(item.no)}</h3>${parsed.number!==parsed.base?'<p class="hint">मूल धारा का पाठ मिला है। माँगी गई उपधारा का पाठ अलग से सत्यापित नहीं है।</p>':""}${hits.map(h=>sectionCard(p[0],h.section,p[1]==="old"?item.law+" "+item.no+" → "+p[0]+" "+h.refs.join(", ")+" (तालिका)":"",p[1]==="old"?h.section.no:item.no)).join("")}</div>`);
      }catch(_){parts.push(`<article class="card">${esc(item.raw)} — स्थानीय डेटा नहीं खुला।</article>`);}
    }
    if(!out.isConnected||id!==token)return;const st=pref("firState","");await loadStateData();if(!out.isConnected||id!==token)return;
    const rep=CaseReport.build(combo,others,stateData,st);
    const scope = st ? (Saar.STATES[st] || st) : "केंद्रीय अनुसूची";
    const sectionDetails = parts.map((html, i) => {
      const row = rows[i];
      const label = row.error ? row.raw : row.law + " " + row.no;
      return `<details class="compact-detail"><summary>${esc(label)}</summary>${html}</details>`;
    }).join("");
    out.innerHTML = `<article class="card compact-report"><h3>धाराओं का सार</h3>
      <p class="hint">${rows.length} में से ${found} का रिकॉर्ड मिला · ${esc(scope)}</p>
      ${rep.out.length ? `<ul>${rep.out.map(o => `<li>${esc(o.title)}</li>`).join("")}</ul>` : ""}
      ${others.length || found < rows.length || combo.some(x=>x.mapped) ? '<p class="hint">कुछ धाराओं की अलग से पुष्टि करें।</p>' : ""}
      ${rep.out.length || rep.notes.length ? `<details class="compact-detail"><summary>ⓘ आधार और सीमाएँ</summary>
        ${rep.out.map(o => `<p><b>${esc(o.title)}</b><br>${esc(o.text)}<br><small>${esc(o.basis)}</small></p>`).join("")}
        ${rep.notes.map(n => `<p>${esc(n)}</p>`).join("")}</details>` : ""}
      ${bailHtml(BailGrounds.grounds(rep.rows, others.some(o => o.kind === "special")))}
      ${sectionDetails}
      ${sources.length ? '<p class="hint">🔒 AI विश्लेषण · पेड सदस्यता अभी उपलब्ध नहीं है।</p>' : ""}
    </article>`;
    attachHindi(out);stat.textContent="";
    }finally{if(out.isConnected&&id===token)go.disabled=false;}
  };
  const reset=document.createElement("button");reset.type="button";reset.className="btn wide";reset.textContent="नई खोज";go.after(reset);reset.onclick=()=>{token++;go.disabled=false;input.value="";num.value="";out.innerHTML="";stat.textContent="";input.focus();};
  if(handed)go.click();
  out.onclick=e=>{const pdf=e.target.closest("[data-bail-pdf]");if(pdf){N.openPdf(pdf.dataset.bailPdf);return;}const b=e.target.closest("[data-section-action]");if(!b)return;const {lawId,no,sectionAction}=b.dataset;if(sectionAction==="draft")handoff("draft",{draftSection:lawId+" "+no});else openJudgmentSection(lawId+" "+no,"sc");};
}
function showMapping() {
  $("#view").innerHTML=$("#tpl-mapping").innerHTML;
  const sel=$("#map-law"),input=$("#map-no"),out=$("#map-results"),stat=$("#map-status"),btn=$("#map-go");
  const targets={IPC:"BNS",CRPC:"BNSS",IEA:"BSA"};
  const samples={IPC:["302","420","498A"],CRPC:["154","438","41"],IEA:["65B","25"]};
  let seq=0;
  const examples=()=>{const box=$("#map-examples");box.innerHTML=samples[sel.value].map(n=>`<button type="button" class="btn" data-example="${esc(n)}">${esc(n)}</button>`).join("");box.querySelectorAll("button").forEach(b=>b.onclick=()=>{input.value=b.dataset.example;run();});};
  const clear=()=>{seq++;btn.disabled=false;input.value="";out.innerHTML="";stat.textContent="";input.focus();};
  const run=async()=>{
    const id=++seq,old=sel.value,target=targets[old],raw=input.value.trim();
    out.innerHTML="";btn.disabled=false;
    const p=SectionSearch.parse(raw,target,"old");
    if(!p.number||p.mode!=="old"||p.law!==target){stat.textContent="चुने गए पुराने कानून की एक सही धारा लिखें, जैसे "+samples[old][0]+"।";return;}
    btn.disabled=true;stat.textContent="मिलान खोज रहे हैं…";
    try {
      const d=await loadLaw(target);if(!out.isConnected||id!==seq)return;
      const hits=SectionSearch.numeric(d,p);
      stat.textContent=hits.length?"उपलब्ध तालिका में "+hits.length+" मिलान":"उपलब्ध तालिका में मिलान नहीं मिला। मूल कानून से जाँचें।";
      const warning='<p class="hint">यह तालिका-आधारित मिलान है, कानूनी समानता का प्रमाण नहीं। पुरानी धारा के उपभाग और घटना की तारीख के अनुसार लागू कानून मूल स्रोत से जाँचें।</p>';
      out.innerHTML=warning+hits.map(h=>`<article class="card"><p class="hint">पुरानी धारा: ${esc(old)} ${esc(p.number)}</p><b>नई धारा: ${esc(target)} ${esc(h.refs.join(", "))}</b><p>${esc(h.section.title||"")}</p><button class="btn wide" data-map-section="${esc(h.section.no)}">नई धारा का पूरा विवरण देखें</button></article>`).join("");
      out.querySelectorAll("[data-map-section]").forEach(b=>b.onclick=()=>handoff("dhara",{dLaw:target,dMode:"new",dQuery:b.dataset.mapSection}));
    }catch(_){if(out.isConnected&&id===seq)stat.textContent="कानून का डेटा नहीं खुला। फिर प्रयास करें।";}
    finally{if(out.isConnected&&id===seq)btn.disabled=false;}
  };
  sel.onchange=()=>{clear();examples();};$("#map-reset").onclick=clear;btn.onclick=run;input.onkeydown=e=>{if(e.key==="Enter")run();};examples();
}

function showDhara() {
  $("#view").innerHTML = $("#tpl-dhara").innerHTML;
  const sel=$("#dhara-law"),input=$("#dq"),out=$("#dres"),stat=$("#dhara-status"),btn=$("#dgo2");
  const oldIds={BNS:"IPC",BNSS:"CRPC",BSA:"IEA"},newIds={IPC:"BNS",CRPC:"BNSS",IEA:"BSA"};
  const handedLaw=sessionStorage.getItem("dLaw")||"",handedMode=sessionStorage.getItem("dMode")||"new",handed=sessionStorage.getItem("dQuery");
  ["dLaw","dMode","dQuery"].forEach(k=>sessionStorage.removeItem(k));
  sel.value=handedMode==="old"||handedMode==="ipc"?(oldIds[handedLaw]||"IPC"):(LAWS[handedLaw]?handedLaw:"");
  let seq=0;
  const examples=()=>{const nums={BNS:["103","318(4)","85"],IPC:["302","420","498A"],BNSS:["173","482","35"],CRPC:["154","438","41"],BSA:["63","23"],IEA:["65B","25"]}[sel.value]||[];const box=$("#dhara-examples");box.innerHTML=nums.map(n=>`<button class="btn" data-example="${esc(n)}">${esc(n)}</button>`).join("");box.querySelectorAll("button").forEach(b=>b.onclick=()=>{input.value=b.dataset.example;run();});};
  const run=async()=>{
    const raw=input.value.trim(),request=++seq;
    if(!raw){input.focus();return;}
    const multi=CaseAnalysis.split(raw,sel.value);if(multi.length>1||multi.some(x=>!x.error&&!CaseAnalysis.primary[x.law])){handoff("case-analysis",{caseQuery:raw,caseDefault:sel.value});return;}
    const single=multi.length===1&&!multi[0].error?multi[0]:null;
    if(!sel.value&&!single&&!SectionSearch.parse(raw,"BNS","new").explicit){out.innerHTML="";btn.disabled=false;stat.textContent="किस कानून की धारा या विषय खोजना है? ऊपर कानून चुनें।";sel.focus();return;}
    if(single)sel.value=single.law;
    const p=single?SectionSearch.parse(single.no,newIds[sel.value]||sel.value,newIds[sel.value]?"old":"new"):SectionSearch.parse(raw,newIds[sel.value]||sel.value||"BNS",newIds[sel.value]?"old":"new");
    if(p.explicit){sel.value=p.mode==="old"?oldIds[p.law]:p.law;examples();}
    out.innerHTML="";stat.textContent="धारा खोज रहे हैं…";btn.disabled=true;
    try{
      const d=await loadLaw(p.law);
      if(!out.isConnected||request!==seq)return;
      if(p.invalidNumber){stat.textContent="एक बार में एक सही धारा नंबर लिखें, जैसे 318(4)।";return;}
      if(p.number){
        const hits=SectionSearch.numeric(d,p);
        const label=p.mode==="old"?oldIds[p.law]:p.law;
        if(!hits.length){stat.textContent=label+" "+p.number+" का "+(p.mode==="old"?"मिलान उपलब्ध तालिका में":"रिकॉर्ड उपलब्ध डेटा में")+" नहीं मिला। आधिकारिक कानून से जाँच करें।";return;}
        stat.textContent=label+" "+p.number+" — "+hits.length+" परिणाम";
        const note=p.number!==p.base?'<p class="hint">मूल धारा का पाठ मिला है। माँगी गई उपधारा का पाठ अलग से सत्यापित नहीं है।</p>':"";
        out.innerHTML=note+hits.map(h=>sectionCard(p.law,h.section,p.mode==="old"?label+" "+p.number+" → "+p.law+" "+h.refs.join(", ")+" (तालिका के अनुसार)":"",p.mode==="old"?h.section.no:p.number)).join("");attachHindi(out);
        if(hits.length===1)rememberSection(p.law,String(hits[0].section.no));return;
      }
      if(p.mode==="old"){stat.textContent="पुरानी धारा के मिलान के लिए नंबर लिखें। विषय से सर्च करने के लिए नया कानून चुनें।";return;}
      const q=p.keyword.split(/\s+/).map(w=>HG[w.toLowerCase()]||w).join(" ");
      const ok=matcher(q);
      const head=s=>({text:norm([s.title,(s.schedule||[]).map(e=>e.offence).join(" ")].join(" "))});
      const hits=d.sections.filter(s=>ok({text:s.text_n})).map(s=>[s,(ok(head(s))?2:0)+((s.schedule||[]).length?1:0)]).sort((a,b)=>b[1]-a[1]).slice(0,40);
      stat.textContent=hits.length?hits.length+" परिणाम (अधिकतम 40)":"कोई परिणाम नहीं। धारा नंबर या दूसरा शब्द लिखें।";
      out.innerHTML=hits.map(([s])=>sectionCard(p.law,s,"")).join("");attachHindi(out);
    }catch(e){if(out.isConnected&&request===seq)stat.textContent="कानून का स्थानीय डेटा नहीं खुला। ऐप अपडेट करें या आधिकारिक कानून खोलें।";}
    finally{if(out.isConnected&&request===seq)btn.disabled=false;}
  };
  sel.onchange=()=>{seq++;btn.disabled=false;out.innerHTML="";stat.textContent="";examples();input.focus();};
  out.onclick=e=>{const b=e.target.closest("[data-section-action]");if(!b)return;const {lawId,no,sectionAction}=b.dataset;rememberSection(lawId,no);if(sectionAction==="draft")handoff("draft",{draftSection:lawId+" "+no});else openJudgmentSection(lawId+" "+no,"sc");};
  const reset=document.createElement("button");reset.type="button";reset.className="btn wide";reset.textContent="नई खोज";btn.after(reset);reset.onclick=()=>{seq++;btn.disabled=false;input.value="";out.innerHTML="";stat.textContent="";input.focus();};
  btn.onclick=run;input.onkeydown=e=>{if(e.key==="Enter")run();};examples();
  if(handed){input.value=handed;run();}
}

function pref(k, d) { try { return localStorage.getItem("adv." + k) ?? d; } catch (_) { return d; } }
function putPref(k, v) { try { localStorage.setItem("adv." + k, v); } catch (_) {} }
function applyPrefs() {
  const theme = pref("theme", "dark");
  document.documentElement.dataset.theme = theme === "system" ? (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark") : theme;
  document.documentElement.dataset.font = pref("font", "normal");
}
function recent() { try { const rows = JSON.parse(pref("recent", "[]")); return Array.isArray(rows) ? rows : []; } catch (_) { return []; } }
function rememberSection(law, no) {
  if (pref("history", "off") !== "on" || !LAWS[law] || !/^\d{1,3}[A-Z]{0,2}$/i.test(no)) return;
  const x = { law, no }; putPref("recent", JSON.stringify([x, ...recent().filter(y => y.law !== law || y.no !== no)].slice(0, 8)));
}
function handoff(tab, values) {
  Object.entries(values).forEach(([k,v]) => sessionStorage.setItem(k,v));
  if (location.hash === "#" + tab) route(); else location.hash = "#" + tab;
}
function searchRoute(q,kind){
  q=q.trim();if(!q)return;
  const p=SectionSearch.parse(q,"BNS","new");
  if((kind==="auto"||kind==="dhara")&&CaseAnalysis.split(q,"BNS").some(x=>!x.error)&&(CaseAnalysis.split(q,"BNS").length>1||CaseAnalysis.split(q,"BNS").some(x=>!x.error&&!CaseAnalysis.primary[x.law]))){handoff("case-analysis",{caseQuery:q,caseDefault:""});return;}
  if(kind==="auto")kind=p.number||p.explicit?"dhara":/\b(act|adhiniyam)\b|अधिनियम|कानून/i.test(q)?"kanoon":"sc";
  if(kind==="judgment-section"){openJudgmentSection(q,"");return;}
  if(kind==="dhara")handoff("dhara",{dLaw:p.explicit?p.law:"",dMode:p.mode,dQuery:q});
  else if(kind==="kanoon")handoff("kanoon",{kQuery:q});
  else if(kind==="hc")handoff("hc",{hcQuery:q});
  else handoff("sc",{scQuery:q});
}
function showRecent(id) {
  const el = $(id), rows = recent().filter(x => LAWS[x.law] && /^\d{1,3}[A-Z]{0,2}$/i.test(x.no));
  el.hidden = !rows.length || pref("history","off") !== "on";
  el.innerHTML = "<b>हाल में देखी धाराएँ</b><div class='chips'>" + rows.map((x,i) => `<button class="btn" data-recent="${i}">${esc(x.law)} ${esc(x.no)}</button>`).join("") + "</div>";
  el.querySelectorAll("[data-recent]").forEach(b => b.onclick = () => {const x=rows[+b.dataset.recent]; searchRoute(x.law+" "+x.no,"dhara");});
}
const JUDGMENT_LAWS = {IPC:"Indian Penal Code",BNS:"Bharatiya Nyaya Sanhita",CRPC:"Code of Criminal Procedure",BNSS:"Bharatiya Nagarik Suraksha Sanhita",IEA:"Indian Evidence Act",BSA:"Bharatiya Sakshya Adhiniyam",NI:"Negotiable Instruments Act",NDPS:"Narcotic Drugs and Psychotropic Substances Act"};
function judgmentSectionInput(raw) {
  const q=String(raw||"").trim().replace(/[०-९]/g,d=>String("०१२३४५६७८९".indexOf(d)));
  const law="(IPC|BNS|CRPC|CR\\.P\\.C\\.?|BNSS|IEA|BSA|NDPS|NI(?: ACT)?|आईपीसी)";
  const no="(\\d{1,3}[A-Z]{0,2}(?:\\s*\\([A-Z0-9]+\\))*)";
  const mark="(?:section|sec\\.?|धारा|dhara|u/s)";
  const m=q.match(new RegExp("^"+law+"\\s*(?:"+mark+"\\s*)?"+no+"$","i"));
  const rev=q.match(new RegExp("^(?:"+mark+"\\s*)?"+no+"\\s*(?:of\\s+)?"+law+"$","i"));
  const only=q.match(new RegExp("^"+mark+"\\s*"+no+"$","i")) || q.match(new RegExp("^"+no+"$","i"));
  const key=(m?m[1]:rev?rev[2]:"").toUpperCase().replace(/\\./g,"").replace(/ ACT$/,"").replace("आईपीसी","IPC");
  return m||rev||only?{law:key||"",no:(m?m[2]:rev?rev[1]:only[1]).replace(/\s/g,"").toUpperCase()}:null;
}
function judgmentQuery(law, number, other) {
  const v=String(number||"").trim().replace(/[०-९]/g,d=>String("०१२३४५६७८९".indexOf(d))).replace(/\s/g,"");
  const name=law==="OTHER"?String(other||"").trim():JUDGMENT_LAWS[law];
  return name&&/^\d{1,4}[A-Z]{0,2}(?:\([A-Z0-9]+\))*$/i.test(v)?"Section "+v.toUpperCase()+" "+name:"";
}
function openJudgmentSection(raw, court) {
  const p=judgmentSectionInput(raw)||{law:"",no:""};
  handoff("judgment-section",{judgmentLaw:p.law,judgmentNo:p.no,judgmentCourt:court||""});
}
function showJudgmentSection() {
  $("#view").innerHTML=$("#tpl-judgment-section").innerHTML;
  const law=$("#js-law"),no=$("#js-no"),other=$("#js-other"),query=$("#js-query"),stat=$("#js-status");
  const l=sessionStorage.getItem("judgmentLaw"),n=sessionStorage.getItem("judgmentNo"),court=sessionStorage.getItem("judgmentCourt");
  ["judgmentLaw","judgmentNo","judgmentCourt"].forEach(k=>sessionStorage.removeItem(k));
  if(JUDGMENT_LAWS[l])law.value=l;else {law.insertAdjacentHTML("afterbegin",'<option value="">कानून चुनें</option>');law.value="";}
  if(n)no.value=n;
  if(court==="hc") {const anchors=[...document.querySelectorAll('#view a.primary')];if(anchors.length===2)anchors[0].before(anchors[1]);}
  const update=()=>{
    other.hidden=$("#js-other-label").hidden=law.value!=="OTHER";
    query.value=judgmentQuery(law.value,no.value,other.value);
    $("#js-copy").disabled=!query.value;
    stat.textContent=query.value?"खोज शब्द तैयार हैं।":no.value.trim()?"कानून और सही धारा नंबर चुनें।":"";
  };
  law.onchange=no.oninput=other.oninput=update;update();
  $("#js-copy").onclick=async()=>{if(!query.value)return;try{await navigator.clipboard.writeText(query.value);stat.textContent="कॉपी हो गया। सरकारी पोर्टल खोलें।";}catch(_){query.focus();query.select();let copied=false;try{copied=document.execCommand("copy");}catch(_){}stat.textContent=copied?"कॉपी हो गया। सरकारी पोर्टल खोलें।":"खोज शब्द चुनकर Copy दबाएँ।";}};
}
// --- एक खोज, सब जगह: one box; MP patrika, Supreme Court, UP patrika and ILR at once (small files, fast),
// then on request the MP High Court's official list (every year) and other High Courts.
const KHOJ_LIMIT = 40;
function khojKind(q) {
  if (patrikaCite(q)) return "citation";
  if (cnrOf(q)) return "cnr";
  if (judgmentSectionInput(q) || /धारा|section|\bu\/s\b|अनुच्छेद|article/i.test(q)) return "dhara";
  if (/^[A-Z.()-]{2,14}[\s/-]*\d{1,6}\s*\/\s*(19|20)\d{2}$/i.test(q)) return "case";
  return "text";
}
const KHOJ_KIND_NAME = { citation: "Citation", cnr: "CNR नंबर", dhara: "धारा / कानून", case: "केस नंबर", text: "नाम / विषय" };
async function showKhoj() {
  loadHcBackup();
  $("#view").innerHTML = $("#tpl-khoj").innerHTML;
  const input = $("#khoj-q"), handed = sessionStorage.getItem("khojQuery");
  sessionStorage.removeItem("khojQuery");
  $("#khoj-form").onsubmit = e => { e.preventDefault(); if (input.value.trim()) run(input.value.trim()); };
  if (handed) { input.value = handed; run(handed); } else input.focus();
  async function run(q) {
    const root = $("#k-mp"), kind = khojKind(q), counts = {};
    $("#khoj-sum").innerHTML = ""; $("#khoj-deep").hidden = true;
    ["#k-mp", "#k-up", "#k-ilr", "#results"].forEach(id => { $(id).innerHTML = ""; });
    document.querySelectorAll(".khoj-h").forEach(h => { h.hidden = true; });
    busy("सब जगह खोज रहे हैं: MP पत्रिका, Supreme Court, UP पत्रिका, ILR… (" + KHOJ_KIND_NAME[kind] + ")");
    const opt = { limit: KHOJ_LIMIT, quiet: true };
    const sc = (async () => {
      const m = await getManifest().catch(() => null);
      const data = await getJSON(m ? m.sc.file : "sc.json.gz");
      if (!data.items) data.items = data.rows.map(scItem);
      const cq = patrikaCite(q), ok = cq ? (it => it.extra.split(" · ").some(x => patrikaCite(x) === cq)) : matcher(q);
      return data.items.filter(ok);
    })().catch(() => null);
    const [mp, up, ilr, scHits] = await Promise.all([
      showPatrika($("#k-mp"), "", "", q, "mp", opt).catch(() => null),
      showPatrika($("#k-up"), "", "", q, "up", opt).catch(() => null),
      kind === "citation" || kind === "cnr" ? Promise.resolve(0) : showIlr($("#k-ilr"), "", "", q, opt).catch(() => null),
      sc]);
    if (!root.isConnected) return;
    results = (scHits || []).sort((x, y) => String(y.date).localeCompare(String(x.date)));
    shown = Math.min(PAGE, KHOJ_LIMIT); render(q);
    if (!results.length) $("#results").innerHTML = "";
    Object.assign(counts, { mp, sc: scHits ? scHits.length : null, up, ilr });
    const parts = [["mp", "MP पत्रिका"], ["sc", "Supreme Court"], ["up", "UP पत्रिका"], ["ilr", "ILR इलाहाबाद"]];
    for (const [k] of parts) { const h = $("#kh-" + k); h.hidden = !counts[k]; }
    $("#khoj-sum").innerHTML = '<div class="chips">' + parts.map(([k, n]) => counts[k] == null ? '<span class="tag">' + n + ': नहीं खुला</span>' :
      counts[k] ? '<a class="btn" href="#kh-' + k + '" data-jump="kh-' + k + '">' + n + " " + counts[k].toLocaleString("en-IN") + "</a>" : '<span class="tag">' + n + " 0</span>").join(" ") + "</div>";
    $("#khoj-sum").querySelectorAll("[data-jump]").forEach(a => a.onclick = e => { e.preventDefault(); $("#" + a.dataset.jump).scrollIntoView(); });
    const total = parts.reduce((t, [k]) => t + (counts[k] || 0), 0);
    status((total ? total.toLocaleString("en-IN") + " फ़ैसले मिले" : "इन जगहों में कुछ नहीं मिला") + " · \"" + esc(q) + "\" (" + KHOJ_KIND_NAME[kind] + ")" +
      (total > KHOJ_LIMIT ? " · हर जगह से पहले " + KHOJ_LIMIT + " दिखाए; पूरी सूची उस जगह के अपने पेज पर" : ""));
    $("#khoj-deep").hidden = false;
    $("#khoj-mphc").onclick = () => deepMphc(q);
    $("#khoj-hc").onclick = () => handoff("hc", { hcQuery: q });
    $("#khoj-up-hc").onclick = () => handoff("hc", { hcQuery: q, hcCourt: "allahabad" });
    $("#khoj-rj-hc").onclick = () => handoff("hc", { hcQuery: q, hcCourt: "rajasthan" });
    const dh = $("#khoj-dhara"); dh.hidden = kind !== "dhara"; dh.onclick = () => searchRoute(q, "dhara");
  }
  // Every year of the MP High Court's official list (mphc.gov.in), newest first, one year in memory at a time.
  async function deepMphc(q) {
    const btn = $("#khoj-mphc"); btn.disabled = true;
    try {
      const m = await getManifest(), c = m.hc.find(isMPHC), index = await getJSON("mphc_cit_index.json");
      const years = Object.keys(index?.years || {}).filter(y => /^\d{4}$/.test(y)).sort().reverse();
      const cq = patrikaCite(q), ok = cq ? ((it, a) => patrikaCite(a.citation) === cq) : matcher(q);
      let found = 0;
      for (const y of years) {
        if (!btn.isConnected) return;
        busy("MP हाई कोर्ट की आधिकारिक सूची: " + y + " (" + found.toLocaleString("en-IN") + " मिले)…");
        const extra = await mphcItems(c, [+y], ok);
        delete cache[index.years[y].file];
        found += addMphc(results, extra);
      }
      results.sort((x, y) => String(y.date).localeCompare(String(x.date)));
      shown = PAGE; render(q); $("#kh-sc").hidden = !results.length;
      status(found.toLocaleString("en-IN") + " फ़ैसले MP हाई कोर्ट की आधिकारिक सूची (" + years.at(-1) + "–" + years[0] + ") में मिले, Supreme Court के साथ नीचे।");
      $("#kh-sc").scrollIntoView();
    } catch (_) { status("MP हाई कोर्ट की सूची नहीं खुली; इंटरनेट जाँचकर फिर दबाएँ।"); btn.disabled = false; }
  }
}

function showSearch() {
  $("#view").innerHTML = $("#tpl-search").innerHTML;
  $("#legal-search").onsubmit = e => {e.preventDefault();searchRoute($("#legal-q").value,$("#legal-kind").value);};
  showRecent("#search-recent");
}
function showSettings() {
  $("#view").innerHTML = $("#tpl-settings").innerHTML;
  for(const [id,key,def] of [["pref-theme","theme","dark"],["pref-size","font","normal"],["pref-state","firState",""]]) {
    const el=$("#"+id); el.value=pref(key,def);
    el.onchange=()=>{putPref(key,el.value);applyPrefs();$("#pref-status").textContent="सेटिंग सेव हुई";};
  }
  const history=$("#pref-history");history.checked=pref("history","off")==="on";
  history.onchange=()=>{putPref("history",history.checked?"on":"off");if(!history.checked)putPref("recent","[]");};
  $("#clear-history").onclick=()=>{putPref("recent","[]");$("#pref-status").textContent="हिस्ट्री हटाई गई";};
}
const SUGGEST_FORM = "";   // switched off for now (owner will choose a new method)
function showHome() {
  $("#view").innerHTML = $("#tpl-home").innerHTML;
  $("#home-khoj").onsubmit = e => { e.preventDefault(); const q = $("#home-khoj-q").value.trim(); if (q) handoff("khoj", { khojQuery: q }); };
  showRecent("#home-recent");
  // 💡 सुझाव: the owner's Google Form (free); hidden until its link is set
  const sug=$("#suggest-tile");if(sug){if(SUGGEST_FORM)sug.href=SUGGEST_FORM;else sug.remove();}
  document.querySelectorAll(".tile").forEach(t => t.addEventListener("click", e => {
    if (t.dataset.soon) { e.preventDefault(); openSoon(t.dataset.soon); }
    if (t.dataset.state) sessionStorage.setItem("kFocus", "state");
    if (t.dataset.updates) sessionStorage.setItem("kFocus", "updates");
    if (t.dataset.ipc) sessionStorage.setItem("dMode", "old");
  }));
}
function openSoon(what) {
  $("#view").insertAdjacentHTML("afterbegin", `<section class="panel" id="soonmsg"><b>🛠️ ${esc(what)} — ban raha hai</b><p class="hint">Jald aayega.</p></section>`);
  const m = $("#soonmsg"); setTimeout(() => m && m.remove(), 6000); window.scrollTo(0, 0);
}

function route() {
  const tab = (location.hash || "#home").slice(1);
  const navTab = ["khoj","hc","sc","journal","dhara","kanoon","judgment-section","case-analysis","mapping"].includes(tab) ? "search" : tab;
  applyPrefs();
  document.querySelectorAll(".tabs a").forEach(a => a.classList.toggle("on", a.dataset.tab === navTab));
  results = []; shown = 0; selected.clear();
  const bar = $("#bulk"); if (bar) bar.remove();
  window.scrollTo(0, 0);
  if (tab === "hc") showHC(); else if (tab === "sc") showSC(); else if(tab === "journal") showJournal(); else if (tab === "saved") showSaved(); else if (tab === "kanoon") showKanoon(); else if (tab === "fir") showFIR(); else if (tab === "dhara") showDhara(); else if(tab==="mapping") showMapping(); else if(tab==="case-analysis") showCaseAnalysis(); else if (tab === "draft") Draft.render(); else if(tab === "search") showSearch(); else if(tab === "khoj") showKhoj(); else if(tab === "judgment-section") showJudgmentSection(); else if(tab === "settings") showSettings(); else if(tab === "anuvad") Tr.render(); else if(tab === "pdf") PdfTools.render(); else showHome();
}

document.addEventListener("click", e => { if (e.target.id === "refresh") refreshData(); });
function refreshData() {
  N.clearCache(); Object.keys(cache).forEach(k => delete cache[k]); manifest = null;
  fresh = true; setTimeout(() => { fresh = false; }, 60000);
  route();
};
window.addEventListener("hashchange", route);
route();
