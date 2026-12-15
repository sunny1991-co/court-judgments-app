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
    "एफआईआर": "FIR", "एफ.आई.आर.": "FIR",
    // IndicTrans2 writes abbreviations with spaces after each full stop
    "बी. एन. एस. एस.": "BNSS", "बी. एन. एस.": "BNS", "बी. एस. ए.": "BSA", "आई. पी. सी.": "IPC", "सी. आर. पी. सी.": "CrPC",
    "सी. पी. सी.": "CPC", "एन. डी. पी. एस.": "NDPS", "एफ. आई. आर.": "FIR" };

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

  // Conservative Hindi corrections: apply only when the exact English legal phrase occurs.
  // Never change the legal outcome, negation, party names, dates or numbers by guessing.
  const HINDI_PHRASES = [
    [/\banticipatory bail\b/i, /पूर्वानुमानित जमानत|प्रत्याशित जमानत|पूर्व जमानत/g, "अग्रिम जमानत"],
    [/\bjudicial custody\b/i, /न्यायिक कस्टडी/g, "न्यायिक हिरासत"],
    [/\bpolice custody\b/i, /पुलिस कस्टडी/g, "पुलिस हिरासत"],
    [/\bimpugned (?:judgment|judgement)\b/i, /विवादित निर्णय|चुनौतीपूर्ण निर्णय/g, "आक्षेपित निर्णय"],
    [/\bimpugned order\b/i, /चुनौतीपूर्ण आदेश|विवादित आदेश/g, "आक्षेपित आदेश"],
    // त्रिभाषी विधि शब्दावली: respondent = प्रत्यर्थी, set aside = अपास्त करना
    [/\brespondents\b/i, /उत्तरदाताओं/g, "प्रत्यर्थियों"],
    [/\brespondents?\b/i, /उत्तरदाता/g, "प्रत्यर्थी"],
    [/\bset aside\b/i, /दरकिनार/g, "अपास्त"],
    // "set aside" is annulled, not "kept aside" (अलग रखा)
    [/\bset aside\b/i, /अलग रख दिया/g, "अपास्त कर दिया"],
    [/\bset aside\b/i, /अलग रखा (गया|जाता|जाएगा)/g, "अपास्त किया $1"],
    [/\bset aside\b/i, /अलग रखी (गई|जाती|जाएगी)/g, "अपास्त की $1"],
    [/\bpunishable offence\b/i, /सजा योग्य अपराध|सज़ा योग्य अपराध/g, "दंडनीय अपराध"],
    [/\bcognizable offence\b/i, /संज्ञान योग्य अपराध/g, "संज्ञेय अपराध"],
    [/\bnon-cognizable offence\b/i, /गैर-संज्ञान योग्य अपराध/g, "असंज्ञेय अपराध"],
    [/\bnon-bailable offence\b/i, /गैर-जमानती अपराध/g, "अजमानतीय अपराध"],
    [/\bcharge sheet\b|\bcharge-sheet\b/i, /चार्ज शीट|चार्जशीट/g, "आरोपपत्र"],
    [/\bhigh court\b/i, /हाई कोर्ट/g, "उच्च न्यायालय"],
    [/\bsupreme court\b/i, /सुप्रीम कोर्ट/g, "उच्चतम न्यायालय"],
  ];
  function hindiQuality(src, out) {
    const t = String(out || "");
    const prose = (String(src).match(/\b[a-zA-Z]{3,}\b/g)||[]).filter(w=>!(/^(?:IPC|BNS|BNSS|BSA|FIR|SCC|AIR|NDPS|POCSO|CPC|CrPC)$/i.test(w)));
    if (prose.length >= 3 && !/[\u0904-\u0939]/.test(t)) return true;
    if (/\uFFFD/.test(t)) return true;
    // A missing negative word may reverse a legal order. Flag for review, not auto-rewrite.
    if (/\b(?:not|never|neither|without)\b/i.test(src) && !/(?:नहीं|नही|न(?:\s|$)|बिना|रहित|कदापि|अभाव|अनुपस्थित|वर्जित|निषिद्ध|मनाही|अस्वीकार|खारिज)/.test(t)) return true;
    return false;
  }

  // repairs after translation; src is the source text, out the translation
  function repair(src, out, dir) {
    let t = String(out).normalize("NFC");
    if (!/[०-९]/.test(src)) t = toAscii(t);                       // keep the source's digits
    const law = Object.keys(LAW_HI).sort((a, b) => b.length - a.length).map(esc).join("|");
    // section numbers the source itself gives as sections (so "Clause 5" or "Article 21" are left alone)
    const secNos = new Set();
    const SRC_SEC = dir === "en-hi" ? `\\b(?:Sec(?:tion)?s?\\.?|u/s|U/S)\\s*(${NUM}(?:\\s*(?:,|and|&|/)\\s*${NUM})*)` : `(?:धाराओं|धाराएँ|धाराएं|धारा|दफा)\\s*(${NUM}(?:\\s*(?:,|व|और|एवं|/)\\s*${NUM})*)`;
    for (const m of src.matchAll(new RegExp(SRC_SEC, "g")))
      for (const n of m[1].match(new RegExp(NUM, "g")) || []) secNos.add(toAscii(n).replace(/\s+/g, ""));
    const isSec = n => secNos.has(toAscii(n).replace(/\s+/g, ""));
    if (dir === "en-hi") {
      for (const [source, wrong, right] of HINDI_PHRASES) if (source.test(src)) t = t.replace(wrong, right);
      if (/\bcharge[- ]sheet\b/i.test(src)) t = t.replace(/आरोपपत्र (दाखिल|पेश|प्रस्तुत) की\b/g, "आरोपपत्र $1 किया").replace(/आरोपपत्र (दाखिल|पेश|प्रस्तुत) की(?=\s|[।,.!?]|$)/g, "आरोपपत्र $1 किया");
      t = t.replace(new RegExp(`(?:${law})`, "g"), m => LAW_HI[m]);
      // "Section 318(4)" comes out as अनुभाग / खंड / सेक्शन 318(4): the law's own word is धारा
      t = t.replace(new RegExp(`(?:अनुभागों|अनुभाग|खंडों|खंड|सेक्शन)\\s*(${NUM})`, "g"), (m, n) => isSec(n) ? "धारा " + n : m);
      t = t.replace(/(?:उप-?अनुभाग|उप-?खंड)\s*(\([0-9a-z]+\))/g, "उपधारा $1");
      t = t.replace(/(^|\s)(?:के|का) (धारा|उपधारा) /g, "$1की $2 ");   // धारा is feminine: "BNS की धारा"
      t = t.replace(/(\d{1,2}[./-]\d{1,2}[./-]\d{2,4}) पर(?=\s|[।,]|$)/g, "$1 को");
      t = t.replace(/([\u0900-\u097F]) - (?=[\u0900-\u097F])/g, "$1-");   // "दिशा - निर्देश" -> "दिशा-निर्देश"
      // a law-report citation the translator spelt out ("( 2014 - 8 एस. सी. सी. 273 )"): back to the source's form
      t = t.replace(/\(\s*(\d{4})\s*[-)]?\s*(\d+)\s+(?:एस\. ?सी\. ?सी\.|SCC)\s+(\d+)\s*\)?/g, (m, y, v, n) => src.includes(`(${y}) ${v} SCC ${n}`) ? `(${y}) ${v} SCC ${n}` : m);   // "on 15.06.2021" = "15.06.2021 को"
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
  // A comma inside digits is a thousands/lakh separator only in Indian grouping ("1,50,000"):
  // every group but the last is exactly 2 digits and the last is exactly 3 ("1,500" also fits,
  // with no middle group). Anything else ("Sections 34,35", "धारा 34,35") is a list, not one number.
  const GROUPED = /^\d{1,3}(?:,\d{2})*,\d{3}$/;
  function numbers(s) {
    const out = {};
    // "05" and "5" are the same number (dates come back without the leading zero)
    for (const run of toAscii(s).match(/\d+(?:,\d+)*/g) || []) {
      const parts = GROUPED.test(run) ? [run.replace(/,/g, "")] : run.split(",");
      for (const m of parts) { if (!m) continue; const k = m.replace(/^0+(?=\d)/, ""); out[k] = (out[k] || 0) + 1; }
    }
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
    if (dir === "en-hi" && hindiQuality(src, out)) flags.push("❗ हिंदी पाठ या निषेधसूचक शब्द मूल से जाँचें।");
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

  const UNAVAILABLE = "इस browser में अनुवाद उपलब्ध नहीं। नया Chrome या Firefox खोलें, या Android ऐप इस्तेमाल करें।";
  const HI_EN_ONLY = "हिंदी → English अनुवाद इस browser में उपलब्ध नहीं — Android ऐप या कंप्यूटर का नया Chrome (138+) इस्तेमाल करें। English → हिंदी यहाँ चलता है।";
  const native = () => window.Native && window.Native.translate;
  // Browser: Chrome's built-in on-device Translator (desktop Chrome 138+). No server, no upload.
  const web = () => !native() && typeof self !== "undefined" && "Translator" in self;
  const engines = {};
  const langs = dir => { const [sourceLanguage, targetLanguage] = dir.split("-"); return { sourceLanguage, targetLanguage }; };
  // Some Chrome builds never answer when the model service is missing: give up after 15 s.
  const seen = {};
  const avail = dir => {
    if (seen[dir] === "unavailable") return Promise.resolve("unavailable");
    return Promise.race([self.Translator.availability(langs(dir)), new Promise(r => setTimeout(() => r("unavailable"), 15000))])
      .catch(() => "unavailable").then(a => (seen[dir] = a));
  };
  async function webEngine(dir, onProgress) {
    if (!engines[dir]) engines[dir] = self.Translator.create({ ...langs(dir), monitor(m) {
      if (onProgress) m.addEventListener("downloadprogress", e => onProgress(Math.round((e.loaded || 0) * 100)));
    } }).catch(e => { delete engines[dir]; throw e; });
    return engines[dir];
  }
  // Other browsers (Firefox, phone browsers): IndicTrans2 on the device, English -> Hindi only
  const it2 = dir => dir === "en-hi" && typeof IT2 !== "undefined" && IT2.supported();
  const picked = {};
  async function engine(dir) {
    if (native()) return "native";
    if (!picked[dir]) picked[dir] = (async () => {
      if (web() && (await avail(dir)) !== "unavailable") return "chrome";
      return it2(dir) ? "it2" : null;
    })();
    return picked[dir];
  }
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
    const bounded = [];
    for (const p of out) {
      if (!p.text || p.text.length <= 1500) { bounded.push(p); continue; }
      let rest = p.text;
      while (rest.length > 1500) {
        let cut = rest.lastIndexOf(" ", 1500);
        if (cut < 1) cut = 1500;
        bounded.push({text:rest.slice(0,cut)}, {keep:" "});
        rest = rest.slice(cut).trimStart();
      }
      if (rest) bounded.push({text:rest});
    }
    // Sentence chunks of the same paragraph must not run into each other.
    return bounded.flatMap((p,i)=>i && p.text && bounded[i-1].text ? [{keep:" "},p] : [p]);
  }

  async function ready(dir = "en-hi") {
    const e = await engine(dir);
    if (e === "it2") return IT2.loaded();
    if (e === "chrome") return (await avail(dir)) === "available";
    if (!e) return false;
    if (!native()) return false; try { return !!(await ncall("trStatus")).ready; } catch (_) { return false; }
  }
  // Call from a button click: Chrome downloads its model only after a user gesture.
  async function download(dir = "en-hi", onProgress) {
    const e = await engine(dir);
    if (!e) throw new Error(dir === "hi-en" && it2("en-hi") ? HI_EN_ONLY : UNAVAILABLE);
    if (e === "chrome") { await webEngine(dir, onProgress); return; }
    if (e === "it2") {
      // about 310 MB once: ask first (mobile data), then it stays in the browser's cache
      if (!(await IT2.cached()) && typeof confirm === "function" &&
        !confirm(`पहली बार हिंदी अनुवाद मॉडल (लगभग ${IT2.MB} MB) डाउनलोड होगा — Wi-Fi पर करें। इसके बाद यह इसी browser में रहेगा और अनुवाद फोन/कंप्यूटर पर ही होगा। डाउनलोड करें?`))
        throw new Error("मॉडल डाउनलोड रद्द किया गया।");
      await IT2.load(onProgress); return;
    }
    const r = await ncall("trDownload", "en", "hi"); if (!r.ok) throw new Error("मॉडल डाउनलोड नहीं हुआ — इंटरनेट जाँचें");
  }

  const lawNames = s => (String(s).match(/\b(?:BNSS|BNS|BSA|IPC|CrPC|CPC|NDPS|POCSO)\b/g) || []).sort().join(",");
  const sameNumbers = (a, b) => { const x = numbers(a), y = numbers(b); const k = Object.keys(x); return k.length === Object.keys(y).length && k.every(n => x[n] === y[n]) && lawNames(a) === lawNames(b); };
  // IndicTrans2: sentence by sentence (it is trained on sentences). In a sentence with numbers every number is first
  // locked in a placeholder and put back exactly as written; if a placeholder is lost the sentence is translated plainly,
  // and translate() marks any number that still differs with the English original.
  const memo = new Map();
  async function it2Sentence(s) {
    if (memo.has(s)) return memo.get(s);
    let out = null;
    if (/[0-9]/.test(s)) {
      const p = IT2.protect(prepare(s, "en-hi"));
      const back = IT2.restore(await IT2.translate(p.text), p.values, p.text);
      if (back) { const t = repair(s, back, "en-hi"); if (sameNumbers(s, t)) out = t; }
    }
    if (out === null) {
      const raw = repair(s, await IT2.translate(prepare(s, "en-hi")), "en-hi");
      out = raw;
    }
    if (memo.size > 2000) memo.clear();
    memo.set(s, out);
    return out;
  }
  // long sentences are cut at a comma or semicolon so each piece fits the model (about 250 words-pieces)
  function short(s) {
    if (s.length <= 400) return [s];
    const out = []; let buf = "";
    for (const x of s.split(/(?<=[,;:])\s+/)) {
      if (buf && (buf + " " + x).length > 400) { out.push(buf); buf = x; } else buf = buf ? buf + " " + x : x;
    }
    if (buf) out.push(buf);
    return out.flatMap(x => { const r = []; while (x.length > 600) { let c = x.lastIndexOf(" ", 600); if (c < 1) c = 600; r.push(x.slice(0, c)); x = x.slice(c).trimStart(); } return x ? [...r, x] : r; });
  }
  async function one(src, tgt, text, dir) {
    const e = await engine(dir);
    if (e === "it2") {
      const outs = [];
      for (const s of sentences(text)) for (const x of short(s)) { const y = await it2Sentence(x); if (!y) throw new Error("अनुवाद नहीं हुआ: खाली उत्तर"); outs.push(y); }
      return outs.join(" ");
    }
    if (e === "chrome") {
      const out = await (await webEngine(dir)).translate(prepare(text, dir));
      if (typeof out !== "string" || !out.trim()) throw new Error("अनुवाद नहीं हुआ: खाली उत्तर");
      return repair(text, out, dir);
    }
    const r = await ncall("translate", src, tgt, prepare(text, dir));
    if (r.error || typeof r.text !== "string" || !r.text.trim()) throw new Error("अनुवाद नहीं हुआ: " + (r.error || "खाली उत्तर"));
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
    if (!(await engine(dir))) throw new Error(dir === "hi-en" && it2("en-hi") ? HI_EN_ONLY : UNAVAILABLE);
    await loadGlossary();
    const [src, tgt] = dir.split("-");
    const parts = pieces(text);
    const total = parts.filter(p => p.text).length;
    let done = 0, outText = "", marked = 0;
    for (const p of parts) {
      if (!p.text) { outText += p.keep; continue; }
      let t = await one(src, tgt, p.text, dir);
      // a number dropped or changed: translate the paragraph again sentence by sentence (shorter input = fewer slips)
      if (!sameNumbers(p.text, t) || (dir === "en-hi" && hindiQuality(p.text, t))) {
        const ss = sentences(p.text);
        if (ss.length > 1 || opts.inlineSource) {
          const outS = [];
          for (const x of ss) {
            const y = await one(src, tgt, x, dir);
            if ((!sameNumbers(x, y) || (dir === "en-hi" && hindiQuality(x, y))) && opts.inlineSource) { marked++; outS.push(y + " ❗[मूल: " + x.trim() + "]"); } else outS.push(y);
          }
          t = outS.join(" ");
        }
      }
      outText += t;
      onProgress && onProgress(++done, total);
    }
    if (tgt === "en") outText = formalEnglish(outText);
    // with inlineSource the original is already beside each doubtful sentence: count those instead of listing numbers
    const flags = opts.inlineSource ? (marked ? [`❗ ${marked} वाक्य में अंक/तारीख या हिंदी की जाँच आवश्यक — वहीं ❗[मूल: …] में अंग्रेज़ी मूल दिया है`] : [])
      : check(text, outText, dir, opts);
    return { text: outText, marked, flags: [...flags, ...glossaryHints(text, outText, dir)] };
  }

  const useGlossary = rows => { GLOSSARY = rows; };   // for tests
  return { translate, prepare, repair, glossaryHints, check, formalEnglish, ready, download, available: () => !!native() || web() || it2("en-hi"), browser: () => !native() && (web() || it2("en-hi")), engine, avail, HI_EN_ONLY, loadGlossary, pieces, useGlossary, hindiQuality, UNAVAILABLE };
})();
// The PDF / photo translator's controls: the अनुवाद screen shows them in full; a judgment or law card
// shows them inline (no file picker) and starts at once with that card's PDF.
Tr.docMarkup = function (inline) {
  const pick = `<label for="tr-file">PDF या अंग्रेजी फोटो चुनें</label>
    <input id="tr-file" type="file" accept="application/pdf,image/*" class="search">
    <label><input id="tr-force-ocr" type="checkbox"> स्कैन / मिश्रित PDF के सभी पृष्ठ फोटो की तरह पढ़ें</label>`;
  return (inline
    ? `<div class="section-actions"><b>📄 हिंदी अनुवाद</b><button type="button" class="btn" data-tr-close aria-label="बंद करें">✕</button></div>
    <div id="tr-remote" hidden><p id="tr-remote-name" hidden></p><a id="tr-remote-original" class="btn wide">मूल PDF खोलें / डाउनलोड करें ↗</a><button type="button" id="tr-remote-clear" hidden></button></div>
    <div hidden>${pick}</div>
    <button class="btn wide" id="tr-file-go" hidden>फिर से कोशिश करें</button>`
    : `<h2>PDF / फोटो का हिंदी अनुवाद</h2>
    <p class="hint">किसी भी स्रोत से अंग्रेजी PDF या फोटो चुनें — पूरा पढ़ने योग्य पाठ, सारांश नहीं।</p><div id="tr-remote" hidden><p id="tr-remote-name"></p><a id="tr-remote-original" class="btn wide fir-action">मूल PDF खोलें / डाउनलोड करें ↗</a><button type="button" class="btn wide" id="tr-remote-clear">दूसरी फाइल चुनें</button></div>
    ${pick}
    <button class="btn primary wide" id="tr-file-go">पूरी फाइल हिंदी में करें</button>`)
    + `
    <button class="btn wide" id="tr-file-stop" hidden>रोकें</button>
    <p class="hint" id="tr-file-status" role="status"></p>
    <div id="tr-file-out"></div>`;
};
// Hindi text → A4 PDF. Each page is drawn by the browser / WebView (correct Devanagari joining) and stored
// as an image with pdf-lib, so the same file can be shared on WhatsApp or saved. Nothing leaves the phone.
Tr.textPdf = async function (title, text) {
  const lib = await PdfTools.pdflib();
  const W = 1240, H = 1754, M = 110, FS = 30, LH = 48, max = W - 2 * M;
  const face = '"Noto Sans Devanagari","Nirmala UI","Mangal",sans-serif';
  try { await document.fonts.load(`${FS}px ${face}`, "हिंदी"); } catch (_) { }
  const c = document.createElement("canvas"); c.width = W; c.height = H;
  const x = c.getContext("2d");
  const fit = s => x.measureText(s).width <= max;
  const lines = [];
  x.font = `bold ${FS + 4}px ${face}`;
  const wrap = (para, bold) => {
    if (!para.trim()) { lines.push({ t: "", bold }); return; }
    let cur = "";
    for (let w of para.split(/\s+/).filter(Boolean)) {
      const t = cur ? cur + " " + w : w;
      if (fit(t)) { cur = t; continue; }
      if (cur) lines.push({ t: cur, bold });
      while (!fit(w)) { let k = w.length - 1; while (k > 1 && !fit(w.slice(0, k))) k--; lines.push({ t: w.slice(0, k), bold }); w = w.slice(k); }
      cur = w;
    }
    lines.push({ t: cur, bold });
  };
  String(title).split("\n").forEach(t => wrap(t, true));
  lines.push({ t: "" });
  x.font = `${FS}px ${face}`;
  // colour emoji turn pale in grey pages: print the warning mark as text
  String(text).replace(/\r/g, "").replace(/❗/g, "(!)").split("\n").forEach(t => wrap(t, false));
  const per = Math.floor((H - 2 * M) / LH), pages = Math.max(1, Math.ceil(lines.length / per));
  const doc = await lib.PDFDocument.create();
  doc.setTitle(String(title).slice(0, 200));
  try {
    for (let i = 0; i < pages; i++) {
      x.fillStyle = "#fff"; x.fillRect(0, 0, W, H); x.fillStyle = "#000"; x.textBaseline = "top";
      lines.slice(i * per, (i + 1) * per).forEach((l, j) => { x.font = `${l.bold ? "bold " : ""}${l.bold ? FS + 4 : FS}px ${face}`; x.fillText(l.t, M, M + j * LH); });
      x.font = `22px ${face}`; x.fillStyle = "#555"; x.fillText(`${i + 1} / ${pages}`, W / 2 - 30, H - M + 30);
      const page = doc.addPage([595.28, 841.89]);
      if (typeof CompressionStream === "function") {
        // 16-level grey, deflated: about 10–20 KB a page instead of ~350 KB as JPEG, so it goes on WhatsApp easily
        const px = x.getImageData(0, 0, W, H).data, row = W / 2, g = new Uint8Array(row * H);
        for (let y = 0; y < H; y++) for (let k = 0; k < row; k++) { const i = (y * W + 2 * k) * 4; g[y * row + k] = (px[i] & 0xf0) | (px[i + 4] >> 4); }
        const z = new Uint8Array(await new Response(new Blob([g]).stream().pipeThrough(new CompressionStream("deflate"))).arrayBuffer());
        const img = doc.context.register(doc.context.stream(z, { Type: "XObject", Subtype: "Image", Width: W, Height: H, ColorSpace: "DeviceGray", BitsPerComponent: 4, Filter: "FlateDecode" }));
        const name = page.node.newXObject("Im", img);
        page.pushOperators(lib.pushGraphicsState(), lib.concatTransformationMatrix(595.28, 0, 0, 841.89, 0, 0), lib.drawObject(name), lib.popGraphicsState());
      } else {
        const jpg = await doc.embedJpg(await new Promise((res, rej) => c.toBlob(b => b ? b.arrayBuffer().then(a => res(new Uint8Array(a))) : rej(Error("PDF पृष्ठ नहीं बना")), "image/jpeg", 0.7)));
        page.drawImage(jpg, { x: 0, y: 0, width: 595.28, height: 841.89 });
      }
    }
  } finally { c.width = c.height = 0; }
  return await doc.save();
};
// ---- the "अनुवाद" screen: translate, check, edit, copy / PDF / share; and the Legal Dictionary search ----
Tr.render = function () {
  const $ = s => document.querySelector(s);
  const h = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const toast = m => { const p = document.createElement("div"); p.className = "toastmsg"; p.textContent = m; document.body.appendChild(p); setTimeout(() => p.remove(), 2600); };
  const ls = { get: (k, d) => { try { return localStorage.getItem(k) ?? d; } catch (_) { return d; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch (_) { } } };
  $("#view").innerHTML = `<section class="panel">
    <h1>अनुवाद ⇄ Hindi · English</h1>
    <p class="hint">मुफ्त — Android ऐप में, और Chrome / Firefox / फोन के browser में आपके ही डिवाइस पर अनुवाद। फाइल कहीं अपलोड नहीं होती।</p>
    <div class="seg3" id="tr-dir" style="grid-template-columns:1fr 1fr"><a href="#" data-dir="en-hi">English → हिंदी</a><a href="#" data-dir="hi-en">हिंदी → English</a></div>
    <textarea id="tr-in" class="search" rows="8" placeholder="अनुवाद के लिए टेक्स्ट यहाँ लिखें या पेस्ट करें"></textarea>
    <input id="tr-names" class="search" placeholder="पक्षकारों के नाम, जाँच के लिए (कॉमा से अलग) — जैसे Ram Kumar">
    <button id="tr-go" class="btn primary wide">⇄ अनुवाद करें</button>
    <p id="tr-status" class="hint" role="status"></p>
  </section>
  <div id="tr-out"></div>
  <section class="panel" id="tr-document">${Tr.docMarkup(false)}</section>
  <section class="panel"><b>📖 कानूनी शब्दकोश (Legal Glossary)</b>
    <input id="tr-dq" class="search" placeholder="शब्द खोजें — English या हिंदी" autocomplete="off">
    <div id="tr-dres" class="hint"></div>
    <p class="hint">स्रोत: त्रिभाषी विधि शब्दावली, विधायी विभाग, विधि और न्याय मंत्रालय।</p>
  </section>`;
  let dir = ls.get("trDir", "en-hi");
  const setDir = d => { dir = d; ls.set("trDir", d); document.querySelectorAll("#tr-dir a").forEach(a => a.classList.toggle("on", a.dataset.dir === d)); };
  document.querySelectorAll("#tr-dir a").forEach(a => a.onclick = e => { e.preventDefault(); setDir(a.dataset.dir); });
  setDir(dir);
  const pre = sessionStorage.getItem("trText"); if (pre) { sessionStorage.removeItem("trText"); $("#tr-in").value = pre; }
  const status = $("#tr-status");
  if (!Tr.available()) status.textContent = "ℹ️ " + Tr.UNAVAILABLE;
  else if (Tr.browser()) {
    const note = () => Tr.engine(dir).then(e => { if (!status.isConnected || /⏳|❌/.test(status.textContent)) return;
      status.textContent = !e ? "ℹ️ " + (dir === "hi-en" ? Tr.HI_EN_ONLY : Tr.UNAVAILABLE)
        : e === "it2" ? `ℹ️ इस browser में अनुवाद आपके डिवाइस पर होगा — पहली बार लगभग ${IT2.MB} MB का मॉडल डाउनलोड होगा (Wi-Fi सुझाव)।` : ""; });
    note(); document.querySelectorAll("#tr-dir a").forEach(a => a.addEventListener("click", note));
  }

  $("#tr-go").onclick = async () => {
    const text = $("#tr-in").value.trim();
    if (!text) { $("#tr-in").focus(); return; }
    if (!Tr.available()) { status.textContent = "ℹ️ " + Tr.UNAVAILABLE; return; }
    const btn = $("#tr-go"); btn.disabled = true;
    try {
      if (!(await Tr.ready(dir))) { status.textContent = "⏳ पहली बार: भाषा-मॉडल डाउनलोड हो रहा है…"; await Tr.download(dir, p => { status.textContent = "⏳ भाषा-मॉडल डाउनलोड: " + p + "%"; }); }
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
    $("#tr-pdf").onclick = () => { if (window.Native && Native.printDraft) Native.printDraft("Advocate Translation", res()); else Tr.printPdf("Advocate Translation", res()); };
    $("#tr-share").onclick = () => { if (window.Native && Native.share) Native.share(res()); else if (navigator.share) navigator.share({ text: res() }).catch(() => {}); else toast("Copy दबाकर साझा करें"); };
    const f = $("#tr-formal"); if (f) f.onclick = () => { $("#tr-res").value = Tr.formalEnglish(res()); toast("✨ औपचारिक अंग्रेज़ी नियम लगाए — जाँच लें"); };
  }

  const remote={url:sessionStorage.getItem("trPdfUrl")||"",title:sessionStorage.getItem("trPdfTitle")||"PDF",backup:sessionStorage.getItem("trPdfBackup")||""};
  ["trPdfUrl","trPdfTitle","trPdfBackup"].forEach(k=>sessionStorage.removeItem(k));
  if (!window.Native) { const f = $("#tr-force-ocr"); if (f) f.closest("label").hidden = true; }
  Tr.bindDocument($("#tr-document"),remote);
  if(remote.url)$("#tr-document").scrollIntoView({block:"start"});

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
// Browser: print the Hindi text; the print dialog's "Save as PDF" makes a PDF with correct Devanagari.
Tr.printPdf = function(title, text) {
  const f = document.createElement("iframe");
  f.style.cssText = "position:fixed;width:0;height:0;border:0;right:0;bottom:0";
  document.body.appendChild(f);
  const d = f.contentDocument;
  d.open(); d.write('<!doctype html><meta charset="utf-8"><title></title><style>body{font:14px/1.7 "Noto Sans Devanagari","Mangal",sans-serif;margin:18mm;white-space:pre-wrap}h1{font-size:18px;white-space:normal}</style><h1></h1><div></div>'); d.close();
  d.title = title; d.querySelector("h1").textContent = title; d.querySelector("div").textContent = text;
  setTimeout(() => { try { f.contentWindow.focus(); f.contentWindow.print(); } finally { setTimeout(() => f.remove(), 60000); } }, 250);
};
// Local file translation; no uploads or external translation service.
Tr.bindDocument = function(root, remote={url:"",title:"PDF",backup:""}) {
  if (!root) return;
  const $ = s => root.querySelector(s);
  const input = $("#tr-file"), go = $("#tr-file-go"), stop = $("#tr-file-stop");
  const status = $("#tr-file-status"), out = $("#tr-file-out");
  let active = null;
  const remoteBox=$("#tr-remote"),remoteName=$("#tr-remote-name"),remoteClear=$("#tr-remote-clear");
  if(remote.url&&remoteBox){remoteBox.hidden=false;remoteName.textContent="चुनी गई PDF: "+remote.title;const original=$("#tr-remote-original");if(original)original.href=remote.url;}
  function clearRemote(){remote={url:"",title:"PDF",backup:""};if(remoteBox)remoteBox.hidden=true;}
  if(remoteClear)remoteClear.onclick=()=>{clearRemote();input.click();};
  input.addEventListener("change",()=>{if(input.files.length)clearRemote();});
  const MAX = 40 * 1024 * 1024;
  const say = s => { status.textContent = s; };
  const live = token => root.isConnected && active === token && !token.cancelled;
  function ensure(token) { if (!live(token)) throw Error("रोक दिया गया"); }
  async function ocr(canvas) {
    const b64 = canvas.toDataURL("image/jpeg", 0.93).split(",")[1];
    const r = await AI.ncall("recognizeEnglish", b64);
    if (r.error) throw Error("फोटो पढ़ने में त्रुटि: " + r.error);
    return String(r.text || "").trim();
  }
  async function photo(file) {
    const url = URL.createObjectURL(file);
    try {
      const img = await new Promise((resolve,reject) => { const i = new Image(); i.onload=()=>resolve(i); i.onerror=()=>reject(Error("फोटो नहीं खुली")); i.src=url; });
      const scale = Math.min(1, 3000 / Math.max(img.naturalWidth,img.naturalHeight));
      const c = document.createElement("canvas"); c.width=Math.max(1,Math.round(img.naturalWidth*scale)); c.height=Math.max(1,Math.round(img.naturalHeight*scale));
      const ctx=c.getContext("2d"); ctx.fillStyle="#fff";ctx.fillRect(0,0,c.width,c.height);ctx.drawImage(img,0,0,c.width,c.height);
      try { return await ocr(c); } finally { c.width=c.height=0; }
    } finally { URL.revokeObjectURL(url); }
  }
  async function scanPage(page) {
    const orig=page.getViewport({scale:1}); const scale=Math.min(3.5,3000/Math.max(orig.width,orig.height));
    const vp=page.getViewport({scale}); const c=document.createElement("canvas");
    c.width=Math.ceil(vp.width);c.height=Math.ceil(vp.height);
    try { await page.render({canvasContext:c.getContext("2d"),viewport:vp,background:"#ffffff"}).promise; return await ocr(c); }
    finally { c.width=c.height=0; }
  }
  function showResult(text, source, complete, name) {
    out.innerHTML = "";
    const label = document.createElement("p"); label.textContent = complete ? "हिंदी अनुवाद — संपादन कर सकते हैं" : "अधूरा अनुवाद — मूल से जाँचें"; out.appendChild(label);
    const area=document.createElement("textarea");area.className="search";area.rows=12;area.value=text;out.appendChild(area);
    const details=document.createElement("details");const summary=document.createElement("summary");summary.textContent="पढ़ा गया मूल अंग्रेजी पाठ";details.appendChild(summary);
    const original=document.createElement("textarea");original.className="search";original.rows=8;original.readOnly=true;original.value=source;details.appendChild(original);out.appendChild(details);
    if (complete) {
      // One Hindi PDF file: share it (WhatsApp, Gmail…) or save it to the phone.
      const pdfName=String(name||"PDF").replace(/\.pdf$/i,"").replace(/[^A-Za-z0-9_-]+/g,"_").replace(/^_+|_+$/g,"").slice(0,60)+"-hindi.pdf";
      let made=null;
      const pdf=async()=>made&&made.text===area.value?made.bytes:(made={text:area.value,bytes:await Tr.textPdf(String(name||"PDF").replace(/\.pdf$/i,"")+" — हिंदी अनुवाद","मशीन अनुवाद — मूल दस्तावेज से मिलान करें।\n\n"+area.value)}).bytes;
      const row=document.createElement("div");row.className="section-actions";
      const act=(label,primary,fn)=>{const b=document.createElement("button");b.type="button";b.className="btn"+(primary?" primary":"");b.textContent=label;b.onclick=async()=>{const was=status.textContent;b.disabled=true;say("हिंदी PDF बन रही है…");try{say(await fn(await pdf())||was);}catch(e){say(e&&e.name==="AbortError"?was:"PDF नहीं बनी: "+(e.message||e));}finally{b.disabled=false;}};row.appendChild(b);};
      act("📤 हिंदी PDF शेयर करें",true,async bytes=>{await PdfTools.handOver([{name:pdfName,mime:"application/pdf",bytes}],"share");return "";});
      act("⬇️ हिंदी PDF सेव करें",false,async bytes=>"✅ सेव: "+await PdfTools.save(pdfName,"application/pdf",bytes));
      out.appendChild(row);
    }
    const copy=document.createElement("button");copy.className="btn wide";copy.textContent="हिंदी टेक्स्ट कॉपी";copy.onclick=async()=>{try {await navigator.clipboard.writeText(area.value);say("कॉपी हो गया");}catch(_){area.select();say("टेक्स्ट चुनकर कॉपी करें");}};out.appendChild(copy);
  }
  stop.onclick=()=>{if(active)active.cancelled=true;say("रोकने का अनुरोध — चालू पृष्ठ के बाद रुकेगा।");};
  go.onclick=async()=>{
    let file=input.files[0]; const source=remote; if(!file&&!source.url){say("पहले PDF या फोटो चुनें।");return;}
    const canOcr=!!(window.Native&&Native.recognizeEnglish);
    if(!Tr.available()){say(Tr.UNAVAILABLE);return;}
    if(window.Native&&!canOcr){say("PDF / फोटो अनुवाद नए Android ऐप में उपलब्ध होगा।");return;}
    if(file&&!canOcr&&!(file.type==="application/pdf"||/\.pdf$/i.test(file.name))){say("browser में फोटो का पाठ नहीं पढ़ा जा सकता। PDF चुनें या Android ऐप में फोटो का अनुवाद करें।");return;}
    if(file&&(!file.size || file.size>MAX)){say("खाली फाइल या 40 MB से बड़ी फाइल समर्थित नहीं है।");return;}
    const token={cancelled:false};active=token;go.disabled=input.disabled=true;if(remoteClear)remoteClear.disabled=true;stop.hidden=false;out.innerHTML="";
    const force=$("#tr-force-ocr").checked;let doc=null,translated=[],sources=[],missing=[],warn=0;
    try {
      // The model first: in a browser its download needs this click.
      if(!(await Tr.ready())){say("पहली बार हिंदी मॉडल डाउनलोड हो रहा है…");await Tr.download("en-hi",p=>{if(live(token))say("हिंदी मॉडल डाउनलोड: "+p+"%");});}
      ensure(token);
      if(!file){
        say("मूल PDF डाउनलोड हो रही है…");
        let bytes=null;
        if(window.Native){
          if(!Native.fetchTranslationPdf)throw Error("नया Android संस्करण चाहिए। मूल PDF डाउनलोड करके यहाँ चुनें।");
          for(const url of [...new Set([source.url,source.backup].filter(Boolean))]){
            ensure(token);
            const r=await AI.ncall("fetchTranslationPdf",url);
            ensure(token);
            if(r&&!r.error&&r.b64){const raw=atob(r.b64);bytes=Uint8Array.from(raw,c=>c.charCodeAt(0));break;}
          }
          if(!bytes)throw Error("स्रोत से PDF नहीं मिली। मूल PDF फोन पर डाउनलोड करके यहाँ चुनें। ऑनलाइन PDF की सीमा 20 MB है।");
        }else{
          for(const url of [...new Set([source.url,source.backup].filter(Boolean))]){
            ensure(token);
            try{const r=await fetch(url,{mode:"cors",credentials:"omit"});if(r.ok){const b=new Uint8Array(await r.arrayBuffer());if(b.length&&b.length<=MAX){bytes=b;break;}}}catch(_){}
          }
          ensure(token);
          if(!bytes)throw Error("यह सरकारी साइट browser को सीधे PDF नहीं देती। ऊपर ‘मूल PDF खोलें / डाउनलोड करें’ से PDF सेव करें, फिर ‘PDF चुनें’ से वही फाइल चुनें।");
        }
        if(!bytes.length||bytes.length>MAX)throw Error("PDF आकार समर्थित नहीं है");
        file=new File([bytes],source.title+".pdf",{type:"application/pdf"});
      }
      const isPdf=file.type==="application/pdf" || /\.pdf$/i.test(file.name);
      if(isPdf){say("PDF खोली जा रही है…");const lib=await AI.loadPdfJs();doc=await lib.getDocument({data:new Uint8Array(await file.arrayBuffer()),isEvalSupported:false}).promise;}
      else if(!file.type.startsWith("image/") && !/\.(jpe?g|png|webp|bmp)$/i.test(file.name))throw Error("PDF या समर्थित फोटो चुनें।");
      const total=doc?doc.numPages:1;
      for(let n=1;n<=total;n++){
        ensure(token);say("पृष्ठ "+n+"/"+total+" पढ़ा जा रहा है…");
        let src="";
        if(doc){const page=await doc.getPage(n);try{if(!force||!canOcr)src=await AI.pageText(page);if(canOcr&&(force || src.trim().length<30)){const scanned=await scanPage(page);if(scanned)src=scanned;}}finally{page.cleanup();}}
        else src=await photo(file);
        ensure(token);
        if(!src.trim()){missing.push(n);translated.push("पृष्ठ "+n+"\n[पाठ नहीं मिला — मूल जाँचें"+(canOcr?"":"; स्कैन पृष्ठ Android ऐप में पढ़ा जा सकता है")+"]");continue;}
        sources.push("पृष्ठ "+n+"\n"+src);
        const r=await Tr.translate(src,"en-hi",{inlineSource:true},(d,t)=>{if(live(token))say("पृष्ठ "+n+"/"+total+" · अनुवाद "+d+"/"+t);});
        ensure(token);if(!r.text.trim())throw Error("पृष्ठ "+n+" का अनुवाद खाली मिला।");
        translated.push("पृष्ठ "+n+"\n"+r.text);warn+=r.marked||0;
      }
      const complete=!missing.length;
      showResult(translated.join("\n\n"),sources.join("\n\n"),complete,file.name);
      say(complete?"सभी "+total+" पृष्ठों का पाठ अनुवादित। "+(warn?warn+" वाक्यों के अंक या हिंदी जाँचें। ":"")+"OCR/कानूनी अर्थ मूल से मिलाएँ।":"अधूरा: पृष्ठ "+missing.join(", ")+" में पाठ नहीं मिला।");
    }catch(e){if(root.isConnected&&active===token){if(translated.length)showResult(translated.join("\n\n"),sources.join("\n\n"),false,file?.name||source.title);say("अधूरा: "+(e.message||e));}}
    finally{if(doc)await doc.destroy().catch(()=>{});if(active===token){go.disabled=input.disabled=false;if(remoteClear)remoteClear.disabled=false;stop.hidden=true;active=null;}}
  };
};
if (typeof module !== "undefined") module.exports = Tr;
