"""A short reply keeps the question it belongs to (docs/116).

"Which companies recruit from SRU?" then "CSE" asks which companies recruit CSE students. "CSE placements" then "and
ECE?" asks for ECE placements. A person at a desk hears it that way without thinking; this module is where Buddy does.

resolve() turns a reply that only names a course into the student's own question about that course, before any route,
card, look-up or fee check runs, so all of them see the same complete question. remember() keeps the last question that
has a different answer for each course. choice() reads "I want ECE" or "my sister wants ECE": a course the student is
looking at, with nothing asked yet.

The words of the question are the student's own. Nothing here holds an answer.
"""
from __future__ import annotations

import re
from functools import lru_cache

from . import comparisons, fees, wording

KEY = "open_question"

# Questions whose answer changes with the course, and the plain English form used when the student's own words cannot
# carry another course (they held marks or a rank).
_PER_COURSE = (
    (r"scholar\w*|scholorship\w*|concession\w*|స్కాలర్\S*|छात्रवृत्ति|स्कॉलरशिप", "What scholarship can I get for {c}?"),
    (r"fees?|tuition|costs?|price|charges?|ఫీజు\S*|ఫీస్|फीस|फ़ीस|शुल्क", "What are the fees for {c}?"),
    (r"eligib\w*|qualif\w*|criteria|cut\s*-?\s*offs?|అర్హత\S*|पात्रता", "Am I eligible for {c}?"),
    (r"place(?:ment|d)\w*|plac?ments?|recruit\w*|compan(?:y|ies)|packages?|salar(?:y|ies)|lpa|internships?|interns?|hir(?:e|es|ing)|"
     r"ప్లేస్\S*|కంపెనీ\S*|ప్యాకేజ్\S*|प्लेसमेंट\S*|कंपनी\S*|पैकेज", "What are the placements for {c}?"),
    (r"curricul\w*|syllab\w*|subjects?|semesters?|first\s+year|stud(?:y|ied)|learn|సిలబస్|సబ్జెక్ట\S*|सिलेबस|विषय", "What is the curriculum of {c}?"),
    (r"careers?|jobs?|roles?|scope|future|ఉద్యోగ\S*|नौकरी|करियर", "What are the career opportunities after {c}?"),
    (r"seats?|intake|duration|labs?|faculty|professors?|projects?|admission\s+process|how\s+(?:do|can)\s+i\s+apply", None),
)
_PER_COURSE_RX = [(re.compile(rf"(?<!\w)(?:{words})(?!\w)", re.I), standard) for words, standard in _PER_COURSE]
# One answer for everyone: naming a course next is a new thought, not "the canteen for ECE".
_SAME_FOR_ALL = re.compile(
    r"(?<!\w)(?:hostels?|mess|canteen|cafeteria|kiosks?|food|librar(?:y|ies)|reading\s+hall|bus(?:es)?|transport\w*|sports?|"
    r"gym|badminton|cricket|clubs?|events?|fests?|campus|wi-?fi|parking|where\s+is|how\s+far|rank(?:ing|ed)\w*|naac|nba|"
    r"accredit\w*|founder|chancellor|హాస్టల్|క్యాంటీన్|हॉस्टल|कैंटीन)(?!\w)", re.I)

# Words that may stand around a course name without asking anything, in the languages students mix.
_AROUND = re.compile(
    r"(?<!\w)(?:sorry|i|we|meant|mean|for|what|about|how|and|ok|okay|oh|hey|actually|no|not|the|a|an|in|of|its|it['’]?s|is|then|"
    r"instead|please|pls|plz|one|course|programme|program|degree|branch|department|also|same|sir|madam|bro|just|only|andi|ji|"
    r"tell|me|now|again|show|check|say|"
    r"ki|ku|gurinchi|kosam|lo|ka|ke|kaa|liye|baa?re|mein|me|mai|sangathi|"
    r"కి|కు|గురించి|కోసం|లో|का|की|के|लिए|बारे|में|और|మరి)(?!\w)", re.I)
_DEGREE = re.compile(r"(?<!\w)(?:b\.?\s?tech|m\.?\s?tech|b\.?\s?e|engineering|hons?\.?|\(hons\.?\)|ug|pg)(?!\w)", re.I)
_SCRIPT_NAMES = (("సీఎస్ఈ", "CSE"), ("సిఎస్ఇ", "CSE"), ("ఈసీఈ", "ECE"), ("ఈఈఈ", "EEE"), ("ఎంబీఏ", "MBA"), ("బీబీఏ", "BBA"), ("మెకానికల్", "Mechanical"),
                 ("సివిల్", "Civil"), ("सीएसई", "CSE"), ("ईसीई", "ECE"), ("ईईई", "EEE"), ("एमबीए", "MBA"), ("बीबीए", "BBA"),
                 ("मैकेनिकल", "Mechanical"), ("सिविल", "Civil"))
_WANTS = re.compile(
    r"(?<!\w)(?:(?:am|is|are|['’]m|['’]s|was)\s+)?(?:(?:really|also|still|only|now)\s+)?"
    r"(?:interested\s+in|want(?:s|ed)?(?:\s+to\s+(?:take|do|go\s+for|choose))?|prefers?|likes?|chose|chooses?|choosing|"
    r"(?:going|planning|looking|thinking|opting)\s+(?:for|of|about|at|to\s+(?:take|do|choose))|considering|will\s+take|selected?|"
    r"kavali|kaavali|teesukuntunna(?:nu)?|chahiye|chahta\s+(?:hoon|hai)|lena\s+hai|"
    r"కావాలి|चाहिए|चाहता\s+(?:हूँ|है)|लेना\s+है)(?!\w)", re.I)
_PERSON = re.compile(
    r"(?<!\w)(?:i|we|he|she|they|my|our|his|her|their|maa|naa|mera|meri|mere|naaku|naku|mujhe|tanaki|మా|నాకు|నా|मेरा|मेरी|मुझे|"
    r"son|daughter|brother|sister|cousin|friend|nephew|niece|child|kid|ward|thammudu|tammudu|chelli|chellelu|annayya|akka|"
    r"bhai|behen|beta|beti|తమ్ముడు|చెల్లి|అన్నయ్య|అక్క|భాయ్|भाई|बहन|बेटा|बेटी)(?:['’]s)?(?!\w)", re.I)
# "Tell me about agriculture", "MBA gurinchi cheppandi": a request for the overview, not only a name
_TELL_ME = re.compile(r"(?<!\w)(?:tell|explain|show|about|what|how|details?|gurinchi|baa?re|గురించి|बारे)(?!\w)", re.I)
_CHECKS = ("eligibility", "scholarship", "scholarships", "fee_personal", "fees", "apply")
_BACK = re.compile(r"(?:\b(?:ok(?:ay)?|now|so|then|please|let['’]?s|can\s+we|go|get|come|return|going)\b\W*)*"
                   r"\bback\s+to\s+(?:my|our)\s+(?P<what>[\w.&() ]{0,40}?)\s*"
                   r"(?:question|questions|query|doubt|topic|course|branch|one)?\W*", re.I)


@lru_cache(maxsize=1)
def _labels() -> dict[str, tuple[str, str]]:
    """Every published way of naming a course: words -> (programme key, how it is written)."""
    found: dict[str, tuple[str, str]] = {}
    for key, entry in fees.load_data()["programs"].items():
        short = fees.short_name(key)
        for spec in fees.specialisations(key) or []:
            found.setdefault(_flat(str(spec)), (key, f"{short} {spec}"))
        for name in (entry.get("name"), short, *entry.get("aliases", [])):
            if name:
                spec = fees.named_specialisation(key, str(name).lower())
                found.setdefault(_flat(str(name)), (key, f"{short} {spec}" if spec else short))
    return found


def _flat(text: str) -> str:
    return " ".join(re.sub(r"[^\w&+]+", " ", _DEGREE.sub(" ", text.casefold())).replace("&", " and ").split())


def _read(message: str) -> tuple[str, str] | None:
    text = " ".join((message or "").split())
    from . import followups
    if not text or len(text) > 80 or followups._ASKS_WHAT_IT_IS.search(text):
        return None
    for native, name in _SCRIPT_NAMES:
        text = text.replace(native, f" {name} ")
    left = _flat(_AROUND.sub(" ", text))
    if not left:
        return None
    if fees.unqualified_aiml(text):
        return "btech_cse", "AI & ML"        # offered under more than one programme: the turn asks which
    if found := _labels().get(left):
        return found
    if len({fees.find_program(part) for part in re.split(r"\band\b|[,/+]|\bor\b", text, flags=re.I)} - {None}) > 1:
        return None                          # two courses: a comparison, not a choice
    key = fees.find_program(left) or fees.find_program(text)
    if not key or key not in fees.load_data()["programs"]:
        return None
    return (key, fees.short_name(key)) if followups._only_names_a_programme(_AROUND.sub(" ", text)) else None


def course_only(message: str) -> str | None:
    """The course a message names when it says nothing else: "CSE", "and ECE?", "MBA gurinchi", "ECE ke liye"."""
    found = _read(message)
    return found[1] if found else None


def _level_unclear(message: str, label: str, state: dict) -> bool:
    """"Mechanical" while M.Tech is being discussed: SRU has it at both levels, so the turn asks which."""
    key = key_of(label)
    return bool(state.get("active_level") == "pg" and key and fees.program_level(key) == "ug" and not _DEGREE.search(message))


def choice(message: str) -> str | None:
    """The course in "CSE", "I want ECE", "my sister Ananya wants ECE", with nothing asked about it."""
    text = " ".join((message or "").split())
    if "?" in text or re.search(r"\d", text) or len(text.split()) > 12:
        return None
    if found := _read(text):
        return found[1]
    if not _WANTS.search(text):
        return None
    head, _, tail = _WANTS.sub("\n", text, count=1).partition("\n")
    # What is left before "wants" is who; a name can stand there. Telugu and Hindi put the course first.
    for course, who in ((tail, head), (head, tail)):
        found = _read(_PERSON.sub(" ", course))
        if found and len(_flat(_AROUND.sub(" ", _PERSON.sub(" ", who))).split()) <= 2:
            return found[1]
    return None


def key_of(label: str | None) -> str | None:
    key = fees.find_program(label or "")
    return key if key in fees.load_data()["programs"] else None


def _topic(message: str) -> str | None:
    """The standard form of a per-course question, "" when it is one without a standard form, None when it is not."""
    if _SAME_FOR_ALL.search(message) or len(comparisons.extract_targets(message) or ()) > 1:
        return None
    return next((standard or "" for words, standard in _PER_COURSE_RX if words.search(message)), None)


def _about(question: str, label: str) -> str:
    """The student's question, now about this course."""
    if re.search(r"\d", question):
        if standard := _topic(question):
            return standard.format(c=label)
    names = sorted({n for n in _spelled() if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", question, re.I)}, key=len, reverse=True)
    if names:
        return re.sub(rf"(?<!\w)(?:b\.?\s?tech\s+|m\.?\s?tech\s+)?{re.escape(names[0])}(?!\w)", label, question, count=1, flags=re.I)
    plain = re.sub(r"\s+(?:at|in|from|of)\s+(?:the\s+)?(?:sru|sr\s+university|this\s+university|your\s+(?:university|college))$", "",
                   question.rstrip(" ?.!"), flags=re.I)
    return f"{plain} for {label}?"


@lru_cache(maxsize=1)
def _spelled() -> frozenset[str]:
    names = set()
    for key, entry in fees.load_data()["programs"].items():
        names.update(str(n) for n in (entry.get("name"), fees.short_name(key), *entry.get("aliases", [])) if n)
    return frozenset(names)


def resolve(message: str, state: dict, *, waiting: str | None, answers_step: bool) -> str | None:
    """The complete question a short reply stands for, or None when the message is already complete or answers a form."""
    from . import dialogue
    if state.get("pending_action") or state.get("confirm_lead") or state.get("merit_step") or state.get("pending_concession") \
            or state.get("offer") == "fee_chart_program" or state.get("fee_flow_state") or (waiting and waiting != "phone"):
        return None
    open_menu = state.get("dialogue") or {}
    if open_menu.get("step") == "program_aspect" and open_menu.get("program") in fees.load_data()["programs"]:
        # "What you’ll study" under one course: a question about that course
        pick = dialogue._pick(message, dialogue.PROGRAM_ASPECTS, "") if len((message or "").split()) <= 5 else None
        # Once the placement answer is open, "Branch recruiters" is a question about it, not a tap on this menu.
        inside = bool(pick) and state.get("active_topic") == "placements" and "placement" in pick[2].lower()
        # "Her fee?" while the son's course is open is about the daughter: the turn works out who, then answers.
        someone = _PERSON.search(message or "")
        # Fees and eligibility are journeys of their own, with their own first step.
        if (pick and pick[0] != "Fees" and not pick[2].startswith("__") and not inside and not someone
                and not fees.find_program(message)):
            return pick[2].format(p=open_menu.get("label") or fees.short_name(open_menu["program"]))
    if back := goes_back(message):
        kept = state.get(KEY)
        return _about(kept, back) if kept and back is not True else kept or None
    label = course_only(message)
    if not label or (answers_step and open_menu.get("step") != "program_aspect" and waiting != "phone") \
            or _level_unclear(message, label, state):
        return None
    question = state.get(KEY)
    return _about(question, label) if question else None


# ---- "Is it per year or semester?", "How much for 4 years total?", "average kitna hai" ----
_MONEY = re.compile(r"\b(?:how\s+much|price|cost|costs|amount|total|average|avg|highest|lowest|per|each|every|years?|yearly|annual(?:ly)?|"
                    r"semesters?|sems?|months?|monthly|enta|entha|kitn[aie]|evlo)\b|ఎంత|कितन[ाीे]", re.I)
_MONEY_WORDS = frozenset("""
a an the is are was be it its this that these those they for in of to on at or and per each every one two three four five six all
how much what whats about do does will would can i we you have has pay paid paying amount price cost costs total totally full
whole entire complete overall altogether together only just also then so ok okay average avg highest lowest maximum minimum max min
year years yearly annual annually annum semester semesters sem sems month months monthly first second third fourth last course program
programme degree once sir madam bro please pls tell me exactly approximately around roughly
hai hain kya ka ki ke ko liye mein me ek saal har undi untundi untadi entha enta anni ki ku kitna kitni kitne evlo mottham
ఎంత మొత్తం సంవత్సరానికి ఏడాదికి సెమిస్టర్ సెమిస్టర్‌కి సెమిస్టరుకి లేదా ఒక నాలుగు సంవత్సరాలకు ఇది అది
कितना कितनी कितने कुल साल का की के है हर एक चार या यह सेमेस्टर औसत
""".split())
_ABOUT = (("placement package", r"placements?|packages?|salar\w*|recruit\w*|ప్లేస్\S*|प्लेसमेंट\S*"),
          ("hostel fee", r"hostels?|hostal|హాస్టల్\S*|हॉस्टल"),
          ("bus fee", r"bus(?:es)?|transport\w*|బస్\S*|बस"),
          ("application fee", r"application\s+(?:fees?|costs?|charges?)"))
_LOOK_BACK = 4


def only_money(message: str) -> bool:
    """An amount or a period and nothing it belongs to: "Is it per year or semester?"."""
    words = [w.strip("?.,!:;()\"'’") for w in re.sub(r"\d", " ", (message or "").casefold().replace("/", " ")).split()]
    words = [w for w in words if w]
    if re.search(r"\d{3}|%", message or ""):
        return False                         # "for the year 2026", marks, a rank
    return bool(0 < len(words) <= 12 and _MONEY.search(message) and all(w in _MONEY_WORDS for w in words))


def about_money(message: str, state: dict, history: list, *, waiting: str | None, answers_step: bool) -> str | None:
    """The same question with what it is about, from what the student asked last: "B.Tech CSE fee: Is it per year or
    semester?". None when the message names its own subject, or the last subject has no price here."""
    from . import details_forms
    if answers_step or waiting or state.get("pending_action") or state.get("confirm_lead") or not only_money(message):
        return None
    said = [h.get("text") or "" for h in history or [] if h.get("role") == "user"][-_LOOK_BACK:]
    if said and (state.get("dining") or {}).get("said") == said[-1]:
        return None                          # "How much does it cost?" after a food answer: dining.py knows what it is about
    for last in reversed(said):
        if only_money(last):
            continue
        subject = next((name for name, words in _ABOUT if re.search(rf"(?<!\w)(?:{words})(?!\w)", last, re.I)), None)
        if subject == "placement package" or state.get("active_topic") == "placements" and not subject:
            # The placement answers know their own follow-ups. "average kitna hai" only must not be taken for a fee.
            return f"Placement package: {message.strip()}" if details_forms.needs_phone(message) else None
        if subject:
            return f"{subject[:1].upper()}{subject[1:]}: {message.strip()}"
        course = fees.find_program(last)
        # After "Tell me about MBA", "How much?" is about its price. "4 years?" is not.
        if details_forms.needs_phone(last) or course and details_forms.needs_phone(message):
            course = course or key_of(state.get("active_program") or "") or state.get("active_program")
            return f"{fees.short_name(course)} fee: {message.strip()}" if course in fees.load_data()["programs"] else None
        if re.search(r"[^\W\d_]", last) and len(last.split()) > 2:
            return None                      # they were talking about something else
    return None


# "Include the hostel also", "Hostel kuda include chesi cheppu", "bus ke saath batao": the same fee with one more charge.
_CHARGES = (("hostel", r"hostels?|hostal|హాస్టల్\S*|हॉस्टल"), ("bus", r"bus|transport|బస్\S*|बस"))
_JOINED = re.compile(r"\b(?:includ\w*|add(?:ing|ed)?|plus|along\s+with|with|tho|kalipi|kalupu\w*|saath|sath|milak\w*|jod\w*)\b|"
                     r"కలిపి|కలుపు\S*|చేర్చి|साथ|सहित|मिला\S*|जोड़\S*", re.I)
_JOINING_WORDS = frozenset("""
a an the and also too as well in to it its this that on of for me my i we want need please pls ok okay so then now what about how much if
include included including add adding added plus along with both fee fees cost costs charge charges price amount total full
tell show give calculate say let know can could you would will be is ac non room sharing sir madam bro
kuda kooda tho to kalipi kalupukoni kalupukuni chesi cheppu cheppandi cheppava cheppagalara entha enta avuthundi avutundi mottham inka mari ki ku
bhi ke ka ki ko saath sath karke kar batao bataiye bataye milakar milake jodkar jod kitna kitni hoga hogi aur mein
కూడా కలిపి చేర్చి చెప్పు చెప్పండి ఎంత మొత్తం అవుతుంది ఫీజు भी के साथ की का करके बताओ बताइए कितना कितनी होगा होगी कुल फीस मिलाकर जोड़कर सहित
""".split())


def added_charges(message: str) -> list[str]:
    """The charges in a message that only asks to add them to something, e.g. ["hostel"]."""
    text = (message or "").casefold()
    if re.search(r"\d|%", text) or not _JOINED.search(text):
        return []
    words = [w.strip("?.,!:;()\"'’।") for w in re.sub(r"[/+-]", " ", text).split()]
    words = [w for w in words if w]
    charge = re.compile("|".join(rx for _, rx in _CHARGES))
    if len(words) > 12 or not all(w in _JOINING_WORDS or charge.fullmatch(w) for w in words):
        return []
    return [name for name, rx in _CHARGES if any(re.fullmatch(rx, w) for w in words)]


def with_charge(message: str, state: dict, history: list, *, waiting: str | None, answers_step: bool) -> str | None:
    """The fee they asked for last, now with this charge: "B.Tech CSE total fee including hostel: Hostel kuda include
    chesi cheppu". None when the last subject was no fee: the message is then about the hostel or the bus itself."""
    from . import details_forms
    more = added_charges(message)
    if not more or answers_step or waiting not in (None, "phone") or state.get("pending_action") or state.get("confirm_lead"):
        return None
    for last in reversed([h.get("text") or "" for h in history or [] if h.get("role") == "user"][-_LOOK_BACK:]):
        if earlier := added_charges(last):
            more = [*earlier, *(m for m in more if m not in earlier)]
            continue
        if only_money(last):
            continue
        course = fees.find_program(last) or key_of(state.get("active_program") or "") or state.get("active_program")
        if not details_forms.needs_phone(last) or course not in fees.load_data()["programs"]:
            return None
        return f"{fees.short_name(course)} total fee including {' and '.join(more)}: {message.strip()}"
    return None


_A_SCORE = re.compile(r"\W*(?:(?:i\s+(?:have|got|scored|secured)|my\s+(?:marks?|percentage|percent|rank|score)(?:\s+(?:is|are|was))?|it['’]?s|around|about)\s+)*"
                      r"\d[\d,.]*(?:\s*(?:/|out\s+of)\s*\d+)?\s*(?:%|per\s?cent(?:age)?|marks?|cgpa|gpa|(?:(?:tg|ts|ap)\s+)?(?:eapcet|eamcet|jee(?:\s+main)?)?\s*rank)?"
                      r"(?:\s+(?:in|for)\s+(?:inter(?:mediate)?|12th|class\s*12|degree|(?:(?:tg|ts|ap)\s+)?(?:eapcet|eamcet)|jee(?:\s+main)?))?\W*", re.I)


def about_support(message: str, state: dict, history: list) -> str | None:
    """"87%" after "What marks or entrance rank do you have? I’ll help you explore the financial assistance ..."."""
    last = next((h.get("text") or "" for h in reversed(history or []) if h.get("role") in ("model", "assistant")), "").strip().rsplit("\n", 1)[-1]
    course = state.get("active_program")
    if course not in fees.load_data()["programs"] or not _A_SCORE.fullmatch(message or ""):
        return None
    asked = any(last.startswith(line.split("{course}")[0]) or line.split("{course}")[0] == "**" and last.endswith(line.split("{course}")[1])
                for line in wording.book(wording.PHRASES)["lines"]["support_ask_marks"].values())
    return f"I have {message.strip(' .!?')}. What scholarship will I get for {fees.short_name(course)}?" if asked else None


_FROM_A_PLACE = re.compile(r"^\W*(?:from\s+(?P<a>[a-z][a-z ]{2,24}?)|(?P<b>[a-z][a-z ]{2,24}?)\s+(?:nundi|nunchi|nunci|se|side))\W*$", re.I)
_COMES_TO = re.compile(r"^\W*(?:does|do|will|can)\s+(?:it|they|that|this|the\s+bus(?:es)?)\s+(?:also\s+)?(?:come|go|stop|reach|run|pass|cover)"
                       r"(?:\s+(?:to|at|near|from|through|via|by|till|until|up\s+to))?\s+(?:the\s+)?(?P<c>[a-z][a-z ]{2,30}?)"
                       r"(?:\s+(?:(?:railway|bus)\s+)?(?:station|stand|stop|junction))?(?:\s+(?:also|too))?\W*$", re.I)
_BUS = re.compile(r"\b(?:bus(?:es)?|transport|shuttle)\b|బస్|बस", re.I)
_AND_THERE = re.compile(r"^\W*(?:and|what\s+about|how\s+about|and\s+what\s+about|and\s+from)\s+(?P<from>from\s+)?(?P<town>[a-z]{4,20}(?:\s+[a-z]{4,20})?)\W*$", re.I)
_ITS_TIME = re.compile(r"\W*(?:(?:and|so|ok|but)\s+)?(?:(?:what|which)\s+times?|when)\s+(?:does|do|will|is|are)\s+(?:it|they|that|this|the\s+bus(?:es)?)\b[^.?!]{0,40}"
                       r"[?.! ]*|\W*(?:what\s+about\s+|and\s+)?(?:the\s+|its\s+)?(?:timings?|schedule|time)\W*", re.I)
# The answer to "Which location would you be travelling from?": "Hanamkonda", "I'm from Karimnagar", "Warangal nunchi".
_HOME_TOWN = re.compile(r"\W*(?:(?:i\s*['’]?\s*a?m|we\s+are|i\s+(?:live|stay)|i\s+(?:will|would)\s+(?:come|travel|be\s+travell?ing)|my\s+(?:place|town|location)\s+is|it['’]?s|"
                        r"main|nenu|memu)\s+)?(?:(?:coming|travell?ing)\s+)?(?:from|in|at)?\s*(?P<town>[a-z][a-z ]{2,28}?)"
                        r"(?:\s+(?:nundi|nunchi|nunci|se|side|lo|town|city|village))?(?:\s+(?:sir|madam|andi|please))?\W*", re.I)
_NO_TOWN = re.compile(r"\b(?:yes|no|not|don['’]?t|okay?|thanks?|hostel|later|skip|fees?|what|when|how|why|which|where|who|is|are|can|do|does|tell|"
                      r"about|courses?|placements?|admissions?|b\.?tech|mba|cse|ece)\b", re.I)


_RIDE_TIME = re.compile(r"\b(?:what\s+time|timings?|how\s+(?:early|late)|when|schedule|eppudu|enni\s+gantal\w*|kitne\s+baje|kab)\b|"
                        r"ఎన్ని\s*గంటల|ఎప్పుడు|कितने\s*बजे|\bकब\b|समय", re.I)
_RIDE_MONEY = re.compile(r"\b(?:how\s+much|fares?|cost|price|charges?|kitna|kiraya|entha|enta)\b|किराया|कितना|ఎంత|ఛార్జ", re.I)
_NOT_THE_RIDE = re.compile(r"\b(?:class(?:es)?|college\s+(?:start|open|clos)\w*|librar\w*|hostels?|mess|canteen|food|gym|exams?|office|admissions?|tuition|"
                           r"courses?|scholar\w*|placements?|packages?|events?|fests?|seats?|joining\s+date|semester|far|distance|km|"
                           r"college\s+fees?|b\.?\s?tech|total)\b", re.I)
_EVERY_DAY = re.compile(r"\b(?:daily|every\s?day|each\s+day|up\s+and\s+down|commut\w*|day\s+scholar|roju|rojuu|roz)\b", re.I)


# "Is there a swimming pool? And what does it cost?" after the bus is not about the bus: every word has to be one of these.
_RIDE_WORDS = frozenset("""
a about all also am an and any approx approximately are at be bus buses can catch charge charges college come comes coming cost costs could daily day do
does each early estimate estimated evening every exact exactly fare fares fee fees first for from get go going home how i in is it its just know last
late leave leaves left like long me month monthly morning much my need next of off ok okay on one or pay per pick picked pickup please pls point price
reach reached ready return returns ride roughly say semester should so start starts stop stops take tell that the them then there they this time timing
timings to travel travelling two up us usually wait way we what when will with would year yearly you your schedule campus afternoon night but
enni entha enta gantala gantalaki gantalaku eppudu epudu vastundi vasthundi vastadi velthundi veltundi bayaluderutundi untundi undi avutundi avuthundi
adi daniki dani nelaki nelaku roju rojuki udayam sayantram pagalu ela kattali charge ki ku lo mari inka cheppandi cheppu andi
kitna kitne kitni baje kab kiraya hai hota hoga lagta lagega lagenge aati aata aayegi jati jaati jayegi ka ke ko se subah shaam sham mahine mahina saal har aur
uska iska batao bataiye chahiye padega
""".split())
_NATIVE_RIDE = re.compile(r"ఎన్ని|గంటల\S*|ఎప్పుడు|సమయం|టైమ్\S*|ఎంత|ఛార్జ\S*|ఫీజు|ఖర్చు|వస్తుంది|వెళ్తుంది|బయలుదేర\S*|ఉంటుంది|అవుతుంది|ఉదయం|సాయంత్రం|రోజు\S*|నెలకు|దానికి|దాని|అది|బస్సు?\S*|"
                          r"कितन\S*|बजे|कब|समय|टाइम\S*|किराया|शुल्क|फीस|खर्च|है|होगा|होता|लगेगा|लगता|आती|आएगी|जाती|जाएगी|सुबह|शाम|रोज|महीने|का|की|के|को|से|और|उसका|इसका|बस|में")


def _only_the_ride(message: str) -> bool:
    from . import standing
    text = message or ""
    if town := standing.town_in(text):
        text = re.sub(rf"\b(?:{re.escape(town)}|hanumakonda)\b", " ", text, flags=re.I)
    words = [w for w in re.split(r"[\s?.!,;:।'’\"()/-]+", text.casefold()) if w and not w.isdigit()]
    return all(w in _RIDE_WORDS or w in ("s", "t", "re", "m", "ll", "am", "pm") or _NATIVE_RIDE.fullmatch(w) for w in words)


def about_the_bus(message: str, history: list) -> str | None:
    """"From Hanamkonda?" or "Does it come to Kazipet station?" while the bus is the subject asks for that bus, not for
    the distance. "What time does it start?" in between changes nothing."""
    from . import standing
    last = next((h.get("text") or "" for h in reversed(history or []) if h.get("role") in ("model", "assistant")), "")
    if standing.asked_for_town(last) and (town := _HOME_TOWN.fullmatch(" ".join((message or "").split()))) and not _NO_TOWN.search(message):
        return f"Is there a bus from {(standing.town_in(message) or town['town']).strip().title()}?"
    said_now, free = message or "", not _NOT_THE_RIDE.search(message or "") and not fees.find_program(message or "")
    if free and _EVERY_DAY.search(said_now) and (home := standing.town_in(said_now)) and not _BUS.search(said_now):
        return f"Is there a bus from {home}?"        # "How will I come daily from Hanamkonda?" is not about the distance
    if free and _BUS.search(last) and not _BUS.search(said_now) and len(said_now.split()) <= 14 and _only_the_ride(said_now):
        if _RIDE_TIME.search(said_now):
            return "What are the bus timings?"
        if _RIDE_MONEY.search(said_now):
            return "How much is the bus fee?"
    if _ITS_TIME.fullmatch(message or "") and any(_BUS.search(h.get("text") or "") for h in [
            h for h in history or [] if h.get("role") == "user"][-2:]):
        return "What are the bus timings?"
    place = _FROM_A_PLACE.match(message or "") or _COMES_TO.match(message or "")
    if not place and (also := _AND_THERE.match(message or "")) and (
            standing.town_in(also["town"]) or also["from"] and not _NO_TOWN.search(also["town"]) and not _NOT_THE_RIDE.search(message)):
        # "What about sports?" is no town, so without "from" it has to be a town on the routes
        mine = [h.get("text") or "" for h in history or [] if h.get("role") == "user"]
        if mine and _BUS.search(mine[-1]) and standing.from_town(mine[-1]):
            return f"Is there a bus from {also['town'].strip().title()}?"
    said = [h.get("text") or "" for h in history or [] if h.get("role") == "user"][-3:]
    while said and not _BUS.search(said[-1]) and re.search(r"\b(?:it|that|they)\b", said[-1], re.I):
        said.pop()
    if not place or not said or not _BUS.search(said[-1]):
        return None
    town = next(v for v in place.groupdict().values() if v).strip()
    return None if re.search(r"\b(?:campus|college|university|hostel|sru|gate|home|house|my|our|time|late|early|daily|every\s?day|here|there|\w+days?)\b", town, re.I) else (
        f"Is there a bus from {town.title()}?")


def exploring(message: str, state: dict) -> str | None:
    """The course named when that is all there is to the turn. In the middle of an academic check, or when another
    course is already being checked, the same words answer or change that check instead."""
    label = choice(message)
    if (not label or state.get("merit_step") or _TELL_ME.search(message) or _level_unclear(message, label, state)
            or (state.get("dialogue") or {}).get("step") not in (None, "program_aspect")):
        return None
    current, details = state.get("active_program"), state.get("applicant_details") or {}
    checking = state.get("active_topic") in _CHECKS or any(details.get(k) is not None for k in ("percent", "raw_marks", "eapcet_rank"))
    return None if current and current != key_of(label) and checking else label


def goes_back(message: str) -> str | bool | None:
    """"Go back to my CSE question": the course named, or True when only "my question" is."""
    match = _BACK.fullmatch(" ".join((message or "").split()))
    if not match or not re.search(r"\b(?:question|query|doubt|topic|course|branch)", message, re.I) and not course_only(match["what"] or ""):
        return None
    return course_only(match["what"] or "") or (True if not (match["what"] or "").strip() else None)


def remember(message: str, state: dict) -> dict:
    """The change to the conversation after a real question: kept when its answer depends on the course."""
    if course_only(message) or choice(message):
        return {}
    # "I like coding. Which companies recruit for CSE?": only the sentence that asks
    asks = [part for part in re.split(r"(?<=[.!?])\s+|\n+", message.strip()) if _topic(part) is not None]
    kept = asks[-1][:200] if asks and _topic(message) is not None else None
    # "Placements by branch" asks which branch: the reply names it, so "ECE" is "ECE placements".
    kept = re.sub(r"\s*\b(?:by|for (?:each|every|all)|branch)\s*-?\s*(?:branch(?:es)?|wise|courses?|programmes?)\b", "", kept,
                  flags=re.I).strip() or None if kept else None
    return {} if kept == state.get(KEY) else {KEY: kept}
