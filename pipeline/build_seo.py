"""Generate crawlable, substantive public guides. Never index bulk judgment records."""
from pathlib import Path
from html import escape
from xml.etree.ElementTree import Element, SubElement, tostring
import json
import re
import sys

ORIGIN = "https://kaagazkit-faisla.pages.dev"
BASE = ORIGIN + "/advocate/"
BRAND = "KaagazKit Advocate"
HOME_TITLE = BRAND + " — FIR, धारा खोज और न्यायालय के फैसले"
HOME_DESC = (BRAND + ": सरकारी FIR लिंक, BNS/BNSS/BSA धारा खोज, IPC-BNS मिलान और उपलब्ध Supreme Court व "
             "High Court फैसले। स्वतंत्र कानूनी सूचना सेवा, सरकारी ऐप नहीं।")
PAGES = {
    "fir-download": (
        "FIR डाउनलोड कैसे करें — MP, राजस्थान और UP",
        "तीन राज्यों के सरकारी FIR पोर्टल, जरूरी विवरण और डाउनलोड की सीमाएँ समझें।",
        [
            ("पहले क्या तैयार रखें?", "जिला, पुलिस थाना, FIR का वर्ष और नंबर रखें। नंबर न मिलने पर कुछ पोर्टल तारीख या अन्य विवरण से खोज की सुविधा देते हैं। उपलब्ध विकल्प राज्य के अनुसार बदलते हैं।"),
            ("मध्य प्रदेश", "MP Police नागरिक पोर्टल में FIR देखने का विकल्प खोलें। सरकारी पोर्टल पर ही मोबाइल नंबर और अन्य जरूरी जानकारी भरें।"),
            ("राजस्थान", "RajCop Citizen ऐप या राजस्थान पुलिस की नागरिक सेवाओं में FIR संबंधी विकल्प देखें। सीधे डाउनलोड की उपलब्धता पोर्टल पर निर्भर है।"),
            ("उत्तर प्रदेश", "UPCOP नागरिक ऐप या UP Police CCTNS नागरिक पोर्टल से View FIR सेवा तक जाएँ। लॉगिन या सत्यापन जरूरी हो सकता है।"),
            ("FIR नहीं मिल रही?", "संवेदनशील या प्रतिबंधित रिकॉर्ड ऑनलाइन उपलब्ध न हों। संबंधित थाने या सक्षम प्राधिकारी से नियमानुसार कॉपी प्राप्त करें। Advocate कोई FIR जारी नहीं करता और सरकारी लॉगिन या CAPTCHA को बायपास नहीं करता।"),
        ], "#fir", "राज्यवार FIR लिंक खोलें",
        [("MP Police नागरिक पोर्टल", "https://citizen.mppolice.gov.in/"), ("राजस्थान पुलिस", "https://police.rajasthan.gov.in/"), ("UP Police", "https://www.uppolice.gov.in/")]
    ),
    "bns-dhara": (
        "BNS, BNSS और BSA धारा खोज — हिंदी में",
        "नई आपराधिक विधियों की धाराएँ, उपलब्ध हिंदी सार और मूल कानून कैसे देखें।",
        [
            ("सही कानून चुनें", "BNS अपराधों और दंड से, BNSS आपराधिक प्रक्रिया से और BSA साक्ष्य के नियमों से संबंधित है। एक ही धारा संख्या अलग-अलग कानूनों में अलग अर्थ रख सकती है।"),
            ("धारा और उपधारा", "धारा खोज में कानून और नंबर लिखें, जैसे BNS 318(4) या BNSS 173। यदि केवल मूल धारा का रिकॉर्ड उपलब्ध है, उसे उपधारा की अलग पुष्टि न समझें।"),
            ("हिंदी सार कैसे पढ़ें?", "जहाँ स्थानीय नियम-आधारित सार उपलब्ध है, वहाँ उसे मूल पाठ के साथ देखें। मशीन अनुवाद में त्रुटि हो सकती है। सभी प्रावधानों का अलग हिंदी सार उपलब्ध नहीं है।"),
            ("मूल कानून से जाँच", "घटना की तारीख, लागू कानून, संशोधन और राज्य की विशेष व्यवस्था देखें। किसी व्यक्ति की गिरफ्तारी या जमानत के बारे में केवल धारा संख्या से अंतिम निष्कर्ष नहीं निकालें।"),
        ], "#dhara", "धारा खोज खोलें", [("India Code — मूल अधिनियम", "https://indiacode.gov.in/")]
    ),
    "ipc-bns-milan": (
        "IPC से BNS धारा मिलान — पुरानी और नई धाराएँ",
        "IPC, CrPC और Evidence Act की धाराओं का उपलब्ध नई विधियों से संदर्भ मिलान।",
        [
            ("मिलान का उद्देश्य", "पुराने दस्तावेज़ में लिखी IPC, CrPC या Indian Evidence Act की धारा से संबंधित नई विधि का संदर्भ खोजें। यह तालिका अध्ययन का प्रारंभिक साधन है।"),
            ("कैसे खोजें?", "धारा खोज में पुराने कानून का विकल्प चुनकर नंबर डालें, जैसे IPC 420 या CrPC 438। उपलब्ध मिलान और मूल नई धारा पढ़ें।"),
            ("मिलान और कानूनी समानता अलग हैं", "पुरानी और नई धाराओं के शब्द, अपवाद, उपधाराएँ तथा दंड पूरी तरह समान होना जरूरी नहीं है। एक पुराने प्रावधान का एक से अधिक नई धाराओं से संबंध भी हो सकता है।"),
            ("कौन सा कानून लागू होगा?", "घटना की तारीख, बचाव और संक्रमण संबंधी प्रावधान, कार्यवाही की अवस्था और संबंधित न्यायिक निर्णयों को ध्यान में रखकर मूल कानून से पुष्टि करें।"),
        ], "#dhara", "पुराना कानून चुनकर धारा खोजें", [("India Code", "https://indiacode.gov.in/")]
    ),
    "multi-section-analysis": (
        "कई कानूनी धाराओं का संयुक्त विश्लेषण",
        "एक साथ BNS, BNSS और उपलब्ध विशेष कानूनों की धाराओं का स्थानीय सार देखें।",
        [
            ("धाराएँ अलग-अलग लिखें", "उदाहरण के लिए BNS 115(2), 352 और IT 66D लिखें। जिस धारा का कानून अलग है उसके आगे कानून का नाम जरूर दें।"),
            ("रिपोर्ट में क्या मिलता है?", "उपलब्ध स्थानीय रिकॉर्ड से अलग-अलग धाराओं के सार तथा लागू होने पर अनुसूची-आधारित गिरफ्तारी, जमानत और विचारण संबंधी संकेत दिखते हैं।"),
            ("सीमाएँ", "विशेष कानून, उपधारा, राज्य संशोधन और पुराने-नए कानून का मिलान अलग सत्यापन मांग सकते हैं। अनुपलब्ध रिकॉर्ड को निर्दोषता या जमानत की पुष्टि न समझें।"),
            ("व्यक्तिगत दस्तावेज़ नहीं डालें", "इस मुफ्त सुविधा में केवल धारा संख्या लिखें। FIR नंबर, पक्षकारों के नाम या गोपनीय तथ्य डालने की जरूरत नहीं है। व्यक्तिगत AI विश्लेषण की पेड सदस्यता अभी उपलब्ध नहीं है।"),
        ], "#case-analysis", "संयुक्त धारा विश्लेषण खोलें", [("India Code", "https://indiacode.gov.in/")]
    ),
    "supreme-court-judgments": (
        "Supreme Court के फैसले कैसे खोजें",
        "सुप्रीम कोर्ट के उपलब्ध फैसलों को नाम, तारीख, CNR और आधिकारिक पोर्टल से खोजने की विधि।",
        [
            ("पक्षकार या केस नंबर से", "Supreme Court खोज में पक्षकार का नाम, केस नंबर या ज्ञात विषय लिखें। वर्ष की सीमा छोटी रखने से परिणाम देखना आसान हो सकता है।"),
            ("तारीख से", "तारीख विकल्प में आरंभ और समाप्ति तारीख चुनें। नवीनतम उपलब्ध फैसलों का विकल्प संग्रह से रिकॉर्ड दिखाता है, लाइव कोर्ट फीड नहीं।"),
            ("धारा से खोज", "धारा वाले विकल्प में कानून और संख्या चुनकर तैयार अंग्रेजी खोज शब्द कॉपी करें। उसे e-SCR के उपलब्ध खोज विकल्प में पेस्ट करें।"),
            ("मूल निर्णय की पुष्टि", "PDF का पूरा पाठ, निर्णय की तारीख, केस नंबर, संबंधित अनुच्छेद और बाद के निर्णय जाँचें। खुले डेटा संग्रह में हर नवीनतम आदेश उपलब्ध होने की गारंटी नहीं है।"),
        ], "#sc", "Supreme Court खोज खोलें", [("Supreme Court e-SCR", "https://scr.sci.gov.in/scrsearch/"), ("Supreme Court", "https://www.sci.gov.in/")]
    ),
    "high-court-judgments": (
        "High Court के फैसले — राज्य और न्यायालय से खोज",
        "इलाहाबाद सहित उपलब्ध उच्च न्यायालयों के फैसलों को वर्ष, पक्षकार और तारीख से खोजें।",
        [
            ("पहले न्यायालय चुनें", "High Court खोज में संबंधित अदालत चुनें, फिर वर्ष और पक्षकार का नाम या विषय लिखें। एक ही नाम कई अलग मामलों में हो सकता है।"),
            ("तारीख और CNR से", "तारीख विकल्प से अवधि सीमित करें। CNR ज्ञात है तो उसे सही न्यायालय के साथ खोजें। उपलब्ध रिकॉर्ड का PDF खोलकर विवरण मिलाएँ।"),
            ("धारा से आधिकारिक खोज", "धारा से तैयार खोज शब्द को eCourts Judgment Search के उपलब्ध विकल्प में उपयोग करें। सरकारी पोर्टल पर CAPTCHA या अतिरिक्त फ़िल्टर की जरूरत हो सकती है।"),
            ("नवीनतम डेटा", "ऐप सार्वजनिक संग्रह की जाँच करता है। नई सामग्री तभी दिखेगी जब स्रोत पर मिले और प्रकाशन सफल हो। महत्वपूर्ण मुकदमे में संबंधित High Court की वेबसाइट से मूल आदेश जाँचें।"),
        ], "#hc", "High Court खोज खोलें", [("eCourts Judgment Search", "https://judgments.ecourts.gov.in/pdfsearch/index.php")]
    ),
    "law-pdf-library": (
        "कानून की किताबें और अधिनियम PDF — हिंदी में खोजें",
        "केंद्रीय कानून, मध्य प्रदेश, राजस्थान और उत्तर प्रदेश के उपलब्ध अधिनियम, नियम और संशोधन की मूल सरकारी PDF खोजें।",
        [
            ("कानून कैसे खोजें?", "कानून की किताबें खोलें। कानून का नाम या विषय लिखें, जैसे BNS, BNSS, जमीन, किराया, उपभोक्ता या साइबर अपराध। केंद्र या संबंधित राज्य चुनकर उपलब्ध दस्तावेज देखें।"),
            ("मूल PDF और संशोधन", "उपलब्ध अधिनियम, संशोधन, नियम, विनियम और अधिसूचनाओं में दस्तावेज का नाम, स्रोत और संस्करण देखें। संग्रह में सुरक्षित PDF उपलब्ध हो तो उसे खोलें या डाउनलोड करें; अन्यथा मूल सरकारी स्रोत पर जाएँ।"),
            ("पुराने और नए संस्करण", "ऐतिहासिक दस्तावेज और पूर्व PDF संस्करण उपलब्ध होने पर तुलना में मदद करते हैं। किसी पुरानी PDF को वर्तमान कानून न मानें। लागू होने की तारीख, निरसन और बाद के संशोधन मूल सरकारी स्रोत से जाँचें।"),
            ("तीन राज्यों के कानून", "मध्य प्रदेश, राजस्थान और उत्तर प्रदेश के लिए राज्य फिल्टर चुनें। केंद्र के कानून अलग श्रेणी में मिलते हैं। संग्रह लगातार अद्यतन करने का प्रयास करता है, लेकिन सभी कानून या हिंदी PDF उपलब्ध होने की गारंटी नहीं है।"),
            ("आधिकारिक स्रोत से पुष्टि", "India Code में अधिनियम और संबंधित सामग्री तथा भारत के ई-राजपत्र में प्रकाशित अधिसूचनाएँ देखें। किसी मुकदमे में इस्तेमाल से पहले लागू पाठ और अधिकार क्षेत्र की पुष्टि करें।"),
        ], "#kanoon", "कानून की किताबें और PDF खोजें", [("India Code", "https://indiacode.gov.in/"), ("भारत का ई-राजपत्र", "https://egazette.gov.in/")]
    ),
    "about": (
        "हमारे बारे में — KaagazKit Advocate",
        "KaagazKit Advocate क्या है, क्या कर सकता है, डेटा कहाँ से आता है और यह क्या नहीं है।",
        [
            ("यह क्या है?", "KaagazKit Advocate हिंदी में स्वतंत्र कानूनी सूचना और खोज का साधन है। यह वेबसाइट kaagazkit-faisla.pages.dev/advocate पर और Android ऐप के रूप में उपलब्ध है। इसका उद्देश्य सरकारी पोर्टल, मूल कानून और उपलब्ध न्यायालय के फैसलों तक पहुँच आसान करना है।"),
            ("क्या कर सकते हैं?", "चार राज्यों के सरकारी FIR पोर्टल के लिंक, BNS, BNSS और BSA की धारा खोज, IPC और CrPC से नई विधियों का मिलान, कई धाराओं का संयुक्त सार, तथा उपलब्ध Supreme Court और High Court फैसलों की खोज।"),
            ("डेटा कहाँ से आता है?", "FIR के लिए संबंधित राज्य पुलिस के सरकारी पोर्टल, कानून के मूल पाठ के लिए India Code, और फैसलों के लिए AWS Open Data Registry पर उपलब्ध खुला संग्रह (Pradeep Vanga / Dattam Labs, CC BY 4.0)। उपलब्धता स्रोत पर निर्भर है।"),
            ("यह क्या नहीं है?", "यह सरकारी ऐप या सरकारी सेवा नहीं है। यह किसी वकील या लॉ फर्म की सेवा नहीं है और व्यक्तिगत कानूनी सलाह नहीं देता। FIR जारी नहीं करता और सरकारी लॉगिन या CAPTCHA को बायपास नहीं करता।"),
            ("त्रुटि की सूचना", "किसी तकनीकी त्रुटि या गलत जानकारी की सूचना परियोजना के सार्वजनिक GitHub पेज पर दें। वहाँ FIR, निजी मुकदमे के तथ्य, लॉगिन या पहचान संबंधी जानकारी न लिखें।"),
        ], "#home", BRAND + " होम खोलें", [("परियोजना की समस्या रिपोर्ट करें", "https://github.com/sunny1991-co/court-judgments-app/issues"), ("India Code", "https://indiacode.gov.in/")]
    ),
    "privacy": (
        "KaagazKit Advocate — गोपनीयता और डेटा उपयोग",
        "वेबसाइट के डेटा उपयोग, स्थानीय सेटिंग, बाहरी पोर्टल और गोपनीय जानकारी संबंधी सूचना।",
        [
            ("इस वेबसाइट का उद्देश्य", "KaagazKit Advocate स्वतंत्र कानूनी सूचना और अध्ययन का साधन है। यह सरकारी सेवा नहीं है और व्यक्तिगत कानूनी सलाह नहीं देता।"),
            ("ब्राउज़र में जानकारी", "वेब संस्करण में खोज सार्वजनिक डेटा की डाउनलोड की गई सूचियों पर ब्राउज़र में होती है। सेटिंग, सहेजे गए फैसले और वैकल्पिक खोज इतिहास ब्राउज़र की स्थानीय स्टोरेज में रह सकते हैं। साझा कंप्यूटर पर निजी विवरण न डालें। ब्राउज़र की साइट स्टोरेज साफ करके इन्हें हटाया जा सकता है।"),
            ("होस्टिंग और बाहरी लिंक", "वेबसाइट Cloudflare Pages पर होस्ट है और फैसलों के खुले संग्रह से डेटा लेती है। होस्टिंग तथा बाहरी वेबसाइटों पर IP, अनुरोध या सामान्य तकनीकी लॉग उनकी अपनी नीतियों के अनुसार संसाधित हो सकते हैं। सरकारी पोर्टल की लॉगिन जानकारी उसी पोर्टल पर भरें।"),
            ("वैकल्पिक उपयोग आँकड़े", "आपकी सहमति पर Google Analytics से वेबसाइट के सामान्य फीचर खुलने और उपयोग के आँकड़े लिए जाते हैं। इसमें खोज का मूल टेक्स्ट या निजी दस्तावेज जानबूझकर नहीं भेजे जाते। Google अपने तकनीकी और डिवाइस संकेत संसाधित कर सकता है। होम के नीचे उपयोग आँकड़े बंद करें विकल्प से भविष्य की रिकॉर्डिंग रोक सकते हैं।"),
            ("विज्ञापन और भुगतान", "इस संस्करण में विज्ञापन, भुगतान और व्यक्तिगत AI सेवा सक्रिय नहीं हैं। Android के कुछ फोन-आधारित फीचर वेब पर उपलब्ध नहीं हैं।"),
            ("सुधार या समस्या", "नीचे दिए गए परियोजना के सार्वजनिक GitHub लिंक पर तकनीकी त्रुटि की सूचना दें। वहाँ FIR, निजी मुकदमे के तथ्य, लॉगिन या पहचान संबंधी जानकारी न लिखें।"),
        ], "#home", BRAND + " होम खोलें", [("परियोजना की समस्या रिपोर्ट करें", "https://github.com/sunny1991-co/court-judgments-app/issues"), ("Cloudflare Privacy Policy", "https://www.cloudflare.com/privacypolicy/")]
    ),
}

def og(title, desc, url):
    tags = {"og:site_name": BRAND, "og:title": title, "og:description": desc, "og:url": url,
            "og:type": "website", "og:locale": "hi_IN"}
    return "".join(f'<meta property="{k}" content="{escape(v, quote=True)}">' for k, v in tags.items())


def json_ld():
    data = [
        {"@context": "https://schema.org", "@type": "WebSite", "name": BRAND,
         "alternateName": ["kaagazkit-faisla", "KaagazKit"], "url": ORIGIN + "/", "inLanguage": "hi"},
        {"@context": "https://schema.org", "@type": "WebApplication", "name": BRAND, "url": BASE,
         "applicationCategory": "ReferenceApplication", "operatingSystem": "Web, Android",
         "inLanguage": "hi", "description": HOME_DESC},
    ]
    return '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + "</script>"


def nav():
    return '<nav aria-label="कानूनी मार्गदर्शिका"><ul>' + "".join(
        f'<li><a href="{BASE}{slug}/">{escape(p[0])}</a></li>' for slug,p in PAGES.items()
    ) + '</ul></nav>'


def write_favicon_png(path):
    """Write a square PNG favicon supported by Google Search."""
    import struct, zlib
    n = 96
    px = bytearray([23, 50, 77, 255] * n * n)
    def dot(x, y, radius=2):
        for yy in range(max(0,y-radius), min(n,y+radius+1)):
            for xx in range(max(0,x-radius), min(n,x+radius+1)):
                if (xx-x)**2 + (yy-y)**2 <= radius*radius:
                    i=(yy*n+xx)*4
                    px[i:i+4]=bytes((255,255,255,255))
    def line(x0,y0,x1,y1):
        dx,dy=abs(x1-x0),abs(y1-y0)
        sx=1 if x0<x1 else -1
        sy=1 if y0<y1 else -1
        err=dx-dy
        while True:
            dot(x0,y0)
            if x0==x1 and y0==y1: break
            e=2*err
            if e > -dy: err-=dy; x0+=sx
            if e < dx: err+=dx; y0+=sy
    line(48,14,48,80)
    line(27,80,69,80)
    line(17,31,79,31)
    for x in (22,74):
        line(x,31,x-12,60)
        line(x,31,x+12,60)
        line(x-12,60,x+12,60)
    raw=b"".join(bytes((0,))+bytes(px[y*n*4:(y+1)*n*4]) for y in range(n))
    def chunk(kind,data):
        return struct.pack(">I",len(data))+kind+data+struct.pack(">I",zlib.crc32(kind+data)&0xffffffff)
    png=bytes.fromhex("89504e470d0a1a0a")+chunk(b"IHDR",struct.pack(">2I5B",n,n,8,6,0,0,0))+chunk(b"IDAT",zlib.compress(raw,9))+chunk(b"IEND",b"")
    Path(path).write_bytes(png)


def build(out):
    out = Path(out)
    index = out / "index.html"
    html = index.read_text()
    head = (f"<title>{escape(HOME_TITLE)}</title>\n<meta name=\"description\" content=\"{escape(HOME_DESC, quote=True)}\">\n"
            f'<link rel="canonical" href="{BASE}">\n' + og(HOME_TITLE, HOME_DESC, BASE) + "\n" + json_ld())
    html, count = re.subn(r"<title>[^<]*</title>", lambda m: head, html, count=1)
    assert count == 1, "index.html has no <title>"
    html = html.replace('<main id="view"></main>', '<main id="view"></main><details class="panel seo-guides compact-detail"><summary>कानूनी जानकारी एवं सहायता</summary><h1 style="font-size:1rem">' + BRAND + '</h1><p class="hint">स्वतंत्र कानूनी सूचना सेवा, सरकारी ऐप नहीं।</p>' + nav() + '</details>')
    icon = '<link rel="icon" type="image/png" sizes="96x96" href="/favicon-96x96.png"><link rel="icon" type="image/svg+xml" href="/favicon.svg">'
    index.write_text(html.replace("</head>", icon + "</head>", 1))
    root = out.parent / "index.html"
    if not root.exists():
        root.write_text(f'<!doctype html><html lang="hi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{BRAND}</title><link rel="canonical" href="{ORIGIN}/">{og(BRAND, HOME_DESC, ORIGIN + "/")}{json_ld()}{icon}</head><body><main><h1>{BRAND}</h1><p>{escape(HOME_DESC)}</p><a href="{BASE}">Advocate खोलें</a>{nav()}</main></body></html>', encoding="utf-8")
    write_favicon_png(out.parent / "favicon-96x96.png")
    (out.parent / "favicon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="12" fill="#17324d"/><path d="M32 10v42M19 52h26M10 20h44M16 20l-8 20h16zM48 20l-8 20h16z" fill="none" stroke="#fff" stroke-width="3" stroke-linejoin="round"/></svg>', encoding="utf-8")
    for slug,(title,desc,sections,route,cta,links) in PAGES.items():
        directory=out/slug
        directory.mkdir(exist_ok=True)
        full_title = title if BRAND in title else f"{title} | {BRAND}"
        content="".join(f"<section><h2>{escape(h)}</h2><p>{escape(t)}</p></section>" for h,t in sections)
        sources="".join(f'<li><a href="{escape(u,quote=True)}">{escape(label)}</a></li>' for label,u in links)
        page=f'''<!doctype html><html lang="hi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(full_title)}</title><meta name="description" content="{escape(desc,quote=True)}">
<link rel="canonical" href="{BASE}{slug}/">{og(full_title, desc, BASE + slug + "/")}<link rel="stylesheet" href="../style.css"></head>
<body><main class="panel seo-guide"><a href="{BASE}">← {BRAND} होम</a><h1>{escape(title)}</h1><p>{escape(desc)}</p>
<a class="btn primary wide fir-action" href="{BASE}{route}">{escape(cta)}</a>{content}
<h2>मूल स्रोत और उपयोगी लिंक</h2><ul>{sources}</ul>
<p class="hint">{BRAND}: स्वतंत्र सूचना सेवा, सरकारी ऐप नहीं। कानूनी सलाह नहीं। मूल कानून और निर्णय से पुष्टि करें।</p>
<p class="hint">फैसलों का संग्रह: Pradeep Vanga / Dattam Labs, AWS Open Data Registry (CC BY 4.0)।</p>
<h2>अन्य सुविधाएँ</h2>{nav()}</main></body></html>'''
        (directory/"index.html").write_text(page)
    ns="http://www.sitemaps.org/schemas/sitemap/0.9"
    root=Element("urlset",xmlns=ns)
    for url in [BASE]+[BASE+s+"/" for s in PAGES]:
        SubElement(SubElement(root,"url"),"loc").text=url
    (out/"sitemap.xml").write_bytes(tostring(root,encoding="utf-8",xml_declaration=True))
    (out.parent/"robots.txt").write_text("User-agent: *\nAllow: /advocate/\nSitemap: "+BASE+"sitemap.xml\n")
    # Exclude bulk datasets and scripts from search results, without blocking fetching.
    headers=out.parent/"_headers"
    with headers.open("a") as f:
        f.write("\n/*.json\n  X-Robots-Tag: noindex\n/*.json.gz\n  X-Robots-Tag: noindex\n/advocate/*.js\n  X-Robots-Tag: noindex\n")

if __name__=="__main__":
    build(sys.argv[1])
