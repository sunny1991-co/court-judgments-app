// Court Judgments — search UI. All data comes through the native cache proxy (/data?u=...).
"use strict";
// Data: Cloudflare Pages mirror first (free CDN that copes with many users at once), GitHub release as fallback.
const MIRROR = "https://kaagazkit-faisla.pages.dev/";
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
  for (const base of [MIRROR, DATA]) {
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

// --- result rendering ---
function card(item, q) {
  const tags = [item.court, item.date, item.disposal].filter(Boolean).map(t => `<span class="tag">${esc(t)}</span>`).join("") +
    subjectsOf(item).filter(s => s !== "other").slice(0, 2).map(s => `<span class="tag subj-tag">${esc(SUBJECT_NAME[s])}</span>`).join("");
  const star = isSaved(item.id) ? "★ Saved" : "☆ Save";
  const pick = item.pdf ? `<label class="pick"><input type="checkbox" data-pick ${selected.has(item.id) ? "checked" : ""} aria-label="Chuno"></label>` : "";
  return `<article class="card${selected.has(item.id) ? " picked" : ""}" data-id="${esc(item.id)}">
    <h3>${pick}${highlight(item.title, q)}</h3>
    <div>${tags}</div>
    ${item.judge ? `<p class="meta">👨‍⚖️ ${highlight(item.judge, q)}</p>` : ""}
    ${item.extra ? `<p class="meta">${highlight(item.extra, q)}</p>` : ""}
    ${item.desc ? `<p class="desc">${highlight(item.desc, q)}</p>` : ""}
    <div class="actions">
      ${item.pdf ? `<button class="btn primary" data-act="open">📄 PDF kholo</button>
      <button class="btn" data-act="dl">⬇️ Download</button>
      <button class="btn" data-act="saar">🈯 Hindi / saar</button>` : `<span class="meta">PDF uplabdh nahi</span>`}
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
  const withPdf = results.filter(r => r.pdf).length;
  if (!withPdf) { if (bar) bar.remove(); return; }
  if (!bar) { bar = document.createElement("div"); bar.id = "bulk"; bar.className = "bulkbar"; document.body.appendChild(bar); }
  const n = [...selected].filter(id => results.some(r => r.id === id)).length;
  bar.innerHTML = `<button class="btn" id="ball">☑️ Sab chuno (${withPdf.toLocaleString("en-IN")})</button>
    ${n ? `<button class="btn" id="bnone">✕ Hatao</button><button class="btn primary" id="bdl">⬇️ Download (${n})</button>` : `<span class="meta">Judgment pe ☐ tick karo</span>`}`;
  $("#ball").onclick = () => { results.forEach(r => { if (r.pdf) selected.add(r.id); }); refreshPicks(); };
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
  const items = results.filter(r => r.pdf && selected.has(r.id));
  if (!items.length) return;
  if (items.length > BULK_MAX) { status(`⚠️ Ek baar mein ${BULK_MAX} tak. Abhi ${items.length.toLocaleString("en-IN")} chune hain — search ya saal chhota karo, ya kuch hatao.`); return; }
  const mb = Math.round(items.length * 0.25);
  if (!btn.dataset.sure) { btn.dataset.sure = "1"; btn.textContent = `⚠️ ${items.length} PDF (~${mb} MB) — pakka? Dobara dabao`; setTimeout(() => { delete btn.dataset.sure; bulkBar(); }, 5000); return; }
  btn.disabled = true;
  for (let i = 0; i < items.length; i++) {
    const it = items[i];
    const nm = (it.fileName || it.title).slice(0, 80);
    if (N.downloadQuiet) N.downloadQuiet(it.pdf, nm); else N.download(it.pdf, nm);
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
  if (!results.length) { box.innerHTML = subjectBar() + `<p class="empty">Kuch nahi mila. Doosre shabd ya saal try karo.</p>`; box.querySelectorAll("[data-subj]").forEach(b => b.onclick = () => setSubject(b.dataset.subj)); return; }
  box.innerHTML = subjectBar() + results.slice(0, shown).map(r => card(r, q)).join("") +
    (shown < results.length ? `<button class="btn more" id="more">Aur dikhao (${results.length - shown} baaki)</button>` : "");
  const more = $("#more");
  if (more) more.onclick = () => { shown += PAGE; render(q, true); };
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
  const b = e.target.closest("button[data-act]");
  if (!b) return;
  const id = b.closest(".card").dataset.id;
  const item = results.find(r => r.id === id) || saved().find(r => r.id === id);
  if (!item) return;
  const act = b.dataset.act;
  if (act === "open") N.openPdf(item.pdf);
  if (act === "dl") N.download(item.pdf, (item.fileName || item.title).slice(0, 80));
  if (act === "official") {
    // Cross-check on the court's own site: CNR is copied, the official search page opens.
    const url = item.id.startsWith("sc:") ? "https://www.sci.gov.in/judgements-case-no/"
      : "https://services.ecourts.gov.in/ecourtindia_v6/";
    if (N.openOfficial) N.openOfficial(url, item.cnr);
  }
  if (act === "saar") AI.open(item);
  if (act === "share") N.share(`${item.title}\n${item.court} · ${item.date}\n${item.pdf || ""}`);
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
  const handed = sessionStorage.getItem("scQuery");
  if (handed) { sessionStorage.removeItem("scQuery"); $("#q").value = handed; run(); }
}

// --- High Courts ---
function hcItem(r, court) {
  const [title, judge, cnr, date, disp, desc, bench, file, year] = r;
  return {
    id: "hc:" + (cnr || file) + ":" + date, court: court.name, title, date, disposal: disp, judge, desc,
    extra: [cnr, bench].filter(Boolean).join(" · "),
    cnr: cnr || "",
    pdf: file ? `${HC_PDF}year=${year}/court=${court.code}/bench=${bench}/${file}` : "",
    fileName: `${court.code}_${date}_${cnr || file}`,
    text: norm([title, judge, cnr, desc, disp].join(" ")),
  };
}

async function showHC() {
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
        try { data = await getJSON(s.files[k]); } catch (e) { status("❌ Data download nahi hua. Internet check karo."); return false; }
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
      if (!(await scan(c, shards, it => inDates(it, d1 <= d2 ? d1 : d2, d1 <= d2 ? d2 : d1) && okq(it), "tareekh", false))) return;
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
      try { data = await getJSON(s.files[k]); } catch (e) { status("❌ Data download nahi hua. Internet check karo."); return; }
      for (const r of data.rows) { const it = hcItem(r, c); if (ok(it)) results.push(it); }
      if (s.files.length > 1) delete cache[s.files[k]];
    }
    shown = PAGE;
    status(`${results.length.toLocaleString("en-IN")} judgments mile — ${esc(c.name)}, ${esc(s.label)}` + (q ? ` · "${esc(q)}"` : ""));
    render(q);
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
  ["Uttar Pradesh ke adhiniyam", icSearchUrl("Uttar Pradesh")],
  ["Madhya Pradesh ke adhiniyam", icSearchUrl("Madhya Pradesh")],
  ["Rajasthan ke adhiniyam", icSearchUrl("Rajasthan")],
  ["Delhi ke adhiniyam", icSearchUrl("Delhi")],
  ["📰 Gazette (Bharat ka Rajpatra) — naye notification", "https://egazette.gov.in/"],
];
function linkList(list) {
  return list.map(([t, u, n]) => `<a class="btn wide" style="text-align:left;text-decoration:none" href="${esc(u)}">${esc(t)} ↗${n ? `<br><small class="hint">${esc(n)}</small>` : ""}</a>`).join("");
}
const STATE_NAME = { central: "Kendra", up: "Uttar Pradesh", mp: "Madhya Pradesh", rj: "Rajasthan", dl: "Delhi" };
let acts = null;  // in-app act list (approved data from the phone collector), null = not published yet
async function loadActs() {
  if (acts) return acts;
  const d = await getJSON("acts.json");
  const cols = d.cols;
  acts = d.rows.map(r => { const a = {}; cols.forEach((c, i) => { a[c] = r[i]; }); a.text = norm([a.title, a.no, a.year, STATE_NAME[a.state]].join(" ")); return a; });
  acts.updated = d.updated || "";
  return acts;
}
// Judgment search words for an act: drop "The", "(...)", the year and a trailing "Act".
function faisleQuery(t) {
  return String(t).replace(/\([^)]*\)/g, " ").replace(/^\s*the\s+/i, "").replace(/,?\s*\d{4}\s*$/, "").replace(/\s+act\s*$/i, "").replace(/\s+/g, " ").trim();
}
function actCard(a) {
  const btn = (u, t) => u ? `<a class="btn" style="text-decoration:none" href="${esc(u)}">${t}</a>` : "";
  const amend = (a.amend || []).length ? `<details><summary class="hint">✏️ Sanshodhan / adhisuchna (${a.amend.length})</summary>${a.amend.map(([t, u]) => `<div><a href="${esc(u)}">${esc(t)} ↗</a></div>`).join("")}</details>` : "";
  return `<article class="card"><b>${esc(a.title)}</b>
    <div class="hint">${esc(STATE_NAME[a.state] || a.state)}${a.no ? " · Adhiniyam sankhya " + esc(a.no) : ""}${a.date ? " · " + esc(a.date) : ""}</div>
    ${amend}
    <div class="actions">${btn(a.pdf_en, "📄 PDF")}${btn(a.pdf_hi, "📄 हिन्दी")}${btn(a.url, "🔗 India Code")}
    <button class="btn" data-faisle="${esc(faisleQuery(a.title))}">⚖️ Is kanoon par faisle</button></div></article>`;
}
function showKanoon() {
  $("#view").innerHTML = $("#tpl-kanoon").innerHTML;
  $("#klinks").innerHTML = "<b>Seedhe kholo</b>" + linkList(ACT_LINKS);
  const icSearch = () => {
    const st = $("#kstate").value;
    const q = [$("#kq").value.trim(), st && st !== "central" ? STATE_NAME[st] : ""].filter(Boolean).join(" ");
    if (!q) { $("#kq").focus(); return; }
    location.href = icSearchUrl(q);
  };
  $("#kgo").onclick = icSearch;
  const box = $("#kresults");
  box.addEventListener("click", e => {
    const b = e.target.closest("[data-faisle]");
    if (b) { sessionStorage.setItem("scQuery", b.dataset.faisle); location.hash = "#sc"; }
  });
  const handed = sessionStorage.getItem("kQuery"), focus = sessionStorage.getItem("kFocus");
  sessionStorage.removeItem("kQuery"); sessionStorage.removeItem("kFocus");
  if (handed) $("#kq").value = handed;
  if (focus === "state") setTimeout(() => $("#kstate").focus(), 50);
  if (focus === "updates") setTimeout(() => { const c = $("#kchanges"); (c && !c.hidden ? c : $("#klinks")).scrollIntoView(); }, 600);
  loadActs().then(list => {
    $("#kfind").hidden = false;
    if (handed) setTimeout(() => $("#kfind").click(), 0);
    $("#kstatus").textContent = `📜 App mein ${list.length.toLocaleString("en-IN")} adhiniyam (India Code se, jaanch ke baad)${list.updated ? " · " + list.updated : ""}. Na mile to 🌐 India Code par dhoondho.`;
    const find = () => {
      const q = $("#kq").value.trim(), st = $("#kstate").value, ok = q ? matcher(q) : () => true;
      const hits = list.filter(a => (!st || a.state === st) && ok(a)).slice(0, 200);
      box.innerHTML = hits.length ? hits.map(actCard).join("") : `<section class="panel"><p class="hint">App mein nahi mila — 🌐 India Code par dhoondho.</p></section>`;
    };
    $("#kfind").onclick = find;
    $("#kq").addEventListener("keydown", e => { if (e.key === "Enter") find(); });
    $("#kstate").onchange = () => { if ($("#kq").value.trim()) find(); };
  }).catch(() => {
    $("#kq").addEventListener("keydown", e => { if (e.key === "Enter") icSearch(); });
  });
  getJSON("acts_changes.json").then(d => {
    const ch = (d.changes || []).slice(0, 25);
    if (!ch.length) return;
    const lab = { new: "🆕 Naya", amend: "✏️ Sanshodhan", changed: "🔄 Badla", removed: "❌ Hata" };
    const sec = $("#kchanges"); sec.hidden = false;
    sec.innerHTML = "<b>🆕 Naye badlaav</b>" + ch.map(c => `<div class="hint">${lab[c.type] || ""} · ${esc(STATE_NAME[c.state] || "")} · ${esc(c.seen)}<br><a href="${esc(c.url)}">${esc(c.title)} ↗</a></div>`).join("");
  }).catch(() => {});
}
function showFIR() {
  $("#view").innerHTML = $("#tpl-fir").innerHTML;
  const sel = $("#fir-favorite"), list = $(".fir-list");
  const initial = [...list.children];
  const arrange = () => {
    const key = sel.value;
    initial.forEach(el => list.appendChild(el));
    const fav = initial.find(el => el.dataset.state === key);
    if (fav) list.prepend(fav);
  };
  sel.value = pref("firState", ""); arrange();
  sel.onchange = () => { putPref("firState", sel.value); arrange(); };
}

// --- Saved ---
function showSaved() {
  $("#view").innerHTML = $("#tpl-saved").innerHTML;
  results = saved(); shown = results.length;
  status(results.length ? `⭐ ${results.length} saved judgments (sirf is phone pe)` : "Abhi kuch saved nahi. Kisi judgment pe ☆ Save dabao.");
  if (results.length) render(""); else $("#results").innerHTML = "";
}

// --- Dhara search: BNS / BNSS / BSA (bundled: official text, BNSS First Schedule, old-law mapping) ---
const LAWS = { BNS: { file: "bns.json", old: "IPC" }, BNSS: { file: "bnss.json", old: "CrPC" }, BSA: { file: "bsa.json", old: "IEA" } };
const lawData = {};
async function loadLaw(law) {
  if (lawData[law]) return lawData[law];
  const d = await (await fetch(LAWS[law].file)).json();
  d.sections.forEach(s => { s.text = s.text || ""; s.text_n = norm([s.title, s.no, s.chapter_title, (s.schedule || []).map(e => e.offence).join(" "), s.text].join(" ")); });
  d.byNo = {}; d.sections.forEach(s => { d.byNo[s.no] = s; });
  d.oldIdx = {}; d.old_to_new.forEach(r => { const k = r.old.toUpperCase(); (d.oldIdx[k] = d.oldIdx[k] || []).push(r); });
  lawData[law] = d; return d;
}
const COG = { yes: ["🔴 संज्ञेय (Cognizable)"], non: ["🟢 असंज्ञेय (Non-cognizable)"], depends: ["⚪ Mool apradh ke anusaar"] };
const BAIL = { yes: ["🟢 जमानतीय (Bailable)"], non: ["🔴 अजमानतीय (Non-bailable)"], depends: ["⚪ Mool apradh ke anusaar"] };
function sectionCard(law, s, why) {
  const sch = s.schedule || [];
  const rows = sch.map(e => e.heading ? `<div class="hint"><b>${esc(e.offence)}</b></div>` :
    `<div class="sch"><div><b>${esc(e.section)}</b> · ${esc(e.offence)}</div>
      <div>⚖️ <b>Saza:</b> ${esc(e.punishment)}</div>
      <div class="chips"><span class="chip">${esc((COG[e.cog] || ["?"])[0])}</span><span class="chip">${esc((BAIL[e.bail] || ["?"])[0])}</span><span class="chip">🏛️ ${esc(e.court)}</span></div></div>`).join("");
  const oldL = LAWS[law].old;
  const old = (s.old || []).length ? `<div class="hint">⇄ Purani ${oldL} dhara: <b>${s.old.map(esc).join(", ")}</b></div>` : `<div class="hint">⇄ ${oldL} mein iske barabar dhara nahi (naya prawdhan)</div>`;
  const none = law === "BNS" ? '<div class="hint">Is dhara mein saza nahi (paribhasha / samanya niyam).</div>' : "";
  return `<article class="card"><div class="hint">${esc(s.chapter)} ${esc(s.chapter_title || "")}${s.change === "new" ? " · 🆕 Naya" : s.change === "changed" ? " · ✏️ Badla" : ""}${why ? " · " + esc(why) : ""}</div>
    <b style="font-size:16px">${law} dhara ${esc(s.no)} — ${esc(s.title || ((sch[0] || {}).offence) || "")}</b>
    ${rows || none}
    ${old}
    <div class="section-actions"><button class="btn" data-section-action="judgment" data-law-id="${esc(law)}" data-no="${esc(s.no)}" data-title="${esc(s.title || "")}">संबंधित फैसले खोजें</button><button class="btn" data-section-action="draft" data-law-id="${esc(law)}" data-no="${esc(s.no)}">ड्राफ्ट बनाएं</button><a class="btn fir-action" href="https://www.indiacode.nic.in/">आधिकारिक कानून ↗</a></div>
    <details${law !== "BNS" ? " open" : ""}><summary class="hint">📜 Dhara ka mool paath (official)</summary><div class="lawtext">${esc(s.text).replace(/\n/g, "<br>")}</div></details>
  </article>`;
}
const HG = { hatya: "murder", qatl: "murder", katl: "murder", chori: "theft", dhokha: "cheating", dhokhadhadi: "cheating", balatkar: "rape",
  dahej: "dowry", marpeet: "hurt", maarpeet: "hurt", apaharan: "kidnapping", jaalsazi: "forgery", jalsazi: "forgery", dhamki: "intimidation",
  lootpaat: "robbery", loot: "robbery", daka: "dacoity", dakaiti: "dacoity", aatmahatya: "suicide", jua: "gambling", ghuskhori: "gratification",
  rishwat: "gratification", chhedkhani: "modesty", gali: "insult", apmaan: "insult", manhani: "defamation", jaali: "counterfeit", nakli: "counterfeit",
  jamanat: "bail", zamanat: "bail", giraftari: "arrest", griftari: "arrest", talashi: "search", hirasat: "custody", saboot: "evidence", gawah: "witness",
  gawahi: "evidence", bayan: "statement", kabooli: "confession", ikbal: "confession", sammaan: "summons", warant: "warrant", kurki: "attachment",
  ashtahar: "proclamation", nyayalay: "court", adalat: "court", appeal: "appeal", nigrani: "revision", chargesheet: "report", aarop: "charge" };
function showDhara() {
  $("#view").innerHTML = $("#tpl-dhara").innerHTML;
  let mode = sessionStorage.getItem("dMode") || "new"; sessionStorage.removeItem("dMode");
  let law = sessionStorage.getItem("dLaw") || "BNS"; sessionStorage.removeItem("dLaw");
  const place = () => {
    const old = LAWS[law].old;
    $("#dm-ipc").textContent = `Purani ${old} → ${law}`;
    $("#dq").placeholder = mode === "old" ? `Purani ${old} dhara likho (jaise ${{ IPC: "302, 420, 498A", CrPC: "154, 438, 482", IEA: "65B, 101, 27" }[old]})`
      : { BNS: "Dhara no. (jaise 103) ya apradh (hatya, cheating, chori)", BNSS: "Dhara no. (jaise 480) ya vishay (jamaanat, giraftari, FIR)", BSA: "Dhara no. (jaise 63) ya vishay (electronic record, gawah, ikbal)" }[law];
  };
  document.querySelectorAll(".seg3 a").forEach(a => {
    a.classList.toggle("on", a.dataset.law === law);
    a.onclick = e => { e.preventDefault(); law = a.dataset.law; document.querySelectorAll(".seg3 a").forEach(x => x.classList.toggle("on", x === a)); place(); out.innerHTML = ""; if ($("#dq").value.trim()) run(); };
  });
  const setMode = m => { mode = m; $("#dm-bns").classList.toggle("on", m === "new"); $("#dm-ipc").classList.toggle("on", m === "old"); place(); };
  $("#dm-bns").onclick = e => { e.preventDefault(); setMode("new"); };
  $("#dm-ipc").onclick = e => { e.preventDefault(); setMode("old"); };
  const out = $("#dres");
  out.onclick=e=>{const b=e.target.closest("[data-section-action]");if(!b)return;const {lawId,no,title,sectionAction}=b.dataset;rememberSection(lawId,no);if(sectionAction==="draft")handoff("draft",{draftSection:lawId+" "+no});else openJudgmentSection(lawId+" "+no,"sc");};
  setMode(mode === "ipc" ? "old" : mode);
  const run = async () => {
    const q = $("#dq").value.trim();
    if (!q) { $("#dq").focus(); return; }
    let d; try { d = await loadLaw(law); } catch (e) { out.innerHTML = '<p class="hint">Data khul nahi paya.</p>'; return; }
    const oldL = LAWS[law].old;
    const num = (q.match(/^(?:ipc|crpc|iea|bns|bnss|bsa|आईपीसी|धारा|dhara|section|sec\.?|s\.)?\s*(\d{1,3}[a-z]{0,2})$/i) || [])[1];
    const oldQ = (q.match(/^(?:ipc|crpc|cr\.p\.c\.?|iea|evidence act|आईपीसी)\s*(\d{1,3}[a-z]{0,2})$/i) || [])[1];
    let hits = [];
    if (mode === "old" || oldQ) {
      const key = (oldQ || num || "").toUpperCase(), seen = new Set();
      (d.oldIdx[key] || []).forEach(r => { const base = (r.new.match(/^\d+[A-Z]?/) || [])[0]; if (base && d.byNo[base] && !seen.has(base)) { seen.add(base); hits.push([d.byNo[base], `${oldL} ${key} → ${law} ${r.new}`]); } });
      if(hits.length===1) rememberSection(law,String(hits[0][0].no));
      out.innerHTML = hits.length ? hits.map(h => sectionCard(law, ...h)).join("") : `<section class="panel"><p class="hint">${oldL} ${esc(key || q)} ka milaan ${law} mein nahi mila. Sahi number likho — ya ye dhara naye kanoon mein hata di gayi hai. (Dusra kanoon upar chuno.)</p></section>`;
      return;
    }
    if (num && d.byNo[num.toUpperCase()]) { hits = [[d.byNo[num.toUpperCase()], ""]]; rememberSection(law,num.toUpperCase()); }
    else {
      const q2 = q.split(/\s+/).map(w => HG[w.toLowerCase()] || w).join(" ");
      const ok = matcher(q2);
      const head = s => ({ text: norm([s.title, (s.schedule || []).map(e => e.offence).join(" ")].join(" ")) });
      hits = d.sections.filter(s => ok({ text: s.text_n })).map(s => [s, (ok(head(s)) ? 2 : 0) + ((s.schedule || []).length ? 1 : 0)])
        .sort((a, b) => b[1] - a[1]).slice(0, 40).map(([s]) => [s, ""]);
    }
    out.innerHTML = hits.length ? hits.map(h => sectionCard(law, ...h)).join("") : `<section class="panel"><p class="hint">Kuch nahi mila. Dusre shabd likho — ya upar dusra kanoon (BNS / BNSS / BSA) chuno.</p></section>`;
  };
  $("#dgo2").onclick = run;
  $("#dq").addEventListener("keydown", e => { if (e.key === "Enter") run(); });
  const handed = sessionStorage.getItem("dQuery"); sessionStorage.removeItem("dQuery");
  if (handed) { $("#dq").value = handed; run(); }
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
function searchRoute(q, kind) {
  q = q.trim(); if (!q) return;
  const clean = q.replace(/[०-९]/g, d => String("०१२३४५६७८९".indexOf(d)));
  const m = clean.match(/^(BNS|BNSS|BSA|IPC|CRPC|IEA|आईपीसी)\s*(?:धारा|section)?\s*(\d{1,3}[a-z]{0,2})$/i);
  const old = {IPC:"BNS", CRPC:"BNSS", IEA:"BSA", "आईपीसी":"BNS"};
  if (kind === "auto") kind = m || /^(?:धारा\s*|section\s*)?\d{1,3}[a-z]{0,2}$/i.test(clean) ? "dhara" : /\b(act|adhiniyam)\b|अधिनियम|कानून/i.test(q) ? "kanoon" : "sc";
  if(kind==="judgment-section"){openJudgmentSection(q,"");return;}
  if (kind === "dhara") { const l = m ? m[1].toUpperCase() : "BNS"; handoff("dhara", {dLaw:old[l] || l,dMode:old[l] ? "old":"new",dQuery:m ? m[2] : clean}); }
  else if (kind === "kanoon") handoff("kanoon",{kQuery:q});
  else if (kind === "hc") handoff("hc",{hcQuery:q});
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
  return m||rev||only?{law:key||"",no:(m?m[2]:rev?rev[1]:only[1]).replace(/\\s/g,"").toUpperCase()}:null;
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
    const v=no.value.trim().replace(/[०-९]/g,d=>String("०१२३४५६७८९".indexOf(d))).replace(/\\s/g,"");
    const name=law.value==="OTHER"?other.value.trim():JUDGMENT_LAWS[law.value];
    query.value=name&&/^\\d{1,3}[A-Z]{0,2}(?:\\([A-Z0-9]+\\))*$/i.test(v)?"Section "+v.toUpperCase()+" "+name:"";
    $("#js-copy").disabled=!query.value;stat.textContent="";
  };
  law.onchange=no.oninput=other.oninput=update;update();
  $("#js-copy").onclick=async()=>{if(!query.value)return;try{await navigator.clipboard.writeText(query.value);stat.textContent="कॉपी हो गया। सरकारी पोर्टल खोलें।";}catch(_){query.focus();query.select();stat.textContent="खोज शब्द चुनकर Copy दबाएँ।";}};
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
function showHome() {
  $("#view").innerHTML = $("#tpl-home").innerHTML;
  showRecent("#home-recent");
  document.querySelectorAll(".tile").forEach(t => t.addEventListener("click", e => {
    if (t.dataset.soon) { e.preventDefault(); openSoon(t.dataset.soon); }
    if (t.dataset.state) sessionStorage.setItem("kFocus", "state");
    if (t.dataset.updates) sessionStorage.setItem("kFocus", "updates");
    if (t.dataset.ipc) sessionStorage.setItem("dMode", "old");
  }));
}
function openSoon(what) {
  $("#view").insertAdjacentHTML("afterbegin", `<section class="panel" id="soonmsg"><b>🛠️ ${esc(what)} — ban raha hai</b><p class="hint">Ye hissa sarkari source (India Code / BNSS ki anusuchi / BPR&amp;D tulna-talika) se banaya ja raha hai, taaki har jaankari sahi aur pramaanit ho. Jald hi isi app mein aayega.</p></section>`);
  const m = $("#soonmsg"); setTimeout(() => m && m.remove(), 6000); window.scrollTo(0, 0);
}

function route() {
  const tab = (location.hash || "#home").slice(1);
  const navTab = ["hc","sc","dhara","kanoon","judgment-section"].includes(tab) ? "search" : tab;
  applyPrefs();
  document.querySelectorAll(".tabs a").forEach(a => a.classList.toggle("on", a.dataset.tab === navTab));
  results = []; shown = 0; selected.clear();
  const bar = $("#bulk"); if (bar) bar.remove();
  window.scrollTo(0, 0);
  if (tab === "hc") showHC(); else if (tab === "sc") showSC(); else if (tab === "saved") showSaved(); else if (tab === "kanoon") showKanoon(); else if (tab === "fir") showFIR(); else if (tab === "dhara") showDhara(); else if (tab === "draft") Draft.render(); else if(tab === "search") showSearch(); else if(tab === "judgment-section") showJudgmentSection(); else if(tab === "settings") showSettings(); else showHome();
}

$("#refresh").onclick = () => {
  N.clearCache(); Object.keys(cache).forEach(k => delete cache[k]); manifest = null;
  fresh = true; setTimeout(() => { fresh = false; }, 60000);
  route();
};
window.addEventListener("hashchange", route);
route();
