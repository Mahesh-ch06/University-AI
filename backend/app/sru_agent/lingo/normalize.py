"""Cross-language understanding for retrieval and the code's own rules (spec section 11), with no model call.

"What is the hostel fee?", "Hostel fees entha?", "Hostel ki fees kitni hai?", "Hostel chi fee kiti aahe?",
"Hostel fee evlo?" and "హాస్టల్ ఫీజు ఎంత?" all mean the same thing. The handbook is in English, and several rules
in the agent look for English words (a fee question allows fee amounts; the fee tool is offered for "fee").

english_gloss() returns the English words for the concepts a message names ("hostel fee how much"). It is ADDED to
the retrieval query and to the text those rules read; the student's own words are never replaced, never shown,
and never sent anywhere else. The final answer is still written from the retrieved English facts, in the
student's language (instruct.py).
"""
from __future__ import annotations

import re

# concept -> words for it, in Indian scripts and as typed in English letters
_CONCEPTS: dict[str, tuple[str, ...]] = {
    "hostel": ("హాస్టల్", "హాస్టల్‌", "वसतिगृह", "हॉस्टल", "होस्टल", "छात्रावास", "ஹாஸ்டல்", "விடுதி", "ಹಾಸ್ಟೆಲ್",
               "ವಸತಿ", "ഹോസ്റ്റൽ", "হোস্টেল", "ছাত্রাবাস", "હોસ્ટેલ", "છાત્રાલય", "ਹੋਸਟਲ", "ہاسٹل", "ହଷ୍ଟେଲ", "হোষ্টেল",
               "vasatigruh", "chhatravas", "viduthi"),
    "fee": ("ఫీజు", "ఫీజులు", "రుసుము", "फीस", "फी", "शुल्क", "கட்டணம்", "பீஸ்", "ಶುಲ್ಕ", "ಫೀಸ್", "ഫീസ്",
            "ഫീസ്", "ফি", "ফিস", "বেতন", "ফী", "ફી", "ਫੀਸ", "فیس", "ଫି", "ଶୁଳ୍କ", "fij", "phees", "katanam",
            "kattanam", "shulk", "shulka"),
    "scholarship": ("స్కాలర్‌షిప్", "స్కాలర్షిప్", "ఉపకార", "स्कॉलरशिप", "छात्रवृत्ति", "शिष्यवृत्ती",
                    "உதவித்தொகை", "ஸ்காலர்ஷிப்", "ವಿದ್ಯಾರ್ಥಿವೇತನ", "ಸ್ಕಾಲರ್‌ಶಿಪ್", "സ്കോളർഷിപ്പ്", "বৃত্তি",
                    "স্কলারশিপ", "શિષ્યવૃત્તિ", "ਵਜ਼ੀਫ਼ਾ", "ਸਕਾਲਰਸ਼ਿਪ", "وظیفہ", "ବୃତ୍ତି", "chhatravritti",
                    "shishyavrutti", "vazifa", "scolarship", "scholorship", "scholership"),
    "admission": ("ప్రవేశం", "ప్రవేశ", "అడ్మిషన్", "प्रवेश", "दाखिला", "एडमिशन", "ॲडमिशन", "சேர்க்கை", "அட்மிஷன்",
                  "ಪ್ರವೇಶ", "ಅಡ್ಮಿಷನ್", "പ്രവേശനം", "അഡ്മിഷൻ", "ভর্তি", "ভৰ্তি", "પ્રવેશ", "એડમિશન", "ਦਾਖਲਾ",
                  "ਦਾਖ਼ਲਾ", "داخلہ", "ଭର୍ତ୍ତି", "pravesh", "dakhila", "dakhla", "serkkai", "admision", "admisson"),
    "eligibility": ("అర్హత", "पात्रता", "योग्यता", "தகுதி", "ಅರ್ಹತೆ", "യോഗ്യത", "যোগ্যতা", "পাত্ৰতা", "પાત્રતા",
                    "ਯੋਗਤਾ", "اہلیت", "ଯୋଗ୍ୟତା", "arhata", "patrata", "yogyata", "thaguthi", "eligiblity"),
    "placement": ("ప్లేస్‌మెంట్", "ప్లేస్మెంట్", "प्लेसमेंट", "नौकरी", "नोकरी", "வேலைவாய்ப்பு", "பிளேஸ்மென்ட்",
                  "ಪ್ಲೇಸ್‌ಮೆಂಟ್", "ഉദ്യോഗം", "പ്ലേസ്മെന്റ്", "চাকরি", "প্লেসমেন্ট", "નોકરી", "ਨੌਕਰੀ", "نوکری",
                  "ప్యాకేజీ", "ప్యాకేజ్", "ప్యాకేజి", "पैकेज", "पॅकेज", "naukri", "naukari", "udyogam", "velai", "placment", "plcement", "package", "salary", "jobs"),
    # 1 Jan 2027: "औसत पैकेज कितना है?" and "SRU అంటే పూర్తి పేరు ఏమిటి?" missed their facts
    "average": ("సగటు", "యావరేజ్", "ఆవరేజ్", "औसत", "एवरेज", "सरासरी", "சராசரி", "ಸರಾಸರಿ", "ശരാശരി", "গড়", "સરેરાશ", "ਔਸਤ", "اوسط"),
    "full form": ("ఫుల్ ఫామ్", "ఫుల్ ఫార్మ్", "ఫుల్ ఫారం", "फुल फॉर्म", "फुल फार्म"),      # not "full name": that is often a person's
    "course": ("కోర్సు", "కోర్స్", "कोर्स", "पाठ्यक्रम", "अभ्यासक्रम", "படிப்பு", "கோர்ஸ்", "ಕೋರ್ಸ್", "കോഴ്സ്",
               "কোর্স", "કોર્સ", "ਕੋਰਸ", "کورس", "ପାଠ୍ୟକ୍ରମ", "padippu"),
    "food mess": ("భోజనం", "మెస్", "खाना", "भोजन", "मेस", "जेवण", "சாப்பாடு", "உணவு", "ಊಟ", "ಮೆಸ್", "ഭക്ഷണം",
                  "മെസ്", "খাবার", "খাদ্য", "ભોજન", "ਖਾਣਾ", "کھانا", "ଖାଦ୍ୟ", "khana", "jevan", "bhojanam", "saapadu",
                  "sapadu", "oota", "bhakshanam", "khabar"),
    "room": ("గది", "రూమ్", "कमरा", "रूम", "खोली", "அறை", "ரூம்", "ಕೊಠಡಿ", "ರೂಮ್", "മുറി", "ঘর", "রুম", "ઓરડો",
             "રૂમ", "ਕਮਰਾ", "کمرہ", "କୋଠରୀ", "gadi", "kamra", "kholi", "arai", "kothadi", "muri"),
    "transport bus": ("బస్సు", "బస్", "बस", "பேருந்து", "ಬಸ್", "ബസ്", "বাস", "બસ", "ਬੱਸ", "بس", "ବସ୍",
                      "bassu", "perunthu"),
    "university": ("యూనివర్సిటీ", "విశ్వవిద్యాలయం", "यूनिवर्सिटी", "विश्वविद्यालय", "विद्यापीठ", "பல்கலைக்கழகம்",
                   "ಯೂನಿವರ್ಸಿಟಿ", "ವಿಶ್ವವಿದ್ಯಾಲಯ", "സർവകലാശാല", "বিশ্ববিদ্যালয়", "યુનિવર્સિટી", "ਯੂਨੀਵਰਸਿਟੀ",
                   "یونیورسٹی", "ବିଶ୍ୱବିଦ୍ୟାଳୟ", "യൂണിവേഴ്സിറ്റി", "ইউনিভার্সিটি", "யுனிவர்சிட்டி", "ୟୁନିଭର୍ସିଟି"),
    "campus": ("క్యాంపస్", "कैंपस", "परिसर", "வளாகம்", "ಕ್ಯಾಂಪಸ್", "ക്യാമ്പസ്", "ক্যাম্পাস", "કેમ્પસ", "ਕੈਂਪਸ"),
    "last date deadline": ("చివరి తేదీ", "अंतिम तिथि", "आखिरी तारीख", "शेवटची तारीख", "கடைசி தேதி", "ಕೊನೆಯ ದಿನಾಂಕ",
                           "അവസാന തീയതി", "শেষ তারিখ", "છેલ્લી તારીખ", "ਆਖਰੀ ਤਾਰੀਖ", "akhri tarikh", "last tarikh",
                           "chivari tedi"),
    "documents": ("పత్రాలు", "డాక్యుమెంట్స్", "दस्तावेज", "कागजात", "कागदपत्रे", "ஆவணங்கள்", "ದಾಖಲೆಗಳು",
                  "രേഖകൾ", "নথি", "કાગળો", "ਦਸਤਾਵੇਜ਼", "kagzat", "kagaj", "patralu"),
    "how much": ("ఎంత", "ఎన్ని", "कितनी", "कितना", "कितने", "किती", "எவ்வளவு", "எத்தனை", "ಎಷ್ಟು", "എത്ര", "কত",
                 "કેટલી", "કેટલું", "કેટલા", "ਕਿੰਨੀ", "ਕਿੰਨਾ", "کتنی", "کتنا", "କେତେ", "কিমান", "कति", "entha", "enta",
                 "enni", "eni", "yenni", "kitni", "kitna", "kitne", "kiti", "evlo", "evvalavu", "evalavu", "ethana", "eshtu", "estu",
                 "ethra", "koto", "ketli", "ketlu", "ketla", "kinni", "kinna", "kete", "kiman", "kati"),
    "how": ("ఎలా", "कैसे", "कसा", "कसे", "कशी", "எப்படி", "ಹೇಗೆ", "എങ്ങനെ", "কিভাবে", "કેવી રીતે", "ਕਿਵੇਂ",
            "کیسے", "କିପରି", "ela", "elaa", "kaise", "kasa", "kase", "epdi", "eppadi", "hege", "engane", "kivabe",
            "kevi", "kiven", "kiwen"),
    "available": ("ఉన్నాయా", "ఉందా", "मिलती", "मिलता", "उपलब्ध", "मिळेल", "இருக்கா", "கிடைக்குமா", "ಇದೆಯಾ",
                  "ഉണ്ടോ", "আছে", "મળશે", "ਮਿਲਦੀ", "unnaya", "unnayaa", "untaya", "milti", "milta", "milegi", "milel",
                  "irukka", "kidaikkuma", "ideya", "undo", "malse"),
    "where": ("ఎక్కడ", "कहाँ", "कहां", "कुठे", "எங்கே", "ಎಲ್ಲಿ", "എവിടെ", "কোথায়", "ક્યાં", "ਕਿੱਥੇ", "کہاں",
              "ekkada", "kahan", "kaha", "kuthe", "enga", "elli", "evide", "kothay", "kithe"),
    # Education loans (docs/94): "లోన్ వస్తుందా", "क्या लोन मिलेगा", "शिक्षा ऋण", "fees ki karza".
    "loan": ("లోన్", "రుణం", "రుణాలు", "లోను", "लोन", "ऋण", "कर्ज", "कर्जा", "கடன்", "லோன்", "ಸಾಲ", "ಲೋನ್", "വായ്പ",
             "ലോൺ", "ঋণ", "লোন", "લોન", "ਲੋਨ", "قرض", "لون", "karza", "karz", "runam", "rinam"),
    "inside": ("లోపల", "अंदर", "आत", "lopala", "andar", "aatmadhe"),
    "gym": ("జిమ్", "जिम", "వ్యాయామశాల", "व्यायामशाळा"),
    "library": ("లైబ్రరీ", "గ్రంథాలయం", "लाइब्रेरी", "पुस्तकालय", "ग्रंथालय", "वाचनालय"),
    "girls": ("అమ్మాయిల", "బాలికల", "लड़कियों", "मुलींच्या", "ammayila", "ladkiyon", "mulinchya"),
    "boys": ("అబ్బాయిల", "బాలుర", "लड़कों", "मुलांच्या", "abbayila", "ladkon"),
    "visa": ("వీసా", "वीजा", "व्हिसा"),
    "transfer": ("మారవచ్చా", "మారొచ్చా", "బదిలీ", "बदल", "बदलता", "marchukovacha", "marochha", "marchukonocha"),
    "reimbursement": ("రీయింబర్స్‌మెంట్", "रीइम्बर्समेंट", "प्रतिपूर्ती", "reimbursment", "reimbursmant"),
    "visit": ("సందర్శన", "भेट", "sandarsana"),
    "same": ("అదే", "वही", "तेच", "ade", "wahi"),
    "again": ("మళ్లీ", "మళ్ళీ", "दोबारा", "फिर से", "पुन्हा", "malli", "phirse", "dobara", "punha"),
    # Campus life (16 Dec 2026, owner: "understand whatever the student asks"): "क्या यहाँ म्यूजिक क्लब है?" and
    # "క్లబ్స్ ఏమి ఉన్నాయి?" are the same questions as "is there a music club?" / "what clubs are there?".
    "clubs": ("క్లబ్", "క్లబ్స్", "క్లబ్బులు", "क्लब", "क्लब्स", "கிளப்", "கிளப்புகள்", "ಕ್ಲಬ್", "ಕ್ಲಬ್‌ಗಳು", "ക്ലബ്",
              "ক্লাব", "ક્લબ", "ਕਲੱਬ", "کلب", "କ୍ଲବ"),
    "music": ("సంగీతం", "మ్యూజిక్", "संगीत", "म्यूजिक", "म्यूज़िक", "இசை", "மியூசிக்", "ಸಂಗೀತ", "ಮ್ಯೂಸಿಕ್", "സംഗീതം",
              "സംഗീത", "সংগীত", "সঙ্গীত", "સંગીત", "મ્યુઝિક", "ਸੰਗੀਤ", "موسیقی", "ସଙ୍ଗୀତ", "sangeet", "sangeetham",
              "sangitam", "isai"),
    "dance": ("నృత్యం", "డాన్స్", "डांस", "नृत्य", "நடனம்", "டான்ஸ்", "ನೃತ್ಯ", "ಡ್ಯಾನ್ಸ್", "നൃത്തം", "ഡാൻസ്", "নাচ",
              "নৃত্য", "ડાન્સ", "નૃત્ય", "ਡਾਂਸ", "ਨਾਚ", "رقص", "ନୃତ୍ୟ", "nrityam", "natyam", "naach", "nach", "natanam"),
    "sports": ("క్రీడలు", "ఆటలు", "స్పోర్ట్స్", "खेल", "खेलकूद", "स्पोर्ट्स", "விளையாட்டு", "ஸ்போர்ட்ஸ்", "ಕ್ರೀಡೆ",
               "ಸ್ಪೋರ್ಟ್ಸ್", "കായികം", "സ്പോർട്സ്", "খেলাধুলা", "খেলা", "રમતગમત", "ਖੇਡਾਂ", "کھیل", "ଖେଳ", "khel",
               "kridalu", "aatalu", "vilayattu"),
    "events": ("ఈవెంట్స్", "ఫెస్ట్", "उत्सव", "इवेंट", "इवेंट्स", "फेस्ट", "कार्यक्रम", "நிகழ்ச்சி", "ஃபெஸ்ட்", "ಕಾರ್ಯಕ್ರಮ",
               "ಫೆಸ್ಟ್", "പരിപാടി", "ফেস্ট", "অনুষ্ঠান", "કાર્યક્રમ", "ਸਮਾਗਮ", "karyakram", "utsav"),
    "when": ("ఎప్పుడు", "कब", "केव्हा", "எப்போது", "ಯಾವಾಗ", "എപ്പോൾ", "কখন", "ક્યારે", "ਕਦੋਂ", "کب", "eppudu",
             "kab", "kevha", "eppo", "yavaga", "eppol", "kokhon", "kyare", "kado"),
}

_ROMAN_INDEX: dict[str, str] = {}
_NATIVE_TERMS: list[tuple[str, str]] = []
for _concept, _words in _CONCEPTS.items():
    for _w in _words:
        if _w.isascii():
            _ROMAN_INDEX[_w.lower()] = _concept
        else:
            _NATIVE_TERMS.append((_w, _concept))
_NATIVE_TERMS.sort(key=lambda kv: -len(kv[0]))


# Words students type that the English rules and retrieval would misread (12 Dec 2026 chats): "I car gurinchi
# cheppandi" is ICAR, not a car (it got the campus vehicle rules); "Bsc agreeculter" is agriculture (it got "not
# offered"); "icar eppudu vaccination" is Tenglish for "when did ICAR come" ("vachindi"), not a vaccine.
_ICAR_TYPED = re.compile(r"\b(?:i\s?\.?\s?c\s?\.?\s?a\s?\.?\s?r|iccar|ikar|i\s+car)\b", re.IGNORECASE)
_CAR_USE = re.compile(r"\b(?:can|could|may|should|will|do|did|have|own|my)\s+i\s+car\b|"
                      r"\bi\s+car\s+(?:park\w*|pool\w*|allow\w*|licen[cs]e|bring|drive|parking)\b", re.IGNORECASE)
_AGRI_TYPED = re.compile(r"\bagr[a-z]{0,4}[cs][a-z]{0,3}t[a-z]{0,2}r[a-z]{0,3}\b", re.IGNORECASE)
_CAME_TYPED = re.compile(r"\bvaccination\b(?=.*\b(?:icar|nirf|naac|nba|rank\w*|accredit\w*|university|sru)\b)|"
                         r"(?:\b(?:icar|nirf|naac|nba|rank\w*|accredit\w*|eppudu|year)\b.*)\bvaccination\b", re.IGNORECASE)


def mentions_icar(message: str) -> bool:
    """True for "ICAR", "I.C.A.R", "iccar", "I car gurinchi" (not "can I car pool")."""
    return bool(_ICAR_TYPED.search(message or "")) and not _CAR_USE.search(message or "")


def phrase_gloss(message: str) -> list[str]:
    """English for the phrases above ("ICAR accreditation", "agriculture", "received")."""
    text = message or ""
    out = []
    if mentions_icar(text) and not re.search(r"\bicar\b", text, re.IGNORECASE):
        out.append("ICAR accreditation")
    if any(w.lower() != "agriculture" for w in _AGRI_TYPED.findall(text)):
        out.append("agriculture")
    if _CAME_TYPED.search(text) and not re.search(r"\b(?:vaccine|camp|doctor|hospital|covid|polio)\b", text, re.I):
        out.append("received")
    return out


def concepts(message: str) -> list[str]:
    """The _CONCEPTS names the message's own words carry ("enni" -> "how much", "కోర్సులు" -> "course"), in order,
    without repeats. English words are not glossed (B.Tech, CSE and hostel need no gloss)."""
    text = message or ""
    found: list[str] = []
    for term, concept in _NATIVE_TERMS:
        if term in text and concept not in found:
            found.append(concept)
    for word in re.findall(r"[a-zA-Z]+", text):
        concept = _ROMAN_INDEX.get(word.lower())
        if concept and concept not in found:
            found.append(concept)
    return found


def english_gloss(message: str) -> str:
    """English words for the concepts the message names, in order, without repeats ('' when none / English)."""
    found: list[str] = phrase_gloss(message or "")
    for concept in concepts(message):
        if concept not in found:
            found.append(concept)
    # Latin words already in English (B.Tech, CSE, hostel) stay in the student's text and need no gloss
    return " ".join(found)


def understood(message: str) -> str:
    """The message plus its English gloss: what retrieval and the code's English-word rules read."""
    gloss = english_gloss(message)
    return f"{message} ({gloss})" if gloss else (message or "")
