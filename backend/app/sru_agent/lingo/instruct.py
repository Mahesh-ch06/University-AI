"""The one prompt line that tells the reply model which language and script to write in.

It goes into the dynamic part of the system prompt (prompt.build_dynamic_suffix), so the cached static prefix is
unchanged and no extra model call is made. The examples come from the UI catalogue's reviewed phrases, so a
Marathi reply is never shown a Telugu example.
"""
from __future__ import annotations

from . import registry
from .localize import script_rule
from .registry import BETA, ENGLISH, LIMITED, ROMAN
from .resolve import Resolution

INSTRUCTION_VERSION = "lang-2026-12-14.1"   # bump when the wording below changes (recorded by the evaluation)

# "How are you?" written the way each language is typed (Roman) and in its own script (spec section 5)
EXAMPLES: dict[str, tuple[str, str]] = {
    "te": ("Meeru ela unnaru?", "మీరు ఎలా ఉన్నారు?"),
    "hi": ("Aap kaise hain?", "आप कैसे हैं?"),
    "mr": ("Tumhi kase aahat?", "तुम्ही कसे आहात?"),
    "ta": ("Neenga eppadi irukeenga?", "நீங்கள் எப்படி இருக்கிறீர்கள்?"),
    "kn": ("Neevu hegiddira?", "ನೀವು ಹೇಗಿದ್ದೀರಾ?"),
    "ml": ("Ningalkku sukhamano?", "നിങ്ങൾക്ക് സുഖമാണോ?"),
    "bn": ("Apni kemon achhen?", "আপনি কেমন আছেন?"),
    "gu": ("Tame kem chho?", "તમે કેમ છો?"),
    "pa": ("Tusi kiven ho?", "ਤੁਸੀਂ ਕਿਵੇਂ ਹੋ?"),
    "ur": ("Aap kaise hain?", "آپ کیسے ہیں؟"),
    "or": ("Apana kemiti achhanti?", "ଆପଣ କେମିତି ଅଛନ୍ତି?"),
    "as": ("Apuni kene ase?", "আপুনি কেনে আছে?"),
    "ne": ("Tapailai kasto chha?", "तपाईंलाई कस्तो छ?"),
    "sa": ("Bhavan katham asti?", "भवान् कथम् अस्ति?"),
    "kok": ("Tumi kashe asat?", "तुमी कशे आसात?"),
    "mai": ("Ahan kena chhi?", "अहाँ केना छी?"),
    "bho": ("Raua kaise bani?", "रउआ कइसे बानी?"),
}

# The usual Roman spelling of common words (14 Dec 2026 chats: "unayi" for unnayi, "matramu" (= only) for "and")
ROMAN_SPELLINGS: dict[str, str] = {
    "te": ("unnayi / undi (there are / there is), mariyu (and), meeru (you), mee (your), cheyyandi (please do), "
           "kavali (need), ledu (no / is not), enni (how many), entha (how much), ekkada (where), eppudu (when), "
           "ela (how), chala (many / very)"),
    "ta": ("irukku (there is), matrum (and), neenga (you), ungal (your), venum (need), illai (no), ethanai (how "
           "many), evvalavu (how much), enga (where), eppo (when), eppadi (how)"),
    "hi": ("hai / hain (is / are), aur (and), aap (you), aapka (your), chahiye (need), nahi (no), kitne (how many), "
           "kitna (how much), kahan (where), kab (when), kaise (how)"),
}

# Words students use as they are, in every language (spec section 8)
KEEP_TERMS = ("admission, scholarship, hostel, placement, fee, B.Tech, CSE, eligibility, university, semester, "
              "campus, counsellor")


def _name(code: str) -> str:
    lang = registry.get(code)
    return lang.name if lang else code


def instruction(res: Resolution) -> str:
    """REPLY LANGUAGE line for the prompt."""
    lang = registry.get(res.language)
    head = "REPLY LANGUAGE FOR THIS MESSAGE (set by the app; earlier messages do not change it): "
    facts = (" FACT LOCK: amounts, percentages, dates, deadlines, phone numbers, URLs, e-mail addresses, programme "
             "and university names stay exactly as in the facts, with Western digits (0-9), and each amount stays with "
             "the item it belongs to.")
    if lang is None or lang.is_english:
        text = ("English only. Do not transliterate or mix in regional-language words, even if earlier messages "
                "were in another language.")
        if res.uncertain:
            text = ("Probably English. If the student's latest message is clearly in an Indian language written "
                    "in English letters, answer in that same language in English letters instead, naturally.")
        return head + text          # the static prompt already keeps English facts exact
    status = registry.script_status(lang.code, res.script)
    if status == LIMITED:
        return head + (f"English (simple and clear). The student is using {lang.name}, which SRU Buddy cannot yet "
                       f"answer reliably; start with ONE short friendly sentence saying you will answer in English "
                       f"to keep the details accurate and that they can keep writing in {lang.name}. Never invent "
                       f"{lang.name} words you are unsure of." + facts)
    roman_ex, native_ex = EXAMPLES.get(lang.code, ("", ""))
    style = (f" Keep common English academic words as they are ({KEEP_TERMS}); never force a pure or formal "
             f"{lang.name} word where students would say the English one. Write it the way a {lang.name} speaker "
             f"naturally says it, not a word-by-word translation of English, with no excessive formality.")
    if res.mixed:
        style += (f" The student mixes {lang.name} and English: mirror that natural mix, stay clear and polite, and "
                  f"do not copy slang beyond a friendly tone (never abusive words).")
    if res.script == ROMAN:
        ex = f' (e.g. "{roman_ex}")' if roman_ex else ""
        spell = ROMAN_SPELLINGS.get(lang.code)
        text = (f"{lang.name} written in English letters (Roman script){ex}, the way students type it on their "
                f"phones. Never {registry.script_name(lang.native_script)}. " + script_rule(lang.code, ROMAN)
                + (f" Use the usual spellings: {spell}." if spell else "") + style)
    else:
        ex = f' (e.g. "{native_ex}")' if native_ex else ""
        text = (f"{lang.name} in {registry.script_name(res.script)}{ex}. Write \"SR University\" and \"SRU\" in "
                f"English letters, never translated or transliterated; programme names, URLs, phone numbers and "
                f"English abbreviations (B.Tech, CSE, AC) may stay in English letters too. "
                + script_rule(lang.code, res.script) + " Spell every word correctly, the standard way." + style)
    if status == BETA:
        text += (f" {lang.name} support is still being validated: prefer short, simple sentences, and if you are not "
                 f"sure how to say something accurately in {lang.name}, say that part in English.")
    if res.source in ("conversation", "preferred", "locked", "override") and res.detection.language not in (
            None, res.language):
        text += f" (The student's latest message looks like {_name(res.detection.language)}; still reply as above.)"
    return head + text + facts


def short_label(res: Resolution) -> str:
    """'Telugu (Roman)' for telemetry and logs."""
    return f"{_name(res.language)} ({'Roman' if res.script == ROMAN else registry.script_name(res.script)})"


def is_default_english(res: Resolution) -> bool:
    return res.language == ENGLISH
