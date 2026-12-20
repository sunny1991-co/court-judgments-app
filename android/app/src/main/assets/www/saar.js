// Dhara saar: rule-based Hindi for the BNSS First Schedule columns (no AI, no network).
// Anything a rule cannot fully convert returns null, and the card shows the official English instead of guessing.
const Saar = (() => {
  const NUM = { one: "1", two: "2", three: "3" };
  const unit = (n, u) => {
    n = NUM[n.toLowerCase()] || n; u = u.toLowerCase();
    return n + " " + (u.startsWith("year") ? "वर्ष" : u.startsWith("month") ? "महीने" : "घंटे");
  };
  const D = "(\\d+|one|two|three) (years?|months?|hours?)";
  const TYPE = "(rigorous imprisonment|simple imprisonment|imprisonment)";
  const typeHi = t => /rigorous/i.test(t) ? "कठोर कारावास" : /simple/i.test(t) ? "साधारण कारावास" : "कारावास";
  const FRAC = { "one-eighth": "आठवें भाग", "one-fourth": "एक-चौथाई", "one-half": "आधे" };
  const rupees = n => n + " रुपये";
  const LIFE = "आजीवन कारावास";
  const LNAT = "आजीवन कारावास (अर्थात् उस व्यक्ति के शेष प्राकृतिक जीवन तक)";

  const EXACT = [
    [/^Same as for offence abetted$/i, "दुष्प्रेरित अपराध के लिए उपबंधित दंड"],
    [/^Same as for abetment of the offence which is the object of the conspiracy$/i, "षड्यंत्र के उद्देश्य वाले अपराध के दुष्प्रेरण के लिए उपबंधित दंड"],
    [/^Same as for (?:the )?offence committed$/i, "किए गए अपराध के लिए उपबंधित दंड"],
    [/^Same as for offence intended to be abetted$/i, "जिस अपराध का दुष्प्रेरण आशयित था, उसके लिए उपबंधित दंड"],
    [/^Same as if he had made or counterfeited such seal, plate or other instrument$/i, "वही दंड जो ऐसी मुद्रा (seal), प्लेट या अन्य उपकरण बनाने या उसकी कूटकृति करने पर है"],
    [/^The same as for a member of such assembly, and for any offence committed by any member of such assembly$/i, "ऐसे जमाव के सदस्य के समान दंड, और जमाव के किसी सदस्य द्वारा किए गए किसी अपराध के लिए भी वही दंड"],
    [/^The same as for giving false evidence$/i, "मिथ्या साक्ष्य देने के लिए उपबंधित दंड"],
    [/^The same as for giving or fabricating false evidence$/i, "मिथ्या साक्ष्य देने या गढ़ने के लिए उपबंधित दंड"],
    [/^The same as for the offence$/i, "उस अपराध के लिए उपबंधित दंड"],
    [/^Punishment for forgery of such document$/i, "ऐसे दस्तावेज़ की कूटरचना के लिए उपबंधित दंड"],
    [/^Punishment for kidnapping or abduction$/i, "व्यपहरण या अपहरण के लिए उपबंधित दंड"],
    [/^Punishment of original sentence, or if part of the punishment has been undergone, the residue$/i, "मूल दंडादेश का दंड, या यदि दंड का कुछ भाग भुगता जा चुका है तो शेष भाग"],
    [/^Upon return of the value of property or restoration of the stolen property, shall be punished with community service$/i, "संपत्ति का मूल्य लौटाने या चुराई गई संपत्ति वापस करने पर सामुदायिक सेवा का दंड"],
  ];

  function punishment(raw) {
    let t = String(raw || "").replace(/\s+/g, " ").trim().replace(/\.$/, "").trim();
    if (!t || !/^(?:death|imprisonment|rigorous|simple|fine|on first|same|the same|punishment|upon)/i.test(t)) return null;
    for (const [re, hi] of EXACT) if (re.test(t)) return hi;
    t = t.replace(/(\w)- (\w)/g, "$1-$2")
      .replace(/\bshall not be less\b/gi, "shall-not-be-less").replace(/\bnot be less\b/gi, "not less").replace(/shall-not-be-less/g, "shall not be less").replace(/\bDeath or with\b/gi, "Death or")
      .replace(/\bor with fine, or with both\b/gi, "or fine, or both").replace(/\b(and|or) with (fine|death)\b/gi, "$1 $2")
      .replace(/\bor both or with community service\b/gi, "or both, or community service")
      .replace(/\bfine, of\b/gi, "fine of");
    // whole-string structures
    t = t.replace(/^On first conviction, with /i, "पहली दोषसिद्धि पर: ")
      .replace(/,? and,? in the event of second or subsequent conviction, with /i, "; दूसरी या बाद की दोषसिद्धि पर: ")
      .replace(/, and with fine of/gi, " and fine of");
    // imprisonment for life which shall mean the remainder of natural life
    t = t.replace(/(?:imprisonment for )?life,? which shall mean (?:imprisonment for )?the remainder of that person's natural life/gi, "‹LNAT›")
      .replace(/(?:imprisonment for )?remainder of that person's natural life/gi, "‹LNAT›");
    const upper = x => /‹LNAT›/.test(x) ? LNAT : /life/i.test(x) ? LIFE : null;
    // minimum + maximum
    t = t.replace(new RegExp(TYPE + " (?:for |of )?not less than " + D + ",? (?:but )?which may extend to (?:imprisonment for )?(?:" + D + "|(life|‹LNAT›))", "gi"),
      (m, ty, n1, u1, n2, u2, top) => "कम से कम " + unit(n1, u1) + " का " + typeHi(ty) + ", जो " + (n2 ? unit(n2, u2) : upper(top)) + " तक हो सकता है");
    t = t.replace(new RegExp(TYPE + " for " + D + ",? (?:but )?which may extend to " + D, "gi"),
      (m, ty, n1, u1, n2, u2) => unit(n1, u1) + " का " + typeHi(ty) + ", जो " + unit(n2, u2) + " तक हो सकता है");
    t = t.replace(new RegExp(TYPE + " (?:for |of )?not less than " + D, "gi"), (m, ty, n, u) => "कम से कम " + unit(n, u) + " का " + typeHi(ty));
    t = t.replace(new RegExp(TYPE + " (?:which may extend to|up to) " + D, "gi"), (m, ty, n, u) => unit(n, u) + " तक का " + typeHi(ty));
    t = t.replace(new RegExp(TYPE + " (?:extending to|for) (one-eighth|one-fourth|one-half)(?: part)? of the longest term(,? and of the descriptions,)?,? provided for the offence", "gi"),
      (m, ty, f, desc) => "उस अपराध के लिए उपबंधित दीर्घतम अवधि के " + FRAC[f.toLowerCase()] + " तक का " + (desc ? "उसी प्रकार का " : "") + typeHi(ty));
    t = t.replace(new RegExp(TYPE + " (?:for|with) " + D, "gi"), (m, ty, n, u) => unit(n, u) + " तक का " + typeHi(ty));
    t = t.replace(/imprisonment for life/gi, LIFE).replace(/‹LNAT›/g, LNAT);
    // fine
    t = t.replace(/fine (?:of )?not less than ([\d,]+) lakh rupees/gi, (m, n) => "कम से कम " + n + " लाख रुपये जुर्माना")
      .replace(/fine (?:which shall not be less than|not less than) ([\d,]+) rupees/gi, (m, n) => "कम से कम " + rupees(n) + " जुर्माना")
      .replace(/fine of ([\d,]+) lakh rupees/gi, (m, n) => n + " लाख रुपये तक जुर्माना")
      .replace(/fine of ([\d,]+) rupees/gi, (m, n) => rupees(n) + " तक जुर्माना")
      .replace(/\band ([\d,]+) rupees/gi, (m, n) => "और " + rupees(n) + " तक जुर्माना")
      .replace(/,? with or without fine/gi, ", जुर्माने सहित या रहित")
      .replace(/or if treating only, fine only/gi, "या केवल सत्कार (treating) का अपराध होने पर केवल जुर्माना")
      .replace(/forfeiture of certain property/gi, "कुछ संपत्ति का समपहरण")
      .replace(/confiscation of property, if purchased/gi, "संपत्ति खरीदी गई हो तो उसका अधिहरण")
      .replace(/,? in addition to any term of imprisonment to under any other section/gi, " (किसी अन्य धारा के अधीन कारावास के अतिरिक्त)")
      .replace(/,? in addition to the punishment under section ([\dA-Z()]+)/gi, " (धारा $1 के अधीन दंड के अतिरिक्त)")
      .replace(/ in addition to other punishment which he is liable to/gi, " (उस अन्य दंड के अतिरिक्त जिसका वह भागी है)")
      .replace(/community service/gi, "सामुदायिक सेवा")
      .replace(/\bfine\b/gi, "जुर्माना").replace(/\bdeath\b/gi, "मृत्यु दंड").replace(/\bas above\b/gi, "ऊपर के अनुसार")
      .replace(/\bboth\b/gi, "दोनों").replace(/\bor\b/gi, "या").replace(/\band\b/gi, "और")
      .replace(/\s+,/g, ",").replace(/,\s*,/g, ",").replace(/\s+/g, " ").trim();
    if (/[A-Za-z]/.test(t.replace(/\(treating\)|\(seal\)/g, ""))) return null;
    return t;
  }

  const COURT = [
    [/^Any Magistrate$/i, "कोई भी मजिस्ट्रेट"],
    [/^(?:Magistrate )?of the first(?: class)?$/i, "प्रथम श्रेणी मजिस्ट्रेट"],
    [/^(?:Court )?of Session$/i, "सत्र न्यायालय"],
    [/^Court of Session\. Magistrate of the first class$/i, "सत्र न्यायालय / प्रथम श्रेणी मजिस्ट्रेट"],
    [/^Magistrate$/i, "मजिस्ट्रेट"],
    [/^High Court$/i, "उच्च न्यायालय"],
    [/^Court by which offence abetted is triable$/i, "वह न्यायालय जिसके द्वारा दुष्प्रेरित अपराध विचारणीय है"],
    [/^Court by which offence of giving false evidence is triable$/i, "वह न्यायालय जिसके द्वारा मिथ्या साक्ष्य देने का अपराध विचारणीय है"],
    [/^Court by which offence of giving or fabricating false evidence is triable$/i, "वह न्यायालय जिसके द्वारा मिथ्या साक्ष्य देने या गढ़ने का अपराध विचारणीय है"],
    [/^(?:The )?Court by which the offence is triable$/i, "वह न्यायालय जिसके द्वारा वह अपराध विचारणीय है"],
    [/^Court by which offence committed is triable$/i, "वह न्यायालय जिसके द्वारा किया गया अपराध विचारणीय है"],
    [/^The court by which the offence attempted is triable$/i, "वह न्यायालय जिसके द्वारा प्रयतित अपराध विचारणीय है"],
    [/^Court by which abetment of the offence which is the object of conspiracy is triable$/i, "वह न्यायालय जिसके द्वारा षड्यंत्र के उद्देश्य वाले अपराध का दुष्प्रेरण विचारणीय है"],
    [/^Court by which the kidnapping or abduction is triable$/i, "वह न्यायालय जिसके द्वारा वह व्यपहरण या अपहरण विचारणीय है"],
    [/^The Court by which the original offence was triable$/i, "वह न्यायालय जिसके द्वारा मूल अपराध विचारणीय था"],
    [/^The Court in which the offence is committed, subject to the provisions of Chapter XXVIII; or, if not committed, in a Court, any Magistrate$/i,
      "वह न्यायालय जिसमें अपराध किया गया (अध्याय XXVIII के उपबंधों के अधीन); या यदि अपराध न्यायालय में नहीं किया गया तो कोई भी मजिस्ट्रेट"],
  ];
  function court(raw) {
    const t = String(raw || "").replace(/\s+/g, " ").trim().replace(/\.$/, "");
    for (const [re, hi] of COURT) if (re.test(t)) return hi;
    return null;
  }

  // STATES: the states a user can pick (only MP and Rajasthan for now). NAMES also covers states whose
  // verified records stay in the data, so a record is always labelled by its real state.
  const STATES = { mp: "मध्य प्रदेश", rj: "राजस्थान" };
  const NAMES = { ...STATES, up: "उत्तर प्रदेश" };
  // Only gazette-verified entries are ever shown; nothing is inferred.
  function amendments(data, state, law, no) {
    const base = String(no).replace(/\(.*$/, "");
    return ((data && data.amendments) || []).filter(a => a.state === state && a.law === law && a.verified &&
      (String(no).includes("(") ? String(a.section) === String(no) || String(a.section) === base
        : String(a.section) === base || String(a.section).startsWith(base + "(")));
  }
  return { punishment, court, amendments, STATES, NAMES };
})();
if (typeof module !== "undefined") module.exports = Saar;
