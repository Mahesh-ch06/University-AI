"""Explicit language and script requests inside a message.

"Explain in English", "Telugu lo cheppu", "Telugu script lo cheppu", "hindi mein batao", "मराठीत सांगा",
"From now on, speak in Hindi", "english letters lo cheppu", "reply in native script".

A request needs a language name (or "script"/"letters") together with a request form (lo / mein / madhe / il /
alli / "in X" + a verb, "please", or a message that is only the language name). A message that merely mentions a
language ("is Telugu taught here?", "telugu medium students eligible?") is not a request.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import registry
from .registry import ROMAN

NATIVE = "native"   # "in Telugu script": the language's own script, whichever it is


@dataclass
class LanguageRequest:
    language: str | None = None     # registry code, or None (only the script was asked for)
    script: str | None = None       # ROMAN, NATIVE or an ISO 15924 code
    permanent: bool = False         # "from now on", "always": change the saved preference

    def __bool__(self) -> bool:
        return bool(self.language or self.script)


_PERMANENT = re.compile(
    r"\b(?:from\s+now(?:\s+on)?|hence\s*forth|going\s+forward|always|every\s*time|permanent(?:ly)?|by\s+default|"
    r"set\s+(?:my\s+)?(?:default\s+)?language|change\s+(?:my\s+)?(?:default\s+)?language|"
    r"ikkada\s+nundi|ippati\s+nundi|ika\s+nundi|inka\s+nundi|ikapai|ippatinunchi|ikapaina|"
    r"ab\s+se|aaj\s+se|aage\s+se|hamesha|humesha|"
    r"ata\s+pasun|aata\s+pasun|ithu\s+mudhal|inimel|inime|ini\s+mel|innu\s+muthal|ini\s+muthal|"
    r"ivattininda|innu\s+mundhe|ekhon\s+theke|have\s+thi|hun\s+ton)\b"
    r"|अब\s*से|आज\s*से|हमेशा|ఇప్పటి\s*నుండి|ఇకపై|आता\s*पासून|இனிமேல்|ಇನ್ನು\s*ಮುಂದೆ|ഇനി\s*മുതൽ|এখন\s*থেকে",
    re.IGNORECASE)

# "in X", "into X" after a request verb, or "in X please"
_VERBS = (r"(?:explain|say|tell|reply|respond|answer|speak|talk|write|continue|translate|chat|text|type|give|"
          r"describe|share|send|use|switch|change|converse|communicate|repeat)")
_INDIC_POST = (r"(?:lo|loo|lone|lone|mein|me|mai|mei|madhe|madhye|mdhe|madhi|la|le|il|il|yil|alli|nalli|dalli|"
               r"te|vich|ma|maa|re|ot|t)")
_INDIC_VERB = (r"(?:cheppu|cheppandi|chepu|chepandi|chep|cheppara|chepthava|matladu|matladandi|matladu|reply|explain|"
               r"batao|bataiye|bataye|bolo|boliye|samjhao|samjhaiye|likho|baat\s+karo|"
               r"sanga|sangaa|bola|sang|saanga|sollu|sollunga|pesu|pesunga|solunga|heli|helu|helri|maatadi|"
               r"parayu|parayoo|paranju|samsarikku|bolun|bolo|kaho|kahe|dasso|dass|kaho|kahiye|kuhantu|"
               r"please|pls|plz)")
_SCRIPT_WORDS = r"(?:script|lipi|letters?|aksharalu|aksharallo|akshar|alphabets?|font|lipiyil|lipiyalli|ezhuthu)"
_ROMAN_WORDS = (r"(?:roman|english\s+(?:letters?|alphabets?|script|font)|latin|transliterat\w*|"
                r"tenglish|hinglish|tanglish|kanglish|manglish)")
_NATIVE_WORDS = (r"(?:native\s+script|own\s+script|original\s+script|mother\s+tongue\s+script|regional\s+script|"
                 r"devanagari|nagari)")

# Native-script requests ("తెలుగులో చెప్పు", "हिंदी में बताओ", "मराठीत सांगा", "தமிழில் சொல்லுங்கள்")
_NATIVE_FORMS = [
    (re.compile(r"తెలుగు\s*లో|తెలుగులో"), "te"), (re.compile(r"(?:हिंदी|हिन्दी)\s*में"), "hi"),
    (re.compile(r"मराठीत|मराठी\s*मध्ये"), "mr"), (re.compile(r"தமிழில்|தமிழ்\s*ல"), "ta"),
    (re.compile(r"ಕನ್ನಡದಲ್ಲಿ|ಕನ್ನಡ\s*ದಲ್ಲಿ"), "kn"), (re.compile(r"മലയാളത്തിൽ"), "ml"),
    (re.compile(r"বাংলায়|বাংলাতে"), "bn"), (re.compile(r"ગુજરાતીમાં"), "gu"), (re.compile(r"ਪੰਜਾਬੀ\s*ਵਿੱਚ"), "pa"),
    (re.compile(r"اردو\s*میں"), "ur"), (re.compile(r"ଓଡ଼ିଆରେ"), "or"), (re.compile(r"অসমীয়াত"), "as"),
    (re.compile(r"नेपालीमा"), "ne"), (re.compile(r"(?:english|इंग्लिश|अंग्रेज़ी|अंग्रेजी)\s*में"), "en"),
    (re.compile(r"ఇంగ్లీష్\s*లో|ఇంగ్లీషులో"), "en"),
]
_NATIVE_SCRIPT_ASK = re.compile(r"లిపి|लिपि|எழுத்தில்|ಲಿಪಿ|ലിപി")


def _names_alt() -> str:
    names = [re.escape(n) for n, _code in registry.name_patterns()]
    return "(?:" + "|".join(names) + ")"


_NAME_RE = None


def _name_re():
    global _NAME_RE
    if _NAME_RE is None:
        _NAME_RE = re.compile(r"(?<![\w])(" + _names_alt()[3:-1] + r")(?![\w])", re.IGNORECASE)
    return _NAME_RE


def _lang_of(name: str) -> str | None:
    lang = registry.find_by_name(name)
    return lang.code if lang else None


def parse(message: str) -> LanguageRequest | None:
    """The explicit language / script request in this message, or None."""
    text = (message or "").strip()
    if not text or len(text) > 400:
        return None
    low = re.sub(r"\s+", " ", text.lower())
    permanent = bool(_PERMANENT.search(text))
    req = LanguageRequest(permanent=permanent)

    # script only: "english letters lo cheppu", "in roman", "native script lo", "in devanagari"
    if re.search(_ROMAN_WORDS, low):
        req.script = ROMAN
    elif re.search(_NATIVE_WORDS, low) or _NATIVE_SCRIPT_ASK.search(text):
        req.script = NATIVE

    for form, code in _NATIVE_FORMS:
        if form.search(text):
            req.language = code
            if req.script is None and code != "en" and _NATIVE_SCRIPT_ASK.search(text):
                req.script = NATIVE
            return req

    words = low.split()
    for m in _name_re().finditer(low):
        name = m.group(1)
        code = _lang_of(name)
        if not code:
            continue
        # tenglish / hinglish etc. name a style: the language in English letters
        if name in ("tenglish", "hinglish", "tanglish", "kanglish", "manglish"):
            req.script = ROMAN
        before, after = low[:m.start()].strip(), low[m.end():].strip()
        esc = re.escape(name)
        is_request = bool(
            re.search(rf"\b{_VERBS}\b[\w\s,]{{0,30}}\b(?:in|into|to)\s+{esc}\b", low)
            or re.search(rf"\b(?:in|into)\s+{esc}\s*(?:{_SCRIPT_WORDS}\s*)?(?:please|pls|plz|only|itself|na|bro|ji)?\s*[.!?]*$", low)
            or re.search(rf"^(?:{_VERBS}\s+)?(?:in\s+)?{esc}\s*(?:{_SCRIPT_WORDS})?\s*(?:please|pls|plz|only)?\s*[.!?]*$", low)
            or re.search(rf"\b{esc}\s*(?:{_SCRIPT_WORDS}\s*)?{_INDIC_POST}\s*(?:\w+\s+)?{_INDIC_VERB}\b", low)
            or re.search(rf"\b{esc}\s*(?:{_SCRIPT_WORDS}\s*)?(?:lo|mein|me|madhe|madhye|il|alli|la)\s*[.!?]*$", low)
            or re.search(rf"\b(?:speak|talk|reply|respond|answer|chat|write)\s+(?:only\s+)?(?:in\s+)?{esc}\b", low)
            or re.search(rf"\b(?:switch|change)\s+(?:the\s+)?(?:language\s+)?(?:back\s+)?to\s+{esc}\b", low)
            or re.search(rf"\b{esc}\s+(?:language\s+)?(?:please|pls|plz)\b", low)
        )
        if not is_request and len(words) <= 2 and not before and not after:
            is_request = True                      # the message is just "Telugu"
        if not is_request:
            continue
        if code == "en" and re.search(rf"\b{esc}\s*(?:letters?|alphabets?|script|font|aksharalu|akshar)", low):
            req.script = ROMAN               # "english letters lo cheppu": same language, Roman script
            return req
        req.language = code
        if re.search(rf"\b{esc}\s*{_SCRIPT_WORDS}", low) or re.search(rf"{_SCRIPT_WORDS}\s*(?:of\s+)?{esc}", low):
            req.script = ROMAN if code == "en" else NATIVE
        if code == "en" and req.script == NATIVE:
            req.script = ROMAN
        return req
    if req.script and re.search(rf"(?:{_SCRIPT_WORDS}|{_ROMAN_WORDS}|{_NATIVE_WORDS})", low) and (
            re.search(rf"\b(?:{_VERBS}|{_INDIC_VERB}|{_INDIC_POST})\b", low) or len(words) <= 4):
        return req
    return None
