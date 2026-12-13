"use strict";
// Bail grounds for the combined case report. No AI. Every ground quotes the BNSS text shipped in
// bnss.json (sections 35, 187, 478, 479, 480, 482, 483); every judgment is a Supreme Court Reports
// record from this app's own SC dataset (sc.json), and each "held" line was checked against the
// headnote of that judgment's original PDF. Old-law (CrPC) judgments name the matching BNSS section.
const BailGrounds = (() => {
  const SC_PDF = "https://indian-supreme-court-judgments.s3.ap-south-1.amazonaws.com/data/pdf/";
  const J = {
    arnesh: { name: "Arnesh Kumar v. State of Bihar", scr: "[2014] 8 S.C.R. 128", insc: "2014 INSC 463", date: "2014-07-02", path: "2014_8_128_143", year: 2014, old: "CrPC 41, 167 → BNSS 35, 187",
      held: "7 वर्ष तक की सजा वाले अपराध में पुलिस केवल यह मानकर गिरफ्तार नहीं कर सकती कि अपराध हुआ है; गिरफ्तारी से पहले धारा 41(1) की शर्तों पर अपनी संतुष्टि दर्ज करनी होगी। अपराध संज्ञेय और अजमानतीय होने मात्र से गिरफ्तारी नहीं; मजिस्ट्रेट हिरासत यांत्रिक रूप से न दें।" },
    antil: { name: "Satender Kumar Antil v. CBI", scr: "[2022] 10 S.C.R. 351", insc: "2022 INSC 690", date: "2022-07-11", path: "2022_10_351_447", year: 2022, old: "CrPC 41, 41A → BNSS 35",
      held: "जमानत अर्जी पर अदालत धारा 41 के पालन की जाँच करे; पालन न होने पर अभियुक्त जमानत का हकदार है। धारा 41 और 41A अनुच्छेद 21 के पहलू हैं; अर्नेश कुमार के निर्देशों का पालन अनिवार्य।" },
    prabir: { name: "Prabir Purkayastha v. State (NCT of Delhi)", scr: "[2024] 6 S.C.R. 666", insc: "2024 INSC 414", date: "2024-05-15", path: "2024_6_666_697", year: 2024, old: "अनुच्छेद 22(1)",
      held: "गिरफ्तार व्यक्ति को गिरफ्तारी के आधार जल्द से जल्द लिखित रूप में बताना अनिवार्य है; पालन न होने पर गिरफ्तारी और हिरासत अवैध हो जाती है।" },
    joginder: { name: "Joginder Kumar v. State of U.P.", scr: "[1994] 3 S.C.R. 661", insc: "1994 INSC 170", date: "1994-04-25", path: "1994_3_661_672", year: 1994, old: "अनुच्छेद 21, 22",
      held: "अंधाधुंध गिरफ्तारी पर रोक; हर गिरफ्तारी में पालन होने वाले दिशा-निर्देश तय; गिरफ्तारी के आधार बताए बिना हिरासत नहीं और वकील से सलाह का अधिकार नहीं छीना जा सकता।" },
    uday: { name: "Uday Mohanlal Acharya v. State of Maharashtra", scr: "[2001] 2 S.C.R. 878", insc: "2001 INSC 184", date: "2001-03-29", path: "2001_2_878_911", year: 2001, old: "CrPC 167(2) → BNSS 187(3)",
      held: "तय अवधि में चालान न आने पर जमानत का अपरिहार्य अधिकार बनता है। अभियुक्त मजिस्ट्रेट के कहे अनुसार जमानत देने को तैयार हो और दे दे तो बाद में चालान आने से यह अधिकार खत्म नहीं होता; जमानत न दे पाने पर चालान दाखिल होते ही अधिकार समाप्त।" },
    bikramjit: { name: "Bikramjit Singh v. State of Punjab", scr: "[2020] 12 S.C.R. 875", insc: "2020 INSC 589", date: "2020-10-12", path: "2020_12_875_914", year: 2020, old: "CrPC 167(2) → BNSS 187(3)",
      held: "अवधि पूरी होने पर और चार्जशीट से पहले डिफ़ॉल्ट जमानत की अर्जी (लिखित होना भी जरूरी नहीं) दे दी गई तो अधिकार पूरा हो जाता है; अदालत अर्जी तय न करे या गलत खारिज करे, तब भी जमानत देनी होगी।" },
    rkpaul: { name: "Rakesh Kumar Paul v. State of Assam", scr: "[2017] 8 S.C.R. 785", insc: "2017 INSC 754", date: "2017-08-16", path: "2017_8_785_851", year: 2017, old: "CrPC 167(2)",
      held: "CrPC के शब्द \"not less than ten years\" का अर्थ न्यूनतम 10 वर्ष की सजा है; जिस अपराध में सजा अधिकतम 10 वर्ष \"तक\" हो वह 90 दिन वाली श्रेणी में नहीं; 60 दिन में चार्जशीट न आने पर डिफ़ॉल्ट जमानत।" },
    dataram: { name: "Dataram Singh v. State of U.P.", scr: "[2018] 1 S.C.R. 882", insc: "2018 INSC 107", date: "2018-02-06", path: "2018_1_882_889", year: 2018, old: "जमानत के सिद्धांत",
      held: "जमानत सामान्य नियम है और जेल अपवाद; विवेक न्यायिक, मानवीय और संवेदनशील ढंग से। जाँच में गिरफ्तारी जरूरी न समझी गई हो तो न्यायिक हिरासत के लिए मजबूत कारण चाहिए; जाँच में सहयोग, पहली बार अपराधी होना आदि देखें।" },
    prasanta: { name: "Prasanta Kumar Sarkar v. Ashis Chatterjee", scr: "[2010] 12 S.C.R. 1165", insc: "2010 INSC 752", date: "2010-10-29", path: "2010_12_1165_1172", year: 2010, old: "CrPC 439 → BNSS 483",
      held: "जमानत पर विचार के कारक: प्रथम दृष्टया आधार, आरोप की प्रकृति व गंभीरता, संभावित सजा, फरार होने का खतरा, अभियुक्त का आचरण व स्थिति, अपराध दोहराने की संभावना, गवाहों पर असर की आशंका, न्याय में बाधा का खतरा। इन्हें देखे बिना यांत्रिक जमानत आदेश अवैध।" },
    sanjay: { name: "Sanjay Chandra v. CBI", scr: "[2011] 13 (ADDL.) S.C.R. 309", insc: "2011 INSC 819", date: "2011-11-23", path: "2011_13_309_346", year: 2011, old: "CrPC 439 → BNSS 483",
      held: "अपराध गंभीर होना अकेले जमानत रोकने का कारण नहीं, जब साक्ष्य से छेड़छाड़ का गंभीर तर्क न हो। जाँच पूरी होकर चार्जशीट आ चुकी हो तो हिरासत जरूरी नहीं हो सकती; अनिश्चितकाल हिरासत अनुच्छेद 21 का उल्लंघन, त्वरित विचारण का अधिकार।" },
    najeeb: { name: "Union of India v. K.A. Najeeb", scr: "[2021] 1 S.C.R. 443", insc: "2021 INSC 50", date: "2021-02-01", path: "2021_1_443_452", year: 2021, old: "अनुच्छेद 21; UAPA 43-D(5)",
      held: "विचाराधीन बंदी को अनिश्चितकाल हिरासत में नहीं रखा जा सकता; समय पर विचारण संभव न हो और लंबी हिरासत हो चुकी हो तो अदालतें सामान्यतः जमानत दें। विशेष कानून की रोक संवैधानिक अदालतों की जमानत शक्ति खत्म नहीं करती।" },
    sisodia: { name: "Manish Sisodia v. Directorate of Enforcement", scr: "[2024] 8 S.C.R. 1061", insc: "2024 INSC 595", date: "2024-08-09", path: "2024_8_1061_1085", year: 2024, old: "CrPC 439 → BNSS 483; PMLA 45",
      held: "लंबी हिरासत के साथ विचारण में देरी हो तो जमानत का अधिकार धारा 439 और PMLA धारा 45 में पढ़ा जाए; देरी अभियुक्त के कारण न हो तो अदालत सामान्यतः जमानत दे (लगभग 17 माह हिरासत, विचारण शुरू नहीं)।" },
    sibbia: { name: "Gurbaksh Singh Sibbia v. State of Punjab", scr: "[1980] 3 S.C.R. 383", insc: "1980 INSC 68", date: "1980-04-09", path: "1980_3_383_420", year: 1980, old: "CrPC 438 → BNSS 482",
      held: "अग्रिम जमानत में उच्च न्यायालय व सत्र न्यायालय का विवेक कठोर सामान्य नियमों से नहीं बाँधा जाए। आवेदक को \"विश्वास का कारण\" दिखाना होगा कि अजमानतीय अपराध में गिरफ्तारी हो सकती है; केवल अस्पष्ट डर पर्याप्त नहीं।" },
    sushila: { name: "Sushila Aggarwal v. State (NCT of Delhi)", scr: "[2020] 2 S.C.R. 1", insc: "2020 INSC 106", date: "2020-01-29", path: "2020_2_1_131", year: 2020, old: "CrPC 438 → BNSS 482",
      held: "अग्रिम जमानत सामान्यतः किसी निश्चित अवधि तक सीमित नहीं; समन या आरोप तय होने पर अपने आप खत्म नहीं होती, विचारण के अंत तक चल सकती है। विशेष तथ्य हों तो अदालत शर्त या अवधि लगा सकती है।" },
  };
  const pdf = id => `${SC_PDF}year=${J[id].year}/english/${J[id].path}_EN.pdf`;
  const span = years => {
    const m = Math.round(years * 12);
    return m >= 12 ? (m % 12 ? `${Math.floor(m / 12)} वर्ष ${m % 12} माह` : `${m / 12} वर्ष`) : `${m} माह`;
  };
  const isSection = (r, re) => re.test(String(r.no).replace(/\s+/g, ""));

  // rows: CaseReport.build(...).rows; special: true when a special-law section was entered
  function grounds(rows, special = false) {
    if (!rows.length) return [];
    const out = [];
    const nonBail = rows.filter(r => r.bailOne === "non"), allBail = rows.every(r => r.bailOne === "yes");
    const cogYes = rows.some(r => r.cogOne === "yes");
    const allMax = rows.every(r => r.max);
    const lifeOrDeath = rows.some(r => r.max && r.max.rank >= 2);
    const topYears = allMax && !lifeOrDeath ? Math.max(...rows.map(r => r.max.years)) : null;

    if (allBail && !special) out.push({ title: "जमानतीय अपराध: जमानत अधिकार है",
      text: "जमानत देने को तैयार व्यक्ति को थाना प्रभारी या अदालत जमानत पर छोड़ेंगे। गरीब (indigent) व्यक्ति, जो ज़मानतदार नहीं दे सकता, निजी मुचलके पर छोड़ा जाना चाहिए; गिरफ्तारी के एक सप्ताह में बेल बॉन्ड न दे पाने पर उसे गरीब माना जाता है।",
      basis: "BNSS 478(1) व परंतुक", cases: [] });

    if (!special && cogYes && allMax && topYears !== null && topYears <= 7) out.push({ title: "7 वर्ष तक की सजा: गिरफ्तारी की शर्तें",
      text: "हर धारा में अधिकतम सजा 7 वर्ष तक है। पुलिस धारा 35(1)(b) की शर्तें पूरी होने और कारण लिखने पर ही बिना वारंट गिरफ्तार कर सकती है; अन्यथा धारा 35(3) में हाज़िरी का नोटिस। इन शर्तों का पालन न होना जमानत का आधार है।",
      basis: "BNSS 35(1)(b), 35(3)", cases: ["arnesh", "antil"] });

    if (cogYes) out.push({ title: "गिरफ्तारी के आधार लिखित में",
      text: "गिरफ्तारी के आधार लिखित रूप में न बताए गए हों तो गिरफ्तारी और रिमांड को चुनौती दी जा सकती है।",
      basis: "संविधान अनुच्छेद 22(1)", cases: ["prabir", "joginder"] });

    if (nonBail.length) out.push({ title: "अजमानतीय अपराध: अदालत के विवेक पर जमानत",
      text: "मजिस्ट्रेट धारा 480 में जमानत दे सकते हैं, पर मृत्यु/आजीवन कारावास वाले अपराध के उचित आधार हों तो नहीं (धारा 480(1)(i))। फिर भी बालक, स्त्री, बीमार या अशक्त व्यक्ति को जमानत दी जा सकती है। पहचान परेड या पहले 15 दिन के बाद पुलिस हिरासत की ज़रूरत अकेले जमानत रोकने का आधार नहीं। 7 वर्ष या अधिक की सजा में लोक अभियोजक को सुनवाई का अवसर ज़रूरी। सत्र न्यायालय व उच्च न्यायालय धारा 483 में जमानत दे सकते हैं।",
      basis: "BNSS 480(1) परंतुक, 483", cases: ["dataram", "prasanta", "sanjay"] });

    let days = "", dayCases = ["uday", "bikramjit"];
    if (lifeOrDeath) days = "मृत्यु या आजीवन कारावास वाली धारा है, इसलिए 90 दिन।";
    else if (allMax && topYears < 10) days = `हर धारा में अधिकतम सजा 10 वर्ष से कम (${span(topYears)}) है, इसलिए 60 दिन।`;
    else if (allMax) { days = "सजा 10 वर्ष या अधिक तक जाती है, पर आजीवन/मृत्यु नहीं: 60 या 90 दिन, यह \"दस वर्ष या अधिक\" के अर्थ पर निर्भर है। Rakesh Kumar Paul ने CrPC के अलग शब्दों (\"not less than ten years\") की व्याख्या की थी; BNSS के शब्द बदले हैं, इसलिए स्वयं जाँचें।"; dayCases = ["uday", "bikramjit", "rkpaul"]; }
    else days = "किसी धारा की सजा अनुसूची से पढ़ी नहीं जा सकी; 60 या 90 दिन स्वयं जाँचें।";
    if (special) days += " विशेष कानून में चार्जशीट की अवधि अलग हो सकती है; उस कानून की धारा स्वयं देखें।";
    out.push({ title: "डिफ़ॉल्ट जमानत: समय पर चार्जशीट न आने पर",
      text: `तय अवधि में जाँच पूरी न हो तो जमानत देने को तैयार अभियुक्त जमानत पर छोड़ा जाएगा। ${days} अवधि पूरी होते ही, चार्जशीट से पहले, अर्जी दें।`,
      basis: "BNSS 187(3)", cases: dayCases });

    const under = [];
    if (topYears !== null && topYears > 0) under.push(`सजा की आधी अवधि (${span(topYears / 2)}) हिरासत में बिता लेने पर अदालत जमानत पर छोड़ेगी; पहली बार के अपराधी को एक-तिहाई (${span(topYears / 3)}) पर निजी बॉन्ड पर। अभियुक्त के कारण हुई देरी गिनी नहीं जाती।`);
    else if (lifeOrDeath) under.push("मृत्यु या आजीवन कारावास वाले अपराध पर धारा 479 की आधी/एक-तिहाई अवधि वाला नियम लागू नहीं।");
    if (rows.length > 1) under.push("एक से अधिक अपराध या मुकदमे लंबित हों तो धारा 479(2) के अनुसार इस धारा में रिहाई नहीं होती।");
    under.push("लंबी हिरासत और विचारण में देरी पर संवैधानिक अदालतें अनुच्छेद 21 के आधार पर जमानत दे सकती हैं।");
    out.push({ title: "विचाराधीन बंदी: लंबी हिरासत", text: under.join(" "), basis: "BNSS 479; संविधान अनुच्छेद 21", cases: special ? ["najeeb", "sisodia", "sanjay"] : ["najeeb", "sisodia"] });

    if (nonBail.length) {
      const barred = rows.filter(r => isSection(r, /^65(\(|$)/) || isSection(r, /^70\(2\)/));
      out.push({ title: "अग्रिम जमानत",
        text: barred.length ? `धारा 482(4): ${barred.map(r => r.label).join(", ")} वाले मामले में अग्रिम जमानत का प्रावधान लागू नहीं।`
          : "अजमानतीय अपराध में गिरफ्तारी का उचित विश्वास हो तो उच्च न्यायालय या सत्र न्यायालय से अग्रिम जमानत माँगी जा सकती है; अदालत जाँच में उपलब्ध रहने, गवाहों को प्रभावित न करने, बिना अनुमति देश न छोड़ने जैसी शर्तें लगा सकती है।",
        basis: "BNSS 482", cases: barred.length ? [] : ["sibbia", "sushila"] });
    }
    return out;
  }
  return { grounds, J, pdf };
})();
if (typeof module !== "undefined") module.exports = BailGrounds;
