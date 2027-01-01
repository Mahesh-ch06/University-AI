"""Follow-up suggestion chips for the agent: about what the student just asked, not generic.

The topic comes first from the tool that answered (a fee calculation, a faculty search ...), then
from whole words in the student's message. The answer text is NOT used to pick the topic: most
answers end with an offer such as "shall I calculate your fee?", which used to turn every chip
row into fee chips. Every chip is a question SRU Buddy can answer, and a chip that repeats what
the student just asked is dropped.
"""
import re

from . import fees

# (topic, pattern on the student's message), checked in order; the first match wins.
_TOPICS = [
    ("tour_choice", r"\b(?:campus\s+tour|college\s+tour|walkthrough|see\s+the\s+campus)\b"),
    ("visit", r"\b(?:visit|visiting|come\s+to\s+(?:the\s+)?campus)\b"),
    ("faculty", r"\b(?:faculty|faculties|professors?|lecturers?|teachers?|hod|dean|deans|head\s+of)\b"),
    ("next_gen", r"\b(?:next[\s-]?gen|ai\s+(?:&|and)\s+robotics|quantum\s+ai|precision\s+agric\w*|robotics\s+(?:&|and)\s+automation)\b"),
    ("concessions", r"\b(?:concessions?|sibling|defen[cs]e|single\s+parent|orphan|sports\s+quota|girl\s+child|"
                    r"special\s+category)\b"),
    ("transport", r"\b(?:bus|buses|transport|transportation|commute|route|routes)\b"),
    ("hostel", r"\b(?:hostels?|mess|warden|curfew|in-?time|room\s+(?:type|sharing)|ac\s+room|non-?ac)\b"),
    ("compare", r"\b(?:vs|versus|compare|comparison|difference\s+between|better\s+than)\b"),
    ("career_guidance", r"\b(?:confused|not\s+sure|don'?t\s+know|what\s+(?:to|should\s+i)\s+study|which\s+(?:course|branch|stream)|options?\s+after\s+(?:mpc|bipc|inter|12th)|career\s+options?|suggest\s+a\s+course|what\s+clicks)\b"),
    ("affordability", r"\b(?:can'?t\s+(?:afford|pay)|cannot\s+(?:afford|pay)|too\s+expensive|costly|pricey|budget|"
                      r"financial\s+(?:problem|issue|help|aid|crisis)|loan|emi|discount|reduce\s+fee)\b"),
    ("scholarship", r"\b(?:scholarships?|waiver|merit)\b"),
    ("fee", r"\b(?:fee|fees|fess|tuition|cost|how\s+much|per\s+sem\w*)\b"),
    ("eligibility", r"\b(?:eligib\w*|cut-?off|minimum\s+marks|can\s+i\s+(?:join|get|apply))\b"),
    ("apply", r"\b(?:apply|application|admission\s+process|how\s+to\s+join|last\s+date|deadline|counselling)\b"),
    ("documents", r"\b(?:documents?|certificates?|tc|marksheet)\b"),
    ("placements", r"\b(?:placements?|package|lpa|ctc|recruiters?|jobs?|internships?|salary|career)\b"),
    ("international", r"\b(?:international|abroad|foreign|2\s*\+\s*2|exchange|overseas)\b"),
    ("research", r"\b(?:research|patents?|startups?|srix|nest|incubat\w*|innovation)\b"),
    ("academics", r"\b(?:attendance|detention|exams?|grading|cgpa|gpa|credits?|minors?|honou?rs|syllabus|"
                  r"curriculum|subjects?)\b"),
    ("about", r"\b(?:rank|ranking|rankings|nirf|naac|nba|accredit\w*|ugc|why\s+sru|why\s+choose|about\s+sru|"
              r"reputation|good\s+university|is\s+sru\s+good|recogni[sz]ed|valid)\b"),
    ("parent_concern", r"\b(?:my\s+(?:son|daughter|child|ward|kid)|(?:my\s+)?parents?|guardian|ragging)\b"),
    ("campus", r"\b(?:campus|library|labs?|sports|gym|wifi|facilities|infrastructure|canteen)\b"),
    ("programs", r"\b(?:courses?|programmes?|programs?|branches?|speciali[sz]ations?|b\.?\s?tech|m\.?\s?tech|"
                 r"mba|bba|mca|bca|b\.?\s?com|b\.?\s?des|ph\.?\s?d|agriculture|"
                 r"ug|pg|under\s*-?\s*grad\w*|post\s*-?\s*grad\w*|bachelor(?:'?s)?|master(?:'?s)?)\b"),
    ("interest_hint", r"\b(?:biolog\w*|biotech\w*|medical|pharma\w*|health\w*|agri\w*|farming|food\s+tech|"
                      r"coding|programming|software|data\s+science|cyber|vlsi|embedded|iot|robotics|mechanical|ev\b|"
                      r"civil|business|management|finance|marketing|commerce|accounting|design|ui\s*/?\s*ux|"
                      r"hospitality|startup|exploring|thinking\s+about)\b"),
]
_TOOL_TOPIC = {"calculate_fee": "fee_personal", "share_fee_estimate": "fee_personal",
               "check_eligibility": "eligibility", "get_program_info": "programs", "compare_programs": "compare",
               "get_special_concessions": "concessions", "find_faculty": "faculty",
               "request_counsellor_callback": "after_request", "request_campus_visit_callback": "after_request",
               "get_university_videos": "virtual_tour"}


def _short_program(profile: dict, active_level: str | None = None) -> str | None:
    key = fees.find_program(str((profile or {}).get("program_interest") or ""))
    if not key:
        return None
    if active_level and fees.program_level(key) != active_level:
        return None
    return fees.load_data()["programs"][key]["name"].split(" (")[0]


def _short_dept(name: str) -> str:
    return (name.replace("Computer Science & Artificial Intelligence", "CSE & AI")
            .replace("Electronics & Communication Engineering", "ECE")
            .replace("Electrical & Electronics Engineering", "EEE").replace(" Engineering", "")
            .replace("Astra School of Business", "the business school").replace("School of ", ""))


def _domain_hint_chips(message: str, lvl: str | None) -> list[str]:
    """Build strictly relevant follow-up chips from an implicit domain hint without assuming unrelated courses or unasked fees."""
    low = (message or "").lower()
    if re.search(r"\b(?:biolog\w*|biotech\w*|medical|pharma\w*|health\w*|agri\w*|farming|food\s+tech|bipc|pcb)\b", low):
        return (["M.Sc Agronomy & Sciences", "MBA Agri Business", "PG eligibility check", "Talk to a counsellor"]
                if lvl == "pg" else
                ["B.Tech Biotechnology details", "B.Sc Agriculture details", "Programmes for BiPC", "Check my eligibility"])
    if re.search(r"\b(?:design|creative|ui\s*/?\s*ux|animation|fashion|architecture)\b", low):
        return ["B.Des programme details", "B.Des eligibility criteria", "How do I apply for 2027-28?", "Plan a campus visit"]
    if re.search(r"\b(?:business|management|finance|marketing|commerce|accounting|hr|bank\w*|law)\b", low):
        return (["MBA eligibility & admission", "MBA Agri Business details", "PG eligibility check", "How do I apply for 2027-28?"]
                if lvl == "pg" else
                ["BBA programme details", "B.Com details", "Check my eligibility", "How do I apply for 2027-28?"])
    if re.search(r"\b(?:coding|programming|software|data\s+science|cyber|ai|artificial\s+intelligence|computing)\b", low):
        return (["M.Tech specialisations", "MCA eligibility & admission", "M.Sc Computer Science", "How do I apply for 2027-28?"]
                if lvl == "pg" else
                ["B.Tech CSE tracks", "B.Tech AI & Robotics", "BCA (Hons.) & B.Sc CS", "Check my eligibility"])
    if re.search(r"\b(?:robotics|vlsi|embedded|iot|electronics|electrical|ev\b|mechanical|civil|construction)\b", low):
        return (["M.Tech specialisations", "PG eligibility check", "Placements & research", "How do I apply for 2027-28?"]
                if lvl == "pg" else
                ["B.Tech ECE & VLSI", "B.Tech Core (Mech/Civil/EEE)", "B.Tech AI & Robotics", "Check my eligibility"])
    return (["MBA eligibility & admission", "M.Tech specialisations", "MCA eligibility & admission", "Talk to a counsellor"]
            if lvl == "pg" else
            ["Explore UG programmes", "Check my eligibility", "Placements at SRU", "Talk to a counsellor"])


def _chips(topic: str, program: str | None, department: str | None, message: str = "",
           level: str | None = None) -> list[str]:
    lvl = fees.said_study_level(message) or level or (fees.program_level(program) if program else None)
    if not program and lvl == "pg":
        p = "MBA"
        mine = "my PG course"
    else:
        p = program
        mine = program or "my course"
    low = (message or "").lower()

    if topic == "loans":   # docs/94: the next financial questions, never counselling or a visit
        from .education_loans import chips as loan_chips
        return loan_chips(message)

    if topic == "hostel":
        if re.search(r"\b(?:fee|fees|cost|price|how\s+much|rent|pay)\b", low):
            return ["AC vs Non-AC room fees", "Mess charges", "Double-sharing availability", "Hostel fee payment details"]
        if re.search(r"\b(?:mess|food|dining|meal|eating)\b", low):
            return ["Does fee include mess?", "Mess timings & food", "AC vs Non-AC room fees", "Hostel in-time rules"]
        return ["AC vs Non-AC room fees", "Mess & dining facilities", "Hostel in-time rules", "Hostel room sharing options"]

    if topic == "placements":
        if re.search(r"\b(?:guarantee|guaranteed|98%|100%|sure)\b", low):
            return ["Placement assistance policy", "Top recruiters & packages", "Average package by branch", "Internship training"]
        return ["Top recruiters & packages", "Average package by branch", "Placement training and internships", "Placement assistance policy"]

    pg_unselected = lvl == "pg" and not program
    table = {
        "fee_personal": ["Special category concessions", f"Add hostel to my {mine} fee",
                         "📋 Prepare my full fee chart", f"Eligibility for {p}" if p else "Check my eligibility",
                         "How do I apply for 2027-28?"],
        "fee": (["Calculate PG scholarship", "MBA fees", "M.Tech fees", "Hostel fees"]
                if pg_unselected else
                (["Scholarship for my marks", "Special category concessions", "Hostel fees", "How do I apply for 2027-28?"]
                 if p else
                 ["Calculate scholarship for my marks", "Explore UG programmes", "Special category concessions",
                  "How do I apply for 2027-28?"])),
        "scholarship": (["Calculate PG scholarship", "Special category concessions",
                         "Do I keep my scholarship every year?", "MBA fee after scholarship"]
                        if pg_unselected else
                        ["Scholarship for my marks", "Special category concessions",
                         "Do I keep my scholarship every year?",
                         f"{p} fee after scholarship" if p else "Calculate my fee"]),
        "concessions": ["Calculate my fee with scholarship", "Documents for a concession", "How do I apply for 2027-28?",
                        "Talk to a counsellor"],
        "next_gen": ["Fee for AI & Robotics", "B.Tech CSE fee structure", "Calculate my scholarship", "How do I apply for 2027-28?"],
        "eligibility": (["MBA eligibility", "M.Tech eligibility", "MCA eligibility", "How do I apply for 2027-28?"]
                        if pg_unselected else
                        ([f"How to apply for {p}", "Documents needed for admission",
                          f"{p} placements & recruiters", "Talk to a counsellor"] if p else _domain_hint_chips(message, lvl))),
        "programs": (["MBA eligibility & admission", "M.Tech specialisations", "MCA eligibility & admission", "M.Sc programmes"]
                     if pg_unselected else
                     ([f"{p} eligibility & admission", f"How to apply for {p}", f"Who teaches {p}?",
                       f"{p} placements & recruiters"]
                      if p else _domain_hint_chips(message, lvl))),
        "compare": (
            ["Scholarship for my marks", "Placement record by branch", "Faculty in each department", "How do I apply for 2027-28?"]
            if re.search(r"\b(?:fee|fees|cost|tuition|scholarship|cheap)\b", low) else
            ["Check my eligibility", "How do I apply for 2027-28?", "Placement record by branch", "Talk to a counsellor"]
        ),
        "career_guidance": ["I like computers", "I like building things", "People and numbers", "Still not sure"],
        "interest_hint": _domain_hint_chips(message, lvl),
        "affordability": ["Calculate scholarship for my marks", "Check special concessions",
                          "Education loan options", "Talk to a counsellor"],
        "parent_concern": ["Curfew & biometric security", "Total course cost", "Placements & career support",
                           "Talk to a counsellor"],
        "faculty": ([f"Faculty research areas in {_short_dept(department)}",
                     f"Placements for {p}" if p else "Research centres at SRU",
                     "Heads of all departments",
                     "Deans of all schools"] if department else
                    ["Heads of all departments", "Deans of all schools", "Faculty working on AI",
                     "Research centres at SRU"]),
        "placements": ["Top recruiters & packages", "Average package by branch", "Placement training and internships",
                       "Placement assistance policy"],
        "hostel": ["AC vs Non-AC room fees", "Mess & dining facilities", "Hostel in-time rules", "Hostel room sharing options"],
        "transport": ["Bus routes and stops", "Transport fee", "Hostel options", "How to reach the campus"],
        "tour_choice": ["🎥 Virtual Tour (Videos & Info)", "🏛️ In-Person Campus Visit"],
        "virtual_tour": ["🏛️ In-Person Campus Visit", "Hostel details", "Why choose SRU?"],
        "visit": ["Ask counsellor to call me", "How to reach the campus", "🎥 Virtual Tour (Videos & Info)", "Hostel details"],
        "apply": ["Documents needed for admission", "Scholarship for my marks", "Education loan options", "Talk to a counsellor"],
        "documents": ["How do I apply for 2027-28?", "Scholarship for my marks", "Talk to a counsellor"],
        "about": ["Placement record", "Faculty and research", "International partnerships", "Scholarship for my marks"],
        "international": ["2+2 study abroad programme", "Scholarships for international students", "Placement record",
                          "How do I apply for 2027-28?"],
        "research": ["SRiX startup incubator", "Research centres at SRU", "Faculty research areas", "Placement record"],
        "academics": ["Attendance rule", "Exams and grading", "Minors and honours", "Placement record"],
        "campus": ["🎥 Virtual Tour (Videos & Info)", "🏛️ In-Person Campus Visit", "Sports facilities", "Hostel details"],
        "after_request": ["Scholarship for my marks", "Documents needed for admission", "How to reach the campus",
                          "Hostel details"],
        "default": (["Explore PG programmes", "M.Tech specialisations", "PG eligibility check", "Talk to a counsellor"]
                    if lvl == "pg" else
                    [f"Eligibility for {p}" if p else "Check my eligibility",
                     f"Apply for {p}" if p else "Explore UG programmes",
                     "Placements at SRU", "Talk to a counsellor"]),
    }
    return table.get(topic, table["default"])


_STOP = set("the a an of for to and or my is are what how do i me in on at with about sru tell can".split())


def _overlaps(chip: str, message: str) -> bool:
    """Would this chip just repeat the student's own question?"""
    words = [w for w in re.findall(r"[a-z0-9+]+", chip.lower()) if w not in _STOP and len(w) > 2]
    if not words:
        return False
    msg = set(re.findall(r"[a-z0-9+]+", message.lower()))
    return sum(1 for w in words if w in msg) / len(words) >= 0.5


# Parts of a programme's name that are not a programme by themselves ("B.Tech", "Hons", "& Engineering").
_PROGRAMME_WORDS = (r"b\.?tech|m\.?tech|b\.?sc|m\.?sc|b\.?e|hons\.?|\(hons\.?\)|ug|pg|engineering|science|"
                    r"computer|&|and|with|specialisation|specialization|cse|ece|eee|aiml|ai|ml|ds")
_PROGRAMME_FOLLOW_UP_TOPICS = {"fee", "fee_personal", "scholarship", "eligibility", "concessions", "placements",
                               "faculty", "hostel", "transport"}
# Words a reply can carry around a programme name without asking anything new ("sorry, I meant BBA").
_FOLLOW_UP_FILLER = {"sorry", "it", "i", "meant", "mean", "for", "what", "about", "how", "and", "ok", "okay", "oh", "actually",
                     "no", "not", "the", "a", "in", "of", "its", "it's", "is", "then", "instead", "please", "pls",
                     "plz", "one", "course", "programme", "program", "degree", "branch", "also", "same", "sir", "madam"}
# "I am asking about CSE only" narrows the last question to one programme (docs/130, SB-12). "Is CSE the only branch?" asks.
_NARROWING = {"am", "i'm", "im", "asking", "asked", "talking", "only", "just", "specifically"}


# "What is IEP?" asks what the programme is. "What is it for CSE?" goes on with the last question.
_ASKS_WHAT_IT_IS = re.compile(r"\bwhat(?:\s+(?:is|are)|['’]?s)\s+(?!(?:it|its|this|that|they|for|about|in|of|the\s+same)\b)", re.I)


def _only_names_a_programme(message: str) -> bool:
    """True when the message names a programme and says nothing else of its own: a reply that changes the programme
    of the question already being discussed, not a new question about the programme."""
    from . import fees
    msg = (message or "").strip()
    if not msg or len(msg.split()) > 8 or _ASKS_WHAT_IT_IS.search(msg) or not fees.find_program(msg):
        return False
    rest = []
    filler = _FOLLOW_UP_FILLER if re.match(r"(?:is|are|do|does|can|will)\b", msg, re.I) else _FOLLOW_UP_FILLER | _NARROWING
    for tok in re.findall(r"[a-z0-9.&'+]+", msg.lower().replace("’", "'")):
        tok = tok.strip(".")
        if not tok or tok in filler:
            continue
        if re.fullmatch(_PROGRAMME_WORDS, tok, re.IGNORECASE) or fees.find_program(tok):
            continue
        rest.append(tok)
    return not rest


def topic_of(message: str, tools_used: list | None = None, active_topic: str | None = None) -> str:
    for t in tools_used or []:
        name = t.get("name") if isinstance(t, dict) else t
        if name in _TOOL_TOPIC and (not isinstance(t, dict) or t.get("status") in ("ok", "saved", "calculated")):
            return _TOOL_TOPIC[name]
    low = (message or "").lower()
    if active_topic in _PROGRAMME_FOLLOW_UP_TOPICS and _only_names_a_programme(message):
        # "sorry I meant BBA" / "for agriculture" / "what about MBA?" during a fee (or placements...) question
        # changes the programme, not the question: the topic stays (Dec 2026: they were read as "programs" and got
        # programme videos under a fee answer)
        return active_topic
    if active_topic == "hostel" and re.search(r"\b(?:fee|fees|cost|how\s+much|charge|charges|rent|annual\s+fee)\b", low):
        if not re.search(r"\b(?:b\.?tech|m\.?tech|bba|mba|bca|mca|b\.?sc|course|branch|engineering|tuition)\b", low):
            return "hostel"
    clean_msg = re.sub(r"\b(?:no|without)\s+hostel\b", " ", message or "", flags=re.I)
    from .education_loans import is_loan_question
    if is_loan_question(message):
        return "loans"     # "loan for the hostel fee" is a loan question (docs/94)
    for topic, pattern in _TOPICS:
        if topic == "hostel" and re.search(r"\b(?:no\s+hostel|day\s*scholar|without\s+hostel)\b", low):
            continue
        if re.search(pattern, clean_msg, re.IGNORECASE):
            return topic
    if active_topic and active_topic in (
        "hostel", "placements", "fee", "scholarship", "programs", "faculty", "campus_visit", "transport", "concessions"
    ):
        return active_topic
    return "default"


FIXED_ADMISSION_CHIP = "💰 Fee & Scholarship Info"
FIXED_ADMISSION_ALT = "How do I apply for 2027-28?"
FIXED_UNIVERSITY_CHIP = "🏫 Why Choose SRU?"
FIXED_UNIVERSITY_ALT = "Plan a campus visit"


_ASKS_FOR_DETAIL = re.compile(
    r"\b(?:know|have|get|share|tell\s+me|give\s+me|provide|enter|type)\s+(?:me\s+)?(?:your|ur)\s+"
    r"(?:(?:full|first|good|mobile|phone|contact|whatsapp)\s+)?(?:name|number|phone|mobile|marks|percentage|"
    r"score|rank|e-?mail|board|school|city)\b", re.I)


def needs_yes_no(answer: str | None) -> bool:
    """Detect if the answer ends with a binary / confirmation question that invites Yes or No."""
    if not answer:
        return False
    text = answer.strip()
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    if not lines:
        return False
    last_line = lines[-1]
    
    if not last_line.endswith("?"):
        return False
        
    low = last_line.lower()
    
    # Exclude open-ended questions starting with question words
    if re.match(r"^(?:what|which|who|where|how|why|when)\b", low):
        return False
    # "Would you like to explore courses or check the fees?" offers a choice, not a yes / no: a "Yes" chip
    # would be meaningless there.
    question = re.split(r"(?<=[.!])\s+", last_line)[-1].lower()
    # The question itself may follow a greeting on the same line ("Hello! What would you like to know?").
    if re.match(r"^\W*(?:what|which|who|where|how|why|when)\b", question):
        return False
    if re.search(r"\bor\b", question):
        return False
    # "May I know your name?" / "Could you share your mobile number?" asks for a detail the student types:
    # "Yes" / "No" buttons can't answer it (15 Dec 2026).
    if _ASKS_FOR_DETAIL.search(question):
        return False

    # Check if it starts with or contains binary question stems
    binary_stems = [
        r"\b(?:would you like|would you want|do you want|shall i|should i|can i|may i)\b",
        r"\b(?:want me to|like me to|interested in|wish to)\b",
        r"\b(?:are you interested|do you have|have you)\b",
        r"\b(?:could i|shall we|can we)\b",
    ]
    for pattern in binary_stems:
        if re.search(pattern, low):
            return True
            
    return False


MAX_CHIPS = 4       # the final reply shows at most suggestion_policy.MAX_CHIPS of them


def ensure_fixed_chips(chips: list[str] | None = None, answer: str | None = None, message: str = "") -> list[str]:
    """The chips to show under an answer (v4.10.0: relevant ones only).

    * the answer ends with a yes/no question: "Yes" / "No";
    * otherwise the contextual chips given (without repeats), at most 4;
    * nothing is added to fill the row: no chips is better than unrelated ones. (Until v4.9 every row was
      padded with "Fee & Scholarship Info" and "Why Choose SRU?", which made most chips irrelevant.)
    """
    if needs_yes_no(answer):
        return ["Yes", "No"]   # the answer to the question just asked; nothing else to pick from
    result = []
    for c in chips or []:
        if c and c not in result:
            result.append(c)
    return result[:MAX_CHIPS]


_ACTIONABLE_YES_NO = re.compile(
    r"\b(?:calculate\s+(?:your|my)\s+(?:fee|scholarship)|check\s+(?:your|my)\s+eligibility|"
    r"know\s+(?:about\s+)?(?:the\s+)?(?:annual\s+)?(?:tuition\s+)?(?:fees?|fee\s+structure|scholarships?)|"
    r"add\s+(?:the\s+)?hostel\s+fee|prepare\s+your\s+complete\s+fee\s+chart|shall\s+i\s+show\s+you)\b",
    re.I,
)


def suggest(message: str, tools_used: list | None = None, profile: dict | None = None,
            department: str | None = None, limit: int = 4, history: list | None = None,
            active_topic: str | None = None, answer: str | None = None,
            active_level: str | None = None) -> list[str]:
    from . import intents

    lvl = fees.said_study_level(message) or active_level
    topic = topic_of(message, tools_used, active_topic=active_topic)
    if topic == "after_request":
        if needs_yes_no(answer) and _ACTIONABLE_YES_NO.search(answer or ""):
            return ["Yes", "No"]
        return []
    if topic == "default" and (intents.small_talk(message) or not (message or "").strip()):
        return []
    if topic not in ("fee_personal", "fee", "programs") and needs_yes_no(answer) and _ACTIONABLE_YES_NO.search(answer or ""):
        return ["Yes", "No"]

    prog_name = _short_program(profile or {}, active_level=lvl)
    chips = _chips(topic, prog_name, department, message=message, level=lvl)
    if topic == "career_guidance":
        return ensure_fixed_chips(chips, answer=None, message=message)   # the four interest options

    # Collect past questions from history to avoid repeating recent queries
    past_queries = set()
    for h in (history or [])[-4:]:
        if h.get("role") == "user":
            past_queries.add(h.get("text", "").lower())

    picked = []
    for c in chips:
        if _overlaps(c, message or ""):
            continue
        if any(_overlaps(c, pq) for pq in past_queries):
            continue
        picked.append(c)

    if not picked and not intents.small_talk(message):
        fallback_pool = _chips("default", prog_name, department, message=message, level=lvl)
        picked = [c for c in fallback_pool if not _overlaps(c, message or "")] or fallback_pool

    return ensure_fixed_chips(picked, answer=None, message=message)


