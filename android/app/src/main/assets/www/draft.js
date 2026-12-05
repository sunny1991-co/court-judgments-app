// ✍️ AI Legal Drafting — first draft for an advocate to check. AI (user's own free key: Gemini / Groq / OpenRouter) writes it;
// the legal provisions it may rely on come from the official texts bundled in this app (BNS / BNSS / BSA),
// and every section number or case citation in the result is checked and flagged.
"use strict";
const Draft = (() => {
  const TYPES = {
    bail: ["Regular Bail Application", "Bail application in a non-bailable offence. Magistrate: BNSS 480; Sessions Court / High Court: BNSS 483. Bailable offence: BNSS 478.", ["BNSS:480", "BNSS:483", "BNSS:478"]],
    anticipatory: ["Anticipatory Bail Application", "Application for direction for grant of bail to a person apprehending arrest, BNSS 482, before the Court of Session or High Court.", ["BNSS:482"]],
    custody: ["Supurdginama / Interim custody application", "Request interim custody or release of seized property before the competent court. Use only facts and applicable provisions verified by advocate.", []],
    objection: ["Objection / Reply", "Prepare a point-by-point reply or objection to the application or pleading as supplied, with appropriate prayer.", []],
    criminal: ["Criminal Application (general)", "A criminal miscellaneous application to the court named, with the relief asked by the client.", []],
    police: ["Police Complaint / FIR application", "Written complaint to the SHO for registration of FIR (BNSS 173); if not registered, to the Superintendent of Police (BNSS 173(4)); application to Magistrate (BNSS 175(3)).", ["BNSS:173", "BNSS:175"]],
    suit: ["Civil Suit (Plaint)", "Plaint under Order VII of the Code of Civil Procedure, 1908: court, parties, cause of action, jurisdiction, valuation and court fee, relief, verification.", []],
    ws: ["Written Statement", "Written statement under Order VIII CPC: preliminary objections, para-wise reply, additional pleas, prayer, verification.", []],
    notice: ["Legal Notice", "Legal notice on behalf of the client: facts, legal position, demand, time limit, consequences.", []],
    affidavit: ["Affidavit", "Affidavit with deponent details, numbered paragraphs, verification with place and date.", []],
    cheque: ["Cheque Bounce Notice (Sec. 138 NI Act)", "Demand notice under section 138 of the Negotiable Instruments Act, 1881: cheque details, dishonour memo date and reason, demand to pay within 15 days of receipt of notice (notice to be sent within 30 days of the dishonour information).", []],
    property: ["Property Dispute Draft", "Draft for a property dispute (e.g. notice, or plaint for injunction / possession / partition) as the facts require.", []],
    family: ["Family Dispute Draft", "Family matter draft as the facts require (e.g. maintenance under BNSS 144, divorce / restitution petition under the personal law that applies).", ["BNSS:144"]],
    consumer: ["Consumer Complaint", "Complaint under the Consumer Protection Act, 2019 before the District Consumer Disputes Redressal Commission: deficiency / unfair trade practice, relief, documents list.", []],
    rti: ["RTI Application", "Application under section 6(1) of the Right to Information Act, 2005 to the Public Information Officer, with the information sought as clear numbered points and the fee.", []],
    other: ["Other Legal Application", "Any other legal application as described by the advocate.", []],
  };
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

  // official text for the provisions: the type's own provisions + what the advocate mentioned (old → new)
  async function grounding(type, facts) {
    const want = TYPES[type][2].map(x => x.split(":"));
    for (const [law, no] of mentioned(facts)) {
      if (NEW_OF[law]) {
        const d = await loadLaw(NEW_OF[law]);
        (d.oldIdx[no] || []).forEach(r => want.push([NEW_OF[law], (r.new.match(/^\d+[A-Z]?/) || [])[0], `${law} ${no}`]));
      } else want.push([law, no]);
    }
    const seen = new Set(), parts = [], notes = [];
    for (const [law, no, from] of want) {
      if (!LAWS[law] || seen.has(law + no)) continue;
      seen.add(law + no);
      const d = await loadLaw(law), s = d.byNo[no];
      if (!s) { notes.push(`${law} ${no} — ye dhara ${law} mein nahi mili`); continue; }
      const sch = (s.schedule || []).filter(e => !e.heading).map(e => `  ${e.section}: ${e.offence} — punishment: ${e.punishment}; ${e.cog === "yes" ? "cognizable" : e.cog === "non" ? "non-cognizable" : "as per offence"}; ${e.bail === "yes" ? "bailable" : e.bail === "non" ? "non-bailable" : "as per offence"}; triable by ${e.court}`).join("\n");
      parts.push(`### ${law} section ${s.no} — ${s.title}${from ? ` (corresponds to old ${from})` : ""}${(s.old || []).length ? ` [old ${LAWS[law].old} ${s.old.join(", ")}]` : ""}\n${s.text.slice(0, 2500)}${sch ? "\nBNSS First Schedule:\n" + sch : ""}`);
    }
    return { text: parts.join("\n\n"), notes };
  }

  // check the result: every cited section must exist in that law; case citations must be checked by hand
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

  const SYSTEM = `You draft Indian legal documents for an advocate, who will check and edit the draft before use.
Rules:
- Use the proper Indian court / office format for the document type, with the court or office name exactly as given.
- Use ONLY the facts given. Where something needed is missing (names, dates, numbers, addresses), write a blank like [________] or [नाम] — never invent facts.
- Cite statutory provisions only from the "OFFICIAL PROVISIONS" block (official text) or ones the advocate wrote; never invent section numbers. Consider the date of the offence and applicable commencement and savings provisions; do not assume all cases use new laws. If uncertain, leave a blank for advocate review.
- Adapt to the named state and court only if a supplied verified local format or rule supports it. Do not invent local court rules, fees, formats or jurisdiction.
- Do NOT cite any judgment / case law unless the advocate gave it.
- For bail: use the bailable / non-bailable and court details from the BNSS First Schedule lines given; argue the usual grounds that fit the facts (no prior record, cooperation, roots in society, parity, custody period, etc.) only where the facts support them.
- Output only the document text (no explanations), ready to edit: headings, numbered paragraphs, prayer, verification / signature block, place and date.`;

  const TRANSLATE = `Translate this Indian legal draft into formal legal Hindi (Devanagari) as used in Indian courts.
Keep the same structure, headings, numbering, paragraphs, names, dates, amounts, case / FIR numbers and every section number exactly.
Keep blanks like [________] as they are. Use standard Hindi legal terms (e.g. प्रार्थी, विपक्षी, अभियुक्त, जमानत, प्रार्थना). Do not add or drop anything. Output only the Hindi draft.`;

  function render() {
    const types = Object.entries(TYPES).map(([k, v]) => `<option value="${k}">${esc(v[0])}</option>`).join("");
    $("#view").innerHTML = `<section class="panel">
      <b>✍️ AI Drafting — vakil ke liye pehla draft</b>
      <label class="hint">Draft ka prakaar<select id="dt" class="search">${types}</select></label>
      <div class="row2"><label class="hint">Bhasha<select id="dl" class="search"><option value="Both">Dono (Hindi + English)</option><option>Hindi</option><option>English</option></select></label>
        <label class="hint">Rajya<select id="ds" class="search"><option>Uttar Pradesh</option><option>Madhya Pradesh</option><option>Rajasthan</option><option>Delhi</option><option>Other</option></select></label></div>
      <input id="dc" class="search" placeholder="Court / office (jaise: Court of Session, Lucknow / SHO, Thana Hazratganj)">
      <input id="dp1" class="search" placeholder="Aapka client (naam, pita ka naam, pata)">
      <input id="dp2" class="search" placeholder="Dusra paksh / opposite party (naam, pata)">
      <input id="dx" class="search" placeholder="FIR / case no., thana, dharayein (jaise: FIR 123/2025, BNS 318(4), IPC 420)">
      <textarea id="df" class="search" rows="6" placeholder="Tathya — kya hua, kab, kahan, kya maang hai (jitna detail, utna achha)"></textarea>
      <p class="hint">AI को ऊपर की जानकारी ${esc(AI.provName())} पर भेजी जाएगी (🔑 सेटिंग में बदलें)। अनावश्यक निजी जानकारी हटाएँ; स्थानीय प्रारूप की पुष्टि वकील करें।</p><label class="pref-check"><input type="checkbox" id="draft-consent"> सामग्री AI को भेजने की अनुमति</label><label class="pref-check"><input type="checkbox" id="draft-remember"> ड्राफ्ट की कॉपी इस फोन में सेव रखें (वैकल्पिक)</label><button id="dgo" class="btn primary wide">✍️ Draft banao</button>
      <p class="hint">⚖️ AI ka pehla draft — <b>vakil ki jaanch ke bina istemaal na karein</b>. Dharayein app ke sarkari paath se jodi jaati hain; galat dhara / judgment ka hawala hone par chetavani milegi.</p>
    </section>
    <div id="dout"></div>
    <section class="panel" id="dsaved"></section>`;
    $("#dt").value = ls.get("dType", "bail"); $("#dl").value = ls.get("dLang", "Both"); $("#ds").value = ls.get("dState", "Uttar Pradesh");
    const section=sessionStorage.getItem("draftSection");sessionStorage.removeItem("draftSection");if(section){$("#dx").value=section;}
    $("#dgo").onclick = make;
    showSaved();
  }

  async function make() {
    if (!$("#draft-consent") || !$("#draft-consent").checked) { toastMsg("AI को भेजने से पहले अनुमति चुनें"); return; }
    if (!AI.hasKey()) { AI.keyScreen(() => { AI.close(); make(); }); return; }
    const v = id => $(id).value.trim();
    const type = v("#dt"), lang = v("#dl"), state = v("#ds");
    if (!v("#df")) { $("#df").focus(); return; }
    ls.set("dType", type); ls.set("dLang", lang); ls.set("dState", state);
    const out = $("#dout"), keepDraft = $("#draft-remember").checked, btn = $("#dgo"); btn.disabled=true;
    out.innerHTML = '<section class="panel"><p class="hint">⏳ Sarkari dharayein jod rahe hain, phir AI draft likh raha hai… (20-60 second)</p></section>';
    try {
      const g = await grounding(type, [v("#dx"), v("#df")].join("\n"));
      const prompt = `DOCUMENT: ${TYPES[type][0]} — ${TYPES[type][1]}
LANGUAGE: ${lang === "Hindi" ? "Hindi (Devanagari), formal legal Hindi as used in Indian courts" : "English, formal Indian legal English"}
STATE: ${state}
COURT / OFFICE: ${v("#dc") || "[court / office]"}
CLIENT (our side): ${v("#dp1") || "[client]"}
OPPOSITE PARTY: ${v("#dp2") || "[opposite party]"}
CASE / FIR / SECTIONS: ${v("#dx") || "-"}
FACTS AND RELIEF WANTED:
${v("#df")}

OFFICIAL PROVISIONS (from the official Gazette text bundled in the app):
${g.text || "(none matched — do not cite section numbers you are not sure of; leave [section] blanks)"}`;
      const clean = t => t.replace(/^```\w*\n?|```$/g, "").trim();
      const first = lang === "Hindi" ? "Hindi" : "English";
      const p1 = lang === "Both" ? prompt.replace(/^LANGUAGE: .*$/m, "LANGUAGE: English, formal Indian legal English") : prompt;
      const versions = [{ lang: first, text: clean(await AI.generate([{ text: p1 }], SYSTEM)) }];
      if (lang === "Both") {
        // the Hindi version is a faithful translation of the same draft, so both say exactly the same
        out.innerHTML = '<section class="panel"><p class="hint">⏳ English draft ban gaya — ab usi ka Hindi roop ban raha hai…</p></section>';
        // offline on the phone (free, no Gemini quota); Gemini only where the phone translator is missing
        let hindi;
        if (typeof Tr !== "undefined" && Tr.available()) {
          try {
            if (!(await Tr.ready())) { out.innerHTML = '<section class="panel"><p class="hint">⏳ Pehli baar: Hindi bhasha-model download ho raha hai (~30 MB)…</p></section>'; await Tr.download(); }
            const names = [v("#dp1"), v("#dp2")].map(x => x.split(",")[0].trim()).filter(Boolean);
            const r = await Tr.translate(versions[0].text, "en-hi", { names });
            hindi = r.text;
            r.flags.filter(f => f.startsWith("❗")).forEach(f => g.notes.push("❗ Hindi anuvaad: " + f.replace(/^❗\s*/, "")));
            g.notes.push("Hindi roop phone par offline machine anuvaad se bana hai — kanooni shabd aur arth vakil zaroor jaanchein.");
          } catch (_) { hindi = null; }
        }
        if (!hindi) hindi = clean(await AI.generate([{ text: versions[0].text }], TRANSLATE));
        versions.unshift({ lang: "Hindi", text: hindi });
      }
      if(!out.isConnected) return;
      const all = versions.map(x => x.text).join("\n");
      const warn = [...g.notes.map(n => n.startsWith("❗") ? n : "ℹ️ " + n), ...(await check(all))];
      show(versions, warn, TYPES[type][0]);
      if(keepDraft) {const list = saved(); list.unshift({ at: new Date().toISOString().slice(0, 16).replace("T", " "), type: TYPES[type][0], versions }); ls.set("drafts", JSON.stringify(list.slice(0, 30))); showSaved();}
    } catch (e) {
      out.innerHTML = `<section class="panel"><p class="hint">❌ ${esc(e.message || e)}</p></section>`;
    } finally {btn.disabled=false;}
  }

  function show(versions, warn, title) {
    if (typeof versions === "string") versions = [{ lang: "", text: versions }];
    const out = $("#dout");
    const label = l => l === "Hindi" ? "🇮🇳 हिंदी" : l === "English" ? "🇬🇧 English" : "Draft";
    out.innerHTML = `<section class="panel">
      <b>📝 ${esc(title)} — draft (yahin badal sakte ho)</b>
      ${warn.length ? `<div class="warnbox">${warn.map(w => `<div>${esc(w)}</div>`).join("")}</div>` : '<div class="hint">✅ Draft ki sabhi BNS / BNSS / BSA dharayein sarkari paath mein maujood hain. Fir bhi vakil ek baar zaroor padhein.</div>'}
      ${versions.map((v, i) => `<div class="hint" style="margin-top:6px"><b>${label(v.lang)}</b></div>
        <textarea class="search dtext" data-i="${i}" rows="16">${esc(v.text)}</textarea>
        <div class="row2"><button class="btn" data-copy="${i}">📋 Copy</button><button class="btn" data-share="${i}">📤 Share</button></div>`).join("")}
      <div class="row2"><button class="btn primary" id="dword">📄 Word file${versions.length > 1 ? " (dono)" : ""}</button><button class="btn" id="dtxt">💾 Text file</button></div>
      <button class="btn wide" id="dpdf">📄 PDF सेव / प्रिंट</button><button class="btn wide" id="dsaveedit">💾 एडिट की हुई कॉपी फोन में रखें</button><p class="hint">⚖️ AI-generated draft — for legal practice only, not legal advice. Use after an advocate's review.</p>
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
    box.innerHTML = "<b>🗂️ Pichhle drafts (sirf is phone mein)</b>" + list.map((d, i) => `<div class="row2" style="align-items:center"><span class="hint">${esc(d.at)} · ${esc(d.type)}</span><div class="actions"><button class="btn" data-open="${i}">खोलें</button><button class="btn" data-remove="${i}">हटाएँ</button></div></div>`).join("");
    box.querySelectorAll("[data-remove]").forEach(b=>b.onclick=()=>{if(!confirm("यह सेव ड्राफ्ट हटाएँ?"))return;list.splice(+b.dataset.remove,1);ls.set("drafts",JSON.stringify(list));showSaved();});
    box.querySelectorAll("[data-open]").forEach(b => b.onclick = async () => { const d = list[+b.dataset.open]; const vs = d.versions || [{ lang: "", text: d.text }]; show(vs, await check(vs.map(x => x.text).join("\n")), d.type); window.scrollTo(0, 0); });
  }

  return { render, mentioned, check };
})();
