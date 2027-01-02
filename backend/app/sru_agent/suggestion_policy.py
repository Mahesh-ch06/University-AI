"""Which quick-reply chips a reply may show (Dec 2026: "Transform SRU Buddy into an agentic AI").

The chip tables in followups.py offer the next questions for a topic; flows add their own. Until now nothing checked
a chip against the conversation, so an informational chat ("What are the hostel facilities?", "Where is the
library?", "Hi") got "Apply for B.Tech CSE", "Talk to a counsellor" or "Check my eligibility", the same chips again
on the next turn, and chips for what the answer had just said. This is the one check every reply's chips pass
through (agent.run_agent applies it to the final event of every route):

* answer options (the reply asked "Which board?" and the chips are the boards) are kept as they are;
* a chip already shown in this chat, or naming what the student just typed, is dropped;
* a chip asking for what the answer already says is dropped: it is about what the student asked and all its subject
  words are in the answer. A chip naming an item the answer only lists ("Which branch would you like to explore?")
  or a side topic it mentions in passing (SRiX under a placements answer) is a next step, not answered;
* a chip must be about this turn: it shares a subject with the student's message or the answer, or the answer
  ends with an open invitation ("What would you like to know?") and the chip is a starting point. Under a broad
  campus question ("How big is the campus?") the campus facilities (sports, hostels, labs, a tour) are on topic;
* an admissions action (apply, counsellor / callback, visit, calculate my scholarship, concession) only when
  the student is on an admissions topic now: their message is about applying, fees, eligibility, marks, seats or a
  visit, the reply itself offers it, or an admissions step (fee check, callback) is open. A question about a
  programme may get its eligibility, fee and scholarships; applying still waits for the student;
* at most 3 (none is fine).

When the answer ends by offering choices ("What would you like to explore first: programmes, campus life or
placements?"), those choices become the chips: they are the answers to the question just asked.
"""
from __future__ import annotations

import re

MAX_CHIPS = 3

# Words that say nothing about a chip's subject.
_STOP = frozenset("""
a an the of in on at to for from with and or is are was be me my our your you i we it its this that these those there
do does did can could would should will shall may might how what which who where when why whether if about more
tell show know see get give find check explore learn ask want like need options option details detail info
information overview highlights list all any some other also just sru sr university college campus's vs versus
available availability included include includes including facilit facilities facility things thing kind type types
let lets us please now next first new same here quick full exact official top best compare record records stats
""".split())

# Words that mean the same subject (stems of 5 letters, see _stem).
_SYNONYMS = [
    {"mess", "food", "dinin", "meal", "meals", "canteen", "cante", "menu", "break", "lunch", "dinne", "snack"},
    {"hoste", "accom", "dorm", "stay"},
    {"room", "shari", "bed"},
    {"fee", "fees", "cost", "charg", "price", "tuiti", "amoun"},
    {"place", "packa", "recru", "salar", "lpa", "job", "jobs", "compa", "hirin", "offer", "caree"},
    {"sport", "games", "gym", "groun", "court", "crick", "footb", "baske", "volle", "badmi", "fitne", "athle", "swimm"},
    {"club", "socie", "chapt"},
    {"event", "fest", "festi", "cultu", "celeb", "spark", "navad", "swaga"},
    {"libra", "book", "books", "journ", "borro", "readi"},
    {"exam", "exams", "exami", "sched", "timet", "mid", "semes"},
    {"resea", "lab", "labs", "labor", "centr", "publi", "phd", "proje"},
    {"facul", "profe", "dean", "hod", "teach", "staff"},
    {"trans", "bus", "buses", "route", "pickup", "reach", "trave"},
    {"safet", "safe", "secur", "cctv", "warde", "raggi"},
    {"medic", "healt", "docto", "hospi", "ambul", "clini"},
    {"schol", "conce", "disco", "merit", "waive"},
    {"inter", "train"},          # internships / training
    {"rank", "ranki", "nirf", "naac", "accre", "nba"},
    {"progr", "cours", "branc", "degre", "speci"},
    {"in-ti", "curfe", "rule", "rules"},
]
_SYN = {w: i for i, group in enumerate(_SYNONYMS) for w in group}

# An admissions action: moves the student towards applying, paying or being called.
_STRONG_PUSH = re.compile(
    r"\b(?:apply\s+(?:now|for|to|online|here|today)|^\W*apply\W*$|application|admissions?\s+(?:process|form|open|status)|how\s+(?:do\s+i|to)\s+apply|counsell?or|"
    r"call\s*back|callback|call\s+me|talk\s+to|book\w*|(?:plan|schedule)\s+(?:a\s+)?(?:campus\s+)?visit|"
    r"in-person\s+(?:campus\s+)?visit|campus\s+visit|enrol\w*|seats?|concessions?|calculate\s+my|"
    r"(?:calculate|check|get|claim)\s+(?:my\s+|your\s+)?(?:scholarships?|fees?)|"
    r"my\s+(?:fee|scholarship|eligibility)|net\s+fee|20\d\d-\d\d)\b", re.I)
# A softer next step after a question about a programme: its eligibility, fee or scholarships (information, not
# an action on the student's own fee).
_SOFT_PUSH = re.compile(r"\b(?:eligib\w*|fees?|tuition|cut-?offs?|scholarships?)\b", re.I)
# The message names a degree programme ("B.Tech in AI & Robotics", "MBA").
_PROGRAMME_NAME = re.compile(r"\b(?:b\.?\s?tech|m\.?\s?tech|mba|bba|bca|mca|b\.?\s?sc|m\.?\s?sc|b\.?\s?com|"
                             r"b\.?\s?des|b\.?\s?pharm|ph\.?\s?d|diploma)\b", re.I)
# The answer asks the student to pick one of the things it lists: the chips are the picks.
_PICK = re.compile(r"\b(?:which|select|choose|pick|tap)\b", re.I)
# A question about the campus as a whole: its facilities are the natural next steps.
_BROAD_CAMPUS = re.compile(r"\b(?:campus|infrastructure|facilit\w*|amenit\w*|student\s+life)\b", re.I)

# The student is on an admissions topic in this message.
_ADMISSIONS_NOW = re.compile(
    r"\b(?:apply\w*|application|admissions?|enrol\w*|eligib\w*|qualif\w*|scholarships?|concessions?|"
    r"discount|waiver|cut-?offs?|seats?|counsell?or|call\s*back|callback|call\s+me|visit(?:ing)?\s+(?:the\s+)?campus|"
    r"(?:a|campus)\s+visit|documents?|deadline|last\s+date|entrance|eapcet|eamcet|jee|icet|marks?|percent\w*|cgpa|"
    r"tuition|accept\w*|admit\w*|loan|refund|intake|reservation|"
    r"(?:my|eapcet|eamcet|jee)\s+rank|rank\s*(?:of|is|:)?\s*\d|"
    r"join(?:ing)?\s+(?:sru|sr\b|the\s+university|this\s+university|here|b\.?\s?tech|m\.?\s?tech|mba|bba|bca|mca|"
    r"b\.?\s?sc|m\.?\s?sc|b\.?\s?com|b\.?\s?des|ph\.?d)|want\s+to\s+join\s*$)\b|\d{2,3}\s*%", re.I)
_FEE_WORD = re.compile(r"\b(?:fees?|cost|how\s+much|price|charges?)\b", re.I)
_NON_ADMISSION_FEE = re.compile(r"\b(?:hostel|mess|room|bus|transport|exam|library|laundry)\b", re.I)

_OPEN_INVITE = re.compile(
    r"\b(?:what|anything)\s+(?:else\s+)?(?:would|do|can|shall)\s+(?:you|i)\b|\bhow\s+can\s+i\s+help\b|"
    r"\banything\s+else\b|\bwhere\s+would\s+you\s+like\s+to\s+start\b|\bwhat\s+would\s+you\s+like\b", re.I)
_VERB_START = re.compile(r"^(?:how|use|check|see|get|go|do|make|know|learn|apply|talk|call|book|ask|tell|share|"
                         r"send|give|start|continue|try|find|visit|calculate|compare)\b", re.I)
_PREP_START = re.compile(r"^(?:for|as|to|with|in|on|at|by|from|into|a|an|it|this|that|me|you)\b", re.I)
_YES_NO = re.compile(r"^\W*(?:yes|no)\b", re.I)


def _stem(word: str) -> str:
    w = word.lower()
    if len(w) > 4 and w.endswith("ies"):
        w = w[:-3] + "y"
    elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        w = w[:-1]
    return w[:5]


def subject_words(text: str) -> set[str]:
    """The stems of the words that say what `text` is about (no question words, fillers or 'SRU')."""
    out = set()
    # "B.Tech" is one word, not "tech" ("tech clubs" is not about the B.Tech programme)
    low = re.sub(r"\b([bm])\.\s?(tech|sc|com|des|e|a|ed|pharm)\b", r"\1\2", str(text or "").lower())
    for raw in re.findall(r"[a-z][a-z0-9\-]*", low):
        for w in ([raw] + raw.split("-")) if "-" in raw and raw not in ("in-time", "non-ac") else [raw]:
            if w in _STOP or (len(w) < 3 and w not in ("ac", "pg", "ug", "it")):
                continue
            s = _stem(w)
            if s in _STOP:
                continue
            out.add(s)
    return out


def _key(stem: str):
    return _SYN.get(stem, stem)


def _covers(words: set[str], stem: str) -> bool:
    if stem in words:
        return True
    group = _SYN.get(stem)
    return group is not None and any(_SYN.get(w) == group for w in words)


def _norm(chip: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (chip or "").lower()).strip()


def _closing_question(answer: str) -> str:
    text = re.sub(r"[*_`>#]+", "", str(answer or "")).strip()
    tail = [line.strip() for line in text.splitlines() if line.strip()][-2:]
    last = " ".join(tail)
    sentences = re.split(r"(?<=[.!?])\s+", last)
    return next((s for s in reversed(sentences) if s.rstrip().endswith("?")), "")


_OFFERS = re.compile(r"(?:would you like|do you want|want to|shall i|should i|can i|may i|are you interested|interested in)\b", re.I)


_OPENERS = ("would you like", "do you want", "want to", "shall i", "should i", "can i", "may i", "are you interested",
            "what would you like", "which would you like", "which one would you like")


def shown_until(text: str) -> int:
    """How much of a reply that is still being written can go on the screen: not a closing question that has just begun,
    because whether it stays is known only when the turn is complete. What is on the screen is never taken back."""
    start = max((m.end() for m in re.finditer(r"[.!?।]\*{0,2}\s+(?=\S)|\n\s*", text)), default=0)
    begun = re.sub(r"^[*_\s]+", "", text[start:]).lower()
    hold = not begun or any(begun.startswith(o) or o.startswith(begun) for o in _OPENERS)
    return len(text[:start].rstrip()) if hold else len(text)


_SENTENCE_END = re.compile(r"(?<!\b[BM]\.Sc)(?<!\bPh\.D)(?<!\b[BM]\.Tech)(?<!\bDr)(?<!\bRs)[.!?।]\*{0,2}\s+(?=\S)")


def without_unearned_question(answer: str, message: str, *, asked_beside: bool = False, admissions_open: bool = False,
                              shown: int = 0) -> str:
    """The answer without a closing question that leads away from what was asked: "Would you like to explore the
    programmes?" under a question about laptops, or any question beside a call offer or the name invitation, which is
    then the one thing asked. `shown` characters are on the screen already and stay."""
    from .fee_access import says_something
    text = str(answer or "").rstrip()
    line = text.rfind("\n") + 1
    at = line + max((m.end() for m in _SENTENCE_END.finditer(text[line:])), default=0)
    question = re.sub(r"^[*_\s]+", "", text[at:])
    if at < shown or not question.rstrip(" *_)").endswith("?") or not says_something(text[:at]):
        return answer
    if not asked_beside:
        asked = subject_words(message) | subject_words(answer[:at])
        about_joining = asked & _PITCHES or admissions_open or admissions_now(message)
        if not _OFFERS.match(question) or about_joining or not subject_words(question) & _PITCHES:
            return answer
    return text[:at].rstrip()


def options_from_question(answer: str) -> list[str]:
    """The choices the answer's closing question offers ("...: programmes, campus life or placements?"), as chips.
    Only short noun phrases (2+ of them); a question without listed choices gives none."""
    q = _closing_question(answer)
    if not q:
        return []
    if ":" in q:
        body = q.rsplit(":", 1)[1].strip().rstrip("?")
    else:
        m = re.search(r".*\b(?:about|like|explore|see|know|interested\s+in|start\s+with|choose|prefer)\s+(.+?)\?$", q,
                      re.I)
        body = m.group(1) if m else ""
    if " or " not in body.lower() or "(" in body or ")" in body:
        return []                 # "Which school would you like details on (eligibility, fees, or syllabus)?"
    body = re.sub(r"^(?:the|our|more\s+about|about)\s+", "", body.strip(), flags=re.I)
    parts = [p.strip(" .,:;") for p in re.split(r",\s*|\s+or\s+", body) if p.strip(" .,:;")]
    # "...timings, membership rules, or our digital database access?": a button never starts with "our"/"your"
    parts = [re.sub(r"^(?:and\s+|or\s+)?(?:the|about|our|your|its|their)\s+", "",
                    re.sub(r"^(?:and|or)\s+", "", p, flags=re.I), flags=re.I) for p in parts]
    # "... or dining arrangements instead?": the button is the subject, not how the question was put
    parts = [re.sub(r"\s+(?:instead|first|next|now|today|as well|too)$", "", p, flags=re.I) for p in parts]
    if len(parts) < 2 or len(parts) > 4:
        return []
    if any(len(p.split()) > 4 or len(p) > 32 or _VERB_START.match(p) or _PREP_START.match(p) or "?" in p
           for p in parts):
        return []
    return [p[0].upper() + p[1:] for p in parts]


def names_programme(message: str) -> bool:
    """The message names a degree programme (B.Tech, MBA, B.Sc ...)."""
    return bool(_PROGRAMME_NAME.search(message or ""))


def _last_line(answer: str) -> str:
    lines = [ln.strip() for ln in re.sub(r"[*_`>#]+", "", str(answer or "")).splitlines() if ln.strip()]
    return lines[-1] if lines else ""


_FACILITY_KEYS = None
_HOSTEL_FAMILY = None


def _hostel_family() -> set:
    """Hostel, rooms, mess, in-time rules, safety, laundry: one subject for a hostel conversation."""
    global _HOSTEL_FAMILY
    if _HOSTEL_FAMILY is None:
        _HOSTEL_FAMILY = {_key(w) for w in ("hoste", "room", "mess", "in-ti", "safet", "laund")}
    return _HOSTEL_FAMILY


def _facility_keys() -> set:
    global _FACILITY_KEYS
    if _FACILITY_KEYS is None:
        _FACILITY_KEYS = {_key(w) for w in ("sport", "hoste", "room", "mess", "libra", "lab", "trans", "medic",
                                            "safet", "club", "event", "tour", "virtu", "video")}
    return _FACILITY_KEYS


def admissions_now(message: str) -> bool:
    """The student's message is about applying, fees, eligibility, marks, seats or a visit (a hostel or bus fee is
    not an admissions question)."""
    msg = message or ""
    if _ADMISSIONS_NOW.search(msg):
        return True
    return bool(_FEE_WORD.search(msg) and not _NON_ADMISSION_FEE.search(msg))


def admissions_step_open(conv_state: dict | None) -> bool:
    """An admissions step is waiting for the student (fee / scholarship check, callback, visit request)."""
    st = conv_state or {}
    intake = st.get("fee_intake") or {}
    if isinstance(intake, dict) and intake.get("waiting_for") not in (None, "done"):
        return True
    ev = st.get("fee_eval") or {}          # fee_journey.KEY: the fee / scholarship check in progress
    if isinstance(ev, dict) and ev.get("active") and not ev.get("final_shown"):
        return True
    return bool(st.get("pending_action") or st.get("gate_pending") or st.get("offer"))


def select(chips, *, message: str, answer: str, options: bool = False, shown_before=(), names_programme: bool = False,
           admissions_open: bool = False, limit: int = MAX_CHIPS) -> list[str]:
    """The chips to show, in order (see the module docstring)."""
    from . import fee_access, intents
    if intents.is_cancel_contact(message):
        return []
    chips = [c for c in (chips or []) if isinstance(c, str) and c.strip()]
    question = _closing_question(answer)
    msg_words, q_words = subject_words(message), subject_words(question)
    said = subject_words(str(answer or "").replace(question, " ")) if question else subject_words(answer)
    ans_words = said | q_words
    context = msg_words | ans_words
    # "We cannot afford it": the ways to pay less are what the student needs, not a push
    adm_now = admissions_open or admissions_now(message) or fee_access.worries_about_cost(message)
    # the answer lists things and asks the student to pick one: chips naming those things are the picks
    pick = bool(_PICK.search(question or _last_line(answer)))
    # "How big is the campus?" is broad; "What are the hostel facilities?" is about the hostel
    broad = bool(_BROAD_CAMPUS.search(message or "")) and not any(_key(w) in _facility_keys() for w in msg_words)
    hostel_talk = any(_key(w) == _key("hoste") for w in context)

    def asked(words: set[str]) -> bool:
        return bool(words & q_words) or any(_covers(q_words, w) for w in words)

    def push(chip: str) -> tuple[bool, bool]:
        strong = bool(_STRONG_PUSH.search(chip))
        soft = bool(_SOFT_PUSH.search(chip)) and not _NON_ADMISSION_FEE.search(chip)
        return strong, soft and not strong

    if options:
        # The answers to the question just asked (boards, programmes, rooms, "Yes" / "No"); an unasked admissions
        # action is still not one of them.
        kept = [c for c in dict.fromkeys(chips)
                if _YES_NO.match(c) or not push(c)[0] or adm_now or asked(subject_words(c))]
        # A list to pick from is shown whole (the five rooms on the fee card). Subjects to read about next are offers:
        # three are enough.
        offers = all(_BROWSE_CHIP.fullmatch(c) or _OFFER_CHIP.search(c) for c in kept)
        return kept[:limit if offers and not pick else 7]
    from . import university_overview
    overview = university_overview.matches(message)
    seen = {_norm(c) for c in shown_before or ()}
    open_invite = bool(question and _OPEN_INVITE.search(question))
    offered = options_from_question(answer)
    out: list[str] = []

    def take(chip: str, from_question: bool = False) -> None:
        n = _norm(chip)
        if not n or n in seen or any(_norm(c) == n for c in out):
            return
        if _YES_NO.match(chip):
            out.append(chip)
            return
        words = subject_words(chip)
        if not words:
            return
        if not from_question:
            if words <= msg_words or _norm(message) == n:
                return                                   # what the student just asked
            asked_for = asked(words)
            strong, soft = push(chip)
            if strong and not (adm_now or asked_for):
                return
            if soft and not (adm_now or asked_for or names_programme):
                return
            keys = {_key(w) for w in words}
            about_ask = any(_covers(msg_words, w) for w in words)
            # the closing question offers this chip: every word the chip adds to the message is in the question
            # (exact words: "sharing" is not offered by "...the hostel fee for an AC room?")
            new_words = words - msg_words
            offered_next = bool(new_words) and new_words <= q_words
            if (len(keys) >= 2 and about_ask and not pick and not offered_next
                    and all(_covers(said, w) for w in words)):
                return                                   # the answer already says it (2+ subjects, all in it)
            # on an admissions topic, an admissions action is on topic ("How do I apply?" -> "Talk to a counsellor");
            # under a question about the whole campus, its facilities are
            related = ((overview and chip in university_overview.PUBLIC_TOPICS)
                       or any(_covers(context, w) for w in words) or (adm_now and (strong or soft))
                       or (broad and any(_key(w) in _facility_keys() for w in words))
                       or (hostel_talk and any(_key(w) in _hostel_family() for w in words)))
            if not (related or asked_for or (open_invite and not strong)):
                return
        out.append(chip)

    for chip in offered:
        take(chip, from_question=True)
    for chip in chips:
        if len(out) >= limit:
            break
        take(chip)
    return out[:limit]


# These are public questions with existing handlers, never applications or lead actions.
# Use the same language as the widget. Localization runs after the final chip check.
_OTHER_TOPICS = (
    ("programs", "Explore UG & PG programmes"), ("life", "Student clubs"),
    ("hostel", "Hostel facilities"), ("library", "Library timings"),
    ("campus", "Campus tour"), ("life", "Sports facilities"),
    ("placements", "Tell me about placements at SRU"), ("research", "SRiX facilities"),
)
# Only known informational rows can opt out of exact-choice behaviour. A new
# board, form or programme picker is protected by default.
_BROWSE_CHIP = re.compile(
    r"(?:placement (?:training|videos)|internships|explore by branch|all placement streams|"
    r"full placement|branch recruiters|student profile by marks|highest package by year|"
    r"(?:technical|corporate|soft) skills|srix .+|women entrepreneurs at srix|"
    r".*\bclubs(?: at sru)?|events(?: at sru)?|sports|hostel life|hostel facilities|"
    r"hostel room options|mess timings|hostel in-time rules|library (?:e-resources|timings)|wi-fi|campus tour|explore ug & pg programmes|tell me about placements at sru|placements at sru|sports facilities)", re.I)
# Things to read about that are written for one answer: a club by name, one side of a programme
_OFFER_CHIP = re.compile(r"\bclubs?\b|^(?:eligibility(?: criteria)?|fees?(?: & scholarships)?|curriculum|laboratories & facilities)$", re.I)
_PUBLIC = {"placements", "hostel", "research", "academics", "campus", "faculty", "transport", "about",
           "international", "programs"}


# What a student exploring one subject may reasonably want next. Placements never lead to library timings.
_NEXT_DOOR = {
    "placements": {"programs"}, "research": {"placements", "programs"}, "programs": {"placements", "campus"},
    "hostel": {"campus", "life"}, "life": {"campus", "hostel"}, "library": {"campus", "life", "programs"}, "campus": {"life", "hostel", "library"},
    "transport": {"campus", "hostel"}, "about": {"programs", "campus"}, "faculty": {"programs", "research"},
    "academics": {"programs", "library"}, "international": {"programs"},
}


def _browse_topic(message: str, active: str | None) -> str | None:
    from . import followups

    if re.search(r"\b(?:srix|startups?|tbi)\b", message, re.I):
        return "research"
    if re.search(r"\b(?:library|reading hall)\b", message, re.I):
        return "library"
    if re.search(r"\b(?:clubs?|events?|campus life|sports|fests?)\b", message, re.I):
        return "life"
    if re.search(r"\b(?:mess|breakfast|lunch|dinner|snacks|laundry)\b", message, re.I):
        return "hostel"
    if re.search(r"\b(?:cssp|cspp|technical skills|corporate skills|soft skills|branch recruiters|"
                 r"student profile by marks|explore by branch|companies|job offers)\b", message, re.I):
        return "placements"
    topic = followups.topic_of(message)
    if topic in _PUBLIC:
        return topic
    if active in {"cssp", "placements"} and re.fullmatch(
            r"(?:yes(?: please)?|sure|ok(?:ay)?|(?:cse|ece|eee|civil|mechanical)(?: branch)?|"
            r"(?:what about (?:the )?)?(?:average|highest|offers|recruiters|internships))", _norm(message)):
        return "placements"
    return None


_SCOPED_BROWSE = {"branch recruiters", "student profile by marks", "full placement", "internships"}


def browse_key(chip: str, scope: str | None = None) -> str:
    """Keep equivalent public destinations from bouncing back under a different label."""
    key = _norm(chip)
    if key in {"placements", "placements at sru", "tell me about placements at sru"}:
        key = "placement overview"
    if key in {"cssp", "cspp", "cssp training", "cspp training", "placement preparation"}:
        key = "placement training"
    if key in _SCOPED_BROWSE and scope:
        return f"{scope}:{key}"
    return key


_PUBLIC_ENTRY_KEYS = {browse_key(label) for _, label in _OTHER_TOPICS} | {
    "placement training", "soft skills", "technical skills", "corporate skills",
}


def record_browse_visit(message: str, state: dict) -> list[str]:
    """Remember only listed destinations and fixed menu names, never arbitrary student text."""
    visited = list(state.get("suggestion_visited") or [])
    current = _norm(message)
    trail = state.get("suggestion_trail") or []
    shown = next((turn for turn in reversed(trail) if current in turn["shown"]), None)
    # The welcome tiles and the CSSP shortcut can be followed without a prior chip row.
    key = browse_key(current, shown["scope"] if shown else None)
    if shown or key in _PUBLIC_ENTRY_KEYS:
        if key not in visited:
            visited.append(key)
    return visited[-80:]


def vary_browsing(chips: list[str], *, message: str, state: dict, options: bool, cards: list,
                  answer: str) -> tuple[list[str], list[dict]]:
    """Keep a short, conversation-local trail of public suggestions. Never retain student input."""
    from . import intents

    current = _norm(message)
    # Explicit branch menus count as part of the visit, but their actual
    # choices are required and must remain available, including on a revisit.
    menu = (options and state.get("active_topic") == "placements"
            and current in {"all placement streams", "explore by branch", "choose another branch"})
    # "Which part: the recruiters, internships or placement training?" names its own choices. Adding another
    # subject to them would answer a question nobody asked.
    asked = _norm(_closing_question(answer))
    asked_to_pick = options and not menu and len(chips) > 1 and all(_norm(c) in asked for c in chips)
    if asked_to_pick:
        return chips, list(state.get("suggestion_trail") or [])
    if (not answer or admissions_step_open(state) or state.get("confirm_lead") or state.get("merit_step")
            or intents.is_cancel_contact(message)
            or (admissions_now(message) and current != "student profile by marks")
            or any(c.get("type") not in {"campus_guide", "video_recommendations", "library_showcase", "event_highlights"} for c in cards)
            or any(_YES_NO.match(c) or _STRONG_PUSH.search(c) for c in chips)
            or (options and not menu and (not chips or not all(_BROWSE_CHIP.fullmatch(c) for c in chips)))):
        return chips, []
    topic = "placements" if menu else _browse_topic(message, state.get("active_topic"))
    if not topic:
        return chips, []
    all_trail = state.get("suggestion_trail") or []
    trail = all_trail if not all_trail or all_trail[-1]["topic"] == topic else []
    visited = set(record_browse_visit(message, state))
    # An ECE recruiter list is a different destination from a CSE recruiter list.
    scope = state.get("placement_program") if topic == "placements" else None
    recent = {item for turn in trail if turn["scope"] == scope for item in turn["shown"]}
    last_seen = {item: i for i, turn in enumerate(trail) for item in turn["shown"]}
    used = {turn["tap"] for turn in trail if turn["scope"] == scope or turn["tap"] not in _SCOPED_BROWSE} | {current}
    eligible = [c for c in chips if _norm(c) not in used and browse_key(c, scope) not in visited]
    result = [c for c in eligible if _norm(c) not in recent][:MAX_CHIPS]
    if menu:
        result = chips
    elif len(trail) >= 2 or (chips and not result):
        # Keep a route within the subject. Prefer a new question, then the
        # least recently offered choice they haven't already selected.
        if (not result and not (scope and eligible) and topic == "placements"
                and state.get("active_topic") == "placements"):
            for prompt in ("Highest package by year", "Placement training", "How many recruiters?"):
                if (_norm(prompt) not in recent | used and browse_key(prompt, scope) not in visited
                        and not subject_words(prompt) <= subject_words(message)):
                    result = [prompt]
                    break
        if not result and eligible:
            result = [min(eligible, key=lambda c: last_seen.get(_norm(c), -1))]
        result = result[:MAX_CHIPS - 1]
        # Rotate even on long visits. Never exhaust the menu or turn an
        # informational detour into an admissions action.
        alternatives = sorted(_OTHER_TOPICS, key=lambda pair: last_seen.get(_norm(pair[1]), -1))
        for other, prompt in alternatives:
            if other not in _NEXT_DOOR.get(topic, ()) or _norm(prompt) in used or prompt in result or browse_key(prompt) in visited:
                continue
            result.append(prompt)
            if len(result) >= 3 or (len(result) == 2 and not eligible):
                break
    known = current in last_seen or any(current == _norm(prompt) for _, prompt in _OTHER_TOPICS)
    turn = {"topic": topic, "scope": scope, "shown": [_norm(c) for c in result],
            "tap": current if known or menu else None}
    return result, [*all_trail[-3:], turn]


_PITCHES = subject_words("programmes programs courses eligibility fees scholarships placements admission admissions application visit")
