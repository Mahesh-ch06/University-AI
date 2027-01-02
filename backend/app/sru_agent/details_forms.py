"""Details are asked for in forms only (Dec 2026).

The student's name, mobile number, marks, rank and board are never asked for in plain text: the reply says
"in the form below" and the matching form card is attached. This module is the one place that decides which
form goes with a reply, for replies the code writes and for the model's replies (a safety net, so a model
reply that still asks in text gets the form under it).

Cards:
- ``contact_details_form`` collects a name or a 10-digit mobile number in separate turns.
  The browser acknowledges a successful profile save and resumes the pending question (docs/113).

General chat and academic intake never require registration. Fee figures and scholarship results need the name AND a
mobile number on file (SRU, 2 Jan 2027; docs/137). A student can close this form and continue with other questions.
- ``counsellor_board_selection`` / ``counsellor_marks_input``: the existing academic step cards. Marks are asked only
  as a step of a check the student started, with the board's total already filled in. No reply gets a marks card because
  of its words: "you need a CGPA of 3.5" once brought one (docs/137).
"""
from __future__ import annotations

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
    r"attendance|credits?|cgpa|sgpa|backlogs?|"
    r"time|days?|hours?|years?|acres?|area|distance|far|km|students?|courses?|branch\w*|programs?|programmes?|"
    r"funds? raised|funding|disbursed|startups?|srix|mandi|people|members?|clubs?|faculty|teachers?|labs?|buses|floors?|blocks?)\b", re.I)


def contact_missing(profile: dict | None) -> list[str]:
    """What is still needed before a price may be shown, in the order the form asks for it."""
    from . import tools
    profile = profile or {}
    return [k for k, there in (("name", len(str(profile.get("name") or "").strip()) >= 2),
                               ("phone", bool(tools.clean_phone(str(profile.get("phone") or ""))))) if not there]


def contact_required(profile: dict | None) -> bool:
    """No price may leave the server until a name and a valid mobile have been saved for this session."""
    return bool(contact_missing(profile))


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


_NO_DETAILS = re.compile(
    r"\s*(?:sorry,?\s+)?(?:no,?\s+)?(?:(?:i\s+|i['’]d\s+)?(?:do\s*not|don['’]?t|won['’]?t|will not|can['’]?t|prefer not to|rather not)"
    r"(?:\s+(?:want|like|wish|going)\s+to)?\s+(?:give|provide|enter|share|add|tell|say)\s+(?:you\s+)?(?:my\s+|the\s+|any\s+)?"
    r"(?:(?:full\s+)?name|(?:personal\s+|contact\s+)?details)(?:\s+(?:and|or)\s+(?:(?:mobile|phone)\s+)?number)?|"
    r"(?:naa?\s+)?(?:peru|details)\s+(?:cheppanu|ivvanu)|(?:mera\s+|apna\s+)?(?:naam|details)\s+nahi+n?\s+(?:dung[ai]|bataung[ai]|dena))"
    r"(?:\s+(?:now|here|please|yet))?[.!\s]*", re.I)


def declines_details(message: str) -> bool:
    """"I don't want to give my name" under the fee form, which asks for the name as well as the number. Read only while
    that form is open: nothing else there asks for them."""
    return bool(_NO_DETAILS.fullmatch(message or ""))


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
        # "scholarships ranging from 10% to 40%". Not "a scholarship needs 75% attendance" or "for marks above 90%".
        r"\b(?:scholarships?|waivers?|discounts?|concessions?)\b(?:\s+(?:that|which|rang\w+|start\w*|go\w*|going|can|are|"
        r"is|worth|of|from|between|up|to|at|merit|covering)\b){1,6}\s*\d+(?:\.\d+)?\s*%(?!\s*(?:marks|attendance|aggregate|in\b))|"
        r"\b(?:tuition|fees?|scholarship|waiver|discount|concession|charges?)\b"
        r"[^\n.!?₹]{0,36}(?:₹|\brs\.?|\binr)\s*\d)", clean, re.I))


# Words that are about SRU's own fees by themselves. "Cost", "price" or "how much" are not: they can be about a laptop.
_OWN_FEE = re.compile(r"\b(?:fees?|fess|feez|tuition|instal+ments?|scholar\s*ships?|concessions?|waiver|special\s+consideration|"
                      r"kharch\w*|karch\w*|kattal\w*|kattanam|dabbu\w*|paisa|paise|shulk\w*)\b|[^\x00-\x7F₹’‘“”–—]", re.I)
_STUDY = re.compile(r"\b(?:study\w*|course\w*|programs?|programmes?|degrees?|years?|semesters?|college|university|sru|here|"
                    r"join\w*|admissions?|hostels?|rooms?|mess|transport\w*|bus(?:es)?|seats?|branch\w*|engineering|exams?|"
                    r"application|enrol\w*|b\.?\s?tech|m\.?\s?tech|ug|pg)\b", re.I)
_PLAIN_WORDS = frozenset(
    "the and but for with per you your our are was what whats how much many does did will would can could should any about "
    "need have has had pay paid paying payment payments payable cost costs costing costly price prices priced charge charges "
    "expensive cheap cheaper cheapest afford affordable budget discount discounts money amount total tell know want please "
    "give show get approx approximately around exactly full complete entire whole overall very too really quite high low less "
    "more there that this which its son daughter his her their them students student details detail info information minimum "
    "maximum average sir madam bro hey hello all also just actually now then kya hai enta entha kitna kitni kitne evlo".split())


def _about_something_else(text: str) -> bool:
    """"How much is a laptop?", "cost of living in Warangal": money, but nothing that SRU charges for."""
    from . import fees
    if _OWN_FEE.search(text) or _STUDY.search(text) or re.search(r"\b(?:enta|entha|kitn[aie]|evlo|evvalavu)\b", text, re.I) \
            or fees.find_program(text):
        return False
    return any(w not in _PLAIN_WORDS for w in re.findall(r"[a-z]{3,}", text.casefold()))


# Small services SRU has no published price for. They are not on the fee card, so there is nothing to unlock.
_SERVICE = r"(?:laundry|washing\s+machines?|gym(?:nasium)?|fitness\s+cent(?:er|re)|library)"
_PRICE = r"(?:fees?|charges?|costs?|prices?|rates?|membership)"
_SERVICE_PRICE = re.compile(
    rf"\b(?:hostel\s+)?{_SERVICE}(?:\s+(?:service|membership|card|monthly|usage))?\s+{_PRICE}\b|"
    rf"\b{_PRICE}\s+(?:for|of|to\s+use)\s+(?:using\s+)?(?:the\s+)?(?:hostel\s+)?{_SERVICE}\b", re.I)
_CARD_SUBJECT = re.compile(r"\b(?:fees?|fess|feez|tuition|instal+ments?|scholar\s*ships?|concessions?|waiver|rent|mess|"
                           r"transport\w*|bus(?:es)?)\b", re.I)


# The transport department names the bus charge; Buddy never shows one, so there is nothing to give a number for (owner, 24 Dec 2026).
_BUS = r"(?:bus(?:es)?|transport(?:ation)?)"
_BUS_PRICE = re.compile(rf"\b{_BUS}\s+(?:timings?|times?|schedules?|routes?|facility|service)\s*(?:,|&|\band\b)\s*(?:the\s+)?(?:fees?|fares?|charges?|costs?)\b"
                        rf"(?!\s+(?:structure|for|of|in|card))|\b{_BUS}\b(?:\s+(?:fees?|fares?|charges?|costs?|price))*", re.I)


def _only_a_small_service(text: str) -> bool:
    """"Hostel laundry charges?", "gym fees?", "bus timings and fee". Not "hostel fee and laundry charges"."""
    from . import fees
    if not re.search(rf"\b(?:{_SERVICE}|{_BUS})\b", text, re.I):
        return False
    rest = _BUS_PRICE.sub(" ", _SERVICE_PRICE.sub(" ", text))
    return not (_CARD_SUBJECT.search(rest) or fees.find_program(rest))


def needs_phone(message: str) -> bool:
    """A question about fees, scholarships or concessions: answered only once a mobile number is on file."""
    from . import fee_access, fee_statements
    text = requested_topic(message)
    if _only_a_small_service(text) or fee_access.only_a_fine(text):
        return False
    if _FEE_WORDS.search(text) or _HOW_MUCH.search(text) and not _NOT_MONEY.search(text):
        return not _about_something_else(text)
    return bool(fee_statements.courses_compared(text))         # "Is CSE costlier than ECE?" says no word for a fee


VIEW_RESULT = "View my scholarship"       # the finished check whose result waits for the form
_A_RESULT = re.compile(r"\bscholar\s*ships?\b|\b(?:my|the)\s+(?:estimate|result)\b|स्कॉलरशिप|छात्रवृत्ति|స్కాలర్", re.I)
_ANOTHER_MATTER = re.compile(
    r"\d|\b(?:hostel|mess|rooms?|bus|transport\w*|available|types?|kinds?|list|all|any|others?|polic\w*|rules?|criteria|slabs?|renew\w*|"
    r"keep|retain|lose|second|next|years?|cgpa|who|when|why|how|what\s+are|which|if|sports?|girls?|sibling|merit|brother|sister|"
    r"friend|son|daughter|again|new|recalculate|calculate|check)\b", re.I)


def asks_for_their_result(message: str, state: dict) -> bool:
    """The scholarship check is finished and its result waits. "Show my scholarship" asks for that result, in other words
    than the button: it is not a new question, which would leave everything they answered behind."""
    from . import fees
    estimate = state.get("pending_estimate") or {}
    if not estimate or not _A_RESULT.search(message or "") or _ANOTHER_MATTER.search(message):
        return False
    return fees.find_program(message) in (None, (estimate.get("args") or {}).get("program"))


def fee_topic(question: str, state: dict | None = None, *, article: bool = False) -> str:
    """What the mobile form opens: "the B.Tech CSE fee details", "the hostel fee"."""
    from . import fee_statements, fees, phd
    state, text = state or {}, question or ""
    if phd.about(text) == phd.AREA and not re.search(r"\b(?:hostel|mess|bus|transport|room)\b", text, re.I):     # not a course from earlier
        return "the Ph.D. fee details" if article else "Ph.D. fee details"
    # "Which one has the lowest fee?" compares courses: it is not about the one the chat was on.
    comparing = re.search(r"\bwhich\b.{0,40}\b(?:lowest|cheapest|least|low|less|highest|costl\w*|cheap(?:er)?)\b", text, re.I)
    program = fees.find_program(text) or (None if comparing else state.get("active_program"))
    course = f"{fees.short_name(program)} " if program else "course " if comparing else ""
    if 2 <= len(compared := fee_statements.courses_compared(text)) <= 3:      # "CSE or ECE, which is cheaper?": both
        names = [fees.short_name(key) for key in compared]
        course = f"{', '.join(names[:-1])} and {names[-1]} "
    if state.get("pending_estimate"):
        words = f"{course}scholarship and fee breakdown"
    elif re.search(r"\b(?:hostel|mess|rooms?)\b", text, re.I):
        words = "hostel fee"
    elif re.search(r"\b(?:transport\w*|bus)\b", text, re.I) and not fees.find_program(text):
        words = "transport fee"
    elif re.search(r"\b(?:concessions?|considerations?)\b", text, re.I):
        words = "concession details"
    elif re.search(r"\bscholar\s*ships?\b|स्कॉलरशिप|छात्रवृत्ति|స్కాలర్", text, re.I) and not re.search(r"\bfees?\b", text, re.I):
        words = f"{course}scholarship details"
    else:
        words = f"{course}fee details"
    return f"the {words}" if article else words


# What makes a fee question one of its own: a year, a part of the fee, another level, paying. "Approx fee please" has none.
_FEE_ASPECT = re.compile(
    r"\d|\b(?:years?|yearly|annual\w*|sem\w*|months?|monthly|total|full|whole|complete|instal\w*|emi|pay\w*|paid|structure|schedule|break\w*|split|pdf|"
    r"due|dates?|when|deadline|refund\w*|loans?|includ\w*|extra|other|others|hidden|reduc\w*|discounts?|less|low\w*|cheap\w*|high\w*|cost\w+|which|compar\w*|"
    r"than|why|increase\w*|same|change\w*|college|university|tuition|course|courses|b\.?\s*tech|m\.?\s*tech|degree|ug|pg|nri|management|quota|"
    r"application|registration|admission|exam\w*|caution|deposit|lab|library|uniform|books?|scholar\w*|concession\w*|hostel|mess|room\w*|bus|transport\w*|"
    r"motham|mottham|samvatsar\w*|saal|pura|poora|kul)\b|సంవత్సర|సెమిస్టర్|మొత్తం|హాస్టల్|బస్సు|साल|सेमेस्टर|कुल|पूरी|हॉस्टल", re.I)


def asks_for_the_same_fee(message: str) -> bool:
    """Under the open form: "approx fee please", "how much is it", "fee kitni hai". The fee that waits, and nothing of its own."""
    from . import fees
    return bool(needs_phone(message) and not _FEE_ASPECT.search(message) and not fees.find_program(message)
                and fee_topic(message) == "fee details")


def fee_phone_text(profile: dict | None, bad_digits: int = 0) -> str:
    """What the reply says above the mobile form, in English."""
    if bad_digits:
        wrong = ("I can see more than one number there." if bad_digits > 14 else
                 "That doesn’t look like an Indian mobile number." if bad_digits == 10 else
                 f"That number has {bad_digits} digits.")
        ask = "Please tell me your name first, then your 10-digit mobile number," if "name" in contact_missing(profile) else \
            "Please enter your 10-digit mobile number in the form below"
        return f"{wrong} {ask} to continue with the fee details."
    return phone_line("", profile=profile, english=True)[0]


def phone_line(question: str, state: dict | None = None, *, profile: dict | None, english: bool = False,
               thank: str | None = None, refused: bool = False) -> tuple[str, bool]:
    """"To see the B.Tech CSE fee details, …": one thing at a time, the name first and the number after it (SRU, 2 Jan
    2027). thank: the name they have just given. refused: they tried to get past it, so it says that this step can't be
    skipped. The second value says whether the sentence is already in the student's
    language."""
    from . import wording
    in_english = english or wording.language()[0] == "en"
    missing = contact_missing(profile)
    key = {("name",): "fee_name_ask", ("phone",): "phone_ask"}.get(tuple(missing), "fee_details_ask")
    topic = fee_topic(question, state, article=in_english)
    if refused:
        return wording.line("no_skip_name" if "name" in missing else "no_skip_phone", english=english, topic=topic)
    if thank and key == "phone_ask":
        return wording.line("phone_after_name", english=english, topic=topic, name=thank)
    return wording.line(key, english=english, topic=topic)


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


def priced_payload(value, heading: str = "") -> bool:
    """Does a card, a list or a text hold a protected price? Each figure is judged by its own label (fee_access)."""
    from . import fee_access
    if isinstance(value, list):
        return any(priced_payload(v, heading) for v in value)
    if isinstance(value, dict):
        name = " ".join(str(value[k]) for k in ("label", "title", "name", "item") if isinstance(value.get(k), str))
        return any(priced_payload(v, "" if v == name else f"{str(k).replace('_', ' ')} {name}") for k, v in value.items())
    if not isinstance(value, str):
        return False
    if heading and "\n" not in value:
        return fee_access.priced(value, heading)
    return fee_access.withhold(value)[1]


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
    """Fee access needs the name and the mobile: the form asks for what is missing. Actions such as callbacks have
    separate requirements."""
    if reason == "introduction":
        return {"type": CONTACT_CARD, "missing": ["name"], "reason": reason}
    if reason == "profile_phone":
        return {"type": CONTACT_CARD, "missing": ["phone"], "reason": reason}
    if reason in ("fee", "scholarship"):
        return {"type": CONTACT_CARD, "missing": contact_missing(profile) or ["phone"], "reason": reason}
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


_POINTS_AT_FORM = re.compile(
    r"\bform\s+(?:just\s+|right\s+)?below\b|"
    r"\b(?:fill(?:\s+(?:in|out|up))?|complete|submit|use)\b(?![^.?!\n]*\b(?:application|online|portal|official)\b)[^.?!\n]{0,30}\bform\b"
    r"[^.?!\n]{0,60}\b(?:mobile|phone|number|details)\b", re.I)


def without_absent_form(text: str, cards: list | None) -> str:
    """The reply without "fill in the form below" when no form is under it. A reply that says only that stays."""
    if not _POINTS_AT_FORM.search(text or ""):
        return text
    kinds = {c.get("type") or "" for c in cards or [] if isinstance(c, dict)}
    if kinds & _ACADEMIC_CARDS or any(re.search(r"form|input|counsellor|visit|callback", kind) for kind in kinds):
        return text
    from . import citations, fee_access
    kept = fee_access.renumbered(citations.without(text, {s for s, _ in citations.claims(text) if _POINTS_AT_FORM.search(s)}))
    return kept if fee_access.says_something(kept) else text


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
    """The form cards a reply needs because it asks for details: contact or board.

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
    if _ASKS_BOARD.search(text or "") and not profile.get("board_key") and not profile.get("board"):
        card = build_counsellor_board_card()
        card.update(title="Which board did you study under?", subtitle=None, step_label="Your board")
        out.append(card)
    return out
