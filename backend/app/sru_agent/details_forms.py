"""Details are asked for in forms only (Dec 2026).

The student's name, mobile number, marks, rank and board are never asked for in plain text: the reply says
"in the form below" and the matching form card is attached. This module is the one place that decides which
form goes with a reply, for replies the code writes and for the model's replies (a safety net, so a model
reply that still asks in text gets the form under it).

Cards:
- ``contact_details_form`` collects a name or a 10-digit mobile number in separate turns.
  The browser acknowledges a successful profile save and resumes the pending question (docs/113).

General chat and academic intake never require registration. Fee figures and scholarship
results need a mobile on file. A student can dismiss this request and continue with other questions.
- ``counsellor_board_selection`` / ``counsellor_marks_input``: the existing academic step cards.
"""
from __future__ import annotations

import hashlib
import re

CONTACT_CARD = "contact_details_form"

# A reply asking the student to type their name or number ("please share your full name and mobile number").
_ASKS_CONTACT = re.compile(
    r"\b(?:share|send|tell\s+me|give\s+me|provide|type|enter|need|may\s+i\s+have|what\s+is|what's)\b[^.?!\n]{0,60}"
    r"\b(?:full\s+name|your\s+name|mobile(?:\s+number)?|phone(?:\s+number)?|contact\s+number|whatsapp\s+number"
    r"|10-digit)\b",
    re.I,
)
# A reply asking which board ("Share your board name and percentage").
_ASKS_BOARD = re.compile(
    r"\bwhich\s+board\b|\b(?:share|send|tell\s+me|give\s+me|provide|enter|type)\b[^.?!\n]{0,40}\bboard\b", re.I)
# A reply asking for marks, a percentage or an entrance rank ("EAPCET rank or intermediate percentage").
_ASKS_SCORE = re.compile(
    r"\b(?:what|which|share|send|tell\s+me|give\s+me|provide|enter|type|need)\b[^.?!\n]{0,70}"
    r"\b(?:marks|percentage|score|aggregate|rank|percentile|cgpa|gpa)\b",
    re.I,
)
_ACADEMIC_CARDS = {"counsellor_marks_input", "counsellor_board_selection", "academic_details_form",
                   "fee_scholarship_form", "counsellor_stage_selection"}


# A question about fees, scholarships or concessions (English, Roman Telugu / Hindi / Tamil, native scripts).
_FEE_WORDS = re.compile(
    r"\b(?:fees?|fess|feez|tuition|cost(?:s|ing)?|costly|expensive|cheap(?:er|est)?|afford\w*|budget|price|"
    r"charges?|payable|payment|instal+ments?|scholar\s*ships?|concessions?|waiver|discount|"
    r"special\s+consideration|kharch\w*|karch\w*|kattal\w*|kattanam|dabbu\w*|paisa|paise|shulk\w*)\b"
    r"|₹|ఫీ[జస]|శుల్క|ఖర్చ|స్కాలర్|రాయితీ|शुल्क|फ़ीस|फीस|छात्रवृत्ति|खर्च|கட்டண|உதவித்தொகை|ಶುಲ್ಕ|ഫീസ്",
    re.I)
# "How much / entha / kitna" is a fee question unless it is about a package, marks, seats or time.
_HOW_MUCH = re.compile(r"\b(?:how\s+much|enta|entha|kitn[aie]|evlo|evvalavu)\b", re.I)
_NOT_MONEY = re.compile(
    r"\b(?:packages?|salary|salaries|ctc|lpa|stipend|placements?|marks?|percent\w*|rank|cut\s*off|seats?|"
    r"time|days?|hours?|years?|acres?|area|distance|far|km|students?|courses?|branch\w*|programs?|programmes?|"
    r"funds? raised|funding|disbursed|startups?|srix|mandi|people|members?|clubs?|faculty|teachers?|labs?|buses|floors?|blocks?)\b", re.I)


def contact_required(profile: dict | None) -> bool:
    """No price may leave the server until a valid mobile has been saved for this session."""
    from . import tools
    return not tools.clean_phone((profile or {}).get("phone") or "")


def standard_query(message: str) -> bool:
    """A published tuition enquiry without individual inputs or a second request."""
    from . import comparisons
    text = message or ""
    if not re.search(r"\b(?:fees?|tuition|fess|feez)\b|ఫీజు", text, re.I):
        return False
    if (re.search(r"%|₹|\d{2,}|\b(?:my|his|her|calculate|estimate|scholar\w*|waiver|concession\w*|"
                  r"rank|marks|hostel|transport|bus|application|exam|total|eligible|why|compare|vs|and|"
                  r"refund|pay|breakdown|payment|worth|share|send|discount|callback)\b", text, re.I)
            or comparisons.extract_targets(text)):
        return False
    return not re.search(r"\b(?:deadline|install?ments?|last date|structure|schedule|payment|loan|when|where)\b", text, re.I)


def public_program(message: str) -> str | None:
    """Never infer the programme or a score from a saved estimate."""
    from . import fees
    return fees.find_program(message) if standard_query(message) else None


def requested_topic(message: str) -> str:
    """Ignore a rejected topic in a correction, retaining the positive request."""
    topic = re.sub(r"\b(?:not|instead of|rather than|forget|skip)\s+(?:the\s+)?"
                  r"(?:fees?|scholarships?|concessions?|tuition)\b", "", message or "", flags=re.I)
    return topic if re.search(r"\w", topic) else message


def declines_number(message: str) -> bool:
    """Only a standalone refusal. A new question in the message still gets its own answer."""
    return bool(re.fullmatch(
        r"\s*(?:sorry,?\s+)?(?:i\s+|i['’]d\s+)?(?:do\s*not|don['’]?t|won['’]?t|will not|can['’]?t|prefer not to|rather not|not|no)"
        r"(?:\s+(?:want|like|wish|going)\s+to|\s+comfortable)?(?:\s+(?:to\s+)?(?:give|giving|provide|enter|share|sharing|add))?\s+"
        r"(?:you\s+)?(?:my\s+|a\s+|the\s+)?(?:(?:phone|mobile|contact)(?:\s+(?:number|no))?|number)"
        r"(?:\s+(?:now|here|please|yet))?[.!\s]*", message or "", re.I))


# A bare number is only a price immediately after a price label and optional billing
# period. Do not treat nearby ranks, intake years, percentages or salaries as fees.
_PLAIN_PRICE = re.compile(
    r"(?:\b(?:tuition|fees?|scholarship|waiver|discount|concession|charges?|payable)\b|"
    r"फीस|फ़ीस|शुल्क|छात्रवृत्ति|ఫీజు|ఫీస్|రుసుము|స్కాలర్‌?షిప్)"
    r"(?:\s+(?:amount|is|of|per|a|each|year|semester|month|annum|annually|costs?|total)){0,5}"
    r"\s*[:=–-]?\s*(?:\d+(?:\.\d+)?\s*(?:lakhs?|lacs?|k|लाख|లక్షలు)|"
    r"\d{1,3}(?:,\d{2})*,\d{3}|\d{5,7}|(?!(?:19|20)\d{2})\d{3,4})"
    r"(?!\w|\s*%|\.\d)", re.I)


def contains_fee_amount(text: str) -> bool:
    """Check text-only replies too. Placement figures, marks and admission cutoffs stay visible."""
    from app.services.guardrail_service import strip_unasked_fee_mentions
    # Markdown may split the figure from its label. Match the visible words.
    clean = re.sub(r"[*_~]+", "", text or "").strip()
    if _PLAIN_PRICE.search(clean):
        return True
    return any(strip_unasked_fee_mentions(line.strip()) != line.strip() for line in clean.splitlines()) or bool(re.search(
        r"(?:\d+(?:\.\d+)?\s*%\s*(?:छात्रवृत्ति|स्कॉलरशिप|స్కాలర్‌?షిప్|உதவித்தொகை)|"
        r"(?:छात्रवृत्ति|स्कॉलरशिप|స్కాలర్‌?షిప్|உதவித்தொகை)\s*[:–-]?\s*\d+(?:\.\d+)?\s*%|"
        r"\d+(?:\.\d+)?\s*%\s*(?:(?:merit|academic|tuition|fee)\s+){0,3}"
        r"(?:scholarship|waiver|discount|concession)|"
        r"(?:scholarship|waiver|discount|concession)\s*(?:of|is|:|up to)?\s*\d+(?:\.\d+)?\s*%|"
        r"\b(?:tuition|fees?|scholarship|waiver|discount|concession|charges?)\b"
        r"[^\n.!?₹]{0,36}(?:₹|\brs\.?|\binr)\s*\d)", clean, re.I))


def needs_phone(message: str) -> bool:
    """A question about fees, scholarships or concessions: answered only once a mobile number is on file."""
    text = requested_topic(message)
    if _FEE_WORDS.search(text):
        return True
    return bool(_HOW_MUCH.search(text)) and not _NOT_MONEY.search(text)


def fee_phone_text(profile: dict | None, bad_digits: int = 0) -> str:
    """What the reply says above the contact form when a fee question needs the mobile number."""
    if bad_digits:
        return (f"That number has {bad_digits} digits. Please enter your 10-digit mobile number "
                "in the form below to continue with the fee details.")
    return ("Please enter your 10-digit mobile number in the form below to view the fee details. "
            "You can also choose **Not now**.")


def estimate_prompt(first: str = "") -> str:
    greeting = f"{first}, your" if first else "Your"
    return (f"{greeting} scholarship estimate is ready! 🎓\n\n"
            "Enter your mobile number to view the scholarship and fee breakdown.")


def introduction(program: str | None, seed: str) -> str:
    from . import fees
    options = (["Great choice! Before we continue, how can I address you?",
                f"Let’s explore **{fees.short_name(program)}** together. What can I call you?",
                "Before we check your academic details, how should I address you?"]
               if program else ["By the way, how should I address you?",
                                "I’d be happy to guide you. What can I call you?",
                                "May I know your name as we explore your options?"])
    return options[hashlib.sha256(seed.encode()).digest()[0] % len(options)]


def interaction(message: str, state: dict, source: str | None, *, submission: bool) -> dict:
    """Count real student turns, including tile presses. Never store another copy of their input."""
    from . import tools
    text = " ".join(message.casefold().split())
    if (submission or not text or not re.search(r"\w", text)
            or tools.clean_phone(text) or tools.find_bad_phone(text, min_digits=7) and text.isdigit()
            or re.fullmatch(r"(?:not now|skip|later|no thanks|continue|resume)[.! ]*", text)
            or (source == "button" and re.fullmatch(r"[\d., ]+(?:%|(?:out of|/)\s*\d+| percent)?", text))):
        return {}
    digest = hashlib.sha256(text.encode()).hexdigest()
    if digest == state.get("last_interaction"):
        return {}
    return {"last_interaction": digest, "meaningful_count": int(state.get("meaningful_count", 0)) + 1}


def safe_payload(value):
    """Strip price fields even inside otherwise public catalogue and course cards, without mutating shared data."""
    if isinstance(value, list):
        return [safe_payload(v) for v in value]
    if isinstance(value, dict):
        return {k: safe_payload(v) for k, v in value.items()
                if not re.search(r"tuition|yearly_increase|scholarship_percent|scholarship_amount|"
                                 r"concession_amount|payable|saving_first_year|concession_first_year|"
                                 r"(?:^|_)(?:slabs|fees?|fee_amount|fee_structure|price|fee_per_\w+)$", k, re.I)
                and not (k in {"amount", "scholarship"} and isinstance(v, (int, float)) and not isinstance(v, bool))}
    return value


def priced_payload(value) -> bool:
    if isinstance(value, list):
        return any(priced_payload(v) for v in value)
    if isinstance(value, dict):
        return any(priced_payload(v) for v in value.values())
    if not isinstance(value, str):
        return False
    # Salary ranges, stipends and incubator funding are public. Classify individual figures, not whole cards.
    rest = re.sub(r"(?:₹|inr|rs\.?)\s*[\d,.]+(?:\s*[-–]\s*(?:₹|inr|rs\.?)?\s*[\d,.]+)?\s*"
                  r"(?:lpa|lpm|l(?:akh)?\s*(?:/|per)\s*month|\+?\s*cr(?:ore)?s?)\b", "", value, flags=re.I)
    return contains_fee_amount(value) or bool(re.search(
        r"(?:₹|\b(?:inr|rs\.?)\s*)\s*\d|\d[\d,]*\s*(?:INR|rupees|रुपये|రూపాయలు|ரூபாய்)\b", rest, re.I))


def is_fee_card(card) -> bool:
    """A card that shows fee amounts (not a form that asks for details)."""
    kind = str(card.get("type") or "") if isinstance(card, dict) else ""
    return ("fee" in kind and "form" not in kind) or kind in {"get_special_concessions", "special_concessions"}


# An explicit offer to add one's own number is a profile edit, never callback consent.
# Match the whole request so refusals, number lookups and mixed callback/fee questions
# remain with their respective flows.
_OFFER_PHONE = re.compile(
    r"(?:(?:hey|hi|ok(?:ay)?|sure|yes|please|pls|plz)[, ]+)*"
    r"(?:(?:(?:can|could|would|will) you (?:please )?)?"
    r"(?:take|save|add|record|collect|note(?: down)?|store|enter|change|update|edit|replace|correct)"
    r"|(?:(?:may|can|could|shall) i|i (?:want to|would like to|can)|let me) "
    r"(?:give(?: you)?|share|add|enter|submit|provide|save|change|update|edit|replace)) "
    r"my (?:(?:mobile|phone|contact|whatsapp|cell)(?: (?:number|no|num))?|number|no|num)"
    r"(?: with you| to my profile)?(?:[, ]+(?:please|pls|plz))?[.!?]*", re.I)


def offers_phone(message: str) -> bool:
    return bool(_OFFER_PHONE.fullmatch(" ".join((message or "").split())))


def contact_form_card(profile: dict | None = None, *, reason: str = "question") -> dict:
    """Fee access only needs a mobile. Actions such as callbacks have separate requirements."""
    if reason == "introduction":
        return {"type": CONTACT_CARD, "missing": ["name"], "reason": reason}
    if reason in ("fee", "scholarship", "profile_phone"):
        return {"type": CONTACT_CARD, "missing": ["phone"], "reason": reason}
    profile = profile or {}
    digits = re.sub(r"\D", "", str(profile.get("phone") or ""))
    missing = [k for k, ok in (("name", len(str(profile.get("name") or "").strip()) >= 2),
                               ("phone", len(digits) >= 10)) if not ok] or ["name", "phone"]
    return {"type": CONTACT_CARD, "missing": missing, "reason": reason}


def contact_gate_text(profile: dict | None, bad_digits: int = 0, pending: bool = False) -> str:
    """What the gate says above the contact form: what is missing, and that the answer follows."""
    profile = profile or {}
    has_name = len(str(profile.get("name") or "").strip()) >= 2
    has_phone = len(re.sub(r"\D", "", str(profile.get("phone") or ""))) >= 10
    after = " I'll answer your question right after." if pending else ""
    if bad_digits and not has_phone:
        return (f"That number has {bad_digits} digits, so it doesn't look like a mobile number. Please enter your "
                "10-digit mobile number in the form below." + after)
    if not has_name:
        return "Please add your full name in the form below, and I'll take care of that right away."
    return "Please add your 10-digit mobile number in the form below, and I'll take care of that right away."


def asks_contact(text: str) -> bool:
    return bool(_ASKS_CONTACT.search(text or ""))


_USER_CONTACT_NEGATION = re.compile(
    r"\b(?:(?:don['’]?t|do\s+not|never|no|not\s+now|skip|without)\s+"
    r"(?:want\s+(?:a\s+|to\s+(?:give|provide|share|enter)\s+)?|need\s+(?:a\s+)?|"
    r"(?:giving|providing|sharing|entering|adding)\s+(?:my\s+|a\s+)?)?"
    r"(?:call(?:\s*back)?|callback|contact|phone|mobile|number|counsell?or)|"
    r"call\s+cheyy?aku|call\s+vaddu|call\s+mat\s+karo|mat\s+call\s+karo)\b",
    re.I,
)
_USER_CALLBACK_INFO_ONLY = re.compile(
    r"\b(?:(?:what\s+is|explain|is|how\s+does|understand)\s+(?:a\s+|the\s+)?call\s*-?\s*back|"
    r"how\s+(?:can|do|would|could)\s+(?:i|we|students?)\s+(?:get|request|arrange|ask for|book)\s+"
    r"(?:an?\s+)?(?:admissions?\s+)?(?:call[ -]?back|counsell?or\s+(?:update|call))|"
    r"(?:call[ -]?back|counsell?or update)\s+(?:process|procedure|steps))\b",
    re.I,
)


def asks_about_callback(text: str) -> bool:
    return bool(_USER_CALLBACK_INFO_ONLY.search(text or ""))


_USER_CONTACT_INTENT = re.compile(
    r"\b(?:(?:call|ring|phone)\s+me(?:\s+back)?|"
    r"(?:request|arrange|schedule|book|want|need|get)\s+(?:a\s+)?call\s*-?\s*back|"
    r"(?:book|schedule|arrange|plan)\s+(?:a\s+)?(?:campus\s+)?visit|"
    r"(?:have|ask|connect\s+me\s+with)\s+(?:a\s+)?(?:admissions?\s+)?counsell?or|"
    r"contact\s+me|reach\s+out\s+to\s+me|take\s+my\s+(?:mobile|phone|number))\b",
    re.I,
)


def refuses_contact(text: str) -> bool:
    return bool(_USER_CONTACT_NEGATION.search(text or "") or re.search(
        r"\b(?:do not|don['’]?t|never|without|please avoid)\s+(?:want to |wish to )?"
        r"(?:give|provide|share|enter|giving|providing|sharing|entering)\s+(?:my |a )?"
        r"(?:mobile|number|phone|contact details)\b", text or "", re.I))


def forms_for_reply(
    text: str,
    cards: list,
    profile: dict | None = None,
    *,
    user_message: str | None = None,
) -> list:
    """The form cards a reply needs because it asks for details: contact, board, marks/rank.

    Only what is still unknown is asked; nothing is added when a matching card is already there.
    When user_message is supplied, a contact form is only attached if the student actually asked
    about fees/scholarships, offered their phone, or requested a contact/callback/visit action."""
    profile = profile or {}
    out = list(cards or [])
    types = {c.get("type") for c in out if isinstance(c, dict)}
    name_ok = len(str(profile.get("name") or "").strip()) >= 2
    phone_ok = len(re.sub(r"\D", "", str(profile.get("phone") or ""))) >= 10
    user_negates_contact = bool(user_message and refuses_contact(user_message))
    if user_negates_contact:
        out = [c for c in out if not (isinstance(c, dict) and c.get("type") in {CONTACT_CARD, "counsellor_update"})]
        types = {c.get("type") for c in out if isinstance(c, dict)}
    callback_info_only = asks_about_callback(user_message)
    user_allows_contact = not user_negates_contact and not callback_info_only and (
        user_message is None
        or needs_phone(user_message)
        or offers_phone(user_message)
        or bool(_USER_CONTACT_INTENT.search(user_message))
    )
    if CONTACT_CARD not in types and asks_contact(text) and user_allows_contact and not (name_ok and phone_ok):
        out.append(contact_form_card(profile, reason="action"))
    if types & _ACADEMIC_CARDS:
        return out
    from app.services.card_service import build_counsellor_board_card

    from . import fee_intake
    has_score = profile.get("percent") is not None or profile.get("raw_marks") is not None
    if _ASKS_BOARD.search(text or "") and not profile.get("board_key") and not profile.get("board"):
        card = build_counsellor_board_card()
        card.update(title="Which board did you study under?", subtitle=None, step_label="Your board")
        out.append(card)
        return out   # one form at a time: the marks follow the board
    if _ASKS_SCORE.search(text or "") and not has_score:
        b_key = profile.get("board_key")
        max_m = fee_intake.get_max_marks(b_key, profile.get("academic_stage") or "completed") if b_key else None
        card = {"type": "counsellor_marks_input", "title": "Enter your marks", "max_marks": max_m,
                "step_label": "Your marks",
                "hint": "Enter your Intermediate marks or percentage. An entrance rank can be added after."}
        if b_key:
            card["board_key"] = b_key
        out.append(card)
    return out
