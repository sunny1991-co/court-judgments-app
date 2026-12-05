"use strict";
const Draft = (() => {
  const ls = { get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : v; } catch (e) { return d; } }, set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* full */ } } };
  const saved = () => { try { return JSON.parse(ls.get("drafts", "[]")); } catch (e) { return []; } };

  // sections the advocate mentioned, e.g. "BNS 318", "IPC 420", "धारा 103 BNS", "CrPC 438"
  function mentioned(text) {
    const out = [];
    const re = /\b(BNSS|BNS|BSA|IPC|CrPC|Cr\.P\.C\.?|IEA)\s*(?:की\s*)?(?:धारा|dhara|section|sec\.?|s\.|u\/s)?\s*(\d{1,3}[A-Z]{0,2})(?:\(\d+\))?|(?:धारा|dhara|section|sec\.?|u\/s)\s*(\d{1,3}[A-Z]{0,2})(?:\(\d+\))?\s*(?:of\s+(?:the\s+)?)?(BNSS|BNS|BSA|IPC|CrPC|IEA)/gi;
    let m;
    while ((m = re.exec(text))) {
      const law = (m[1] || m[4] || "").toUpperCase().replace(/\./g, "").replace("CRPC", "CrPC");
      const no = (m[2] || m[3] || "").toUpperCase();
      out.push([law === "CRPC" ? "CrPC" : law, no]);
    }
    return out;
  }
  const NEW_OF = { IPC: "BNS", CrPC: "BNSS", IEA: "BSA" };

  async function check(draft) {
    const warn = [];
    for (const [law, no] of mentioned(draft)) {
      if (LAWS[law]) { const d = await loadLaw(law); if (!d.byNo[no]) warn.push(`❗ ${law} ${no} — ye dhara ${law} mein maujood nahi. Hatao ya sahi karo.`); }
      else if (NEW_OF[law]) warn.push(`ℹ️ Draft mein purani ${law} ${no} likhi hai — 1 July 2024 ke baad ke maamle mein nayi ${NEW_OF[law]} dhara likho (Dhara search → Purani dhara).`);
    }
    const cites = draft.match(/\b(?:AIR\s+\d{4}|\(\d{4}\)\s*\d+\s*SCC|\d{4}\s+SCC\s+(?:OnLine\s+)?\w+|\d{4}\s+\(\d+\)\s*SCC|SCR\s+\d+|[A-Z][\w.]+\s+(?:vs?\.?|versus)\s+[A-Z][\w.]+)/g);
    if (cites) warn.push(`⚠️ Draft mein judgment ka hawala hai (${[...new Set(cites)].slice(0, 3).join("; ")}) — AI kabhi-kabhi galat hawala bana deta hai. Court mein dene se pehle asli judgment se zaroor milao.`);
    return [...new Set(warn)];
  }

  function render() {
    sessionStorage.removeItem("draftSection");
    $("#view").innerHTML = `<section class="panel"><h1>ड्राफ्ट</h1><p>🔒 नया AI ड्राफ्ट · पेड सदस्यता अभी उपलब्ध नहीं है।</p></section>
      <div id="dout"></div><section class="panel" id="dsaved" hidden></section>`;
    showSaved();
  }

  function show(versions, warn, title) {
    if (typeof versions === "string") versions = [{ lang: "", text: versions }];
    const out = $("#dout");
    const label = l => l === "Hindi" ? "🇮🇳 हिंदी" : l === "English" ? "🇬🇧 English" : "Draft";
    out.innerHTML = `<section class="panel">
      <b>📝 ${esc(title)} — ड्राफ्ट (यहाँ बदलाव करें)</b>
      ${warn.length ? `<div class="warnbox">${warn.map(w => `<div>${esc(w)}</div>`).join("")}</div>` : '<div class="hint">✅ Draft ki sabhi BNS / BNSS / BSA dharayein sarkari paath mein maujood hain. Fir bhi vakil ek baar zaroor padhein.</div>'}
      ${versions.map((v, i) => `<div class="hint" style="margin-top:6px"><b>${label(v.lang)}</b></div>
        <textarea class="search dtext" data-i="${i}" rows="16">${esc(v.text)}</textarea>
        <div class="row2"><button class="btn" data-copy="${i}">📋 Copy</button><button class="btn" data-share="${i}">📤 Share</button></div>`).join("")}
      <div class="row2"><button class="btn primary" id="dword">📄 Word file${versions.length > 1 ? " (dono)" : ""}</button><button class="btn" id="dtxt">💾 Text file</button></div>
      <button class="btn wide" id="dpdf">📄 PDF सेव / प्रिंट</button><button class="btn wide" id="dsaveedit">💾 एडिट की हुई कॉपी फोन में रखें</button><p class="hint">⚖️ इस्तेमाल से पहले वकील से जाँच कराएँ।</p>
    </section>`;
    out.scrollIntoView({ behavior: "smooth", block: "start" });
    const cur = () => [...document.querySelectorAll(".dtext")].map((t, i) => ({ lang: versions[i].lang, text: t.value }));
    const name = ext => "Draft_" + title.replace(/[^A-Za-z]+/g, "_").slice(0, 30) + "_" + new Date().toISOString().slice(0, 10) + ext;
    out.querySelectorAll("[data-copy]").forEach(b => b.onclick = () => { const t = cur()[+b.dataset.copy].text; navigator.clipboard ? navigator.clipboard.writeText(t).then(() => toastMsg("📋 Copy ho gaya")) : toastMsg("Copy nahi hua"); });
    out.querySelectorAll("[data-share]").forEach(b => b.onclick = () => { const t = cur()[+b.dataset.share].text; if (window.Native && Native.share) Native.share(t); else if (navigator.share) navigator.share({ text: t }); });
    $("#dword").onclick = () => save(name(".doc"), "application/msword", wordHtml(title, cur()));
    $("#dtxt").onclick = () => save(name(".txt"), "text/plain", cur().map(v => v.text).join("\n\n" + "=".repeat(40) + "\n\n"));
    $("#dpdf").onclick=()=>{if(window.Native && Native.printDraft)Native.printDraft(name(""),cur().map(v=>v.text).join("\n\n"+ "=".repeat(40)+"\n\n"));else toastMsg("PDF के लिए Android ऐप का नया संस्करण चाहिए");};
    $("#dsaveedit").onclick=()=>{const list=saved();list.unshift({at:new Date().toISOString().slice(0,16).replace("T"," "),type:title,versions:cur()});ls.set("drafts",JSON.stringify(list.slice(0,30)));showSaved();toastMsg("एडिट की हुई कॉपी सेव हुई");};
  }

  // Word opens an HTML document saved as .doc (keeps Hindi text and line breaks)
  function wordHtml(title, versions) {
    const one = t => esc(t).split(/\n{2,}/).map(p => `<p>${p.replace(/\n/g, "<br>")}</p>`).join("\n");
    const body = versions.map(v => one(v.text)).join('\n<br clear="all" style="page-break-before:always">\n');
    return `<html xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:w="urn:schemas-microsoft-com:office:word"><head><meta charset="utf-8"><title>${esc(title)}</title>
<style>body{font-family:"Mangal","Nirmala UI","Times New Roman",serif;font-size:13pt;line-height:1.5}p{margin:0 0 10pt}</style></head><body>${body}</body></html>`;
  }
  async function save(fname, mime, content) {
    if (window.Native && Native.saveFile) {
      const r = await AI.ncall("saveFile", fname, mime, content);
      toastMsg(r && r.ok ? "✅ Save ho gaya: Downloads/Advocate/" + fname : "Save nahi hua");
      return;
    }
    const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([content], { type: mime })); a.download = fname;
    document.body.appendChild(a); a.click(); a.remove();
  }
  function toastMsg(m) { const p = document.createElement("div"); p.className = "toastmsg"; p.textContent = m; document.body.appendChild(p); setTimeout(() => p.remove(), 2600); }

  function showSaved() {
    const list = saved(), box = $("#dsaved");
    if (!box) return;
    box.hidden = !list.length;
    box.innerHTML = "<b>🗂️ फोन में सेव ड्राफ्ट</b>" + list.map((d, i) => `<div class="row2" style="align-items:center"><span class="hint">${esc(d.at)} · ${esc(d.type)}</span><div class="actions"><button class="btn" data-open="${i}">खोलें</button><button class="btn" data-remove="${i}">हटाएँ</button></div></div>`).join("");
    box.querySelectorAll("[data-remove]").forEach(b=>b.onclick=()=>{if(!confirm("यह सेव ड्राफ्ट हटाएँ?"))return;list.splice(+b.dataset.remove,1);ls.set("drafts",JSON.stringify(list));showSaved();});
    box.querySelectorAll("[data-open]").forEach(b => b.onclick = async () => { const d = list[+b.dataset.open]; const vs = d.versions || [{ lang: "", text: d.text }]; show(vs, await check(vs.map(x => x.text).join("\n")), d.type); window.scrollTo(0, 0); });
  }

  return { render, mentioned, check };
})();
