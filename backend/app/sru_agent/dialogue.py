"""Conversation manager: understands what the student is actually asking before anything is answered.

Runs before every other route in agent.run_agent, with no AI call. It handles four things:

1. BROAD TOPICS ("tell me about the hostel", "placements", "transport"): ask which aspect the student
   wants (one short question with chips). The reply ("Hostel fees.") is turned into a specific question
   ("What are the hostel fees?") that the normal routes answer, and nothing else about the hostel is added.
2. BROAD PROGRAMMES ("tell me about CSE", "B.Tech"): ask the branch if needed, then the aspect
   (eligibility, fees, curriculum, placements, faculty, labs, careers, admission process). The chosen aspect
   is asked about THAT programme only.
3. ADMISSION JOURNEY ("I want to join", "I'm interested", "I want to join B.Tech CSE", "am I eligible"):
   programme -> branch -> goal (eligibility / process / fees) -> marks -> subjects -> verdict from
   eligibility.py. Each step asks one question, never re-asks what the student already said, and keeps
   the programme for the rest of the conversation.
4. SHORT FOLLOW-UPS: "placements" / "fees" / "faculty" right after the student chose a programme are read
   as being about that programme.

Specific questions ("What are the hostel fees?", "CSE fees with 85%") are NOT touched: decide() returns
None and the existing routes answer directly.

State lives in conv_state["dialogue"]: {"step", "intent", "topic", "program", "degree", "goal"}.
"""
from __future__ import annotations

import contextvars
import re

from . import config, eligibility, fee_intake, fees

# ----------------------------------------------------------------------------------------------- topics
# Each aspect: chip label, words that select it, and the specific question it becomes. Only aspects with
# answers in the verified sources (or that the AI answers from the handbook) are offered.
TOPICS = {
    "hostel": {
        "words": r"hostels?|hostals?|hostles?|accommodation|accomodation|residen(?:ce|tial)(?:\s+life)?",
        "question": "Sure! What would you like to know about the hostel?",
        "aspects": [
            ("Room facilities", r"room|facilit|amenit|\bac\b|non[\s-]?ac|wi-?fi|sharing", "What are the hostel room facilities?"),
            ("Hostel fees", r"fee|cost|price|charge|how\s+much", "What are the hostel fees?"),
            ("Food & mess", r"food|mess|meal|dining|menu", "Tell me about the hostel mess and food."),
            ("Rules & timings", r"rule|curfew|timing|in[\s-]?time|out[\s-]?pass|discipline", "What are the hostel rules and timings?"),
            ("Safety & wardens", r"safe|secur|warden|cctv", "How safe is the hostel? Tell me about the wardens and security."),
        ],
    },
    "placements": {
        "words": r"placements?|placments?|placemnts?|placement\s+(?:cell|details)",
        "question": "Sure! What would you like to know about placements at SR University?",
        "aspects": [
            ("Packages & record", r"package|record|salary|lpa|highest|average|stat", "What is SR University's placement record: highest and average packages?"),
            ("Top recruiters", r"recruit|compan|employer|hiring", "Which companies recruit at SR University?"),
            ("Placement training", r"train|support|prepar|assist|process|cell", "How does SR University prepare and support students for placements?"),
            ("Internships", r"intern", "Tell me about internships at SR University."),
        ],
    },
    "admissions": {
        "words": r"admissions?(?:\s+details)?",
        "question": "Sure! What would you like to know about admissions?",
        "aspects": [
            ("Check my eligibility", r"eligib|qualif|marks|check", "__journey_eligibility__"),
            ("Admission process", r"process|apply|application|procedure|steps", "__journey_process__"),
            ("Fees & scholarships", r"fee|scholar|cost|waiver", f"What is the fee structure for {config.ADMISSION_YEAR}?"),
            ("Documents required", r"document|certificate|papers", "What documents are required for admission?"),
        ],
    },
    "scholarships": {
        "words": r"scholarships?|scholorships?|scolarships?|scholership?s?|merit\s+scholarships?",
        "question": "Sure! What would you like to know about scholarships?",
        "aspects": [
            ("Merit scholarship slabs", r"slab|merit|criteria|how\s+much|percent|table", f"What are the merit scholarship slabs for {config.ADMISSION_YEAR}?"),
            ("Calculate my scholarship", r"calculat|my\s+scholar|estimate|check", "Calculate my scholarship"),
            ("Special category concessions", r"special|concession|category|sports|defen[cs]e|single\s+parent|orphan", "What are the special category concessions?"),
        ],
    },
    "transport": {
        "words": r"transport(?:ation)?|tranport|bus(?:es)?|college\s+bus",
        "question": "Sure! What would you like to know about transport?",
        "aspects": [
            ("Transport fee", r"fee|cost|price|charge|how\s+much", "What is the transport fee?"),
            ("Bus routes", r"route|area|cover|stop|pick", "Which areas do the SR University buses cover?"),
            ("Transport contact", r"contact|incharge|in-charge|phone|number", "Who do I contact about transport?"),
        ],
    },
    "campus": {
        "words": r"campus(?:\s+facilities)?|facilities|infrastructure",
        "question": "Sure! Which campus facilities would you like to know about?",
        "aspects": [
            ("Labs", r"lab", "What labs and research facilities does SR University have?"),
            ("Hostel", r"hostel|accommodation", "__topic_hostel__"),
            ("Dining & cafeteria", r"food|dining|canteen|cafe", "Tell me about the campus canteen and cafeteria."),
            ("Library", r"librar|books", "Tell me about the SR University library."),
            ("Sports", r"sport|gym|ground|play", "What sports facilities does SR University have?"),
        ],
    },
    "faculty": {
        "words": r"faculty|professors?|teachers?|lecturers?",
        "question": "Sure! Which department's faculty would you like to know about?",
        "aspects": [
            ("Computer Science & AI", r"\bcse\b|computer|\bai\b|data", "Who are the faculty in the CSE department?"),
            ("ECE / EEE", r"\bece\b|\beee\b|electronic|electrical", "Who are the faculty in the ECE department?"),
            ("Mechanical / Civil", r"mech|civil", "Who are the faculty in the Mechanical department?"),
            ("Management", r"manag|business|mba|bba", "Who are the faculty in the School of Business?"),
            ("Agriculture", r"agri", "Who are the faculty in the School of Agriculture?"),
        ],
    },
    "labs": {
        "words": r"labs?|laborator(?:y|ies)",
        "question": "Sure! Which area's labs would you like to know about?",
        "aspects": [
            ("AI & Computer Science", r"\bai\b|comput|\bcse\b|data|software", "What AI and computer science labs does SR University have?"),
            ("Robotics & IoT", r"robot|iot|drone|embedded", "What robotics and IoT labs does SR University have?"),
            ("Electronics", r"electron|\bece\b|vlsi", "What electronics and VLSI labs does SR University have?"),
            ("Agriculture", r"agri|farm", "What agriculture labs and farms does SR University have?"),
        ],
    },
    "internships": {
        "words": r"internships?",
        "question": "Sure! What would you like to know about internships?",
        "aspects": [
            ("Internship opportunities", r"opportunit|available|where|compan", "What internship opportunities do SR University students get?"),
            ("Stipends", r"stipend|paid|salary|money", "Do SR University students get paid internships?"),
            ("Startups & SRiX", r"startup|srix|incubat|entrepreneur", "Tell me about SRiX and startup opportunities at SR University."),
        ],
    },
    "research": {
        "words": r"research(?:\s+opportunities)?",
        "question": "Sure! What would you like to know about research at SR University?",
        "aspects": [
            ("Research centres", r"cent(?:re|er)|lab|facilit", "What research centres does SR University have?"),
            ("Ph.D. programmes", r"ph\.?\s?d|doctor", "Tell me about Ph.D. programmes at SR University."),
            ("Research rankings", r"rank|quality|times\s+higher", "What are SR University's research rankings?"),
            ("Startups & SRiX", r"startup|srix|incubat|innovation", "Tell me about SRiX and startup opportunities at SR University."),
        ],
    },
    "student_life": {
        "words": r"student\s+life|campus\s+life|clubs?|college\s+life",
        "question": "Sure! What part of student life would you like to know about?",
        "aspects": [
            ("Clubs & activities", r"club|activit|societ", "What clubs and student activities are there at SR University?"),
            ("Events & fests", r"event|fest|cultural|technical", "What events and fests happen at SR University?"),
            ("Hostel life", r"hostel|residen", "__topic_hostel__"),
            ("Sports", r"sport|game|gym", "What sports facilities does SR University have?"),
        ],
    },
    "events": {
        "words": r"events?|fests?|festivals?",
        "question": "Sure! Which kind of events would you like to know about?",
        "aspects": [
            ("Technical fests & hackathons", r"(?<![.\w])tech(?!\s*(?:cse|ece|eee|mech|civil|fee))|hackathon|coding", "What technical fests and hackathons happen at SR University?"),
            ("Cultural events", r"cultur|dance|music", "What cultural events happen at SR University?"),
            ("Sports events", r"sport|game|tournament", "What sports events happen at SR University?"),
        ],
    },
    "departments": {
        "words": r"departments?|schools?",
        "question": "Sure! Which school or department would you like to know about?",
        "aspects": [
            ("Computer Science & AI", r"comput|\bcse\b|\bai\b", "__program_btech_cse__"),
            ("Engineering", r"engineer|ece|eee|mech|civil", "__degree_btech__"),
            ("Business (BBA / MBA)", r"business|manag|bba|mba", "__program_bba__"),
            ("Agriculture", r"agri", "__program_bsc_agri__"),
            ("Design", r"design", "__program_bdes__"),
        ],
    },
}

# Aspects of a programme, with the specific question each becomes ({p} = programme name).
PROGRAM_ASPECTS = [
    ("Eligibility", r"eligib|qualif|criteria|minimum|cut-?off|can\s+i\s+(?:join|get)", "__journey_eligibility__"),
    ("Fees", r"\bfees?\b|cost|tuition|how\s+much|price|scholar", "{p} fees"),
    ("Curriculum", r"curricul|syllab|subject|course\s+structure|what\s+(?:(?:will|do)\s+(?:i|you|we)|(?:i|you|we)\W{0,2}(?:ll|will))\s+(?:study|learn)",
     "What is the curriculum of {p}?"),
    ("Placements", r"placement|package|recruit|job", "What are the placements for {p}?"),
    ("Faculty", r"faculty|professor|teacher", "Who are the faculty for {p}?"),
    ("Labs", r"\blabs?\b|laborator|facilit", "What labs and facilities are there for {p}?"),
    ("Career opportunities", r"career|scope|future|opportunit", "What are the career opportunities after {p}?"),
    ("Admission process", r"process|apply|application|procedure|admission", "__journey_process__"),
]

_FILLER = re.compile(
    r"\b(?:tell|me|about|abt|what|whats|what's|wat|is|are|the|a|an|on|of|for|at|in|sru|sr|university|your|ur|"
    r"you|guys|please|pls|plz|can|could|would|give|share|some|any|info|information|details?|detail|overview|"
    r"know|want|wanna|to|i|explain|describe|more|regarding|related|all|show|let|us|do|have|how|hi|hello|"
    r"okay|ok|so|and|like|this|college|program|programme|course|branch)\b",
    re.IGNORECASE)
_DEGREE_WORDS = re.compile(r"\b(?:b\.?\s?tech|btech|engineering|bachelor\s+of\s+technology)\b", re.IGNORECASE)
# Words that only ask whether a programme exists ("is agriculture available at SRU?", "does SRU offer IEP?").
_AVAILABILITY = re.compile(r"\b(?:available|availability|offered|offers?|offering|provided?|provides|there|does|exists?|"
                           r"courses|programs|programmes|seats?|yes|no)\b", re.IGNORECASE)
_AVAILABILITY_Q = re.compile(r"^\W*(?:do\s+you\s+(?:have|offer|provide)|is\s+there|are\s+there|"
                             r"does\s+(?:sru|sr\s*u(?:niversity)?)\s+(?:have|offer|provide)|is\s+\S+(?:\s+\S+){0,2}\s+"
                             r"(?:available|offered|there)|"
                             r"(?:is|are)\s+(?:sru|sr\s*u(?:niversity)?)\s+(?:offering|providing|having))\b", re.IGNORECASE)

_JOIN = re.compile(
    r"\b(?:(?:i\s+)?(?:want|wanna|would\s+like|wish|am\s+planning|planning|plan|looking|hope)\s+(?:to\s+)?"
    r"(?:join|apply|take\s+(?:an\s+)?admission|get\s+(?:an\s+)?admission|get\s+(?:a\s+)?seat|study)"
    r"|how\s+(?:can|do)\s+i\s+(?:join|get\s+(?:an\s+)?admission|get\s+(?:a\s+)?seat)"
    r"|can\s+i\s+(?:join|get\s+(?:an\s+)?admission|get\s+(?:a\s+)?seat)"
    r"|i\s+need\s+(?:an\s+)?admission|interested\s+in\s+joining|admission\s+(?:in|into|for)\b)",
    re.IGNORECASE)
_CAN_JOIN = re.compile(r"^\W*(?:can|could|may)\s+i\s+(?:join|get\s+(?:an?\s+)?(?:admission|seat)(?:\s+(?:in|into|at))?|"
                       r"study\s+(?:in|at)|apply\s+(?:to|at))\s*(?:sru|sr\s*u(?:niversity)?|your\s+(?:college|university))"
                       r"\W*$", re.IGNORECASE)
_INTEREST_ONLY = re.compile(
    r"^\s*(?:hi|hello|hey)?[,\s]*(?:i\s*(?:am|'m|m)\s+|me\s+)?(?:very\s+|really\s+|so\s+)?interested"
    r"(?:\s+in\s+(?:sru|sr\s+university|this\s+university|your\s+university|it|this))?\s*[.!]*\s*$",
    re.IGNORECASE)
_ELIGIBILITY_Q = re.compile(r"\b(?:am\s+i\s+eligible|eligib\w*|can\s+i\s+get\s+(?:a\s+)?seat|minimum\s+marks|"
                            r"cut-?off|qualify\s+for\s+admission)\b", re.IGNORECASE)
_PROCESS_Q = re.compile(r"\b(?:how\s+(?:do|can)\s+i\s+apply|how\s+to\s+apply|application\s+process|"
                        r"admission\s+process|admission\s+procedure|steps\s+to\s+apply|apply\s+online|"
                        r"how\s+(?:to|do\s+i|can\s+i|should\s+i)\s+(?:get\s+(?:an\s+)?admission|join)\b(?!\s+(?:a\s+)?club))",
                        re.IGNORECASE)
_GOALS = [
    ("eligibility", r"eligib|qualif|check|marks|criteria|can\s+i\s+(?:join|get)"),
    ("process", r"process|apply|application|procedure|steps|how\s+to\s+join"),
    ("fees", r"\bfees?\b|cost|scholar|tuition|how\s+much"),
]
# A whole message that is only an aspect word ("fees", "placements?", "syllabus") is a follow-up about the
# programme being discussed. Anything longer ("calculate my scholarship") is a question of its own.
_ASPECT_ONLY = re.compile(
    r"(?:fees?|fee\s+structure|cost|tuition|placements?|packages?|curriculum|syllabus|subjects|faculty|"
    r"professors|labs?|eligibility|careers?|career\s+opportunities|scope|admission\s+process)", re.IGNORECASE)
def _goal_in(message: str) -> str | None:
    """The goal a message states along with the programme ("Check my eligibility for CSE", "CSE fees")."""
    if _ELIGIBILITY_Q.search(message or ""):
        return "eligibility"
    if _PROCESS_Q.search(message or ""):
        return "process"
    if re.search(r"\b(?:fees?|tuition|cost)\b", message or "", re.IGNORECASE):
        return "fees"
    return None


_SKIP_WORDS = re.compile(r"^\s*(?:skip|no|nope|not\s+now|later|never\s*mind|cancel|stop)\b", re.IGNORECASE)

def short_name(key: str) -> str:
    return fees.short_name(key)


def _norm(message: str) -> str:
    low = (message or "").lower()
    low = re.sub(r"[?!.,;:'\"()]+", " ", low)
    return re.sub(r"\s+", " ", low).strip()


def _strip_filler(text: str) -> str:
    return re.sub(r"\s+", " ", _FILLER.sub(" ", text)).strip()


def _program_in(message: str) -> str | None:
    """Programme key named in the message (not a generic 'B.Tech')."""
    return fees.find_program(message or "")


def _generic_btech(message: str) -> bool:
    return bool(_DEGREE_WORDS.search(message or "")) and not _program_in(message)


def _broad_topic(message: str) -> str | None:
    """Topic name when the whole message is just that topic ("tell me about the hostel", "placements?")."""
    from app.services.decomposition_service import _is_compound_query
    if _is_compound_query(message):
        return None
    rest = _strip_filler(_norm(message))
    if not rest:
        return None
    for name, topic in TOPICS.items():
        if re.fullmatch(rf"(?:{topic['words']})", rest):
            return name
    return None


def _broad_program(message: str) -> tuple[str | None, bool]:
    """(program_key, generic_btech) when the whole message only names a programme ("CSE", "tell me about B.Tech")."""
    low = _norm(message)
    key = _program_in(low)
    rest = low
    if key:
        aliases = sorted(fees.load_data()["programs"][key]["aliases"] + [short_name(key).lower()], key=len, reverse=True)
        for alias in aliases:
            for form in {alias.lower(), _norm(alias)}:          # "B.Des" is "b des" once the message is normalised
                if form:
                    rest = re.sub(rf"(?<![a-z]){re.escape(form)}(?![a-z])", " ", rest)
    if key:
        # "M.Tech VLSI" (the specialisation card): the specialisation is part of the programme's name (v4.19.2)
        spec = fees.named_specialisation(key, low)
        if spec:
            rest = re.sub(rf"(?<![a-z]){re.escape(_norm(spec))}(?![a-z])", " ", rest)
    rest = _DEGREE_WORDS.sub(" ", rest)
    rest = re.sub(r"\b(?:b\s?sc|bsc|hons|bachelor|degree|engineering|school|department|dept)\b", " ", rest)
    if key:
        # "is agriculture available at SRU?" only names the programme. Only for a named programme: "B.Tech
        # programmes offered" (the welcome chip) asks for the B.Tech overview, not "which branch?".
        rest = _AVAILABILITY.sub(" ", rest)
    rest = _strip_filler(rest)
    if rest:
        return None, False
    if key:
        return key, False
    if _DEGREE_WORDS.search(low):
        return None, True
    return None, False


def _pick(message: str, options: list[tuple], own_topic: str | None = None) -> tuple | None:
    """The option a reply selects: exact chip label first, then the option's words.

    A longer message that names another topic ("what is the hostel curfew?" after "what about
    research?") is a new question, not a choice, even when one of its words matches an option."""
    low = _norm(message)
    for opt in options:
        if low == _norm(opt[0]):
            return opt
    if len(low.split()) > 3 and any(re.search(rf"\b(?:{t['words']})\b", low)
                                     for name, t in TOPICS.items() if name != own_topic):
        return None
    for opt in options:
        if re.search(opt[1], low, re.IGNORECASE):
            return opt
    return None


def _ask(text: str, chips: list[str], state: dict, cards: list | None = None) -> dict:
    out = {"kind": "reply", "text": text, "chips": chips if state.get("catalogue_pick") else chips[:4], "state": state}
    if cards is not None:
        out["cards"] = cards
    return out


def _rewrite(message: str, state: dict | None, profile_updates: dict | None = None) -> dict:
    return {"kind": "rewrite", "message": message, "state": state, "profile_updates": profile_updates or {}}


# ------------------------------------------------------------------------------------------ the journey
def _ask_program(intent: str, state: dict, name: str | None = None) -> dict:
    state.update(step="program", intent=intent)
    name_bit = f", {name}" if name else ""
    if state.get("level") == "pg":
        if intent == "join":
            text = (f"That's great{name_bit}! I'd be glad to guide you through joining, step by step. "
                    f"Which postgraduate programme are you interested in joining at SR University?")
        else:
            text = f"Sure{name_bit}! Which postgraduate programme are you looking for?"
        return _ask(text, ["MBA", "MCA", "M.Tech", "M.Sc"], state)
    if state.get("goal") == "fees":
        text = (f"Sure, I can help you with that{name_bit}! Which programme are you interested in? "
                f"Are you looking for B.Tech or another course?")
    elif intent == "join":
        text = (f"That's great{name_bit}! I'd be glad to guide you through joining, step by step. "
                f"Which programme or course are you interested in joining at SR University?")
    else:
        text = f"Sure{name_bit}! Which programme would you like to explore?"
    return _ask(text, ["B.Tech", "BBA", "MBA", "B.Sc Agriculture"], state)


def _ask_branch(intent: str, state: dict) -> dict:
    state.update(step="branch", intent=intent, degree="btech")
    text = ("Which B.Tech branch are you interested in? "
            "Choose one below or type another, such as EEE or Civil.")
    return _ask(text, ["CSE", "AI & Robotics", "ECE", "Mechanical"], state)


# v4.15.0 (Phase 2 roadmap): "Tell me about B.Tech CSE" gets the programme itself first, from the official
# 2027-28 fee card only (name, duration, specialisations, eligibility, tuition, scholarship range), then the
# question of what to explore next. Nothing is added that the fee card does not say.
_ABOUT_Q = re.compile(r"\b(?:tell\s+me\s+(?:about|more\s+about)|about|details?|overview|info(?:rmation)?\s+(?:on|about)|"
                      r"what\s+is)\b", re.IGNORECASE)


def program_overview(key: str, *, include_prices: bool = True) -> str:
    prog = fees.load_data()["programs"].get(key) or {}
    if not prog:
        return ""
    full = fees.clean_program_name(key)
    years = prog.get("duration_years")
    lines = [f"**{full}** at SR University:"]
    m = re.search(r"\(([^)]+)\)", prog.get("name") or "")
    spec = _named(key)
    if "(" in spec and spec != short_name(key):          # the specialisation the student named
        lines.append(f"• **Specialisation:** {spec.split('(')[-1].rstrip(')')}, one of the {short_name(key)} specialisations")
    elif key in ("mtech", "msc"):
        # The grouped PG names contain a list per discipline. The first pair of
        # parentheses only describes CSE for M.Tech and Computer Science for M.Sc.
        groups = re.split(r"(?<=\))\s*(?:,|/)\s*", prog["name"])
        lines.extend(f"• {group}" for group in groups)
    elif m and "," in m.group(1):
        lines.append(f"• **Specialisations:** {m.group(1)}")
    if years:
        lines.append(f"• **Duration:** {years} years")
    if prog.get("eligibility_note"):
        lines.append(f"• **Eligibility:** {prog['eligibility_note']}"
                     + (f", with at least {prog['min_percent']}%" if prog.get("min_percent") else ""))
    if not include_prices:
        return "\n".join(lines)
    if prog.get("tuition_per_year"):
        extra = prog.get("specialization_fee_per_year_from_year2")
        lines.append(f"• **Tuition {config.ADMISSION_YEAR}:** {fees.inr(prog['tuition_per_year'])} a year, before any scholarship"
                     + (f" (plus a specialisation fee of {fees.inr(extra)} a year from the 2nd year)" if extra else ""))
    if prog.get("level") == "pg":
        lines.append("• **Merit scholarship:** up to 40% of tuition, from your qualifying-degree percentage")
    elif fees._uses_entrance(key) if hasattr(fees, "_uses_entrance") else key.startswith(("btech_", "bsc_agri")):
        lines.append("• **Merit scholarship:** up to 40% of tuition, from your marks, EAPCET rank or JEE Main percentile")
    else:
        lines.append("• **Merit scholarship:** up to 40% of tuition, from your 10+2 / Intermediate marks")
    return "\n".join(lines)


def _ask_goal(key: str, state: dict, name_first: str = "Great! ") -> dict:
    state.update(step="goal", intent="join", program=key)
    p = short_name(key)
    if _ABOUT_Q.search(_MESSAGE.get() or "") and program_overview(key):
        text = (program_overview(key) + f"\n\nWould you like to check your eligibility, see how to apply, or "
                                         f"work out your {p} fee?")
        return _ask(text, ["Check my eligibility", "Admission process", f"{p} fees"], state)
    text = f"{name_first}Are you looking to check your {p} eligibility, understand the admission process, or know the fees?"
    return _ask(text, ["Check my eligibility", "Admission process", f"{p} fees"], state)


# The specialisation the student named ("AI & ML" is a B.Tech CSE specialisation in the official fee data), so
# the reply names what they asked about (v4.14.0, 1,000-student test).
_MESSAGE: contextvars.ContextVar[str] = contextvars.ContextVar("dialogue_message", default="")
_CSE_SPECS = (("AI & ML", r"\bai\s*(?:&|and)?\s*ml\b|\baiml\b|artificial\s+intelligence\s+(?:&|and)\s+machine"),
              ("Data Science", r"\bdata\s+science\b"), ("Cyber Security", r"\bcyber\s*security\b"),
              ("Quantum AI", r"\bquantum\b"))


def _named(key: str) -> str:
    p = short_name(key)
    spec = fees.named_specialisation(key, _MESSAGE.get() or "") if key in ("mtech", "msc") else None
    if spec:
        return f"{p} ({spec})"
    if key == "btech_cse":
        for label, pattern in _CSE_SPECS:
            if re.search(pattern, _MESSAGE.get() or "", re.I):
                return f"{p} ({label})"
    return p


def _ask_aspect(key: str, state: dict, lead: str = "Sure! ", overview: bool = False,
                *, include_prices: bool = True) -> dict:
    """What to explore about one programme. With ``overview`` (or an "about" question) its key facts from the fee
    circular come first: a programme picked from the programme list gets them whether it was tapped or typed."""
    if state.pop("catalogue", None) and overview:
        state["catalogue_pick"] = True
    else:
        state.pop("catalogue_pick", None)
    state.update(step="program_aspect", intent="explore", program=key)
    p = _named(key)
    summary = program_overview(key, include_prices=include_prices) if overview or _ABOUT_Q.search(_MESSAGE.get() or "") else ""
    if summary:
        if state.get("catalogue_pick"):
            text = summary + f"\n\nWhat would you like to explore about {p} next?"
            return _ask(text, ["Eligibility", "Fees", "Placements", "Curriculum", "Career opportunities", "Admission process"], state)
        return _ask(summary + f"\n\nWhat would you like to explore about {p} next: eligibility, fees or placements?",
                    ["Eligibility", "Fees", "Placements"], state)
    if _AVAILABILITY_Q.search(_MESSAGE.get() or "") or re.search(r"\b(?:available|offered)\b", _MESSAGE.get() or "", re.I):
        lead = f"Yes, SR University offers {p}. "
    return _ask(f"{lead}What would you like to explore about {p}: eligibility, fees or placements?",
                ["Eligibility", "Fees", "Placements"], state)


STUDY, CAREERS = "What you’ll study", "Career opportunities"


def explored(key: str, label: str, person: str = "self") -> dict:
    """A course named with nothing asked about it yet: show it was heard, then offer what SRU has verified about it.
    The question names exactly the choices under it."""
    from . import placement_answers
    third = ("Placements", "the placements") if key in placement_answers.PROGRAMMES else ("Eligibility", "who can join")
    whose = "" if person == "self" else f" for your {person.replace('_', ' ')}" if person != "student" else " for the student"
    study = (STUDY, "what you’ll study") if person == "self" else ("Subjects", "the subjects")
    text = (f"You’re looking at **{label}**{whose}. Would you like to see {study[1]}, {third[1]} or the careers it can lead to?")
    return {"kind": "reply", "text": text, "chips": [study[0], third[0], CAREERS],
            "state": {"step": "program_aspect", "intent": "explore", "program": key, "label": label}}


def whose_course(person: str) -> dict:
    """"I am asking for my daughter", with no course named yet."""
    who = "the student" if person == "student" else f"your {person.replace('_', ' ')}"
    return {"kind": "reply", "text": f"Thanks for telling me. Which course is {who} considering?", "chips": [], "state": None}


def _process_text(key: str | None) -> str:
    """How to apply, from sru.edu.in/admission (handbook 11, section 5). Nothing beyond what it states."""
    for_p = f" for **{short_name(key)}**" if key else ""
    return (f"Here is how to apply{for_p} (from the official admission page, sru.edu.in/admission):\n\n"
            f"1. **Register online** on the admission portal: {config.APPLY_URL}\n"
            "2. **Complete the application**: enter your details, choose the programme and upload your documents.\n"
            "3. **Submit your scores**: JEE Main or EAPCET result where available; your Intermediate / 10+2 marks "
            "are used for merit scholarships.\n"
            "4. **Confirm your seat**: accept the offer and pay the fee.\n\n"
            "Before submitting, check the document checklist, application dates and refund policy "
            "for your intake with SR University Admissions.")


def _marks_question(key: str) -> str:
    if fees.load_data()["programs"][key].get("level") == "pg":
        return (f"Sure! To check your {short_name(key)} eligibility, what percentage did you score (or expect) in your "
                f"bachelor's degree?")
    return (f"Sure! What were your Intermediate (10+2) marks? A percentage like 78%, or marks with the total like "
            f"850 out of 1000.")


def _read_marks(message: str, state: dict) -> dict:
    """{'percent', 'raw', 'max'} from the reply, or {'raw_only': n} when the total is missing."""
    said = fee_intake.parse_details(message)
    if said.get("raw_marks") is not None and said.get("max_marks"):
        exact = eligibility.percent_from_marks(said["raw_marks"], said["max_marks"])
        if exact is not None:
            return {"percent": exact, "raw": float(said["raw_marks"]), "max": float(said["max_marks"])}
    if said.get("percent") is not None and said.get("cgpa") is None:
        return {"percent": float(said["percent"])}
    number = fee_intake._bare_number(message)
    if state.get("pending_raw") is not None and number is not None and number >= state["pending_raw"] and number <= 2000:
        exact = eligibility.percent_from_marks(state["pending_raw"], number)
        if exact is not None:
            return {"percent": exact, "raw": float(state["pending_raw"]), "max": float(number)}
    b_key = said.get("board_key") or state.get("board_key")
    s_key = said.get("academic_stage") or state.get("academic_stage")
    raw = said.get("raw_marks") or (number if number is not None and number > 100 else None)
    if raw is not None:
        if b_key and s_key and state.get("step") == "marks":
            max_m = fee_intake.get_max_marks(b_key, s_key)
            if max_m > 100 and 35 <= float(raw) <= max_m:
                exact = eligibility.percent_from_marks(raw, max_m)
                if exact is not None:
                    return {"percent": exact, "raw": float(raw), "max": float(max_m)}
        return {"raw_only": float(raw)}
    if number is not None and 0 <= number <= 100:
        if b_key == "ib" and 0 < number <= 45:
            exact = eligibility.percent_from_marks(number, 45)
            return {"percent": exact, "raw": float(number), "max": 45.0, "ib_score": int(number)}
        return {"percent": float(number)}
    return {}


def _verdict_reply(key: str, marks: dict, stream: str | None, state: dict) -> dict:
    verdict = eligibility.assess(key, marks["percent"], stream)
    score_text = (f"{fee_intake._num(marks['raw'])} marks out of {fee_intake._num(marks['max'])}"
                  if marks.get("max") and marks["max"] > 100 else None)
    updates: dict = {"percent": round(marks["percent"], 2), "program_interest": key}
    if marks.get("raw") is not None:
        updates.update(raw_marks=marks["raw"], max_marks=marks["max"])
    if marks.get("ib_score") is not None:
        updates["ib_score"] = marks["ib_score"]
    for k_b in ("board", "board_key", "board_label", "academic_stage", "stage_label", "is_projected"):
        if state.get(k_b) is not None:
            updates[k_b] = state[k_b]
    if verdict["status"] == eligibility.BELOW and updates.get("is_projected") and not fees.is_pg_program(key):
        interim = fee_intake.format_ineligible_response(updates, {}, key)
        state.update(step=None, goal=None, marks=None, pending_raw=None, program=key, eligibility=None)
        return {"kind": "reply", "text": interim["text"], "chips": interim["chips"], "state": state,
                "profile_updates": updates, "eligible": None}
    if verdict["needs_stream"] and verdict["status"] != eligibility.BELOW:
        state.update(step="stream", program=key, marks=marks)
        return {**_ask(eligibility.stream_question(verdict), eligibility.stream_chips(verdict), state),
                "profile_updates": updates}
    p = short_name(key)
    if verdict["status"] == eligibility.BELOW or verdict.get("stream_ok") is False:
        chips = ["Talk to an admissions counsellor"]
    elif verdict["status"] == eligibility.CONFIRM:
        chips = ["Talk to an admissions counsellor", f"{p} fees"]
    else:
        chips = [f"{p} fees & scholarship", f"{p} admission process", f"{p} placements"]
    if stream:
        updates["stream"] = stream
    state.update(step=None, goal=None, marks=None, pending_raw=None, program=key,
                 eligibility={"program": key, "status": verdict["status"]})
    return {"kind": "reply", "text": eligibility.explain(verdict, score_text), "chips": chips, "state": state,
            "profile_updates": updates, "eligible": verdict["eligible"]}


def _eligibility_step(key: str, message: str, state: dict, profile: dict, first_time: bool) -> dict:
    """Board -> Academic Status -> Marks -> Group -> Eligibility verdict (same flow as Scholarship so max marks
    are always known automatically; also handles direct marks / saved details in one step)."""
    from app.services.card_service import (
        build_counsellor_board_card,
        build_counsellor_stage_card,
        build_counsellor_marks_card,
    )

    said = fee_intake.parse_details(message)
    prof_updates: dict = {}
    for k_b in ("board", "board_key", "board_label", "academic_stage", "stage_label", "is_projected"):
        if said.get(k_b) is not None:
            state[k_b] = said[k_b]
            prof_updates[k_b] = said[k_b]

    board_key = state.get("board_key") or profile.get("board_key")
    board_label = state.get("board_label") or profile.get("board_label")
    stage_key = state.get("academic_stage") or profile.get("academic_stage")
    is_pg = fees.load_data()["programs"][key].get("level") == "pg"

    # Reject impossible or out-of-range marks if the student is currently answering the marks/total step.
    if not first_time and state.get("step") in ("marks", "total"):
        num = fee_intake._bare_number(message)
        prob = fee_intake._marks_problem(
            message,
            said,
            num,
            {"board_key": board_key, "academic_stage": stage_key or "completed"},
            "marks",
        )
        if prob:
            if is_pg:
                card = build_counsellor_marks_card(
                    board_key=None, stage_key="completed", max_marks=100, board_label="your qualifying degree",
                    title="What percentage did you score in your degree?",
                    subtitle="Enter your aggregate percentage in the qualifying degree (final or expected).",
                    step_label="Degree Percentage",
                )
                return _ask(f"{prob}\n\n{_marks_question(key)}", [], state, cards=[card])
            b_k = board_key or "ts_state_board"
            s_k = stage_key or "completed"
            max_m = fee_intake.get_max_marks(b_k, s_k)
            n_total = 4 if eligibility.stream_requirement(key).get("any_of") else 3
            step_lbl = f"Step 3 of {n_total}"
            card = build_counsellor_marks_card(
                board_key=b_k, stage_key=s_k, max_marks=max_m, board_label=board_label or "your board",
                step_label=step_lbl,
            )
            card["program"] = key
            which = ("your 1st-year marks" if s_k == "1st_year" else
                     "your marks so far" if s_k == "2nd_year" else "your final marks")
            hint = f" (out of {max_m})" if max_m > 100 else (" (out of 45)" if b_k == "ib" else "")
            return _ask(f"{prob}\n\n{step_lbl}: what are {which}{hint}?", [], state, cards=[card])

    marks = _read_marks(message, state)
    if not marks and first_time and profile.get("percent") is not None and not is_pg:
        # A saved score and its academic stage belong together, including after
        # browsing another course or returning through a suggestion chip.
        for k in ("academic_stage", "stage_label", "is_projected"):
            if profile.get(k) is not None:
                state[k] = profile[k]
        marks = {"percent": float(profile["percent"])}
        if profile.get("raw_marks") and profile.get("max_marks"):
            marks.update(raw=float(profile["raw_marks"]), max=float(profile["max_marks"]))
            exact = eligibility.percent_from_marks(marks["raw"], marks["max"])
            marks["percent"] = exact if exact is not None else marks["percent"]
    if marks.get("raw_only") is not None:
        raw = fee_intake._num(marks["raw_only"])
        state.update(step="total", program=key, goal="eligibility", pending_raw=marks["raw_only"])
        return {**_ask(f"Thanks! Out of how many total marks is **{raw}**? For example, 1000 for TS / AP Intermediate, "
                       f"or 500 / 600 for some other boards.",
                       [f"{raw} out of 1000", f"{raw} out of 600", f"{raw} out of 500"], state),
                **({"profile_updates": prof_updates} if prof_updates else {})}

    if marks.get("percent") is None:
        if is_pg:
            state.update(step="marks", program=key, goal="eligibility")
            card = build_counsellor_marks_card(
                board_key=None, stage_key="completed", max_marks=100, board_label="your qualifying degree",
                title="What percentage did you score in your degree?",
                subtitle="Enter your aggregate percentage in the qualifying degree (final or expected).",
                step_label="Degree Percentage",
            )
            card["program"] = key
            return _ask(_marks_question(key), [], state, cards=[card])

        n_total = 4 if eligibility.stream_requirement(key).get("any_of") else 3
        p_short = short_name(key)
        saved_chips = []
        if profile.get("saved_academic") and first_time:
            from . import journey
            saved = journey.saved_summary(profile)
            if saved:
                saved_chips = [f"Use my saved details ({saved})"]

        if not board_key:
            state.update(step="board", program=key, goal="eligibility")
            step_lbl = f"Step 1 of {n_total}"
            card = build_counsellor_board_card()
            card.update(title="Which board did you study under?", subtitle=None, step_label=step_lbl, program=key)
            opener = (f"Sure! Let's check your **{p_short}** eligibility with a few quick questions about your "
                      f"studies. ") if first_time else ""
            return {**_ask(f"{opener}{step_lbl}: which board did you study under?", saved_chips, state, cards=[card]),
                    **({"profile_updates": prof_updates} if prof_updates else {})}

        if not stage_key:
            state.update(step="stage", program=key, goal="eligibility", board_key=board_key, board_label=board_label)
            step_lbl = f"Step 2 of {n_total}"
            card = build_counsellor_stage_card(board_label=board_label)
            card.update(title="Are you still studying, or have you finished Intermediate?", subtitle=None,
                        step_label=step_lbl, program=key)
            return {**_ask(f"{step_lbl}: where are you in Intermediate right now?", saved_chips, state, cards=[card]),
                    **({"profile_updates": prof_updates} if prof_updates else {})}

        max_m = fee_intake.get_max_marks(board_key, stage_key)
        state.update(step="marks", program=key, goal="eligibility", board_key=board_key,
                     board_label=board_label, academic_stage=stage_key)
        step_lbl = f"Step 3 of {n_total}"
        card = build_counsellor_marks_card(
            board_key=board_key, stage_key=stage_key, max_marks=max_m,
            board_label=board_label or "your board", step_label=step_lbl,
        )
        card["program"] = key
        which = ("your 1st-year marks" if stage_key == "1st_year" else
                 "your marks so far" if stage_key == "2nd_year" else "your final marks")
        hint = f" (out of {max_m})" if max_m > 100 else (" (out of 45)" if board_key == "ib" else "")
        return {**_ask(f"{step_lbl}: what are {which}{hint}?", saved_chips, state, cards=[card]),
                **({"profile_updates": prof_updates} if prof_updates else {})}

    stream = eligibility.parse_stream(message) if re.search(r"\b(?:mpc|pcm|bipc|pcb)\b", message.lower()) else None
    out = _verdict_reply(key, marks, stream or profile.get("stream"), state)
    if prof_updates:
        out["profile_updates"] = {**prof_updates, **out.get("profile_updates", {})}
    return out


def _goal_reply(goal: str, key: str, message: str, state: dict, profile: dict) -> dict:
    if goal == "eligibility":
        return _eligibility_step(key, message, state, profile, first_time=True)
    if goal == "process":
        state.update(step=None, goal=None, program=key)
        p = short_name(key)
        return {"kind": "reply", "text": _process_text(key), "chips": ["Check my eligibility", f"{p} fees", "Talk to an admissions counsellor"],
                "state": state, "profile_updates": {"program_interest": key}}
    state.update(step=None, goal=None, program=key)
    return _rewrite(f"{fees.clean_program_name(key)} fees", state, {"program_interest": key})


def _resolve_special(target: str, state: dict, profile: dict, message: str) -> dict | None:
    """Aspect targets that continue the dialogue instead of becoming a question."""
    if target == "__journey_eligibility__":
        key = state.get("program")
        if key:
            return _eligibility_step(key, "", state, profile, first_time=True)
        state.update(goal="eligibility")
        return _ask_program("join", state) | {"state": {**state, "step": "program", "goal": "eligibility"}}
    if target == "__journey_process__":
        key = state.get("program")
        state.update(step=None)
        chips = ["Check my eligibility", "Fees & scholarships", "Talk to an admissions counsellor"]
        if not key:
            text = _process_text(None) + "\n\nWhich programme are you considering? I can check your eligibility for it."
            state.update(step="program", intent="join", goal=None)
            return _ask(text, ["B.Tech", "BBA", "MBA", "B.Sc Agriculture"], state)
        return {"kind": "reply", "text": _process_text(key), "chips": chips, "state": state, "profile_updates": {}}
    if target.startswith("__topic_"):
        topic = target[len("__topic_"):-2]
        return _ask_topic(topic, state)
    if target == "__degree_btech__":
        return _ask_branch("explore", state)
    if target.startswith("__program_"):
        return _ask_aspect(target[len("__program_"):-2], state)
    return None


def _ask_topic(topic: str, state: dict, program: str | None = None) -> dict:
    t = TOPICS[topic]
    asked = list(state.get("asked_topics") or [])
    if topic in asked:
        # Asked once already in this conversation: do not ask the same question again; answer with the
        # topic's main aspect instead (the student can still pick another from the chips under it).
        target = t["aspects"][0][2]
        if not target.startswith("__"):
            state.update(step=None, topic=topic)
            return _rewrite(target, state)
    state["asked_topics"] = (asked + [topic])[-8:]
    state.update(step="topic_aspect", topic=topic, intent="explore")
    chips = [a[0] for a in t["aspects"]]
    labels = [a[0].lower() for a in t["aspects"]]
    text = f"{t['question']} For example: {', '.join(labels[:-1])} or {labels[-1]}."
    return _ask(text, chips, state)



# ---------------------------------------------------------------------------- incomplete messages
# "I want to...", "Can you explain", "I need information about", "What about the": the request is unfinished,
# so ask what the student means (using the conversation's context) instead of guessing from keywords.
_INCOMPLETE = re.compile(
    r"""^\s*(?:
        (?:hi|hello|hey|ok|okay|so|and|also)?[,\s]*
        (?:
            (?:i\s*(?:'m|am)?\s*)?(?:want|wanna|would\s+like|need|wish|am\s+looking|looking)(?:\s+to)?
                (?:\s+(?:know|ask|see|get|learn|check|find(?:\s+out)?|understand|enquire|inquire|clarify))?
                (?:\s+(?:about|regarding|on|the|some|info(?:rmation)?|details|something|a|an))*
          | (?:can|could|will|would)\s+you\s+(?:please\s+)?(?:explain|tell(?:\s+me)?|show(?:\s+me)?|help(?:\s+me)?|describe|give(?:\s+me)?|share)
                (?:\s+(?:about|with|on|the|some|me))*
          | (?:i\s+)?(?:need|want)\s+(?:some\s+)?(?:information|info|details|help|clarity)(?:\s+(?:about|on|regarding|with|for))?
          | what\s+about(?:\s+the)?
          | (?:please\s+)?(?:tell\s+me|explain|show\s+me|describe|i\s+have\s+a\s+(?:question|doubt))(?:\s+(?:about|the|regarding))*
          | (?:and|so|also|then|but|what|how|is|the|about|regarding|i|my)
        )
    )\s*(?:\.{2,}|…|\.|,)?\s*$""",
    re.IGNORECASE | re.VERBOSE,
)
# Only words that cannot end a complete question ("what is SRU known for" and "what does it lead to" are fine).
_DANGLING_END = re.compile(r"\b(?:about|the|a|an|and|or|regarding|my|your)\s*(?:\.{2,}|…)?\s*$",
                           re.IGNORECASE)
_TOPIC_PHRASE = {"hostel": "the hostel", "placements": "placements", "admissions": "admissions",
                 "scholarships": "scholarships", "transport": "transport", "campus": "campus facilities",
                 "faculty": "our faculty", "labs": "the labs", "internships": "internships", "research": "research",
                 "student_life": "student life", "events": "events", "departments": "our schools and departments"}


def is_incomplete(message: str) -> bool:
    text = (message or "").strip()
    if not text or re.search(r"\d", text):
        return False
    if _INCOMPLETE.match(text):
        return True
    words = re.findall(r"[a-zA-Z']+", text)
    trailing_dots = bool(re.search(r"(?:\.{2,}|…)\s*$", text))
    return len(words) <= 6 and (bool(_DANGLING_END.search(text)) or (trailing_dots and len(words) <= 4))


def _incomplete_reply(state: dict, conv_state: dict) -> dict:
    """Ask what the student means, from what the conversation is about. The pending question is kept."""
    step = state.get("step")
    topic = state.get("topic") if step == "topic_aspect" else None
    key = state.get("program")
    if topic in TOPICS:
        chips = [a[0] for a in TOPICS[topic]["aspects"]]
        return _ask(f"No problem! What would you like to know about {_TOPIC_PHRASE.get(topic, topic)}?", chips, state)
    if step == "program_aspect" and key:
        return _ask(f"No problem! What would you like to know about {short_name(key)}? For example, its eligibility, "
                    f"fees, curriculum or placements.", ["Eligibility", "Fees", "Placements", "Curriculum"], state)
    if step == "program":
        return _ask("No problem! Which programme are you interested in?", ["B.Tech", "BBA", "MBA", "B.Sc Agriculture"], state)
    if step == "branch":
        return _ask("No problem! Which B.Tech branch are you interested in?", ["CSE", "AI & Robotics", "ECE", "Mechanical"], state)
    if step == "goal" and key:
        p = short_name(key)
        return _ask(f"No problem! Would you like to check your {p} eligibility, understand the admission process, or "
                    f"know the fees?", ["Check my eligibility", "Admission process", f"{p} fees"], state)
    if step in ("marks", "total", "form", "stream") and key:
        return _ask(f"No problem, take your time. Whenever you're ready, share your marks and I'll check your "
                    f"{short_name(key)} eligibility.", [], state)
    active_topic = conv_state.get("active_topic")
    if active_topic in TOPICS:
        new_state = {**state, "step": "topic_aspect", "topic": active_topic, "intent": "explore"}
        chips = [a[0] for a in TOPICS[active_topic]["aspects"]]
        return _ask(f"No problem! What would you like to know about {_TOPIC_PHRASE.get(active_topic, active_topic)}?",
                    chips, new_state)
    if key:
        return _ask(f"Could you tell me a little more about what you'd like to know? For example, {short_name(key)}'s "
                    f"fees, eligibility, placements or curriculum.", ["Fees", "Eligibility", "Placements", "Curriculum"], state)
    return _ask("Could you tell me a little more about what you're looking for? For example, admissions, fees, "
                "scholarships or the hostel.", ["Admissions", "Fees", "Scholarships", "Hostel"], state)


# ---------------------------------------------------------------------------- fees without a programme
_OTHER_FEE = re.compile(r"\b(?:hostel|mess|transport|bus|exam(?:ination)?|other|application|admission\s+fee|"
                        r"enrol+ment|specialis|specializ|caution|laundry|deposit|ph\.?\s?d|refund|late)\b", re.IGNORECASE)
_FEE_WORD = re.compile(r"\b(?:fees?|fee\s+structure|tuition|cost)\b", re.IGNORECASE)
_FEE_ONLY = re.compile(
    r"(?:fees?|fee\s+structure|structure|tuition|tuition\s+fees?|course\s+fees?|college\s+fees?|total\s+fees?|cost|"
    r"how\s+much|much|academic|per\s+(?:year|annum|sem(?:ester)?)|semester|yearly|annual|breakdown|full|complete|"
    r"overall|20\d\d|\d\d|-|\s)+", re.IGNORECASE)


def _broad_fee(message: str) -> bool:
    """'What are the fee details?', 'fee structure', 'how much is the fee' with no programme named."""
    low = _norm(message)
    if not _FEE_WORD.search(low) or _OTHER_FEE.search(low) or _program_in(message):
        return False
    years = re.findall(r"\b(20\d\d)\b", low)
    if any(y != config.ADMISSION_YEAR[:4] for y in years):
        return False  # another academic year: the future-year reply handles it
    cleaned = fees._STUDY_LEVEL_PG.sub(" ", fees._STUDY_LEVEL_UG.sub(" ", _DEGREE_WORDS.sub(" ", low)))
    rest = _strip_filler(cleaned)
    return bool(rest) and bool(_FEE_ONLY.fullmatch(rest))


_RESULTS = re.compile(
    r"\b(?:got|received|have|has\s+come|came|out|released|announced|declared)\b.{0,30}\b(?:results?|rank|marks|"
    r"scores?|percentile|scorecard|memo)\b|\b(?:results?|rank|scorecard|marks)\s+(?:came|is|are|has\s+been)\s+"
    r"(?:out|released|announced|declared)\b", re.IGNORECASE)

# An optional study level before the noun: "explore UG programmes", "list of postgraduate courses". (Until Dec 2026 the
# space after the level was inside the last alternative only, so "Explore UG programmes" never matched.)
_LEVEL_WORD = r"(?:(?:ug|pg|undergrad(?:uate)?|postgrad(?:uate)?)\s+)?"
_EXPLORE_PROGRAMS = re.compile(
    rf"\bexplore\s+(?:all\s+)?(?:the\s+)?(?:ug\s*(?:&|and|/)\s*pg\s+|{_LEVEL_WORD})(?:programs?|programmes?|courses?)\b"
    r"|\b(?:programs?|programmes?|courses?|degrees?)\s+(?:offered|available)\b(?!\s+(?:after|for|with))"
    rf"|\bwhat\s+(?:all\s+)?{_LEVEL_WORD}(?:courses?|programs?|programmes?|degrees?)\s+(?:do|does|are|can)\b"
    rf"|\b(?:list\s+of|all)\s+(?:the\s+)?{_LEVEL_WORD}(?:courses?|programs?|programmes?)\b"
    r"|\bwhich\s+(?:courses?|programs?|programmes?)\s+(?:do|are|does|can)\b",
    re.IGNORECASE,
)
_EXPLORE_FAMILY_WORDS = re.compile(
    r"\bb\.?\s?tech|\bengineering\b|\bmba\b|\bbba\b|\bb\.?\s?sc|\bm\.?\s?tech|\bm\.?\s?sc|"
    r"\bbca\b|\bmca\b|\bb\.?\s?des|\bb\.?\s?com|\bagri|\bph\.?\s?d|\bmpc\b|\bbipc\b|\bmec\b",
    re.IGNORECASE,
)
_EXPLORE_LEVEL_UG = re.compile(r"\b(?:ug|undergrad(?:uate)?|bachelor(?:'?s)?)\b", re.IGNORECASE)
_EXPLORE_LEVEL_PG = re.compile(r"\b(?:pg|postgrad(?:uate)?|master(?:'?s)?)\b", re.IGNORECASE)
_DIRECT_LEVEL_VIEW = re.compile(
    r"^\s*(?:view\s+(?:ug|pg)\s+(?:program(?:me)?s?|courses?)"
    r"|(?:undergraduate\s*\(ug\)|postgraduate\s*\(pg\)|ug\s+program(?:me)?s?|pg\s+program(?:me)?s?))\s*[.!?]*\s*$",
    re.IGNORECASE,
)

# 15 Dec 2026: "clg lo enni branches unay" (Roman Telugu: how many branches does the college have?) was left to the
# model, which answered "total 21" (the UG count). "How many programmes / courses / branches?" in any language is
# answered here with the fee card's exact numbers (programme_counts: 26 = 21 UG + 5 PG), the same list the buttons
# open. "How many" in other languages comes from lingo.normalize ("enni", "kitne", "evlo", ఎన్ని, कितने, ...).
_COUNT_WORD = re.compile(r"\bhow\s+many\b|\b(?:number|no\.?|count|total)\s+of\b|"
                         r"\btotal\s+(?:no\.?\s+)?(?:courses?|programs?|programmes?|branch\w*|degrees?)\b", re.IGNORECASE)
_COUNT_NOUN = re.compile(r"\b(?:branch(?:es|s|ilu|lu)?|courses?|programs?|programmes?|degrees?)\b|"
                         r"బ్రాంచ్|బ్రాంచీలు|బ్రాంచిలు|ब्रांच|ब्रांचेस|ப்ராஞ்ச்", re.IGNORECASE)
_BRANCH_WORD = re.compile(r"\bbranch\w*|బ్రాంచ|ब्रांच|ப்ராஞ்ச்", re.IGNORECASE)
# a count of something else ("how many seats in CSE", "how many years is B.Tech", "how many courses have
# placements") or about one programme: not this question
_NOT_PROGRAMME_COUNT = re.compile(
    r"\b(?:seats?|intake|students?|years?|semesters?|subjects?|credits?|hours?|days?|months?|faculty|teachers?|"
    r"professors?|labs?|laborator\w*|clubs?|events?|companies|recruiters?|placements?|placed|packages?|salary|"
    r"(?:job|placement)\s+offers?|specialis\w*|specializ\w*|"
    r"electives?|minors?|honou?rs|rank\w*|campus(?:es)?|hostels?|buses|applications?|apply|eligib\w*|cut-?off|"
    r"scholarships?|concessions?|loans?|admissions?|documents?|internships?)\b",
    re.IGNORECASE)
_OTHER_TOPIC_CONCEPTS = {"fee", "scholarship", "eligibility", "placement", "hostel", "loan", "transport bus",
                         "food mess", "room", "documents", "last date deadline", "admission", "where", "when", "how"}


def asks_programme_count(message: str) -> bool:
    """True for "how many courses are there?", "clg lo enni branches unay", "kitne courses hai", "SRU lo enni courses
    unnayi?", "total number of programmes": the number of programmes SR University offers, in any language. False
    for a count of something else (seats, years, clubs), a fee or eligibility question, or one programme
    ("how many B.Tech branches" is answered by the model from show_programmes, which carries that count)."""
    from .lingo.normalize import concepts as said_concepts
    text = (message or "").strip()
    if not text or len(text.split()) > 12 or _program_in(text) or _EXPLORE_FAMILY_WORDS.search(text):
        return False
    concepts = set(said_concepts(text))
    counting = bool(_COUNT_WORD.search(text)) or "how much" in concepts
    noun = bool(_COUNT_NOUN.search(text)) or "course" in concepts
    if not (counting and noun):
        return False
    return not _NOT_PROGRAMME_COUNT.search(text) and not _FEE_WORD.search(text) \
        and not (concepts & _OTHER_TOPIC_CONCEPTS)


def _parse_explore_level(message: str, allow_numeric: bool = False) -> str | None:
    low = _norm(message)
    if allow_numeric:
        if low in ("1", "option 1"):
            return "ug"
        if low in ("2", "option 2"):
            return "pg"
    has_ug = bool(_EXPLORE_LEVEL_UG.search(message or ""))
    has_pg = bool(_EXPLORE_LEVEL_PG.search(message or ""))
    if has_ug and not has_pg:
        return "ug"
    if has_pg and not has_ug:
        return "pg"
    return None


def _ask_explore_level(state: dict, name: str | None = None, branches: bool = False) -> dict:
    """Ask the user to choose Undergraduate (UG) or Postgraduate (PG) before listing programmes.

    branches: the student asked how many "branches" (15 Dec 2026): the total still comes first, with the number of
    B.Tech (Engineering) entries among the UG ones."""
    from app.services.card_service import build_explore_level_card, programme_counts
    next_state = {k: v for k, v in state.items() if k not in ("program", "topic", "goal")}
    next_state["step"] = "explore_level"
    # 14 Dec 2026: the number first (from the fee card, the same list the buttons open), then the choice; kept
    # under 220 characters so tapping Explore again never turns it into an "As I shared just above" recap
    counts = programme_counts()
    ug, pg = counts["levels"]["ug"]["count"], counts["levels"]["pg"]["count"]
    btech = next((a["count"] for a in counts["levels"]["ug"]["areas"] if "b.tech" in a["label"].lower()), None)
    if branches and btech:
        split = f"**{ug} UG** ({btech} of them B.Tech branches) and **{pg} PG**"
    else:
        split = f"**{ug} undergraduate (UG)** and **{pg} postgraduate (PG)**"
    return _ask(
        f"SR University offers **{counts['total']} programmes** for {counts.get('academic_year') or ''}, "
        f"including {split}.\n\nWhich level would you like to explore?",
        [],
        next_state,
        cards=[build_explore_level_card()],
    )


def _explore_level_reply(level: str, state: dict) -> dict:
    """The programmes of one study level (UG or PG) as a tappable card, grouped by area of study.

    The list comes from the fee card data (one source for every programme), the text stays short so it is
    never "the same long answer again" when the student switches UG -> PG -> UG, and the card's switch shows the
    other level. A tap sends the programme's name: the next step asks what to explore about it."""
    from app.services.card_service import build_programme_catalogue_card
    card = build_programme_catalogue_card(level)
    word = "undergraduate" if card["level"] == "ug" else "postgraduate"
    # the count (14 Dec 2026), and still under 220 characters: a longer text shown again is cut to a recap (_say)
    text = (f"Here are SR University's **{card['count']} {word} programmes** for "
            f"{card.get('academic_year') or 'the coming year'}, grouped by area. Tap one to see its eligibility, "
            "fees, curriculum and placements.")
    clean_state = {k: v for k, v in state.items() if k not in ("step", "intent", "topic", "goal")}
    # The list asks "which programme?": the student's next reply picks one, tapped or typed ("Cse").
    clean_state.update(catalogue_state(card["level"]))
    # No "View PG / UG programmes" chip under the card: the card's own switch does that, and a second copy of it
    # below the card is the back-and-forth students complained about (Dec 2026).
    return _ask(text, ["Check my eligibility"], clean_state, cards=[card])


def catalogue_pick(message: str, state: dict, *, include_prices: bool) -> dict | None:
    """Resolve an exact button label before topic shortcuts such as 'food' or 'hotel'."""
    if not state.get("catalogue") or state.get("step") != "program":
        return None
    from app.services.card_service import catalogue_label
    for key in fees.load_data()["programs"]:
        if fees.program_level(key) == state.get("level") and catalogue_label(key).casefold() == message.strip().casefold():
            _MESSAGE.set(message)
            return _ask_aspect(key, dict(state), lead="", overview=True, include_prices=include_prices)
    return None


_AREA_FILLER = frozenset("""the a an in of and or i we want like would prefer am interested to see show me courses course
programmes programme programs program branches branch options field area side stream please pls only ones for yes ok okay
b tech btech""".split())


def catalogue_area(message: str, state: dict) -> dict | None:
    """"Engineering" after the programme list: the programmes of that area, as choices. The areas and their names are
    the headings of the list itself, so a new area works without a change here. None for anything else."""
    if state.get("step") not in ("program", "explore_level") or state.get("intent") not in (None, "explore"):
        return None
    if state.get("step") == "program" and not state.get("catalogue"):
        return None
    from app.services.card_service import build_programme_catalogue_card
    said = [w.rstrip("s") for w in re.findall(r"[a-z]+", (message or "").lower())]
    wanted = {w for w in said if w not in _AREA_FILLER and w + "s" not in _AREA_FILLER}
    if not wanted and not re.search(r"\bb\.?\s*tech\b", message or "", re.I) or len(said) > 9 or "?" in (message or ""):
        return None
    for level in (state.get("level"),) if state.get("level") else ("ug", "pg"):
        groups = build_programme_catalogue_card(level)["groups"]
        for group in groups:
            heading = {w.rstrip("s") for w in re.findall(r"[a-z]+", group["label"].lower())}
            names = [p["label"] for p in group["programs"]]
            if (wanted <= heading if wanted else {"b", "tech"} <= heading) and len(names) > 1:
                area = re.sub(r"\s*\(.*?\)", "", group["label"])
                area = area if area.isupper() else area.lower()
                text = f"SRU has **{len(names)} {area} programmes** at {level.upper()} level. Which one would you like to look at?"
                card = {"type": "counsellor_choice", "step_label": group["label"], "title": group["label"],
                        "options": [{"key": p["key"], "label": p["label"]} for p in group["programs"]]}
                return _ask(text, [], {**state, **catalogue_state(level)}, cards=[card])
    return None


def catalogue_state(level: str) -> dict:
    """The dialogue state after the programme list (the programme_catalogue card) is shown, by this module or by the
    model's show_programmes tool. The list asked "which programme?", so a reply that names one is read as a pick from
    it - typed "Cse" gets the same answer as tapping B.Tech CSE, not an admissions push (Dec 2026 widget chat). The
    question waits for the next reply only: a model-first turn about something else closes it (agent.py)."""
    return {"level": level, "step": "program", "intent": "explore", "catalogue": True}


# ------------------------------------------------------------------------------------------- decide()
def decide(message: str, conv_state: dict, profile: dict, name: str | None = None, *, include_prices: bool = True) -> dict | None:
    """See _decide. Topics already asked about in this conversation are remembered across every step (several
    steps return a fresh state), so a topic question is never asked twice."""
    _MESSAGE.set(message or "")
    if _CAN_JOIN.match(message or ""):
        state = dict(conv_state.get("dialogue") or {})
        state.pop("step", None)
        key = state.get("program") or conv_state.get("active_program")
        lead = "Yes, you can! SR University admits students who meet each programme's eligibility. "
        if key in fees.load_data()["programs"]:
            return _ask_goal(key, state, name_first=lead)
        state.update(step="program", intent="join")
        return _ask(lead + "Would you like to check your eligibility for a programme, or see how to apply?",
                    ["Check my eligibility", "How do I apply?", "Programmes offered"], state)
    result = _decide(message, conv_state, profile, name, include_prices=include_prices)
    asked = (conv_state.get("dialogue") or {}).get("asked_topics")
    if result and asked and result.get("state") is not None:
        merged = list(dict.fromkeys(list(asked) + list(result["state"].get("asked_topics") or [])))[-8:]
        result["state"] = {**result["state"], "asked_topics": merged}
    return result


def _decide(message: str, conv_state: dict, profile: dict, name: str | None = None, *, include_prices: bool = True) -> dict | None:
    """What to do with this message before any other route. None = not handled (state unchanged).
    Otherwise a dict with kind 'reply' (send text + chips), 'rewrite' (continue with a more specific
    message) or 'pass' (continue as is), plus the new dialogue state."""
    from app.services.decomposition_service import _is_compound_query
    # A multi-question message is not taken over by a topic menu, but an answer to our own pending question
    # ("Which branch?" -> "CSE and AIML") is still read as that answer.
    if _is_compound_query(message) and not (conv_state.get("dialogue") or {}).get("step"):
        return None
    # A question about SRU's cut-offs / closing ranks is a fact question, not the start of the eligibility steps.
    if re.search(r"\bclosing\s+(?:rank|cut)|\bcut[- ]?off\s+ranks?\b|\blast\s+year'?s?\s+(?:closing|cut[- ]?off|ranks?)\b",
                 message or "", re.I) and not (conv_state.get("dialogue") or {}).get("step"):
        return None
    # ICAR questions and "which agriculture courses?" are answered by the model with their notes
    # (response_builder), not taken over by the programme menu (12 Dec 2026 chats).
    if not (conv_state.get("dialogue") or {}).get("step"):
        from .lingo.normalize import mentions_icar
        from .response_builder import is_agriculture_family_question
        if mentions_icar(message) or is_agriculture_family_question(message):
            return None
    original = dict(conv_state.get("dialogue") or {})
    state = dict(original)
    step = state.get("step")
    low = _norm(message)
    program_now = _program_in(message)
    level_now = fees.said_study_level(message)
    if level_now and not program_now:
        if state.get("program") and fees.program_level(state.get("program")) != level_now:
            state = {
                **({"asked_topics": state["asked_topics"]} if state.get("asked_topics") else {}),
                "level": level_now,
            }
            step = None
        else:
            state["level"] = level_now

    # ---- 1. An answer to our own last question -------------------------------------------------------
    if step:
        if step in ("goal", "board", "stage", "marks", "total", "form", "stream") and program_now and program_now != state.get("program") \
                and not _broad_fee(message):
            # The student changed the programme midway: switch, keep the marks already given, redo the check.
            state.update(program=program_now, eligibility=None)
            p = short_name(program_now)
            if state.get("goal") == "eligibility" or step in ("board", "stage", "marks", "total", "form", "stream"):
                out = _eligibility_step(program_now, message, state, profile, first_time=True)
                out["text"] = f"Got it, switching to **{p}**. " + out["text"]
                return out
            return _ask_goal(program_now, state, name_first=f"Got it, switching to {p}. ")
        if is_incomplete(message):
            return _incomplete_reply(state, conv_state)
        if _SKIP_WORDS.match(low) and len(low.split()) <= 3:
            return {"kind": "reply", "text": "No problem! What else would you like to know about SR University?",
                    "chips": ["Explore programmes", "Hostel", "Placements", "Scholarships"], "state": {}}
        if step == "topic_aspect" and state.get("goal") == "fees" and re.search(r"\b(?:course|tuition|programme|program|college)\b", low):
            return _ask_program("explore", {**state, "goal": "fees"}, name)
        if step == "topic_aspect":
            topic = TOPICS.get(state.get("topic") or "")
            opt = _pick(message, topic["aspects"], state.get("topic")) if topic else None
            if opt:
                special = _resolve_special(opt[2], state, profile, message)
                if special:
                    return special
                return _rewrite(opt[2], {"program": state.get("program")} if state.get("program") else {})
        elif step == "program_aspect":
            key = state.get("program")
            if (key and not program_now and _JOIN.search(message or "") and not _ELIGIBILITY_Q.search(message or "")
                    and not _read_marks(message, state)):
                # "I'm interested in joining" right after a programme's overview means that programme (15 Dec).
                return _ask_goal(key, state, name_first=f"It's great that you're interested in joining "
                                                        f"{short_name(key)}! ")
            opt = _pick(message, PROGRAM_ASPECTS, "")
            if key and opt:
                special = _resolve_special(opt[2], state, profile, message)
                if special:
                    return special
                return _rewrite(opt[2].format(p=fees.clean_program_name(key)), {"program": key},
                                {"program_interest": key})
        elif step == "program":
            if program_now:
                goal = state.get("goal") or _goal_in(message)
                if goal:
                    state.pop("catalogue", None)
                    return _goal_reply(goal, program_now, message, state, profile)
                if state.get("intent") == "join":
                    return _ask_goal(program_now, state)
                if state.get("catalogue"):
                    # picked from the programme list: its key facts, then what to explore next
                    return _ask_aspect(program_now, state, lead="", overview=True, include_prices=include_prices)
                return _ask_aspect(program_now, state, lead="Got it. ")
            if _generic_btech(message):
                return _ask_branch(state.get("intent") or "join", state)
        elif step == "branch":
            if program_now:
                goal = state.get("goal") or _goal_in(message)
                if goal:
                    return _goal_reply(goal, program_now, message, state, profile)
                if state.get("intent") == "join":
                    return _ask_goal(program_now, state)
                return _ask_aspect(program_now, state, lead="Got it. ")
        elif step == "goal":
            key = state.get("program")
            goal = next((g for g, pat in _GOALS if re.search(pat, low)), None)
            if key and goal:
                return _goal_reply(goal, key, message, state, profile)
        elif step in ("board", "stage", "marks", "total", "form"):
            key = state.get("program")
            said = fee_intake.parse_details(message)
            marks = _read_marks(message, state)
            if key and (
                (step == "board" and (said.get("board_key") or marks.get("percent") is not None or marks.get("raw_only") is not None))
                or (step == "stage" and (said.get("academic_stage") or marks.get("percent") is not None or marks.get("raw_only") is not None))
                or (step in ("marks", "total", "form") and (
                    marks.get("percent") is not None
                    or marks.get("raw_only") is not None
                    or fee_intake._bare_number(message) is not None
                    or fee_intake._marks_problem(
                        message, said, fee_intake._bare_number(message),
                        {"board_key": state.get("board_key"), "academic_stage": state.get("academic_stage") or "completed"},
                        "marks",
                    ) is not None
                ))
            ):
                return _eligibility_step(key, message, state, profile, first_time=False)
        elif step == "stream":
            key, marks = state.get("program"), state.get("marks")
            stream = eligibility.parse_stream(message)
            if key and marks and stream:
                return _verdict_reply(key, marks, stream, state)
        elif step == "explore_level":
            level = _parse_explore_level(message, allow_numeric=True)
            if level:
                return _explore_level_reply(level, state)
        elif step == "interest":
            if program_now:
                return _ask_aspect(program_now, state)
            if _generic_btech(message):
                return _ask_branch("explore", state)
            if re.fullmatch(r"admissions?", _strip_filler(low)):
                return _ask_topic("admissions", state)
            if re.fullmatch(r"(?:a\s+)?(?:particular\s+)?(?:programmes?|programs?|courses?|degrees?)", low):
                return _ask_program("explore", state)
            if re.search(r"admission|join|apply|eligib", low):
                return _ask_program("join", state)
            topic = _broad_topic(message) or next((n for n, t in TOPICS.items() if re.search(rf"\b(?:{t['words']})\b", low)), None)
            if topic:
                return _ask_topic(topic, state)

        # Not an answer to our question: drop the question (keep the programme being discussed) and treat
        # the message as a new question below.
        state = {"program": state.get("program")} if state.get("program") else {}

    # ---- 2. Admission intent and vague interest ------------------------------------------------------
    from . import intents
    if re.match(r"\s*(?:school\s+of|astra\s+school)\b", low):
        # A tap on the school card ("School of Engineering"): the course browser continues it.
        return {"kind": "pass", "state": state} if state != original else None
    if intents.is_branch_guidance_query(message):
        # "850 marks, planning to join B.Tech, which branch?" is a specific request: branch guidance answers it.
        return {"kind": "pass", "state": state} if state != original else None

    if asks_programme_count(message):
        # "how many courses / branches?" in any language: the exact count, then UG or PG (or that level's list)
        level = _parse_explore_level(message)
        if level:
            return _explore_level_reply(level, state)
        return _ask_explore_level(state, name, branches=bool(_BRANCH_WORD.search(message or "")))

    if is_incomplete(message):
        return _incomplete_reply(state, conv_state)

    if (_EXPLORE_PROGRAMS.search(message or "") and not _EXPLORE_FAMILY_WORDS.search(message or "")
            and not _FEE_WORD.search(message or "") and not _ELIGIBILITY_Q.search(message or "")
            and not _JOIN.search(message or "")
            and not re.search(r"\bprograms\s+and\s+courses\s+available\b", message or "", re.I)):
        direct_level = _parse_explore_level(message)
        if direct_level:
            return _explore_level_reply(direct_level, state)
        return _ask_explore_level(state, name)
    if _DIRECT_LEVEL_VIEW.match(message or ""):
        direct_level = _parse_explore_level(message)
        if direct_level:
            return _explore_level_reply(direct_level, state)

    if _RESULTS.search(message or "") and not re.search(r"\d", message or ""):
        key = state.get("program")
        name_bit = f", {name}" if name else ""
        for_p = f" for {short_name(key)}" if key else ""
        if key:
            state.update(step="marks", goal="eligibility", intent="join")
        return _ask(f"That's great{name_bit}! How did you do? Share your marks (with the total), rank or percentile, "
                    f"and I can check your eligibility and scholarship{for_p}.", [], state)

    if _broad_fee(message):
        state["goal"] = "fees"
        if state.get("program"):
            key = state["program"]
            return _rewrite(f"{fees.clean_program_name(key)} fees", {"program": key}, {"program_interest": key})
        if conv_state.get("active_topic") in ("hostel", "transport") and not level_now:
            # The conversation is about the hostel / transport: "what is the fee?" means that fee.
            topic = conv_state["active_topic"]
            fee_aspect = next(a for a in TOPICS[topic]["aspects"] if "fee" in a[0].lower())
            return _rewrite(fee_aspect[2], {k: v for k, v in state.items() if k != "goal"})
        if _DEGREE_WORDS.search(message or "") and level_now != "pg":
            return _ask_branch("explore", state)
        return _ask_program("explore", state, name)

    if _INTEREST_ONLY.match(message or ""):
        state.update(step="interest", intent="explore")
        return _ask("That's great! What are you interested in exploring at SR University: admissions, a particular "
                    "programme, scholarships, campus life, or something else?",
                    ["Admissions", "Programmes", "Scholarships", "Campus life"], state)

    wants_join = bool(_JOIN.search(message or ""))
    asks_eligibility = bool(_ELIGIBILITY_Q.search(message or ""))
    asks_process = bool(_PROCESS_Q.search(message or ""))
    if asks_process:
        key = program_now or state.get("program")
        return _resolve_special("__journey_process__", {**state, "program": key} if key else state, profile, message)

    if wants_join or asks_eligibility:
        prof_prog = profile.get("program_interest")
        if level_now and prof_prog and fees.program_level(prof_prog) != level_now:
            prof_prog = None
        key = program_now or ((state.get("program") or prof_prog) if asks_eligibility else None)
        if key and key not in fees.load_data()["programs"]:
            key = None
        marks = _read_marks(message, state)
        if key:
            if asks_eligibility or marks:
                state.update(intent="join", goal="eligibility")
                return _eligibility_step(key, message, state, profile, first_time=True)
            return _ask_goal(key, state)
        if _generic_btech(message):
            state.update(goal="eligibility" if (asks_eligibility or marks) else None)
            return _ask_branch("join", state)
        if not asks_eligibility:
            state.update(goal=None)
            return _ask_program("join", state, name)
        min_check_level = level_now or "ug"
        if marks.get("percent") is not None and marks["percent"] < eligibility.lowest_minimum_any_program(min_check_level):
            # Below the lowest minimum of every programme: say so now, whatever the programme.
            known = {"percent": marks["percent"], "raw_marks": marks.get("raw"), "max_marks": marks.get("max")}
            out = fee_intake.format_ineligible_response(known, {})
            return {"kind": "reply", "text": out["text"], "chips": ["Talk to an admissions counsellor"],
                    "state": {}, "eligible": False}
        state.update(goal="eligibility" if asks_eligibility else None)
        if asks_eligibility and not wants_join:
            # "What is the eligibility criteria?": the overview from the data, then which programme.
            state.update(step="program", intent="join", goal="eligibility")
            eff_pct = fees.pg_degree_percent(profile) if level_now == "pg" else profile.get("percent")
            prog_chips = ["MBA", "MCA", "M.Tech", "M.Sc"] if level_now == "pg" else ["B.Tech CSE", "BBA", "MBA", "B.Sc Agriculture"]
            if eff_pct is not None:
                # Marks already given: do not ask again, only the programme is missing.
                pct = eligibility.show_percent(float(eff_pct))
                return _ask(f"I have your marks (**{pct}**). Admission eligibility depends on the programme, because "
                            f"the minimum marks differ between programmes. Which programme are you interested in?",
                            prog_chips, state)
            return _ask(eligibility.overview_text() + "\n\nWhich programme are you interested in? Share your marks and "
                        "I'll check your eligibility for it.", prog_chips, state)
        return _ask_program("join", state)

    # ---- 3. Broad topic / programme ------------------------------------------------------------------
    this_ref = re.search(r"\bthis\s+(?:branch|course|programme|program)\b", low)
    topic = _broad_topic(re.sub(r"\bthis\s+(?:branch|course|programme|program)\b", " ", low)) if this_ref else _broad_topic(message)
    if this_ref and not state.get("program") and topic in ("placements", "faculty", "labs"):
        return _ask_program("explore", state)
    # Right after a fee answer, "what about hostel?" / "and transport?" means that topic's fee.
    follow_up = re.search(r"\b(?:what|how)\s+about\b|^\s*(?:and|plus|also)\b|\bwith\b", low)
    if topic and follow_up and conv_state.get("active_topic") in ("fee", "scholarship", "hostel_fee", "fees"):
        fee_aspect = next((a for a in TOPICS[topic]["aspects"] if "fee" in a[0].lower()), None)
        if fee_aspect:
            return _rewrite(fee_aspect[2], state)
    if topic == "placements" and state.get("program"):
        key = state["program"]
        return _rewrite(f"What are the placements for {fees.clean_program_name(key)}?", {"program": key})
    # Inside an admission journey, a scholarship question is about the chosen programme: estimate it with the
    # details already collected (only missing ones are asked). Special-category questions keep their route.
    if state.get("program") and not topic and re.search(r"\bscholarships?\b", low) and not program_now \
            and not re.search(r"\b(?:special|categor|concession|sports|defen[cs]e|orphan|single\s+parent|girl|"
                              r"disab|ncc|calculat)\w*", low):
        key = state["program"]
        return _rewrite(f"Calculate my scholarship for {fees.clean_program_name(key)}", {"program": key},
                        {"program_interest": key})
    if topic == "scholarships" and state.get("program"):
        key = state["program"]
        return _rewrite(f"Calculate my scholarship for {fees.clean_program_name(key)}", {"program": key},
                        {"program_interest": key})
    if topic in ("faculty", "labs") and state.get("program"):
        key = state["program"]
        aspect = "Faculty" if topic == "faculty" else "Labs"
        target = next(a[2] for a in PROGRAM_ASPECTS if a[0] == aspect)
        return _rewrite(target.format(p=fees.clean_program_name(key)), {"program": key})
    if topic:
        return _ask_topic(topic, state)

    key, generic = _broad_program(message)
    if key:
        return _ask_aspect(key, state, include_prices=include_prices)
    if generic:
        return _ask_branch("explore", state)

    # ---- 4. Short follow-up about the programme already being discussed ("fees", "curriculum") -------
    if state.get("program") and not program_now and _ASPECT_ONLY.fullmatch(_strip_filler(low) or "-"):
        opt = _pick(message, PROGRAM_ASPECTS)
        if opt and not opt[2].startswith("__"):
            key = state["program"]
            return _rewrite(opt[2].format(p=fees.clean_program_name(key)), {"program": key})
        if opt:
            special = _resolve_special(opt[2], dict(state), profile, message)
            if special:
                return special

    if program_now and program_now != state.get("program"):
        # A specific question about a programme: remember it as the conversation's programme.
        return {"kind": "pass", "state": {"program": program_now}}
    if state != original:
        return {"kind": "pass", "state": state}
    return None
