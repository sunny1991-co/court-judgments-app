/* PDF tools, all on the phone (no server, files never leave the phone):
   JPG→PDF, Word→PDF, Excel→PDF, compress PDF, PDF→Word, PDF→Excel, PDF→JPG.
   Libraries (bundled in lib/, loaded only when a tool is used): pdf.js (read/render PDF, Apache-2.0),
   pdf-lib (make PDF, MIT), mammoth (read .docx, BSD-2), SheetJS (read/write Excel, Apache-2.0).
   Word/Excel → PDF go through Android's print dialog ("Save as PDF"), so the PDF keeps real text. */
const PdfTools = (() => {
  const TOOLS = [
    { id: "jpg2pdf", icon: "🖼️", name: "JPG से PDF", sub: "कई फोटो → एक PDF", accept: "image/*", multi: true },
    { id: "word2pdf", icon: "📝", name: "Word से PDF", sub: ".docx फाइल", accept: ".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document" },
    { id: "excel2pdf", icon: "📊", name: "Excel से PDF", sub: ".xlsx · .xls · .csv", accept: ".xlsx,.xls,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel,text/csv" },
    { id: "compress", icon: "🗜️", name: "PDF छोटी करें", sub: "Compress PDF", accept: "application/pdf" },
    { id: "pdf2word", icon: "📄", name: "PDF से Word", sub: "सिर्फ टेक्स्ट", accept: "application/pdf" },
    { id: "pdf2excel", icon: "📈", name: "PDF से Excel", sub: "सीधी टेबल वाली PDF", accept: "application/pdf" },
    { id: "pdf2jpg", icon: "🏞️", name: "PDF से JPG", sub: "हर पेज की फोटो", accept: "application/pdf" },
  ];
  const MAX = 40 * 1024 * 1024;
  const $ = s => document.querySelector(s);
  const h = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const N = () => window.Native || {};
  const ncall = (fn, ...a) => typeof AI !== "undefined" && AI.ncall ? AI.ncall(fn, ...a) : Promise.reject(new Error("bridge"));

  const loaded = {};
  function load(src) {
    if (!loaded[src]) loaded[src] = new Promise((res, rej) => {
      const s = document.createElement("script"); s.src = src;
      s.onload = res; s.onerror = () => { delete loaded[src]; rej(new Error("लाइब्रेरी लोड नहीं हुई: " + src)); };
      document.head.appendChild(s);
    });
    return loaded[src];
  }
  async function pdfjs() { await load("lib/pdf.min.js"); window.pdfjsLib.GlobalWorkerOptions.workerSrc = "lib/pdf.worker.min.js"; return window.pdfjsLib; }
  async function pdflib() { await load("lib/pdf-lib.min.js"); return window.PDFLib; }

  const base = name => (name || "file").replace(/\.[^.]+$/, "").replace(/[^A-Za-z0-9ऀ-ॿ_-]+/g, "_").slice(0, 60) || "file";
  const kb = n => n > 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB";
  function toB64(bytes) {
    let s = "";
    for (let i = 0; i < bytes.length; i += 32768) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 32768));
    return btoa(s);
  }
  // save to Downloads/Advocate (Android) or download (browser)
  async function save(name, mime, bytes) {
    if (N().saveB64) {
      const r = await ncall("saveB64", name, mime, toB64(bytes));
      if (!r.ok) throw new Error("सेव नहीं हुआ" + (r.error ? ": " + r.error : ""));
      return "Downloads/Advocate/" + name;
    }
    const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([bytes], { type: mime })); a.download = name; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 10000);
    return name;
  }
  // files a tool made: kept in memory until the advocate taps Download / Open / Send (nothing is saved by itself)
  let outFiles = [];
  function made(name, mime, bytes) { outFiles.push({ name, mime, bytes }); return name; }
  // open in a PDF / photo app, or send (WhatsApp, Gmail…) — through Android, the file stays on the phone until shared
  async function handOver(files, mode) {
    if (N().shareFiles) {
      const r = await ncall("shareFiles", JSON.stringify(files.map(f => ({ name: f.name, mime: f.mime, b64: toB64(f.bytes) }))), mode);
      if (!r.ok) throw new Error(r.error === "noapp" ? "इसे खोलने वाला कोई ऐप फोन में नहीं है" : "नहीं हुआ" + (r.error ? ": " + r.error : ""));
      return;
    }
    const blobs = files.map(f => new File([f.bytes], f.name, { type: f.mime }));
    if (mode === "share" && navigator.canShare && navigator.canShare({ files: blobs })) { await navigator.share({ files: blobs }); return; }
    const u = URL.createObjectURL(blobs[0]); window.open(u, "_blank"); setTimeout(() => URL.revokeObjectURL(u), 60000);
  }
  function printHtml(title, body) {
    const html = `<!doctype html><html><head><meta charset="utf-8"><title>${h(title)}</title><style>
      @page{size:A4;margin:16mm}body{font-family:"Noto Sans Devanagari","Noto Sans",sans-serif;font-size:11pt;line-height:1.45;color:#000}
      table{border-collapse:collapse;width:100%;margin:6px 0 14px;font-size:9.5pt}td,th{border:1px solid #888;padding:3px 5px;vertical-align:top}
      img{max-width:100%}h1,h2,h3{margin:10px 0 6px}.sheet{page-break-before:always}.sheet:first-child{page-break-before:auto}</style></head><body>${body}</body></html>`;
    if (N().printHtml) { N().printHtml(title, html); return; }
    const w = window.open("", "_blank"); if (!w) throw new Error("Popup बंद है"); w.document.write(html); w.document.close(); w.focus(); w.print();
  }
  const canvasBytes = (canvas, q) => new Promise((res, rej) => canvas.toBlob(b => b ? b.arrayBuffer().then(x => res(new Uint8Array(x))) : rej(new Error("फोटो नहीं बनी")), "image/jpeg", q));
  function loadImage(file) {
    return new Promise((res, rej) => {
      const url = URL.createObjectURL(file), img = new Image();
      img.onload = () => { URL.revokeObjectURL(url); res(img); };
      img.onerror = () => { URL.revokeObjectURL(url); rej(new Error("यह फोटो नहीं खुली: " + file.name)); };
      img.src = url;
    });
  }
  async function openPdf(file) {
    const lib = await pdfjs();
    return lib.getDocument({ data: new Uint8Array(await file.arrayBuffer()), isEvalSupported: false }).promise;
  }
  async function renderPage(page, scale) {
    const vp = page.getViewport({ scale });
    const c = document.createElement("canvas"); c.width = Math.ceil(vp.width); c.height = Math.ceil(vp.height);
    const ctx = c.getContext("2d"); ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, c.width, c.height);
    await page.render({ canvasContext: ctx, viewport: vp }).promise;
    return c;
  }
  // text lines of a page, with x positions (for Word and Excel)
  async function pageLines(page) {
    const tc = await page.getTextContent();
    const lines = [];
    for (const it of tc.items) {
      if (!it.str || !it.str.trim()) continue;
      const x = it.transform[4], y = Math.round(it.transform[5]);
      let line = lines.find(l => Math.abs(l.y - y) < 3);
      if (!line) { line = { y, items: [] }; lines.push(line); }
      line.items.push({ x, w: it.width || 0, t: it.str });
    }
    lines.sort((a, b) => b.y - a.y);
    lines.forEach(l => l.items.sort((a, b) => a.x - b.x));
    return lines;
  }

  // ---------- tools ----------
  const run = {
    async jpg2pdf(files, say) {
      const { PDFDocument } = await pdflib();
      const doc = await PDFDocument.create();
      const A4 = [595.28, 841.89], M = 18;
      for (let i = 0; i < files.length; i++) {
        say(`फोटो ${i + 1}/${files.length}…`);
        const img = await loadImage(files[i]);
        // phone photos are large: at most 2000 px on the long side, JPEG 85%
        const k = Math.min(1, 2000 / Math.max(img.naturalWidth, img.naturalHeight));
        const c = document.createElement("canvas"); c.width = Math.round(img.naturalWidth * k); c.height = Math.round(img.naturalHeight * k);
        const ctx = c.getContext("2d"); ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, c.width, c.height); ctx.drawImage(img, 0, 0, c.width, c.height);
        const jpg = await doc.embedJpg(await canvasBytes(c, 0.85));
        const land = c.width > c.height, [pw, ph] = land ? [A4[1], A4[0]] : A4;
        const s = Math.min((pw - 2 * M) / c.width, (ph - 2 * M) / c.height);
        const page = doc.addPage([pw, ph]);
        page.drawImage(jpg, { x: (pw - c.width * s) / 2, y: (ph - c.height * s) / 2, width: c.width * s, height: c.height * s });
      }
      const out = await doc.save();
      return [made(`${base(files[0].name)}${files.length > 1 ? "_" + files.length + "photos" : ""}.pdf`, "application/pdf", out), kb(out.length), { pdf: out }];
    },

    async word2pdf([file], say) {
      if (!/\.docx$/i.test(file.name)) throw new Error("सिर्फ .docx फाइल चलती है (पुरानी .doc को Word में .docx में सेव करें)");
      say("Word फाइल पढ़ी जा रही है…");
      await load("lib/mammoth.browser.min.js");
      const r = await window.mammoth.convertToHtml({ arrayBuffer: await file.arrayBuffer() });
      printHtml(base(file.name), r.value);
      return ["प्रिंट विंडो में “Save as PDF” चुनें", "", { html: r.value, title: base(file.name) }];
    },

    async excel2pdf([file], say) {
      say("Excel फाइल पढ़ी जा रही है…");
      await load("lib/xlsx.full.min.js");
      const wb = window.XLSX.read(new Uint8Array(await file.arrayBuffer()), { type: "array" });
      const body = wb.SheetNames.map(n => {
        const html = window.XLSX.utils.sheet_to_html(wb.Sheets[n], { header: "", footer: "" });
        return `<div class="sheet">${wb.SheetNames.length > 1 ? `<h3>${h(n)}</h3>` : ""}${html}</div>`;
      }).join("");
      printHtml(base(file.name), body);
      return ["प्रिंट विंडो में “Save as PDF” चुनें", "", { html: body, title: base(file.name) }];
    },

    async compress([file], say) {
      const { PDFDocument } = await pdflib();
      const src = await openPdf(file);
      // normal first (about 100 dpi, readable); if that is not smaller, once more at lower quality
      let out = null;
      for (const [scale, q, label] of [[1.4, 0.6, ""], [1.0, 0.45, " (ज़्यादा दबाव)"]]) {
        const doc = await PDFDocument.create();
        for (let n = 1; n <= src.numPages; n++) {
          say(`पेज ${n}/${src.numPages}${label}…`);
          const page = await src.getPage(n), vp = page.getViewport({ scale: 1 });
          const c = await renderPage(page, scale);
          const jpg = await doc.embedJpg(await canvasBytes(c, q));
          doc.addPage([vp.width, vp.height]).drawImage(jpg, { x: 0, y: 0, width: vp.width, height: vp.height });
        }
        out = await doc.save();
        if (out.length < file.size * 0.95) break;
      }
      if (out.length >= file.size * 0.95) throw new Error(`यह PDF पहले से छोटी है (${kb(file.size)}) — और छोटी नहीं हुई`);
      return [made(base(file.name) + "_chhoti.pdf", "application/pdf", out), `${kb(file.size)} → ${kb(out.length)} · टेक्स्ट अब चुना/कॉपी नहीं होगा`, { pdf: out }];
    },

    async pdf2word([file], say) {
      const src = await openPdf(file);
      let body = "", any = false;
      for (let n = 1; n <= src.numPages; n++) {
        say(`पेज ${n}/${src.numPages}…`);
        const lines = await pageLines(await src.getPage(n));
        if (lines.length) any = true;
        const gaps = lines.slice(1).map((l, i) => lines[i].y - l.y).filter(g => g > 0).sort((a, b) => a - b);
        const normal = gaps[Math.floor(gaps.length / 2)] || 12;
        let para = [], paras = [];
        lines.forEach((l, i) => {
          if (i && lines[i - 1].y - l.y > normal * 1.6 && para.length) { paras.push(para.join(" ")); para = []; }
          para.push(l.items.map(x => x.t).join(" ").replace(/\s+/g, " ").trim());
        });
        if (para.length) paras.push(para.join(" "));
        body += (n > 1 ? '<br style="page-break-before:always">' : "") + paras.map(p => `<p>${h(p.replace(/(\w)- (\w)/g, "$1$2"))}</p>`).join("");
      }
      if (!any) throw new Error("इस PDF में टेक्स्ट नहीं है (स्कैन की हुई है) — Word में नहीं बदल सकती");
      const doc = `<html xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:w="urn:schemas-microsoft-com:office:word"><head><meta charset="utf-8"><title>${h(base(file.name))}</title><style>body{font-family:"Times New Roman",serif;font-size:12pt}p{margin:0 0 8pt}</style></head><body>${body}</body></html>`;
      const bytes = new TextEncoder().encode("﻿" + doc);
      return [made(base(file.name) + ".doc", "application/msword", bytes), "सिर्फ टेक्स्ट — टेबल/डिज़ाइन Word में ठीक करें", { html: body, title: base(file.name) }];
    },

    async pdf2excel([file], say) {
      await load("lib/xlsx.full.min.js");
      const src = await openPdf(file);
      const wb = window.XLSX.utils.book_new();
      let any = false;
      for (let n = 1; n <= Math.min(src.numPages, 100); n++) {
        say(`पेज ${n}/${src.numPages}…`);
        const lines = await pageLines(await src.getPage(n));
        if (!lines.length) continue;
        any = true;
        // cells: words closer than 6 pt belong together; columns: cell start positions within 12 pt are one column
        const rows = lines.map(l => {
          const cells = [];
          for (const it of l.items) {
            const last = cells[cells.length - 1];
            if (last && it.x - (last.x + last.w) < 6) { last.t += " " + it.t; last.w = it.x + it.w - last.x; }
            else cells.push({ x: it.x, w: it.w, t: it.t });
          }
          return cells;
        });
        const starts = rows.flat().map(c => c.x).sort((a, b) => a - b), cols = [];
        for (const x of starts) if (!cols.length || x - cols[cols.length - 1] > 12) cols.push(x);
        const aoa = rows.map(cells => {
          const r = [];
          for (const c of cells) {
            let k = 0; while (k + 1 < cols.length && cols[k + 1] <= c.x + 6) k++;
            const v = c.t.trim(), num = /^-?[\d,]+(\.\d+)?$/.test(v) ? Number(v.replace(/,/g, "")) : null;
            r[k] = r[k] ? r[k] + " " + v : (num !== null && isFinite(num) && v.length < 16 ? num : v);
          }
          return Array.from(r, x => x === undefined ? "" : x);
        });
        window.XLSX.utils.book_append_sheet(wb, window.XLSX.utils.aoa_to_sheet(aoa), "Page " + n);
      }
      if (!any) throw new Error("इस PDF में टेक्स्ट नहीं है (स्कैन की हुई है) — Excel में नहीं बदल सकती");
      const out = new Uint8Array(window.XLSX.write(wb, { type: "array", bookType: "xlsx" }));
      const first = wb.SheetNames.slice(0, 3).map(n => `<h3>${h(n)}</h3>` + window.XLSX.utils.sheet_to_html(wb.Sheets[n], { header: "", footer: "" })).join("");
      return [made(base(file.name) + ".xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", out), "हर पेज अलग शीट में · कॉलम जाँच लें", { html: first + (wb.SheetNames.length > 3 ? `<p>… और ${wb.SheetNames.length - 3} शीट</p>` : ""), title: base(file.name) }];
    },

    async pdf2jpg([file], say) {
      const src = await openPdf(file);
      const names = [], imgs = [];
      for (let n = 1; n <= src.numPages; n++) {
        say(`पेज ${n}/${src.numPages}…`);
        const c = await renderPage(await src.getPage(n), 2);       // about 144 dpi
        const jpg = await canvasBytes(c, 0.9);
        names.push(made(`${base(file.name)}_page${n}.jpg`, "image/jpeg", jpg));
        if (imgs.length < 30) imgs.push(jpg);
      }
      return [names.length === 1 ? names[0] : `${names.length} फोटो`, "", { images: imgs }];
    },
  };

  // the made file is shown right here, below the result (PDF pages, photos, or the text/table)
  const urls = [];
  function clearPreview() { urls.splice(0).forEach(u => URL.revokeObjectURL(u)); const b = $("#pt-preview"); if (b) b.innerHTML = ""; }
  async function preview(box, pv) {
    if (!pv || !box) return;
    if (pv.pdf) {
      const lib = await pdfjs();
      const doc = await lib.getDocument({ data: pv.pdf.slice(), isEvalSupported: false }).promise;
      const shown = Math.min(doc.numPages, 30);
      box.innerHTML = `<p class="hint">👁️ बनी हुई PDF (${doc.numPages} पेज${doc.numPages > shown ? `, पहले ${shown} दिखाए` : ""}):</p>`;
      const w = Math.max(280, box.clientWidth || 360);
      for (let n = 1; n <= shown; n++) {
        if (!box.isConnected) return;
        const page = await doc.getPage(n), vp1 = page.getViewport({ scale: 1 });
        const c = await renderPage(page, Math.min(2.5, (w * (window.devicePixelRatio || 1)) / vp1.width));
        c.className = "pt-page"; c.setAttribute("aria-label", "पेज " + n); box.appendChild(c);
      }
    } else if (pv.images) {
      box.innerHTML = `<p class="hint">👁️ बनी हुई फोटो:</p>`;
      for (const b of pv.images) { const u = URL.createObjectURL(new Blob([b], { type: "image/jpeg" })); urls.push(u); const i = new Image(); i.src = u; i.className = "pt-page"; i.alt = "पेज"; box.appendChild(i); }
    } else if (pv.html) {
      // shown in a sandboxed frame: the file's own content can run nothing
      box.innerHTML = `<p class="hint">👁️ ${h(pv.title || "")} — पूर्वावलोकन:</p><iframe class="pt-frame" sandbox="" title="पूर्वावलोकन"></iframe>`;
      box.querySelector("iframe").srcdoc = `<!doctype html><meta charset="utf-8"><style>body{font-family:"Noto Sans Devanagari","Noto Sans",sans-serif;font-size:14px;line-height:1.5;color:#000;background:#fff;margin:10px}table{border-collapse:collapse;font-size:12px}td,th{border:1px solid #999;padding:2px 4px}img{max-width:100%}</style>${pv.html}`;
    }
  }

  function actions(files) {
    const box = $("#pt-actions"), msg = $("#pt-msg"), one = files.length === 1, pdf = files[0].mime === "application/pdf";
    box.innerHTML = `<button class="btn primary" data-a="save">⬇️ Download${one ? "" : ` (${files.length})`}</button>` +
      `<button class="btn" data-a="share">↗️ भेजें / Share</button>` + (one ? `<button class="btn" data-a="open">📂 ${pdf ? "PDF ऐप में" : "ऐप में"} खोलें</button>` : "");
    box.querySelectorAll("button").forEach(b => b.onclick = async () => {
      b.disabled = true;
      try {
        if (b.dataset.a === "save") {
          let where = "";
          for (let i = 0; i < files.length; i++) { msg.textContent = files.length > 1 ? `⏳ सेव ${i + 1}/${files.length}…` : "⏳ सेव…"; where = await save(files[i].name, files[i].mime, files[i].bytes); }
          msg.textContent = "✅ फोन में सेव: " + (files.length > 1 ? where.replace(/[^/]+$/, "") + ` (${files.length} फाइल)` : where);
          b.textContent = "✅ सेव हो गया"; return;
        }
        msg.textContent = "";
        await handOver(files, b.dataset.a);
      } catch (e) { msg.textContent = "❌ " + (e.message || e); }
      b.disabled = false;
    });
  }

  function render() {
    $("#view").innerHTML = `<section class="panel"><h1>📑 PDF टूल्स</h1>
      <p class="hint">सब कुछ फोन पर ही — फाइल किसी सर्वर पर नहीं जाती। बनी फाइल यहीं दिखेगी — फिर ⬇️ Download (Downloads/Advocate में), ↗️ भेजें या 📂 खोलें।</p></section>
      <div class="tiles">${TOOLS.map(t => `<a class="tile" href="#" data-tool="${t.id}"><span>${t.icon}</span><b>${h(t.name)}</b><small>${h(t.sub)}</small></a>`).join("")}</div>
      <section class="panel" id="pt-out" hidden><b id="pt-title"></b><p id="pt-status" class="hint" role="status"></p><div id="pt-actions" class="row" style="flex-wrap:wrap;gap:8px"></div><p id="pt-msg" class="hint" role="status"></p><div id="pt-preview"></div></section>
      <input type="file" id="pt-file" hidden>
      <p class="hint center">Word/Excel से PDF: फोन की प्रिंट विंडो खुलेगी — वहाँ “Save as PDF” चुनें। PDF छोटी करने पर पेज फोटो बन जाते हैं।</p>`;
    const input = $("#pt-file");
    let tool = null, busy = false;
    document.querySelectorAll("[data-tool]").forEach(a => a.onclick = e => {
      e.preventDefault();
      if (busy) return;
      tool = TOOLS.find(t => t.id === a.dataset.tool);
      input.value = ""; input.accept = tool.accept; input.multiple = !!tool.multi;
      input.click();
    });
    input.onchange = async () => {
      const files = [...input.files];
      if (!files.length || !tool) return;
      const out = $("#pt-out"), st = $("#pt-status");
      out.hidden = false; $("#pt-title").textContent = `${tool.icon} ${tool.name}`;
      const big = files.find(f => f.size > MAX);
      if (big) { st.textContent = `❌ फाइल बहुत बड़ी है (${kb(big.size)}) — 40 MB तक`; return; }
      busy = true; clearPreview(); outFiles = []; $("#pt-actions").innerHTML = "";
      try {
        const [where, note, pv] = await run[tool.id](files, m => { st.textContent = "⏳ " + m; });
        st.innerHTML = `✅ ${h(where)}${note ? "<br>" + h(note) : ""}`;
        if (outFiles.length) actions(outFiles.slice());
        try { await preview($("#pt-preview"), pv); } catch (e) { $("#pt-preview").textContent = "पूर्वावलोकन नहीं दिखा (फाइल सेव हो गई है)"; }
      } catch (e) {
        st.textContent = "❌ " + (e.message || e);
      } finally { busy = false; out.scrollIntoView({ behavior: "smooth", block: "nearest" }); }
    };
  }
  return { render, TOOLS, run };
})();
