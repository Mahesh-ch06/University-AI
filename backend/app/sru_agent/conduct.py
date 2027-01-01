"""Professional conduct: identity questions, abusive messages and vulgar off-topic questions (docs/79).

The checks here run before any model call, so an abusive message never reaches the model, never gets a
placement or ranking pitch, and never hears the student's name. They are about HOW the bot replies, not about
facts: a student with a real problem who is angry ("wtf nobody called me back") still gets their problem handled,
and a student raising ragging or harassment is never blocked.

classify(message) -> Verdict | None:
  "identity"        "what is your name" / "nee peru enti" / "tumhara naam kya hai": the fixed identity line.
  "builders"        "who built you" / "ee website evaru chesaru" / "tumhe kisne banaya": the Student Ambassadors.
  "vulgar_meaning"  "wtf meaning", "full form of bc", sexual content: the scope line.
  "abuse"           profanity, slurs or insults aimed at the bot or the university, threats ("go die"):
                    a short, calm reply that never repeats the words (progressive: see reply()).
  "insult"          a complaint aimed at the bot ("you are useless"): an apology and a question.
  "frustrated"      the same words beside a real concern (fees, a callback, a refund, a problem): not a reply;
                    the turn goes on with the words removed (Verdict.cleaned) and a calm-tone note for the model.
  "crisis"          the student may be thinking of self-harm: a fixed, caring reply with SR University's
                    counsellors and the national helpline (never the model, never counted as abuse).
None: anything else, including every other serious concern (ragging, harassment, safety), which the normal turn
answers from the handbook.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from . import config

IDENTITY_LINE = ("I am SRU Buddy, SR University's AI assistant, designed to help you with university-related "
                 "information and services.")
SCOPE_LINE = "I can help you with questions related to SR University."
# The owner's answer of 1 Jan 2027 (fact.about.sru_buddy_builders). Before it the model named "a development team".
BUILDERS_LINE = ("SRU Buddy was proudly built with **SR University’s Student Ambassadors**! 🚀\n\n"
                 "Students helped create me, and I’m here for students like you: admissions, scholarships, placements, hostels, "
                 "clubs and campus life, all in one chat.\n\n"
                 "That’s the SRU spirit: students here don’t just use AI, they help build it! 💙")

# The two fixed lines in the languages students write most, checked by hand (the translator wrote "naku help" -
# "help me" - for the Telugu identity line). Other languages go through the usual translator.
_LOCALISED = {
    IDENTITY_LINE: {
        ("te", "Latn"): ("Nenu SRU Buddy, SR University AI assistant ni. University ki sambandhinchina information mariyu "
                         "services lo meeku help cheyyadaniki nannu design chesaru."),
        ("te", "Telu"): ("నేను SRU Buddy, SR University AI అసిస్టెంట్‌ని. యూనివర్సిటీకి సంబంధించిన సమాచారం మరియు సేవలలో "
                         "మీకు సహాయం చేయడానికి నన్ను రూపొందించారు."),
        ("hi", "Latn"): ("Main SRU Buddy hoon, SR University ka AI assistant. Mujhe university se judi jaankari aur services "
                         "mein aapki madad ke liye banaya gaya hai."),
        ("hi", "Deva"): ("मैं SRU Buddy हूँ, SR University का AI असिस्टेंट। मुझे यूनिवर्सिटी से जुड़ी जानकारी और सेवाओं में "
                         "आपकी मदद के लिए बनाया गया है।"),
    },
    SCOPE_LINE: {
        ("te", "Latn"): "Nenu SR University ki sambandhinchina prashnalato meeku help cheyagalanu.",
        ("te", "Telu"): "నేను SR University కి సంబంధించిన ప్రశ్నలతో మీకు సహాయం చేయగలను.",
        ("hi", "Latn"): "Main SR University se jude sawaalon mein aapki madad kar sakta hoon.",
        ("hi", "Deva"): "मैं SR University से जुड़े सवालों में आपकी मदद कर सकता हूँ।",
    },
    BUILDERS_LINE: {
        ("te", "Latn"): ("SRU Buddy ni **SR University Student Ambassadors** tho kalisi garvanga build chesaru! 🚀\n\n"
                         "Nannu create cheyadam lo students help chesaru, nenu mee lanti students kosame unnanu: admissions, "
                         "scholarships, placements, hostel, clubs, campus life, anni oke chat lo.\n\n"
                         "Ide SRU spirit: ikkada students AI ni use cheyadame kaadu, build cheyadam lo kuda bhagam avutaru! 💙"),
        ("te", "Telu"): ("SRU Buddy ని **SR University Student Ambassadors** తో కలిసి గర్వంగా రూపొందించారు! 🚀\n\n"
                         "నన్ను తయారు చేయడంలో విద్యార్థులు సహాయం చేశారు, నేను మీలాంటి విద్యార్థుల కోసమే ఉన్నాను: అడ్మిషన్లు, "
                         "స్కాలర్‌షిప్‌లు, ప్లేస్‌మెంట్లు, హాస్టల్, క్లబ్‌లు, క్యాంపస్ లైఫ్, అన్నీ ఒకే చాట్‌లో.\n\n"
                         "ఇదే SRU స్పిరిట్: ఇక్కడ విద్యార్థులు AI ని వాడటమే కాదు, దాన్ని తయారు చేయడంలోనూ భాగమవుతారు! 💙"),
        ("hi", "Latn"): ("SRU Buddy ko **SR University ke Student Ambassadors** ke saath milkar garv se banaya gaya hai! 🚀\n\n"
                         "Mujhe banane mein students ne madad ki, aur main aap jaise students ke liye hi hoon: admissions, "
                         "scholarships, placements, hostel, clubs aur campus life, sab ek hi chat mein.\n\n"
                         "Yahi SRU ka spirit hai: yahan students AI ko sirf use nahi karte, use banane mein bhi haath bantate hain! 💙"),
        ("hi", "Deva"): ("SRU Buddy को **SR University के Student Ambassadors** के साथ मिलकर गर्व से बनाया गया है! 🚀\n\n"
                         "मुझे बनाने में छात्रों ने मदद की, और मैं आप जैसे छात्रों के लिए ही हूँ: एडमिशन, स्कॉलरशिप, प्लेसमेंट, "
                         "हॉस्टल, क्लब और कैंपस लाइफ, सब एक ही चैट में।\n\n"
                         "यही SRU का स्पिरिट है: यहाँ छात्र AI को सिर्फ़ इस्तेमाल नहीं करते, उसे बनाने में भी हाथ बँटाते हैं! 💙"),
    },
}


def localised(text: str, language: str | None, script: str | None) -> str | None:
    """A hand-checked translation of a fixed line, or None (then the usual translator is used)."""
    return _LOCALISED.get(text, {}).get((language or "", script or ""))


# Progressive replies to abuse: the first is a polite reminder, the second firmer, then only the scope line.
_ABUSE_REPLIES = (
    "Let's keep our conversation respectful. " + SCOPE_LINE,
    "I can continue only with respectful messages. " + SCOPE_LINE,
    SCOPE_LINE,
)
# A mild insult with no profanity ("you are useless"): calm, not defensive, and an invitation to say what went wrong.
_INSULT_REPLY = ("I'm sorry I haven't been helpful so far. Please tell me what you're looking for, and I'll do my "
                 "best to help with your SR University question.")

FRUSTRATED_NOTE = ("TONE: The student is frustrated and used strong language. Do not repeat or comment on their words, "
                   "do not use their name, and do not promote the university. Acknowledge the problem calmly in one "
                   "short sentence, then answer or help with exactly what they need.")



def crisis_reply() -> str:
    return ("I'm really sorry you're feeling this way. You don't have to go through it alone, and talking to someone "
            "can help right now.\n\n"
            f"- **SR University counsellors** (free and confidential): Mr. Benson **{config.COUNSELLING_PHONE_BOYS}**, "
            f"Ms. Swapna **{config.COUNSELLING_PHONE_GIRLS}**, {config.COUNSELLING_EMAIL}\n"
            f"- **Tele-MANAS** (Government of India, free, 24x7): **{config.NATIONAL_MENTAL_HEALTH_HELPLINE}**\n"
            f"- If you are in immediate danger, please call **{config.EMERGENCY_NUMBER}** or go to the nearest "
            "hospital.\n\n"
            "If you'd like, tell me what's going on. I'm here to listen and help.")


@dataclass(frozen=True)
class Verdict:
    kind: str                 # identity | builders | vulgar_meaning | abuse | insult | frustrated | crisis
    cleaned: str = ""         # frustrated only: the message without the strong words


# ---- normalisation ------------------------------------------------------------------------------------------------
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "!": "i"})


def _normalise(text: str, mask: str = "u") -> str:
    """Lower case, accents and leetspeak folded, masked letters (f*ck, sh*t) filled with `mask`, spaced letters
    (f u c k, f.u.c.k) joined, letter runs cut to two ("fuuuuck" -> "fuuck", matched by u+ in the lexicon)."""
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(ch for ch in t if not unicodedata.combining(ch)).lower()
    t = re.sub(r"(?<=[a-z])[*#]+(?=[a-z]|\b)", mask, t)
    t = t.translate(_LEET)
    t = re.sub(r"\b(?:[a-z][.\-_ ]){3,}[a-z]\b", lambda m: re.sub(r"[.\-_ ]", "", m.group(0)), t)
    return re.sub(r"([a-z])\1{2,}", r"\1\1", t)


def _variants(text: str) -> tuple[str, ...]:
    return (_normalise(text, "u"), _normalise(text, "i")) if re.search(r"[a-z][*#]", text or "", re.I) else \
        (_normalise(text),)


# ---- lexicon (word-bounded; spelled the way students type them) -------------------------------------------------
# Left out on purpose, because they are ordinary words here: "BS" / "MF" (degrees, funds), "BC" / "MC" (reservation
# categories), "randi" (Telugu "please come"), "gudda" (Telugu "cloth"), "naa kodaka" / "nee abba" (a parent's
# "my son" / "your father"), "chodo" (Hindi "leave it"), "chutti" (holiday), "dengue" (the fever), "hell", "damn".
_EN = (r"f+u+c*k+(?:e[dr]s?|i+n[g']?|s|ing)?|fcuk|fck(?:ing|ed|er)?|fk(?:in[g']?)?|fuk(?:ing|ed|er)?|"
       r"motherf\w*|wtf|stfu|gtfo|shit+(?:ty|s|head)?|bullshit|bitch(?:es|y)?|bastard|asshole|arsehole|dumbass|"
       r"jackass|dickhead|cunt|slut|whore|retard(?:ed)?|piss\s+off|screw\s+(?:you|u)|go\s+die|go\s+to\s+hell|kys|"
       r"kill\s+(?:yo)?urself|(?:i\s+will|i'?ll)\s+kill\s+(?:you|u)")
_TE = (r"deng(?:u|ey|ei|ara|uta|utha|ichu|esta|ina)|lanja\w*|puka|puku|erripuka|modda|sulli|kojja|"
       r"ne+\s*yamma|nee\s+amma\s+ni")
_HI = (r"chutiy[ae]|chutia|chootiya|madarchod|maderchod|behenchod|bhenchod|bhanchod|bsdk|bhosdi\w*|bhosad\w*|"
       r"gandu|gaand|gand\s+mar\w*|lund|lauda|lavda|harami|haramkhor|kamina|kamine|teri\s+maa\s+ki|saala\s+kutta")
_SEXUAL = r"porn\w*|nudes?|boobs?|horny|xxx|sexy\s+(?:pic|photo|video)s?|onlyfans"
_PROFANITY_SRC = r"\b(?:" + "|".join((_EN, _TE, _HI)) + r")\b"
_PROFANITY = re.compile(_PROFANITY_SRC)
_PROFANITY_RAW = re.compile(_PROFANITY_SRC, re.IGNORECASE)
_SEXUAL_RE = re.compile(r"\b(?:" + _SEXUAL + r")\b")

# Insults count only when aimed at the bot ("useless bot", "you are stupid", "u slave") or when they are the whole
# message. A complaint about help ("you are useless") gets an apology and a question; name-calling is abuse.
_COMPLAINT_WORD = r"useless|worthless|waste|pathetic|nonsense|rubbish|bakwas|bekar|kachra|not\s+helpful|no\s+use"
_NAME_CALL_WORD = (r"stupid|idiot\w*|dumb|fool|moron|slave|donkey|buffalo|monkey|joker|pagal|bewakoof|pichi|"
                   r"pichodu|erri|vedhava|vedava|gadha")
_TARGET = (r"(?:you|u|ur|you'?re|youre|your|this\s+(?:bot|app|chat|ai|chatbot)|bot|buddy|sru\s*buddy|chatbot|"
           r"nuvvu|nv|tu|tum)")
_LINK = r"(?:\s+(?:are|r|is|a|an|so|such|very|totally|really|just|ra|ga|hai|ho|h|chala|bahut))*"


def _aimed(words: str) -> re.Pattern:
    return re.compile(rf"\b{_TARGET}\b{_LINK}\s+(?:{words})\b|\b(?:{words})\s+(?:bot|app|chatbot|buddy|fellow|ra|ga)\b|"
                      rf"^\s*(?:{words})(?:\s+(?:bot|app|chatbot|buddy))?[\s!.?]*$")


_COMPLAINT = _aimed(_COMPLAINT_WORD)
_NAME_CALL = _aimed(_NAME_CALL_WORD)
_NAME_CALL_ALONE = re.compile(rf"\b(?:{_NAME_CALL_WORD})\b")


def is_offensive(text: str) -> bool:
    """Profanity, a sexual word or a name-calling word anywhere in `text`, in any of the spellings classify() knows
    (masked, spaced, leetspeak, stretched). For short fields such as a name (names.check), where any of them is
    enough to refuse the value."""
    return any(_PROFANITY.search(v) or _SEXUAL_RE.search(v) or _NAME_CALL_ALONE.search(v) for v in _variants(text))

# A meaning / full-form question about a rude word.
_MEANING = re.compile(r"\b(?:meaning|mean(?:s)?|full\s*form|stands?\s+for|define|definition|matlab|ardham|artham)\b")

# Words that show a real concern behind the anger: the turn is answered, with a calm tone.
_CONCERN = re.compile(
    r"\b(?:fee|fees|refund|money|paid|payment|call(?:ed)?|callback|call\s*back|counsell?or|admission|seat|"
    r"hostel|scholarship|result|exam|marks|certificate|document|problem|issue|complain\w*|waiting|wait(?:ed)?|"
    r"reply|replied|respond\w*|nobody|no\s+one|not\s+(?:working|answering|picking)|still|again|why|when|how|"
    r"application|apply|form|portal|login|bus|transport|placement|job|interview|class(?:es)?|faculty|attendance|"
    r"deadline|missed|late)\b")

# The student may be thinking of harming themselves.
_CRISIS = re.compile(
    r"\b(?:suicid\w*|self[\s-]*harm\w*|kill(?:ing)?\s+my\s*self|end(?:ing)?\s+(?:my\s+life|it\s+all)|"
    r"(?:want|wanna|going)\s+to\s+die|don'?t\s+want\s+to\s+live|no\s+reason\s+to\s+live|hurt(?:ing)?\s+my\s*self|"
    r"cut(?:ting)?\s+my\s*self|chachipota|chachipovali|chanipota|marna\s+chahta|mar\s+jaunga|mar\s+jaungi|"
    r"khudkushi|aatmahatya|atmahatya)\b")

# Never blocked or changed: the student may be describing what happened to them.
_SERIOUS = re.compile(
    r"\b(?:ragg\w*|harass\w*|bull(?:y|ied|ying)|abus(?:e|ed|ing)|assault\w*|molest\w*|stalk\w*|threat\w*|"
    r"unsafe|safety|suicid\w*|self[\s-]*harm|kill\s+my\s*self|end\s+my\s+life|depress\w*|"
    r"complaint|grievance|ombudsman|police|discriminat\w*|caste|sexual)\b")

# "What is your name" and the same in Roman Telugu / Hindi, "who are you", "are you ChatGPT".
_IDENTITY = re.compile(
    r"^\s*(?:(?:hi|hello|hey)\s*,?\s*)?(?:"
    r"(?:what|wat|wht)(?:'?s|\s+is|\s+s)?\s+(?:your|ur|yr)\s+name|(?:your|ur)\s+name\s*(?:please|pls|plz)?|"
    r"who\s+(?:are|r)\s+(?:you|u)(?:\s+(?:actually|exactly|really))?|"
    r"what\s+should\s+i\s+call\s+(?:you|u)|do\s+(?:you|u)\s+have\s+a\s+name|introduce\s+your\s*self|"
    r"(?:are|r)\s+(?:you|u)\s+(?:chat\s*gpt|gemini|claude|a\s+human|human|a\s+real\s+person|real)|"
    r"(?:nee|mee|ni|mi)\s+peru\s+(?:enti|emiti|em|cheppu|cheppandi)|nuvvu\s+evaru|nuvvevaru|meeru\s+evaru|"
    r"(?:tumhara|tera|aapka|apka)\s+naam\s+(?:kya|kia)(?:\s+(?:hai|h|he))?|(?:tum|aap|ap)\s+kaun\s+(?:ho|hai|hain)"
    r")\s*[?!.]*\s*$")

# "Who built you", "who is behind SRU Buddy", "ee website evaru chesaru", "tumhe kisne banaya". The thing asked about is
# always Buddy or this page: "who built SR University" is the founder and "who made the SRU website" is not Buddy.
_BUDDY = (r"(?:you|u|(?:the\s+|this\s+)?sru\s*buddy|(?:the\s+|this\s+)?buddy|(?:this|ur|your)\s+(?:\w+\s+)?"
          r"(?:website|web\s*site|site|web\s*page|page|app|chat\s*bot|bot|ai|assistant|chat)|the\s+(?:chat\s*bot|bot|assistant))")
_MADE = r"(?:buil[dt]|build(?:ed|s)|ma[dk]e|creat(?:e|ed)|develop(?:ed)?|design(?:ed)?|program(?:m?ed)?|cod(?:e|ed)|invent(?:ed)?|train(?:ed)?)"
_TE_OBJ = r"(?:ninnu|ninu|nin|nuvvu|nuvvuni|mimmalni|meeru|(?:ee\s+)?(?:sru\s*)?buddy\s*(?:ni)?|ee\s+(?:website|site|app|chat\s*bot|bot|ai)\s*(?:ni)?)"
_HI_OBJ = r"(?:tumhe|tumhein|tumko|tujhe|aapko|apko|(?:ye\s+|yeh\s+|is\s+)?(?:sru\s*)?buddy(?:\s+ko)?|(?:ye|yeh|is)\s+(?:website|site|app|chat\s*bot|bot|ai)(?:\s+ko)?)"
_BUILDERS = re.compile(
    # one separator of its own after each opening word: "hi hi hi hi ..." must not be tried in every way
    r"^\s*(?:(?:hi|hello|hey|ok|okay|so|and|but|bro|buddy|please|btw)[\s,]+)*(?:(?:can|could)\s+(?:you|u)\s+)?"
    r"(?:(?:please\s+)?(?:tell|let)\s+me\s+(?:know\s+)?|do\s+(?:you|u)\s+know\s+|i\s+want\s+to\s+know\s+)?(?:"
    rf"who(?:\s+(?:all|exactly|actually|has|have|had))?\s+{_MADE}\s+{_BUDDY}|"
    rf"by\s+who?m?\s+(?:are|were|was|is)\s+{_BUDDY}\s+{_MADE}|(?:are|were|was|is)\s+{_BUDDY}\s+{_MADE}\s+by\s+(?:the\s+)?(?:sru?\s+)?(?:students?|student\s+ambassadors?|who?m?)|"
    rf"{_BUDDY}\s+(?:is|was|are|were)\s+{_MADE}\s+by\s+who?m?|"
    rf"who(?:'?s|\s+is|\s+are|\s+was|\s+were)?\s+(?:behind\s+{_BUDDY}|(?:your|ur|the)\s+(?:creators?|developers?|makers?|builders?|inventors?|programmers?|designers?)"
    rf"(?:\s+of\s+{_BUDDY})?)|(?:which|what)\s+(?:team|students?|people|company)\s+{_MADE}\s+{_BUDDY}|"
    rf"{_TE_OBJ}\s+(?:evaru|yevaru|evaro)\s+(?:(?:tayaru|build|create|develop|design|make)\s+)?(?:ches(?:a|aa)ru|chesindi|chesaaru|chesadu|nirmincharu)|"
    r"(?:ninnu|mimmalni)\s+chesindi\s+(?:evaru|yevaru)|"
    rf"{_HI_OBJ}\s+(?:kisne|kis\s+ne|kaun)\s+(?:banaya|banayi|banai|bnaya|develop\s+kiya|create\s+kiya|design\s+kiya)(?:\s+(?:hai|h|he))?|"
    r"(?:నిన్ను|మిమ్మల్ని|ఈ\s+వెబ్‌?సైట్(?:‌?ను|‌?ని)?|(?:SRU\s+)?(?:Buddy|బడ్డీ)\s*(?:ని|ను)?)\s+ఎవరు\s+(?:తయారు\s+చేశారు|రూపొందించారు|నిర్మించారు|సృష్టించారు|చేశారు)|"
    r"(?:तुम्हें|तुमको|तुझे|आपको|यह\s+वेबसाइट|ये\s+वेबसाइट|(?:SRU\s+)?(?:Buddy|बडी)(?:\s+को)?)\s+किसने\s+(?:बनाया|बनाई|विकसित\s+किया)(?:\s+है)?"
    r")\s*[?!.]*\s*$", re.I)


def classify(message: str) -> Verdict | None:
    raw = (message or "").strip()
    if not raw:
        return None
    if len(raw) <= 80 and _IDENTITY.match(raw.lower()):
        return Verdict("identity")
    if len(raw) <= 100 and _BUILDERS.match(raw):
        return Verdict("builders")
    if _CRISIS.search(_normalise(raw)):
        return Verdict("crisis")
    if _SERIOUS.search(raw.lower()):
        return None                     # ragging, harassment, safety: always answered properly
    norms = _variants(raw)
    rude = next((n for n in norms if _PROFANITY.search(n)), None)
    sexual = any(_SEXUAL_RE.search(n) for n in norms)
    norm = rude or norms[0]
    if not rude and not sexual:
        for pattern, kind in ((_NAME_CALL, "abuse"), (_COMPLAINT, "insult")):
            if pattern.search(norm):
                rest = pattern.sub(" ", norm)
                if _CONCERN.search(rest) and len(rest.split()) >= 3:
                    return Verdict("frustrated", cleaned=_clean(raw))
                return Verdict(kind)
        return None
    if sexual and not rude:
        return Verdict("vulgar_meaning")
    if _MEANING.search(norm) and len(norm.split()) <= 8:
        return Verdict("vulgar_meaning")
    rest = _PROFANITY.sub(" ", norm)
    if _CONCERN.search(rest) and len(rest.split()) >= 3:
        return Verdict("frustrated", cleaned=_clean(raw))
    if re.fullmatch(r"\s*(?:omg\s+)?wtf+\s*[?!.]*\s*", norm):
        return Verdict("vulgar_meaning")          # a bare "wtf": a reaction, answered with the scope line
    return Verdict("abuse")


def _clean(raw: str) -> str:
    """The message without the strong words, for the rest of the turn ("wtf why no callback" -> "why no callback")."""
    text = _PROFANITY_RAW.sub(" ", raw)
    for pattern in (_NAME_CALL, _COMPLAINT):
        text = re.compile(pattern.pattern, re.IGNORECASE).sub(" ", text)
    kept = [w for w in text.split()
            if not any(_PROFANITY.fullmatch(v.strip("?!.,")) for v in _variants(w))]
    return re.sub(r"\s+([?!.,])", r"\1", " ".join(kept)).strip(" ,") or raw


def reply(verdict: Verdict, abuse_count: int = 0) -> str | None:
    """The reply for a verdict the bot answers itself (None for "frustrated", which goes on to the normal turn).
    abuse_count: abusive messages earlier in this conversation (0 for the first)."""
    if verdict.kind == "identity":
        return IDENTITY_LINE
    if verdict.kind == "builders":
        return BUILDERS_LINE
    if verdict.kind == "crisis":
        return crisis_reply()
    if verdict.kind == "vulgar_meaning":
        return SCOPE_LINE
    if verdict.kind == "insult":
        return _INSULT_REPLY if abuse_count == 0 else _ABUSE_REPLIES[min(abuse_count, len(_ABUSE_REPLIES) - 1)]
    if verdict.kind == "abuse":
        return _ABUSE_REPLIES[min(abuse_count, len(_ABUSE_REPLIES) - 1)]
    return None
