"use strict";
// Sanyukt report for a case with several sections. No AI: every line comes from the BNSS First
// Schedule (bns.json), verified state entries (state-amendments.json) and the BNSS text of
// sections 2(1)(h), 35, 174, 283, 359, 478, 480, 483. Anything unclear is reported as unclear.
const CaseReport = (() => {
  const S = typeof Saar !== "undefined" ? Saar : require("./saar.js");

  // BNSS s.359 tables, copied from the official text (bnss.json, section 359)
  const FREE = {   // 359(1): without court permission
    "84": "पति और वह स्त्री", "115(2)": "जिसे चोट पहुँची", "122(1)": "जिसे चोट पहुँची", "122(2)": "जिसे चोट पहुँची",
    "126(2)": "जिसे रोका/परिरुद्ध किया गया", "127(2)": "जिसे रोका/परिरुद्ध किया गया", "127(3)": "जिसे परिरुद्ध किया गया",
    "127(4)": "जिसे परिरुद्ध किया गया", "127(6)": "जिसे परिरुद्ध किया गया", "131": "जिस पर हमला/आपराधिक बल प्रयोग हुआ",
    "133": "जिस पर हमला/आपराधिक बल प्रयोग हुआ", "136": "जिस पर हमला/आपराधिक बल प्रयोग हुआ",
    "302": "जिसकी धार्मिक भावनाएँ आहत करने का आशय था", "303(2)": "चुराई गई संपत्ति का स्वामी", "314": "दुर्विनियोजित संपत्ति का स्वामी",
    "316(3)": "संपत्ति का स्वामी", "317(2)": "चुराई गई संपत्ति का स्वामी", "317(5)": "चुराई गई संपत्ति का स्वामी",
    "318(2)": "जिससे छल हुआ", "319(2)": "जिससे छल हुआ", "320": "प्रभावित लेनदार", "321": "प्रभावित लेनदार",
    "322": "प्रभावित व्यक्ति", "323": "प्रभावित व्यक्ति",
    "324(2)": "जिसे हानि हुई (जब केवल निजी व्यक्ति की हानि हो)", "324(4)": "जिसे हानि हुई (जब केवल निजी व्यक्ति की हानि हो)",
    "325": "पशु का स्वामी", "326(a)": "जिसे हानि हुई (जब केवल निजी व्यक्ति की हानि हो)",
    "329(3)": "संपत्ति पर कब्ज़े वाला व्यक्ति", "329(4)": "संपत्ति पर कब्ज़े वाला व्यक्ति", "332(c)": "घर पर कब्ज़े वाला व्यक्ति",
    "345(3)": "जिसे हानि/क्षति हुई", "347(1)": "जिसे हानि/क्षति हुई", "349": "जिसे हानि/क्षति हुई",
    "351(2)": "जिसे धमकाया गया", "351(3)": "जिसे धमकाया गया", "352": "जिसका अपमान हुआ", "354": "जिसे विश्वास दिलाया गया",
    "356(2)": "जिसकी मानहानि हुई (राष्ट्रपति आदि वाले मामले छोड़कर)", "356(3)": "जिसकी मानहानि हुई", "356(4)": "जिसकी मानहानि हुई",
    "357": "जिससे सेवा-संविदा थी",
  };
  const COURT = {  // 359(2): with permission of the court where the prosecution is pending
    "79": "वह स्त्री", "82(1)": "पति या पत्नी", "88": "वह स्त्री", "117(2)": "जिसे चोट पहुँची", "125(a)": "जिसे चोट पहुँची",
    "125(b)": "जिसे चोट पहुँची", "135": "जिस पर हमला/बल प्रयोग हुआ", "306": "चुराई गई संपत्ति का स्वामी",
    "316(2)": "संपत्ति का स्वामी", "316(4)": "संपत्ति का स्वामी", "318(3)": "जिससे छल हुआ", "318(4)": "जिससे छल हुआ",
  };
  const key = s => String(s).replace(/\s+/g, "");
  function compound(no) {
    const k = key(no);
    if (FREE[k]) return { kind: "free", who: FREE[k] };
    if (COURT[k]) return { kind: "court", who: COURT[k] };
    const base = k.replace(/\(.*$/, "");
    const subs = [...Object.keys(FREE), ...Object.keys(COURT)].filter(x => x.startsWith(base + "("));
    if (k === base && subs.length) return { kind: "depends", subs };
    return { kind: "none" };
  }

  // maximum punishment as a rank: death 3, life 2, otherwise years (null if the text cannot be read)
  function maxOf(p) {
    const t = String(p || "");
    if (!t || !/imprisonment|fine|death/i.test(t) || /same as|punishment for|original sentence|longest term|one half/i.test(t)) return null;
    if (/death/i.test(t)) return { rank: 3, years: Infinity };
    if (/life|natural life/i.test(t)) return { rank: 2, years: Infinity };
    let y = 0, seen = false;
    for (const m of t.matchAll(/(\d+|one)\s+(years?|months?|hours?)/gi)) {
      const n = m[1].toLowerCase() === "one" ? 1 : +m[1], u = m[2].toLowerCase();
      y = Math.max(y, u.startsWith("year") ? n : u.startsWith("month") ? n / 12 : n / 8760); seen = true;
    }
    if (!seen) return /^fine/i.test(t.trim()) ? { rank: 1, years: 0 } : null;
    return { rank: 1, years: y };
  }
  const COURT_RANK = { "Court of Session.": 3, "Magistrate of the first class.": 2, "Any Magistrate.": 1 };

  // items: [{label, no, entries:[schedule rows], mapped:bool}] (BNS only); others: [{label, kind:"special"|"procedure"}]
  function build(items, others, stateData, state) {
    const rows = [];
    for (const it of items) {
      const es = it.entries.filter(e => !e.heading);
      const r = { ...it, cog: new Set(), bail: new Set(), disputed: false, stateNote: [] };
      for (const e of es) {
        let cog = e.cog || "?", bail = e.bail || "?";
        for (const a of state ? S.amendments(stateData, state, "BNS", e.section) : []) {
          if (a.info) continue;
          if (a.disputed) { r.disputed = true; r.stateNote.push(e.section); continue; }
          if (/cog/.test(a.change)) cog = "yes";
          if (/bail/.test(a.change)) bail = "non";
          r.stateNote.push(e.section);
        }
        r.cog.add(cog); r.bail.add(bail);
      }
      r.entries = es;
      r.cogOne = r.cog.size === 1 && !r.disputed ? [...r.cog][0] : (es.length ? "mixed" : "?");
      r.bailOne = r.bail.size === 1 && !r.disputed ? [...r.bail][0] : (es.length ? "mixed" : "?");
      const maxes = es.map(e => maxOf(e.punishment));
      r.max = es.length && maxes.every(Boolean) ? maxes.reduce((a, b) => (b.rank > a.rank || (b.rank === a.rank && b.years > a.years)) ? b : a) : null;
      r.maxText = r.max ? (es[maxes.indexOf(r.max)] || {}).punishment : null;
      r.courts = [...new Set(es.map(e => e.court).filter(Boolean))];
      r.comp = key(it.no) === "3(5)" || (es.length && es.every(e => e.cog === "depends")) ? { kind: "main" }
        : es.length ? compound(it.no) : { kind: "unknown" };
      if (r.stateNote.length) r.label += " (" + (S.STATES[state] || state) + ")";
      rows.push(r);
    }
    const names = list => list.map(r => r.label).join(", ");
    const out = [];
    // Special-law sections (NDPS, POCSO, ...) are not in the BNSS First Schedule; every "all sections"
    // statement below covers only BNS rows, so say so, and drop BNS-only conclusions when one is present.
    const hasSpecial = others.some(o => o.kind === "special"), only = hasSpecial ? " (केवल BNS धाराएँ)" : "";
    const unclear = rows.filter(r => r.cogOne === "mixed" || r.cogOne === "?" || r.cogOne === "depends");
    const cogYes = rows.filter(r => r.cogOne === "yes"), cogNon = rows.filter(r => r.cogOne === "non");
    // 1. cognizable
    if (cogYes.length) out.push({ icon: "🔴", title: "मामला संज्ञेय माना जाएगा",
      text: `संज्ञेय धारा: ${names(cogYes)}। दो या अधिक अपराधों में एक भी संज्ञेय हो तो पूरा मामला संज्ञेय माना जाता है।`, basis: "BNSS 174(4)" });
    else if (rows.length && cogNon.length === rows.length) out.push({ icon: "🟢", title: "सभी धाराएँ असंज्ञेय" + only,
      text: "पुलिस मजिस्ट्रेट के आदेश के बिना जाँच नहीं कर सकती; जाँच के बाद पुलिस की रिपोर्ट परिवाद (complaint) मानी जाती है।", basis: "BNSS 174(2), 2(1)(h) स्पष्टीकरण" });
    if (unclear.length) out.push({ icon: "⚠️", title: "संज्ञेयता पक्की नहीं",
      text: `${names(unclear)} — उपधारा, मूल अपराध या राज्य की स्थिति पर निर्भर/विवादित, या अनुसूची में अलग प्रविष्टि नहीं। सही उपधारा लिखें और राज्य बॉक्स देखें।`, basis: "BNSS प्रथम अनुसूची" });
    // 2. bail
    const bailNon = rows.filter(r => r.bailOne === "non"), bailYes = rows.filter(r => r.bailOne === "yes");
    const bailUnclear = rows.filter(r => !["non", "yes"].includes(r.bailOne));
    if (bailNon.length) out.push({ icon: "🔴", title: "जमानत अधिकार नहीं, अदालत के विवेक पर",
      text: `अजमानतीय धारा: ${names(bailNon)}। मजिस्ट्रेट धारा 480 में, सत्र न्यायालय/उच्च न्यायालय धारा 483 में जमानत दे सकते हैं।`, basis: "BNSS 480, 483" });
    else if (rows.length && bailYes.length === rows.length) out.push({ icon: "🟢", title: "सभी धाराएँ जमानतीय" + only,
      text: "जमानत देने को तैयार अभियुक्त को जमानत पर छोड़ा जाना है।", basis: "BNSS 478" });
    if (bailUnclear.length) out.push({ icon: "⚠️", title: "जमानत की स्थिति पक्की नहीं", text: `${names(bailUnclear)} — उपधारा/राज्य स्थिति पर निर्भर या विवादित।`, basis: "BNSS प्रथम अनुसूची" });
    // 3. court
    const known = rows.filter(r => r.courts.length && r.courts.every(c => COURT_RANK[c]));
    const special = rows.filter(r => r.courts.some(c => !COURT_RANK[c]));
    if (known.length) {
      const top = Math.max(...known.map(r => Math.max(...r.courts.map(c => COURT_RANK[c]))));
      const at = known.filter(r => r.courts.some(c => COURT_RANK[c] === top));
      out.push({ icon: "🏛️", title: "सबसे ऊँचा विचारण न्यायालय: " + S.court(Object.keys(COURT_RANK).find(c => COURT_RANK[c] === top)) + only,
        text: `धारा: ${names(at)}।`, basis: "BNSS प्रथम अनुसूची, कॉलम 6" });
    }
    if (special.length) out.push({ icon: "🏛️", title: "विशेष न्यायालय नियम", text: special.map(r => r.label + ": " + r.courts.map(c => S.court(c) || c).join(" / ")).join("; "), basis: "BNSS प्रथम अनुसूची" });
    // 4. maximum punishment
    const withMax = rows.filter(r => r.max);
    if (withMax.length) {
      const top = withMax.reduce((a, b) => (b.max.rank > a.max.rank || (b.max.rank === a.max.rank && b.max.years > a.max.years)) ? b : a);
      const ties = withMax.filter(r => r.max.rank === top.max.rank && r.max.years === top.max.years);
      out.push({ icon: "⚖️", title: "सबसे बड़ी सजा: " + names(ties) + only, text: ties.map(r => r.label + " — " + (S.punishment(r.maxText) || r.maxText)).join("; ") + "। सजाएँ जोड़कर कुल सजा तय नहीं होती।", basis: "BNSS प्रथम अनुसूची" });
    }
    const allMax = rows.length && withMax.length === rows.length;
    const highest = allMax ? Math.max(...rows.map(r => r.max.rank === 1 ? r.max.years : Infinity)) : Infinity;
    // 5. arrest
    if (!hasSpecial && allMax && highest <= 7 && cogYes.length) out.push({ icon: "🚓", title: "गिरफ्तारी: धारा 35(1)(b) की शर्तें",
      text: "हर धारा में अधिकतम सजा 7 वर्ष तक है। पुलिस बिना वारंट तभी गिरफ्तार कर सकती है जब धारा 35(1)(b) की शर्तें पूरी हों और कारण दर्ज हों; अन्यथा धारा 35(3) में हाज़िरी का नोटिस (अर्नेश कुमार दिशा-निर्देश)।", basis: "BNSS 35(1)(b), 35(3)" });
    else if (!hasSpecial && rows.length && cogNon.length === rows.length) out.push({ icon: "🚓", title: "बिना वारंट गिरफ्तारी नहीं",
      text: "असंज्ञेय अपराध में मजिस्ट्रेट के वारंट या आदेश के बिना गिरफ्तारी नहीं (धारा 39 की स्थिति छोड़कर)।", basis: "BNSS 35(2)" });
    // 6. summary trial
    if (!hasSpecial && allMax && highest <= 3) out.push({ icon: "📋", title: "सारांश विचारण संभव",
      text: "कोई धारा मृत्यु/आजीवन/3 वर्ष से अधिक की नहीं; मजिस्ट्रेट अभियुक्त को सुनकर, कारण दर्ज कर सारांश विचारण कर सकता है।", basis: "BNSS 283(2)" });
    // 7. compounding
    const cFree = rows.filter(r => r.comp.kind === "free"), cCourt = rows.filter(r => r.comp.kind === "court");
    const cNone = rows.filter(r => r.comp.kind === "none"), cDep = rows.filter(r => r.comp.kind === "depends"), cMain = rows.filter(r => r.comp.kind === "main");
    if (rows.length) {
      const lines = [];
      if (cFree.length) lines.push("बिना अदालत की अनुमति: " + cFree.map(r => `${r.label} (${r.comp.who})`).join("; "));
      if (cCourt.length) lines.push("अदालत की अनुमति से: " + cCourt.map(r => `${r.label} (${r.comp.who})`).join("; "));
      if (cDep.length) lines.push("उपधारा पर निर्भर: " + cDep.map(r => `${r.label} (समझौता-योग्य उपधाराएँ: ${r.comp.subs.join(", ")})`).join("; "));
      if (cMain.length) lines.push("मूल अपराध के अनुसार: " + names(cMain) + " (दुष्प्रेरण, प्रयत्न, धारा 3(5) या 190 में मूल अपराध समझौता-योग्य हो तो वैसे ही — 359(3))");
      if (cNone.length) lines.push("समझौता-योग्य नहीं: " + names(cNone));
      const cUnk = rows.filter(r => r.comp.kind === "unknown");
      if (cUnk.length) lines.push("अनुसूची में प्रविष्टि नहीं, स्वयं जाँचें: " + names(cUnk));
      out.push({ icon: "🤝", title: cNone.length ? "समझौता: कुछ धाराएँ समझौता-योग्य नहीं" : cDep.length || cMain.length ? "समझौता: उपधारा/मूल अपराध देखें" + only : "समझौता: सभी धाराएँ समझौता-योग्य" + only,
        text: lines.join("। ") + "। पिछली दोषसिद्धि से बढ़ी सजा का भागी हो तो समझौता नहीं (359(7)); समझौता केवल धारा 359 के अनुसार।", basis: "BNSS 359" });
    }
    // 8. what is not covered
    const notes = [];
    if (rows.some(r => r.mapped)) notes.push("पुरानी धारा से बनी प्रविष्टियाँ तालिका-मिलान हैं; सही नई उपधारा लिखने पर रिपोर्ट ज़्यादा पक्की होगी।");
    const sp = others.filter(o => o.kind === "special"), pr = others.filter(o => o.kind === "procedure");
    if (sp.length) notes.push(`विशेष कानून (${sp.map(o => o.label).join(", ")}) की जमानत/संज्ञेयता इस गणना में शामिल नहीं — उनके अपने नियम नीचे देखें।`);
    if (pr.length) notes.push(`प्रक्रिया/साक्ष्य की धाराएँ (${pr.map(o => o.label).join(", ")}) अपराध नहीं, इसलिए गणना में शामिल नहीं।`);
    if (state) notes.push("राज्य: " + (S.STATES[state] || state) + " — केवल सत्यापित राज्य संशोधन लगाए गए।");
    notes.push("यह रिपोर्ट केवल धाराओं की कानूनी स्थिति बताती है; FIR के तथ्य, साक्ष्य या बचाव नहीं परखती।");
    return { rows, out, notes };
  }
  return { build, compound, maxOf, FREE, COURT };
})();
if (typeof module !== "undefined") module.exports = CaseReport;
