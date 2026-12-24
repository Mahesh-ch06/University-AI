"""The university's own standing answers (owner, 24 December 2026; docs/116).

Whether admissions are open, what to say about online reviews, the bus, and how a missing detail is named. The words are
in knowledge_base/standing_answers.json, in every reviewed language; the facts behind them are in verified_facts.json, so
an answer stops the day its fact is withdrawn or runs out. Nothing here holds a date, a bus time or an amount.
"""
from __future__ import annotations

import re

from . import companion, conversation, fact_service, fees, quick_facts, wording
from .focused_answers import _CAMPUS, Reply, _source
from .lingo.normalize import understood

BOOK = "standing_answers"
ADMISSIONS = "fact.admissions.status"
TRANSPORT = "fact.campus.transport"


def _say(*keys: str, sep: str = " ", english: bool = False, **values) -> tuple[str, bool]:
    lines = [wording.line(key, book=BOOK, english=english, **values) for key in keys]
    return sep.join(text for text, _ in lines), all(native for _, native in lines)


# ---- admissions ---------------------------------------------------------------------------------------------------
_APPLYING = r"(?:admissions?|admision|applications?|apply(?:ing)?|registrations?|intake)"
_NOT_THE_STATUS = re.compile(
    r"\b(?:fees?|pay(?:ment|ing)?|scholar\w*|concession\w*|loans?|documents?|certificates?|refund\w*|cancel\w*|withdraw\w*|visit|hostel|"
    r"ph\.?\s?d|doctora\w*|exams?|results?|class(?:es)?|semester|orientation|counsell?ing|process|procedure|steps|criteria|eligib\w*|"
    r"guarantee\w*|confirm(?:ed|ation)?|quota|lateral|job|career|internship|"
    r"number|status\s+of\s+my|my\s+(?:application|admission))\b", re.I)
_CLOSING = re.compile(
    rf"\b(?:last\s+da(?:te|y)|dead\s?line|closing\s+date)\b|\b{_APPLYING}\b.{{0,40}}\b(?:clos(?:e|es|ing)|ends?|until|till)\b|"
    rf"\b(?:clos(?:e|es|ing)|ends?|until\s+when|till\s+when)\b.{{0,30}}\b{_APPLYING}\b", re.I)
_OPEN = re.compile(
    rf"\b{_APPLYING}\b.{{0,40}}\b(?:open(?:ed|s|ing)?|start(?:ed|s|ing)?|begin|began|begun|commence\w*|going\s+on|ongoing|on\s+now|closed|over|"
    rf"available|still|currently|now|today|status|shuru|suru|khul\w*|modal\w*|mundu)\b|"
    rf"\b(?:open(?:ed)?|start(?:ed)?|begin|still|currently|now|status)\b.{{0,30}}\b{_APPLYING}\b|"
    rf"\bwhen\b.{{0,15}}\b(?:do|does|will|are|is|can\s+i|should\s+i)\b.{{0,15}}\b{_APPLYING}\b|\btoo\s+late\s+to\s+(?:apply|join)\b|"
    rf"\bcan\s+i\s+(?:still\s+)?(?:apply|join)\s+(?:now|today|this\s+year)\b", re.I)
_NATIVE_OPEN = re.compile(r"\badmission\b.*\bwhen\b|\bwhen\b.*\badmission\b", re.I)
_NATIVE_STARTED = re.compile(r"ఓపెన్|మొదల|ప్రారంభ|शुरू|खुल|चालू|सुरू", re.I)
_YES_NO = re.compile(r"^\W*(?:(?:hi|hey|hello|buddy|sir|madam|ok|so|and|but|please)\W+)*(?:is|are|has|have|did|do|does|can|could|will)\b|"
                     r"\b(?:open(?:ed)?|started?|available)\s*\?*\s*$|\b(?:aa|undha|unda|unnaya|unnayaa|ayyaya|hai\s+kya|kya)\b", re.I)
_OTHER_COURSE = re.compile(r"\bfor\s+(?!(?:the|this|next|coming|current|new|all|any|every|your|us|me|my|both|now|academic|admission|sru|sr|"
                           r"students?|ug|pg|under\w*|post\w*|btech|b\.?\s?tech|engineering|courses?|programmes?|programs?|year|20\d\d)\b)[a-z]", re.I)


def admissions_year() -> str | None:
    """"2027–28" while the university says admissions for it are open, else None."""
    fact = fact_service.get_fact(ADMISSIONS)
    if not fact or fact.verification_status != "verified" or not fact_service._is_active(fact) or (fact.metadata or {}).get("status") != "open":
        return None
    return fact.academic_year.replace("-", "–")


def closing_line(*, english: bool = False) -> tuple[str, bool] | None:
    """What is known about the closing date: that there is none yet. None as soon as one is recorded with the fact."""
    fact = fact_service.get_fact(ADMISSIONS)
    return _say("admissions_closing", english=english) if admissions_year() and not (fact.metadata or {}).get("closing_date") else None


def asks_admissions(message: str) -> str | None:
    """"open", "closing" or None: whether a student may apply now, and until when."""
    text = understood(message or "").strip()
    if len(text.split()) > 22 or len(conversation.parts(message or "")) > 1:
        return None
    if _NOT_THE_STATUS.search(re.sub(r"\badmissions?\s+office\b", "", text)):
        return None
    if _CLOSING.search(text) and (re.search(rf"\b{_APPLYING}\b|\bjoin\b", text, re.I) or len((message or "").split()) <= 5):
        return "closing"
    if _OPEN.search(text) or text != message and (_NATIVE_OPEN.search(text) or "admission" in text and _NATIVE_STARTED.search(message)):
        return "open"
    return None


def _admissions(message: str, state: dict) -> Reply | None:
    asked, year = asks_admissions(message), admissions_year()
    if not asked or not year:
        return None
    sources = (_source(ADMISSIONS, "Admissions status"),)
    said = re.findall(r"\b20\d\d\b", message)
    if said and year[:4] not in said:
        return None                                  # another year: focused_answers says which one is open
    named = fees.find_program(message)
    if not named and _OTHER_COURSE.search(message):
        return None                                  # "for LLB": whether SRU has that course comes first
    if asked == "closing":
        line = closing_line()
        return Reply(line[0], sources, line[1], ("How do I apply?", "Eligibility criteria")) if line else None
    course = named or state.get("active_program")
    course = fees.short_name(course) if course in fees.load_data()["programs"] else None
    closed = re.search(r"\b(?:too\s+late|closed?|over)\b", message, re.I)      # "Is it too late?" is not answered "Yes!"
    keys = [*(["yes"] if _YES_NO.search(message) and not closed else []), "admissions_open_course" if course else "admissions_open"]
    text, native = _say(*keys, year=year, **({"course": course} if course else {}))
    ask, _ = _say("ask_eligibility" if course else "ask_course")
    return Reply(f"{text}\n\n{ask}", sources, native,
                 (f"{course} eligibility", "How do I apply?") if course else ("View UG programmes", "View PG programmes", "How do I apply?"),
                 f"{course} eligibility" if course else "")


# ---- online reviews -------------------------------------------------------------------------------------------------
_REVIEWS = re.compile(r"\b(?:reviews?|ratings?|comments?|feed\s?back|complaints?)\b|రివ్యూ|కామెంట్|रिव्यू|कमेंट", re.I)
_ONLINE = re.compile(r"\b(?:google|online|internet|quora|reddit|youtube|instagram|social\s+media|justdial|shiksha|collegedunia|careers360|web|"
                     r"stars?)\b|గూగుల్|ఆన్‌?లైన్|गूगल|ऑनलाइन", re.I)
_BAD = re.compile(r"\b(?:bad|negative|poor|worst|terrible|horrible|awful|low|not\s+good|less|harsh|critical|worr\w*|scared|"
                  r"chedda|chedu|baagoledu|bagoledu|baaledu|kharab|bura|bure|buri|ganda|gande)\b|చెడ్డ|బాగో?లే|బాలేదు|బాలేవు|నెగటివ్|नकारात्मक|खराब|बुर", re.I)
_OWN_REVIEW = re.compile(r"\b(?:(?:give|leave|write|post|submit|share|add)\s+(?:a\s+|my\s+|your\s+)?(?:review|feedback|rating|comment|complaint)|"
                         r"review\s+(?:my|the|this|it|meeting|process)|peer[- ]review\w*|literature|paper|exam\w*|marks|re-?valuation|credit\s+rating|"
                         r"complaints?\s+(?:cell|box|committee|to|about|against)|ragging)\b", re.I)
_NAMED_WORRY = re.compile(r"\b(?:hostels?|mess|food|placements?|packages?|faculty|teach\w*|fees?|labs?|bus|transport|wi-?fi|ragging|safety|"
                          r"infrastructure|management|attendance)\b", re.I)


def _reviews(message: str, name: str | None) -> Reply | None:
    if not _REVIEWS.search(message) or _OWN_REVIEW.search(message) or len(message.split()) > 40:
        return None
    bad, online = _BAD.search(message), _ONLINE.search(message)
    if not (online or bad) or _NAMED_WORRY.search(message):
        return None                                  # "reviews say the food is bad": the model answers about the food
    text, native = _say(*(["concerned"] if bad else []), "reviews")
    ask, _ = _say("ask_concern")
    text = companion.address(text, name) if bad else text
    return Reply(f"{text}\n\n{ask}", (), native, ("Placements at SRU", "Academics", "Hostel facilities", "Campus life"))


# ---- the bus ----------------------------------------------------------------------------------------------------------
_BUS = re.compile(r"\b(?:bus(?:es)?|transport(?:ation)?|tranport)\b", re.I)
_NOT_OUR_BUS = re.compile(
    r"\b(?:tsrtc|tgsrtc|rtc|city\s+bus(?:es)?|public|railway|train|airport|metro|auto|cab|taxi|bus\s+(?:stand|station|stop)|far|distance|"
    r"refund|cancel\w*|opt\s+out|drop\s+out|complain\w*|contact|in-?charge|phone|e-?mail|number|driver|staff|student\s+help|accident|"
    r"saturdays?|sundays?|weekends?|holidays?|days|engineering|management|logistics|course|job|"
    r"tuition|exam\w*|library|hostels?|mess|scholarships?|how\s+(?:to|do\s+i|can\s+i)\s+(?:reach|come|get))\b", re.I)
_BUS_TIME = re.compile(r"\b(?:when|what\s+time|timings?|times?|schedules?|start(?:s|ing)?|leaves?|depart\w*|reach(?:es)?|return|arriv\w*|"
                       r"late|early|morning|evening|first|last|eppudu|kab|kitne\s+baje|enni\s+gantalaki)\b", re.I)
_BUS_MONEY = re.compile(r"\b(?:fees?|cost\w*|charg\w*|price|pay|how\s+much|amount|expens\w*|free)\b", re.I)
_BUS_ANY = re.compile(r"\b(?:available|availability|facilit\w*|provide\w*|have|there|need|want|use|offer\w*|service|about|details?|info\w*|undha|unda|undi|"
                      r"unnaya|hai|kavali|chahiye)\b", re.I)
_BUS_ALONE = re.compile(r"\W*(?:(?:college|university|sru|campus|the|and|what\s+about|tell\s+me\s+about)\s+)*(?:bus(?:es)?|transport(?:ation)?)\W*", re.I)


def towns() -> list[str]:
    """The places the campus handbook lists for the bus."""
    line = " ".join(quick_facts._lines(_CAMPUS, "**Routes**")[:1])
    routes = re.search(r"tri-cities \(([^)]+)\) and neighboring towns: ([^.]+)\.", line)
    return [t.strip() for t in re.split(r",|\band\b", ", ".join(routes.groups())) if t.strip()] if routes else []


def town_in(text: str) -> str | None:
    spelled = re.sub(r"\bhanumakonda\b", "hanamkonda", text or "", flags=re.I)
    return next((t for t in towns() if re.search(rf"\b{re.escape(t)}\b", spelled, re.I)), None)


def _town_so_far(history: list) -> str | None:
    """The town already named while the bus was the subject, so that it is not asked again."""
    said = [h.get("text") or "" for h in history or [] if h.get("role") == "user"][-6:]
    if not any(_BUS.search(understood(s)) for s in said):
        return None
    return next((t for s in reversed(said) if len(s.split()) <= 14 and (t := town_in(s))), None)


def _bus(message: str, history: list) -> Reply | None:
    text = understood(message)
    if not _BUS.search(text) or _NOT_OUR_BUS.search(text) or len(text.split()) > 24 or len(conversation.parts(message)) > 1:
        return None
    fact = fact_service.get_fact(TRANSPORT)
    if not fact or fact.verification_status != "verified" or not fact_service._is_active(fact):
        return None
    if fees.find_program(message) and _BUS_MONEY.search(text):
        return None                                  # "B.Tech CSE fee and bus fee": the course fee has its own path
    wants_detail = bool(_BUS_TIME.search(text) or _BUS_MONEY.search(text))
    if not (wants_detail or _BUS_ANY.search(text) or _BUS_ALONE.fullmatch(message) or text != message):
        return None                                  # routes and stops: focused_answers lists them
    named = town_in(text)
    if (named or re.search(r"\b(?:from|to|via|near)\s+[a-z]|\b(?:routes?|areas?|places|towns?|stops?|cover\w*|which|where)\b", text, re.I)) \
            and not wants_detail:
        return None                                  # "Is there a bus from Karimnagar?"
    sources = (_source(TRANSPORT, "University bus"),)
    if town := named or _town_so_far(history):
        line, native = _say("bus_town", town=town, email=(fact.metadata or {}).get("contact_email") or "transport@sru.edu.in")
        return Reply(line, sources, native)
    line, native = _say("bus", "ask_town", sep="\n\n")
    return Reply(line, sources, native)


def just_asked(key: str, history: list, book: str = BOOK) -> bool:
    """Whether Buddy's last answer ended with this question, in any language."""
    last = next((h.get("text") or "" for h in reversed(history or []) if h.get("role") in ("model", "assistant")), "")
    return last.strip().rsplit("\n", 1)[-1].strip() in wording.book(book)["lines"][key].values()


def course_chosen(course: str) -> tuple[str, bool]:
    """The answer to "Which course are you interested in?"."""
    return _say("course_chosen", course=course)


def asked_for_town(last_reply: str) -> bool:
    """Whether Buddy's last words were "Which location would you be travelling from?"."""
    end = (last_reply or "").strip().rsplit("\n", 1)[-1].strip()
    return end in wording.book(BOOK)["lines"]["ask_town"].values()


# ---- a detail nobody has confirmed --------------------------------------------------------------------------------------
_OFFICES = (
    (r"\b(?:bus(?:es)?|transport\w*|shuttle)\b", "The transport department (transport@sru.edu.in)"),
    (r"\b(?:hostels?|warden|mess|curfew|out-?pass|roommates?)\b", "The hostel office"),
    (r"\b(?:placements?|recruit\w*|compan(?:y|ies)|internships?|packages?|campus\s+drives?|google|amazon|microsoft)\b", "The placement cell"),
    (r"\b(?:exams?|examinations?|results?|backlogs?|re-?valuation|hall\s+ticket|transcripts?|grade\s*(?:card|sheet)s?)\b", "The examination office"),
    (r"\b(?:librar(?:y|ies)|books?|reading\s+hall)\b", "The library desk"),
    (r"\b(?:labs?|laborator\w*|syllabus|curriculum|timetable|attendance|class(?:es)?|professors?|faculty)\b", "The department office"),
)


def office(question: str) -> str:
    text = understood(question or "")
    return next((name for words, name in _OFFICES if re.search(words, text, re.I)), "The Admissions Office (833 100 3030)")


def missing(question: str) -> tuple[str, bool]:
    """Names what is not confirmed, and who can confirm it, for a gap that has no other name."""
    asked = " ".join(re.sub(r"[\"“”*_`]", "", question or "").split()).rstrip(" ?.!,")
    who = office(question)
    if asked and len(asked) <= 90 and len(conversation.parts(question)) == 1:
        return _say("missing", asked=asked[0].upper() + asked[1:], office=who)
    return _say("missing_part", office=who)


def read(message: str, state: dict, history: list, *, source: str, name: str | None = None) -> Reply | None:
    """The standing answer to this message, or None."""
    if source not in ("typed", "button") or not (message or "").strip():
        return None
    return _admissions(message, state) or _reviews(message, name) or _bus(message, history)


def other_year(year: str) -> str:
    """"Is the 2028 intake open?": what is open now, then the year that is not confirmed."""
    now = admissions_year()
    return f"Admissions are currently open for the **{now}** academic year. " if now and year != now[:4] else ""
