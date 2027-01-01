"""The university's own standing answers (owner, 24 December 2026; docs/116).

Whether admissions are open, what to say about online reviews, the bus, and how a missing detail is named. The words are
in knowledge_base/standing_answers.json, in every reviewed language; the facts behind them are in verified_facts.json, so
an answer stops the day its fact is withdrawn or runs out. Nothing here holds a date, a bus time or an amount.
"""
from __future__ import annotations

import re

from . import companion, config, conversation, fact_service, fees, quick_facts, wording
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
    r"ph\.?\s?d|doctora\w*|exams?|results?|class(?:es)?|semester|orientation|counsell?ing|counsell?ors?|staff|team|process|procedure|steps|criteria|eligib\w*|"
    r"guarantee\w*|confirm(?:ed|ation)?|quota|lateral|job|career|internship|"
    r"number|status\s+of\s+my|my\s+(?:application|admission))\b", re.I)
_CLOSING = re.compile(
    rf"\b(?:last\s+da(?:te|y)|dead\s?line|closing\s+date|cut\s*-?\s*off\s+date)\b|\b{_APPLYING}\b.{{0,40}}\b(?:clos(?:e|es|ing)|ends?|until|till)\b|"
    rf"\b(?:clos(?:e|es|ing)|ends?|until\s+when|till\s+when)\b.{{0,30}}\b{_APPLYING}\b|"
    rf"\b(?:by|until|till|before|up\s*to)\s+(?:when|(?:which|what)\s+(?:month|date|day|time))\b.{{0,40}}\b(?:{_APPLYING}|join|admission)\b|"
    r"\b(?:eppati|eppudu|enni\s+rojula|kab)\s+(?:varaku|daka|tak)\b.{0,30}\b(?:apply|admission|join)|"
    r"\b(?:apply|admission|join)\b.{0,30}\b(?:eppati|eppudu|kab)\s+(?:varaku|daka|tak)\b", re.I)
_OPEN = re.compile(
    rf"\b{_APPLYING}\b.{{0,40}}\b(?:open(?:ed|s|ing)?|start(?:ed|s|ing)?|begin|began|begun|commence\w*|going\s+on|ongoing|on\s+now|closed|over|"
    rf"available|still|currently|now|today|status|shuru|suru|chalu\w*|khul\w*|modal\w*|mundu)\b|"
    rf"\b(?:open(?:ed)?|start(?:ed)?|begin|still|currently|now|status)\b.{{0,30}}\b{_APPLYING}\b|"
    rf"\bwhen\b.{{0,15}}\b(?:do|does|will|are|is|can\s+i|should\s+i)\b.{{0,15}}\b{_APPLYING}\b|\blate\s+to\s+(?:apply|join)\b|"
    rf"\bcan\s+i\s+(?:still\s+)?(?:apply|join)\s+(?:now|today|this\s+year)\b", re.I)
_NATIVE_OPEN = re.compile(r"\badmission\b.*\bwhen\b|\bwhen\b.*\badmission\b", re.I)
_NATIVE_STARTED = re.compile(r"ఓపెన్|మొదల|ప్రారంభ|జరుగుతున్న|शुरू|खुल|चालू|चल\s+रह|हो\s+रह|सुरू", re.I)
_YES_NO = re.compile(r"^\W*(?:(?:hi|hey|hello|buddy|sir|madam|ok|so|and|but|please)\W+)*(?:is|are|has|have|did|do|does|can|could|will)\b|"
                     r"\b(?:open(?:ed)?|started?|available)\s*\?*\s*$|\b(?:aa|undha|unda|unnaya|unnayaa|ayyaya|hai\s+kya|kya)\b", re.I)
_OTHER_COURSE = re.compile(r"\bfor\s+(?!(?:the|this|next|coming|current|new|all|any|every|your|us|me|my|both|now|academic|admission|sru|sr|"
                           r"students?|appl(?:y|ying|ications?)|admissions?|joining|regist\w*|ug|pg|under\w*|post\w*|btech|b\.?\s?tech|engineering|courses?|programmes?|programs?|year|20\d\d)\b)[a-z]", re.I)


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
    # "Has the admission process begun?" is about the start, "what is the admission process?" about the steps.
    text = re.sub(r"(\badmissions?)\s+process(?=\W+(?:\w+\W+){0,3}(?:begun|start(?:ed|s)?|open(?:ed)?|begin|on)\b)", r"\1", understood(message or "").strip(), flags=re.I)
    if len(text.split()) > 22 or len(conversation.parts(message or "")) > 1:
        return None
    if _NOT_THE_STATUS.search(re.sub(r"\badmissions?\s+office\b", "", text)):
        return None
    if _CLOSING.search(text) and (re.search(rf"\b{_APPLYING}\b|\bjoin\b", text, re.I) or len((message or "").split()) <= 7):
        return "closing"
    if _OPEN.search(text) or text != message and (_NATIVE_OPEN.search(text) or "admission" in text and _NATIVE_STARTED.search(message)):
        return "open"
    return None


def _admissions(message: str, state: dict, history: list = ()) -> Reply | None:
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
    if any(_given(key, history, year=year, course=course or "") for key in ("admissions_open", "admissions_open_course")):
        text, native = _say("admissions_still", year=year)      # "Someone told me they open only in May": not the whole answer again
        return Reply(text, sources, native, ("How do I apply?", "Eligibility criteria"))
    closed = re.search(r"\b(?:late|closed?|over)\b", message, re.I)      # "Is it too late?" is not answered "Yes!"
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
_BAD = re.compile(r"\b(?:bad|negative|poor|worst|terrible|horrible|awful|fake|false|scam|fraud|cheat\w*|waste|useless|low|not\s+good|less|harsh|critical|worr\w*|scared|"
                  r"chedda|chedu|baagoledu|bagoledu|baaledu|kharab|bura|bure|buri|ganda|gande)\b|చెడ్డ|బాగో?లే|బాలేదు|బాలేవు|నెగటివ్|नकारात्मक|खराब|बुर", re.I)
_OWN_REVIEW = re.compile(r"\b(?:(?:give|leave|write|post|submit|share|add)\s+(?:a\s+|my\s+|your\s+)?(?:review|feedback|rating|comment|complaint)|"
                         r"review\s+(?:my|the|this|it|meeting|process)|peer[- ]review\w*|literature|paper|exam\w*|marks|re-?valuation|credit\s+rating|"
                         r"complaints?\s+(?:cell|box|committee|to|about|against)|ragging)\b", re.I)
_NAMED_WORRY = re.compile(r"\b(?:hostels?|mess|food|placements?|packages?|faculty|teach\w*|fees?|labs?|bus|transport|wi-?fi|ragging|safety|"
                          r"infrastructure|management|attendance)\b", re.I)


_POSTED = re.compile(r"\b(?:reddit|quora|google|instagram|youtube|online|twitter|facebook)\b.{0,40}\b(?:say\w*|said|complain\w*|post(?:s|ed)?|claim\w*)\b.{0,60}"
                     r"\b(?:bad|worst|scam|fraud|fake|waste|useless|terrible|poor)\b|\bcomplain\w*\s+(?:on|in|over)\s+(?:reddit|quora|google|instagram|youtube|online|"
                     r"twitter|facebook|social\s+media)\b|\b(?:people|students?|friends?|some(?:one)?|others|they)\b.{0,15}\b(?:say\w*|said|told|claim\w*)\b"
                     r".{0,30}\b(?:scam|fraud|fake|waste|useless|worst)\b", re.I)
_IS_IT_TRUE = re.compile(r"\b(?:true|real|right|correct|say|says|saying|said|read|saw|nijam\w*|sach)\b", re.I)
# What a review was about, and the button that shows what SR University has confirmed about it.
_REVIEW_SUBJECTS = ((r"\b(?:hostels?|mess|food|rooms?)\b", "Hostel facilities"), (r"\b(?:placements?|packages?|jobs?)\b", "Placements at SRU"),
                    (r"\b(?:faculty|teach\w*|professors?|class(?:es)?|labs?|attendance|lectur\w*|studies|academics?)\b", "Academics"))
_REVIEW_SAYS = re.compile(r"\b(?:reviews?|ratings?|comments?)\b|రివ్యూ|కామెంట్|रिव्यू|कमेंट", re.I)
_ABOUT_THOSE_REVIEWS = re.compile(r"\bwhy\b.{0,30}\b(?:they|people|students?|someone|anyone|write|wrote|written|say|post|complain\w*|so\s+many)\b|"
                                  r"\b(?:true|real|fake|genuine|believe|trust|namm\w*|nijam\w*|abaddam\w*|sach|jhoo?th\w*|enduku|kyun?|kyon)\b|నిజ|ఎందుకు|అబద్ధ|सच|झूठ|क्यों", re.I)


def _reviews_again(message: str, history: list) -> Reply | None:
    """"Then why would they write like that?", "Is it true?" after an answer about reviews: no reason is made up."""
    if len(message.split()) > 14 or not _ABOUT_THOSE_REVIEWS.search(message) or fees.find_program(message) or not (
            _given("reviews", history) or _given("reviews_why", history)):
        return None
    if _given("reviews_why", history):               # said once; the next step is to see it for oneself
        text, native = _say("reviews_see")
        return Reply(text, (), native, ("Plan a campus visit",), "Plan a campus visit")
    text, native = _say("reviews_why", "ask_concern", sep="\n\n")
    return Reply(text, (), native, ("Placements at SRU", "Academics", "Hostel facilities", "Campus life"))


def _reviews(message: str, name: str | None) -> Reply | None:
    bad, online = _BAD.search(message), _ONLINE.search(message)
    posted = _POSTED.search(message)                 # "a reddit post saying SRU is worst", "people say it is a scam"
    if not (_REVIEWS.search(message) or posted) or _OWN_REVIEW.search(message) or len(message.split()) > 40:
        return None
    named = _NAMED_WORRY.search(message) or next((True for words, _ in _REVIEW_SUBJECTS if re.search(words, message, re.I)), None)
    if not (online or bad or named and _IS_IT_TRUE.search(message)) or named and not (posted or _REVIEW_SAYS.search(message)):
        return None                                  # "complaints about the food": the model answers about the food
    chip = next((chip for words, chip in _REVIEW_SUBJECTS if re.search(words, message, re.I)), None)
    worried = bad or named
    text, native = _say(*(["concerned"] if worried else []), "reviews")
    text = companion.address(text, name) if worried else text
    if chip:                                         # "reviews say the faculty don't come": neither defended nor agreed with
        return Reply(f"{text}\n\n{_say('reviews_named')[0]}", (), native, (chip, "Plan a campus visit"), chip)
    ask, _ = _say("ask_concern")
    return Reply(f"{text}\n\n{ask}", (), native, ("Placements at SRU", "Academics", "Hostel facilities", "Campus life"))


# ---- the bus ----------------------------------------------------------------------------------------------------------
_BUS = re.compile(r"\b(?:bus(?:es)?|transport(?:ation)?|tranport)\b", re.I)
_NOT_OUR_BUS = re.compile(
    r"\b(?:tsrtc|tgsrtc|rtc|city\s+bus(?:es)?|public|railway|train|airport|metro|auto|cab|taxi|bus\s+(?:stand|station|stop)|far|distance|"
    r"refund|cancel\w*|opt\s+out|drop\s+out|complain\w*|contact|in-?charge|phone|e-?mail|number|driver|staff|student\s+help|accident|"
    r"saturdays?|sundays?|weekends?|holidays?|days|engineering|management|logistics|course|job|"
    r"tuition|exam\w*|library|hostels?|mess|scholarships?|ragging|fines|fined|fine\s+for|late\s+fine|"
    r"how\s+(?:to|do\s+i|can\s+i)\s+(?:reach|come|get))\b", re.I)
_BUS_PART_YEAR = re.compile(
    r"\b(?:only|just)\s+(?:for\s+)?(?:one|1|a|first|second|some|few|two|2|half)\b.{0,12}\b(?:sem(?:ester)?s?|months?|year)\b|"
    r"\b(?:one|1|single|half)\s+(?:sem(?:ester)?|month|year)\s+(?:only|alone)\b|\bmid[\s-]?(?:year|sem\w*)\b|"
    r"\b(?:stop|leave|quit|discontinue|give\s+up)\s+(?:using\s+|taking\s+)?(?:the\s+)?bus\b|\bmonthly\b", re.I)
_BUS_TIME = re.compile(r"\b(?:when|what\s+time|timings?|times?|schedules?|start(?:s|ing)?|leaves?|depart\w*|reach(?:es)?|return|arriv\w*|"
                       r"late|early|morning|evening|first|last|eppudu|kab|kitne\s+baje|enni\s+gantalaki)\b", re.I)
_BUS_MONEY = re.compile(r"\b(?:fees?|fares?|cost\w*|charg\w*|price|pay|how\s+much|amount|expens\w*|free)\b", re.I)
_BUS_POINT = re.compile(r"\W*(?:(?:and|what|when|how|is|are|the|its|it|i|we|should|about|much|does|do|also|tell|me)\W+)*"
                        r"(?:(?:fees?|fares?|costs?|charges?|timings?|time|schedule)(?:\s+(?:does|do|will)\s+it\s+\w+)?|pay(?:\s+(?:it|for\s+it))?)\W*", re.I)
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


_FROM = re.compile(r"\bfrom\s+(?P<a>[a-z]{4,20}(?:\s+(?!(?:to|and|or|for|are|does|every|each|daily|side|area|town|city|village|also|till|until|with|please|then)\b)[a-z]{4,20})?)|"
                   r"\b(?P<b>[a-z]{4,20})\s+(?:nundi|nunchi|nunci)\b", re.I)
_NOT_A_TOWN = re.compile(r"\b(?:home|house|here|there|where|which|what|other|another|outside|any\w*|some\w*|every\w*|campus|college|university|hostels?|station|stand|stop|block|"
                         r"railway|airport|morning|evening|places?|towns?|villages?|cit(?:y|ies)|near\w*|that|this|these|those|your|next|first|monday|tuesday|wednesday|"
                         r"thursday|friday|saturday|sunday|ekkada|inti|intlo|today|tomorrow|both|sides?|time)\b", re.I)


def from_town(text: str) -> str | None:
    """The town a student says they come from, listed for the bus or not: "a bus from Khammam"."""
    found = _FROM.search(text or "")
    town = (found["a"] or found["b"]).strip() if found else ""
    return town.title() if town and not _NOT_A_TOWN.search(town) else None


def _town_so_far(history: list) -> str | None:
    """The town already named while the bus was the subject, so that it is not asked again."""
    said = [h.get("text") or "" for h in history or [] if h.get("role") == "user"][-6:]
    if not any(_BUS.search(understood(s)) for s in said):
        return None
    return next((t for s in reversed(said) if len(s.split()) <= 14 and (t := town_in(s))), None)


def _given(key: str, history: list, **values) -> bool:
    """Whether one of Buddy's last three answers already held this line, in any language."""
    said = [h.get("text") or "" for h in history or [] if h.get("role") in ("model", "assistant")][-3:]
    return any(line.format(**values) in text for line in wording.book(BOOK)["lines"][key].values() for text in said)


def _bus(message: str, history: list) -> Reply | None:
    text = understood(message)
    if re.search(r"\bhow\s+many\s+(?:\w+\s+){0,2}bus(?:es)?\b(?!\s+stops?)", text, re.I) and not _NOT_OUR_BUS.search(text) \
            and not re.search(r"\bfrom\b", text, re.I) and (fact := fact_service.get_fact(TRANSPORT)):
        line, native = _say("bus_count", email=(fact.metadata or {}).get("contact_email") or "transport@sru.edu.in")
        return Reply(line, (_source(TRANSPORT, "University bus"),), native)
    if not _BUS.search(text) or _NOT_OUR_BUS.search(text) or len(text.split()) > 24:
        return None
    if any(not _BUS.search(understood(part)) and not _BUS_POINT.fullmatch(part) for part in conversation.parts(message)):
        return None                                  # the bus and something else: each part gets its own answer
    fact = fact_service.get_fact(TRANSPORT)
    if not fact or fact.verification_status != "verified" or not fact_service._is_active(fact):
        return None
    if fees.find_program(message) and _BUS_MONEY.search(text):
        return None                                  # "B.Tech CSE fee and bus fee": the course fee has its own path
    if _BUS_PART_YEAR.search(text):
        return None                                  # "only for one semester": the handbook has the rule
    wants_detail = bool(_BUS_TIME.search(text) or _BUS_MONEY.search(text))
    if not (wants_detail or _BUS_ANY.search(text) or _BUS_ALONE.fullmatch(message) or text != message):
        return None                                  # routes and stops: focused_answers lists them
    named = town_in(text)
    if (named or re.search(r"\b(?:from|to|via|near)\s+[a-z]|\b(?:routes?|areas?|places|towns?|stops?|cover\w*|which|where)\b", text, re.I)) \
            and not wants_detail:
        return None                                  # "Is there a bus from Karimnagar?"
    sources = (_source(TRANSPORT, "University bus"),)
    values = {"town": named or _town_so_far(history), "email": (fact.metadata or {}).get("contact_email") or "transport@sru.edu.in"}
    told = any(_BUS.search(understood(h.get("text") or "")) and from_town(h.get("text")) for h in (history or [])[-8:] if h.get("role") == "user")
    if not named and (told or _given("bus", history)) or values["town"] and _given("bus_town", history, **values):
        # "bus timings" and then "bus fee": the point that was asked, not the whole answer again
        money, time = _BUS_MONEY.search(text), _BUS_TIME.search(text)
        if money or time:
            line, native = _say(*(["bus_schedule"] if time else []), *(["bus_charge"] if money else []))
            return Reply(line, sources, native)
    if values["town"]:
        line, native = _say("bus_town", **values)
        return Reply(line, sources, native)
    line, native = _say("bus", "ask_town", sep="\n\n")
    return Reply(line, sources, native)


def just_asked(key: str, history: list, book: str = BOOK) -> bool:
    """Whether Buddy's last answer ended with this question, in any language."""
    last = next((h.get("text") or "" for h in reversed(history or []) if h.get("role") in ("model", "assistant")), "")
    return last.strip().rsplit("\n", 1)[-1].strip() in wording.book(book)["lines"][key].values()


def worry_shown(history: list) -> bool:
    """Whether Buddy's last answer listed the ways to make the fee affordable: a course named next belongs to that."""
    last = next((h.get("text") or "" for h in reversed(history or []) if h.get("role") in ("model", "assistant")), "")
    return any(line.split("\n\n")[0] in last for line in wording.book(wording.PHRASES)["lines"]["cost_worry"].values()) or just_asked("support_ask_course", history, wording.PHRASES)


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
    from . import phd
    text = understood(question or "")
    if (area := phd.about(question)) and not re.search(r"\b(?:hostels?|mess|bus(?:es)?|transport\w*|librar\w*|placements?)\b", text, re.I):
        return re.sub(r"\*", "", phd.office(area)).replace("the ", "The ", 1)      # never the admissions helpline for the Ph.D. (docs/125)
    return next((name for words, name in _OFFICES if re.search(words, text, re.I)), "The Admissions Office (833 100 3030)")


def missing(question: str, *, english: bool = False) -> tuple[str, bool]:
    """Names what is not confirmed, and who can confirm it, for a gap that has no other name."""
    asked = " ".join(re.sub(r"[\"“”*_`]", "", question or "").split()).rstrip(" ?.!,")
    who = office(question)
    if asked and len(asked) <= 90 and len(conversation.parts(question)) == 1:
        return _say("missing", asked=asked[0].upper() + asked[1:], office=who, english=english)
    return _say("missing_part", office=who, english=english)


FEE_PORTAL = "https://sraap.in/"                       # University FAQ, "Online Fee Portal"
_PAY_TO = re.compile(r"\b(?:bank\s+)?account\s+(?:number|no\.?|details?)\b|\bbank\s+(?:details?|account)\b|\bifsc\b|\bupi\s*(?:id|number|details?)\b|\bqr\s+code\b|\b(?:google\s*pay|g\s?pay|phone\s?pe|paytm)\s+(?:number|id|no)\b|"
                     r"बैंक\s*(?:खाता|अकाउंट|डिटेल)|యూపీఐ|బ్యాంక్\s*(?:అకౌంట్|ఖాతా)", re.I)
_PAYS = re.compile(r"\b(?:fees?|pay\w*|transfer|deposit|send|neft|rtgs|university|college|sru)\b|फीस|ఫీజు|भुगतान", re.I)


def _payment(message: str) -> Reply | None:
    """"What is the bank account number for the fee?" is no price question, and a guessed account would cost a family its money."""
    if not _PAY_TO.search(message) or not _PAYS.search(message) or re.search(r"\bloans?\b|\bopen\b|\bmy\s+account\b", message, re.I):
        return None
    text, native = _say("pay_details", phone=config.ADMISSIONS_PHONE, portal=FEE_PORTAL)
    return Reply(text, ({"document_id": "university-faq-fee-portal", "title": "University FAQ — Online Fee Portal"},), native)


def read(message: str, state: dict, history: list, *, source: str, name: str | None = None) -> Reply | None:
    """The standing answer to this message, or None."""
    if source not in ("typed", "button") or not (message or "").strip():
        return None
    return (_payment(message) or _admissions(message, state, history) or _reviews(message, name) or _reviews_again(message, history)
            or _bus(message, history))


def other_year(year: str) -> str:
    """"Is the 2028 intake open?": what is open now, then the year that is not confirmed."""
    now = admissions_year()
    return f"Admissions are currently open for the **{now}** academic year. " if now and year != now[:4] else ""
