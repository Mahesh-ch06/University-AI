"""Decision support for incomplete evidence.

A topic identifies a question worth checking, never an answer. Only whitelisted
source passages and existing verified fact handlers can supply university facts.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from . import education_loans, fees
from .lingo.normalize import understood


@dataclass(frozen=True)
class Concern:
    subject: str
    check: str
    kind: str = ""

    def instruction(self) -> str:
        return (f"Focus on {self.subject}. When evidence is incomplete, suggest how to check {self.check}. "
                "These are questions to investigate, never SRU promises or proof.")

    def gap(self) -> str:
        if self.kind == "exam_results":
            return ("SR University hasn’t confirmed those exam results. "
                    "A counsellor can check the figures for your programme, semester and year with the "
                    "examination office. One student can fail more than one paper.")
        return f"I can't confirm {self.subject}. Check {self.check}."


def international(text: str) -> bool:
    return bool(re.search(r"\b(?:iep|international engineering)\b", text, re.I) or (
        re.search(r"\b(?:2\s*\+\s*2|3\s*\+\s*1)\b", text)
        and re.search(r"\b(?:USA?|pathway|abroad|transfer|visa|programme?|credits?|degrees?|awards?|university)\b", text, re.I)))


def transfer_risk(text: str) -> bool:
    return international(text) and bool(re.search(
        r"\b(?:visa|backlogs?|transfer|continu\w*|shift|regular|switch|reject\w*|deni\w*|refus\w*|"
        r"unable|cannot|can.t|credits?|wasted?|vellaka\w*|nahi ja\w*|nahi jau\w*)\b", text, re.I))


def concern(query: str) -> Concern | None:
    """Use the whole question and, for a follow-up, its resolved subject."""
    text = understood(query).casefold()
    def has(rx):
        return bool(re.search(rx, text))

    if education_loans.reimbursement_only(text):
        return Concern("whether this seat qualifies for fee reimbursement",
                       "the current state scheme, admission route, course and income criteria on the state portal")
    if international(text):
        if has(r"success rate|transfer rate|how many (?:iep )?students|went abroad|transferred last|went to the usa"):
            outcome = "visa approval" if has("visa") else "overseas transfer"
            return Concern(f"the {outcome} rate",
                           "how many in the same cohort enrolled, applied, received visas, transferred and graduated",
                           "outcomes")
        if has(r"visa.*(?:refus|reject|deni|fail|doesn.t|don.t|nahi|milala|raaka|rakap|raka|cancel)|"
               r"(?:refus|reject|deni|fail|no |don.t get|cannot get|can.t get).*visa|wasted|regular|"
               r"finish (?:at|in)|continue (?:at|in)|vellaka|nahi ja|"
               r"(?:can.t|cannot|unable to|couldn.t|don.t|doesn.t) (?:go|travel|move|transfer)\b"):
            return Concern("whether the student could finish at SRU if the overseas transfer falls through",
                           "in writing which local programme is available, which credits would count, "
                           "and whether the change would add fees or delay graduation", "fallback")
        if has(r"backlog|arrear|cgpa|academic standing"):
            return Concern("the partner's academic transfer conditions",
                           "the minimum grades and when any pending subjects must be cleared for that intake")
        if has(r"awards?|awarding|degree|diploma|(?:university|partner).*certificate|certificate.*(?:university|partner)"):
            return Concern("who awards the final degree", "the awarding institution and degree title in the signed pathway agreement", "degree")
        if has(r"proof|balance|statement|financial document"):
            return Concern("the financial document deadline",
                           "the partner's admission and transfer checklists for the required documents and submission dates")
        if has(r"cheapest|afford|cost|budget|expensive|cheap|total|price|sasta|takkuva|swasta"):
            return Concern("which pathway costs less overall",
                           "partner tuition, living expenses, aid and the years spent at each campus for the same intake")
        if has(r"how many") and not has("credit"):
            return Concern("the overseas transfer count",
                           "how many in the same cohort enrolled, transferred and graduated")
        if has(r"eapcet|eamcet|counsell?ing|quota"):
            return Concern("whether IEP is a counselling option",
                           "the programme code and seat category on the current counselling list")
        if has(r"credits?\b") and not has("card"):
            return Concern("which completed credits will count",
                           "the course-by-course credit mapping, required repeats and remaining semesters "
                           "with the university awarding the degree", "credits")
        if has(r"visa"):
            return Concern("the visa requirements for your intake",
                           "the partner university’s visa checklist, document deadlines and current consular instructions")
        if has(r"equival|transfer|eligible|bipc|mpc|subject"):
            return Concern("the requirements for that IEP pathway",
                           "the subject prerequisites at entry and the partner's separate credit and transfer conditions")
    if (has(r"\b(?:gym\w*|fitness|wi-?fi|laundry|reading room|medical|wheelchair|lift|elevator)\b")
            and has(r"hostel|residence|dorm") and has(r"inside|itself|building|block|floor|where|location|gym|fitness|wheelchair|lift|elevator")):
        facility = next((v for k, v in (
            (r"gym|fitness", "gym"), (r"wi-?fi", "Wi-Fi access point"), ("laundry", "laundry"),
            ("reading room", "reading room"), ("medical", "medical facility"), ("wheelchair", "accessible route"),
            ("lift|elevator", "lift")) if has(k)), "facility")
        block = "girls’ hostel" if has(r"girls?\b|women") else "boys’ hostel" if has(r"boys?\b") else "hostel"
        return Concern(f"whether the {facility} is inside the {block} itself",
                       f"the exact block and who can use the {facility} with the hostel warden")
    if (has(r"how many|number of|percentage|proportion|rate") and has(r"\b(?:fail(?:ed|ures?)?|pass(?:ed)?|cleared)\b")
            and has(r"\b(?:semester|exams?|examinations?|subjects?|backlogs?|pass rate|failure rate)\b")):
        return Concern("the exam results for that group",
                       "the examination office’s results for the programme, semester and year. "
                       "Ask for distinct students who sat and passed, since one student can fail several papers",
                       "exam_results")
    if has(r"\b(?:placed|hired|got jobs?|placement rate)\b") and has(r"student|how many|headcount|percentage"):
        return Concern("the number of distinct students placed", "the branch, graduating batch and unique hires "
                       "with the placement cell. One student can receive multiple offers")
    if has(r"how many|number of|strength|enrolment|enrollment|class size|intake") and has(r"student|intake|enrol|seats?|class size|class strength") and not (
            has(r"how many\s+(?:(?!students?\b|seats?\b)\w+\s+){1,3}?(?:do|does|can|could|must|should|may|will)\b") and not has("intake|seats?|enrol")):
        key = fees.find_program(text)
        programme = fees.short_name(key) if key else "the programme"
        return Concern(f"the current student count for {programme}",
                       "the department’s figures for the relevant batch, distinguishing annual intake from total enrolment")
    if has(r"\b(?:block|lab|building|floor|classroom|labora\w*)s?\b") and has(r"\b(?:where|located|location|directions?|which|inside|exact|ask about)\b"):
        key = fees.find_program(text)
        place = f"the {fees.short_name(key)} department" if key else "that facility"
        return Concern(f"the exact campus location of {place}", "the building name and nearest entrance on the current campus map or at reception")
    if has(r"refund|withdrawal|cancell?ation"):
        return Concern("the refund that would apply", "the withdrawal date, refundable items and processing timeline in the written fee policy")
    if has(r"pickup|bus stop|route|shuttle"):
        return Concern("the route for that stop", "the boarding point and schedule with the transport department (transport@sru.edu.in) at the time of joining")
    if has(r"\bbus(?:es)?\b|transport") and has(r"when|time|timings?|schedule|start|leave|reach|return"):
        return Concern("the bus schedule", "it with the transport department (transport@sru.edu.in) at the time of joining")
    if has(r"placement|recruiter|salary|package|median"):
        return Concern("that placement figure", "the graduating year, branch and number of eligible students behind the figure")
    if has(r"library") and has(r"access|hours|open|weekend|saturday|sunday|timing|eppudu"):
        return Concern("library access at that time", "the library's opening hours for that day and any holiday closure")
    if has(r"attendance"):
        return Concern("the attendance rule for this case", "the course minimum and any approved exceptions in the academic regulations")
    if has(r"deadline|last date|when|timings?|schedule"):
        return Concern("the exact timing", "the latest dated notice for your programme and batch before making plans")
    return None


# Heuristic restricted to answers consisting only of uncertainty/referral.
# A grounded answer that also states a limitation must remain intact.
_GAP = re.compile(
    r"(?:(?:do(?:es)? not|don['’]t|doesn['’]t|didn['’]t|cannot|can['’]t|couldn['’]t|unable to) "
    r"(?:(?:explicitly|directly|specifically|currently|clearly) )?(?:verify|confirm|find|mention|specify|provide|list|state|publish|know|have (?:any |that |the )?(?:information|data|details))\b|"
    r"not (?:been )?(?:(?:explicitly|directly|specifically|currently|clearly) )?(?:verified|specified|confirmed|listed|mentioned|provided|clear|published)|"
    r"(?:information|data|records|details|source|policy) (?:is |are )?(?:not available|unavailable)|"
    r"no (?:verified|official|specific|confirmed)|no information|not sure|not enough information|"
    r"not find|not stated|not documented|not covered|no (?:official )?source (?:is )?available|"
    r"confirm (?:kaaledu|kaledu|cheyyalenu|nahi|nahiye)|samacharam ledu|maloom nahi|mala mahit nahi)", re.I)
_REFERRAL = re.compile(
    r"^(?:(?:for [^.!?]{1,50},? )?(?:you (?:can|should|may) |please |kindly )?"
    r"(?:contact|check with|ask|reach out to|call|consult|confirm with|speak to)\b|"
    r"(?:the )?admissions? (?:office|team) (?:can|will|may) confirm)", re.I)


def loan_diversion(answer: str) -> bool:
    """A loan-only reply cannot settle a state reimbursement question."""
    return (bool(re.search(r"\b(?:loans?|borrowing|vidh?ya\s*la\w*|banks?)\b", answer or "", re.I))
            and not re.search(r"\b(?:reimburs\w*|e[ -]?pass|state scholarship|state scheme)\b", answer, re.I))


def empty_referral(answer: str) -> bool:
    if not answer or len(answer) > 390:
        return False
    # A pathway name is not a quoted figure. Preserve real numbers and useful contact details.
    body = re.sub(r"\b(?:2\s*\+\s*2|3\s*\+\s*1)\b", "IEP", answer)
    if re.search(r"[\d₹@%]|https?://|\?", body):
        return False
    sentences = [s.strip(" *\t") for s in re.split(r"[.!;\n]+", answer) if s.strip()]
    if not sentences:
        return False
    return all(((_GAP.search(s) and re.search(
        r"verif|confirm|official|record|specif|inform|detail|evidence|source|data|availab|mention|publish|"
        r"handbook|passages|provided|document|listed|not clear|not sure|not stated|not covered|samacharam|maloom|mahit", s, re.I)) or _REFERRAL.search(s))
        and not re.search(r"\b(?:but|however|although|instead|whereas|while)\b", s, re.I) for s in sentences)


def _covered(words: set[str], text: str) -> bool:
    return any(w in text for w in words)


# Synonyms are for finding unattended parts only. Lack of lexical overlap
# never grants permission to assert a university policy.
_TOPICS = {
    "library": {"library", "reading hall", "books"},
    "laboratory": {"lab ", "lab.", "lab?", "laborator", "labs "},
    "attendance": {"attendance", "condonation"},
    "exams": {"exams", "exam ", "examination", "assessment", "evaluation"},
    "wifi": {"wi-fi", "wifi", "internet", "wi fi"},
    "atm": {"atm", "cash machine"},
    "teaching language": {"medium of instruction", "medium of teaching", "language of instruction", "language for both"},
    "out-pass": {"outpass", "out pass", "out-pass"},
    "meals": {"lunch", "menu", "mess food", "vegetarian"},
    "fitness": {"gym", "fitness"},
    "hostel": {"hostel", "accommodation", "dorm", "residence hall"},
    "transport": {"transport", "shuttle", "bus ", "pickup"},
    "visits": {"visit", "campus tour", "parents are welcome", "parents can come"},
    "timings": {"timing", "opening hours", "opening time", "schedule", "am to", "pm to"},
    "scholarship": {"scholarship", "merit", "concession", "waiver"},
    "eligibility": {"eligib", "qualif", "minimum marks"},
    "placement": {"placement", "recruiter", "salary", "package"},
    "reimbursement": {"reimburse", "epass"},
    "visa": {"visa", "immigration"},
    "credits": {"credit transfer", "credits", "transferable"},
    "tuition": {"tuition", "course fee", "academic fee"},
}


def plain(answer: str) -> str:
    """The answer's words, with the English of other scripts and without Markdown ("**bus**" is the word "bus")."""
    return re.sub(r"[*_#|`]+", " ", understood(answer)).lower() + " "


def topics_of(ask: str) -> set[str]:
    return {k for k, terms in _TOPICS.items() if _covered(terms, understood(ask).lower() + " ")}


def mentions(topics: set[str], body: str) -> bool:
    return any(_covered(_TOPICS[key], body) for key in topics)


def missing_parts(asks: list[str], answer: str) -> list[int]:
    """Return the 1-based indices of independently recognisable unanswered questions."""
    if len(asks) < 2 or not answer or len(asks) > 6:
        return []
    body = plain(answer)
    labels = [topics_of(ask) for ask in asks]
    # Only attempt a rewrite when there is positive evidence that some other
    # independent part was answered. Pronouns or an unfamiliar language are weak signals.
    if sum(bool(terms) for terms in labels) < 2 or not any(
            _covered(_TOPICS[key], body) for terms in labels for key in terms):
        return []
    missing = []
    for i, keys in enumerate(labels):
        unique = keys.difference(*(s for j, s in enumerate(labels) if i != j))
        if unique and not any(_covered(_TOPICS[key], body) for key in unique):
            missing.append(i+1)
    return missing if len(missing) < len(asks) else []


# What a removed sentence was about. Its gap is named only when the question was about the same thing: a wrong year in a
# paragraph on ECE is dropped quietly, a wrong closing time under "When does the library close?" is not.
_ASKED = {
    "scholarship": r"scholar\s*ship|concession|waiver|merit (?:band|slab)",
    "deadline": r"deadline|last da(?:y|te)|clos(?:e|es|ed|ing) (?:on|date)|when .{0,30}(?:start|begin|open|clos|end)|apply (?:by|before)",
    "hours": r"timings?|hours|(?:open|clos)\w*|what time|\b(?:sun|mon|tues|wednes|thurs|fri|satur)day|weekend|\d\s*(?:am|pm)\b",
    "money": r"₹|\brs\.?\s?\d|\binr\b|\bfees?\b|\bcosts?\b|\bprices?\b|\bcharges?\b|how much|\bpay(?:ment)?\b|deposit",
    "pay": r"\blpa\b|package|salar|placement|recruit|stipend",
    "count": r"how many|number of|percentage of|\brate\b|intake|strength",
    "ranking": r"\bnirf\b|\bqs\b|times higher|greenmetric|\brank(?:ed|ings?)\b|\b(?:sru|university|college)(?:['’]s)?\s+(?:\w+\s+){0,2}rank\b|"
               r"\brank\s+(?:of|for|is)\s+(?:the\s+)?(?:sru?|university|college)\b",
    "marks": r"cgpa|\bmarks?\b|\brank|percentile|cut-?\s?off|eligib|qualif",
    "permission": r"allow|permit|can (?:i|we|my|they|you|he|she)\b|prohibit|banned",
    "place": r"\bwhere\b|locat|how far|distance|\bkm\b",
}


def _asked_about(query: str, claims: str) -> set[str]:
    return {kind for kind, words in _ASKED.items() if re.search(words, query, re.I) and re.search(words, claims, re.I)}


def _placement_record() -> str:
    """One line with the published highest packages, year by year, or nothing."""
    from . import placements
    years = (placements.highlights("years") or {}).get("years") or []
    if not years:
        return ""
    return "SRU’s reported highest packages, internships included: " + ", ".join(
        f"**{row['package']}** ({row['company']}, {row['year']})" for row in years) + "."


def conflict_reply(query: str, cite: dict, passages: str, *, repeated=False, english=True) -> str:
    """The reply without its wrong sentences. The missing piece is named only when the student asked about it."""
    from . import rankings
    from .fee_access import says_something
    kept = cite["kept"] if "kept" in cite else " ".join(cite.get("supported_claims") or [])
    if kept and not english:
        return kept                      # the unsupported sentence is gone; an English note does not belong under it
    issue = " ".join(row[0] for row in cite.get("contradicted") or [])
    asked = _asked_about(query, issue)
    if not says_something(kept):
        kept = ""
    elif not asked:
        return kept
    if re.search(r"\blibrary\b", issue, re.I) and re.search(r"open|clos|hours?|sunday|weekend", issue, re.I):
        gap = ("I can’t confirm the library hours for that visit. Check the day’s closing time with the "
               "library desk before you travel.")
    elif "scholarship" in asked:
        # The fee card has every band, so nothing is unconfirmed: the marks decide which one applies.
        gap = "Your board, final marks and programme decide the merit band. Tell me your marks and I’ll check it on the fee card."
    elif "ranking" in asked and not re.search(r"cet\b|\bjee\b", query, re.I) and (results := rankings.official(query)):
        gap = results                    # a rank no source has is replaced by SRU's results in that ranking
    elif asked == {"pay"} and kept and (record := _placement_record()):
        gap = record                     # a wrong package is replaced by the ones SRU has published
    elif "deadline" in asked and (closing := _application_deadline(query)):
        gap = closing
    elif "deadline" in asked:
        gap = ("I can’t confirm the deadline. Check the dated notice for your programme and intake before "
               "planning around it.")
    else:
        gap = helpful_gap(query, passages or "", repeated=repeated)
    return "\n\n".join(filter(None, (kept, gap)))


def _application_deadline(query: str) -> str | None:
    """"When do admissions close?" in the university's own words; None for any other deadline."""
    from . import standing
    line = standing.closing_line() if standing.asks_admissions(query) == "closing" else None
    return line[0] if line else None


def helpful_gap(query: str, passages: str, *, repeated: bool = False) -> str:
    """A final safety net for a bare referral. No invented counts, costs or guarantees."""
    issue = concern(query)
    if not issue:
        if repeated:
            return ("I still can't verify that detail. Are you checking whether you can take part, "
                    "what it costs, or when you need to decide?")
        if re.search(r"\b(?:eligible|can (?:my|a|i|we|they|she|he)|allow\w*|permission)\b", query, re.I):
            return ("I can't confirm whether that's allowed. Please ask the university office before you plan "
                    "around it.")
        if re.search(r"\b(?:cost|price|fee|charge|payment|deposit)\w*\b", query, re.I):
            return ("I can't verify the amount. Before paying, ask for an itemised quote that separates "
                    "one-time charges from recurring costs and lists what is refundable.")
        if re.search(r"\b(?:where|directions?|location|nearest)\b", query, re.I):
            return ("I can't confirm the exact location. Ask campus reception for the building name, "
                    "nearest gate and a landmark before you travel.")
        gap = "I can't confirm that detail."
        if re.search(r"\b(?:rules?|polic(?:y|ies)|regulations?|programmes?|programs?|courses?|branch|intake)\b", query, re.I):
            gap += (" If you're using it to choose a programme, check the current written rule for your intake "
                    "and whether any exceptions apply.")
        return gap

    def source_text(prefix):
        return " ".join(block for block in re.split(r"\n\n(?=\[)", passages.casefold())
                        if f"| source: {prefix}" in block.partition("\n")[0])

    fact = ""
    if "gym" in issue.subject and "gymnasium with fitness trainers" in source_text("04_hostels_"):
        fact = "SRU lists a gym with trainers among its hostel amenities."
        if repeated:
            return (f"I can't confirm {issue.subject}. The hostel warden can clarify one thing — "
                    "can residents reach it without leaving their building?")
    if international(query) and "costs less" in issue.subject:
        low = source_text("17_international_engineering_")
        if ("3 years of study in india + 1 year in the usa" in low and
                "2 years of study in india + 2 years in the usa" in low):
            fact = "SRU’s brochure lists 3+1 and 2+2, with one and two years in the USA respectively."
            if re.search(r"2\s*\+\s*2\s*\+\s*1", query):
                fact += " I can't verify a 2+2+1 option."
    if "student count" in issue.subject and re.search(r"\bclass (?:size|strength)\b", query, re.I):
        return ("I can't verify the number of students in one class. Ask the department for the typical "
                "section size and lab group size. Annual intake can cover several sections.")
    if "student count" in issue.subject and not repeated and not re.search(
            r"\b(?:annual|intake|class size|total|across|all years|batch)\b", query, re.I):
        return f"I can't confirm {issue.subject}. Do you mean the yearly intake, current enrolment across all years, or students in one class?"
    if education_loans.reimbursement_only(query):
        return education_loans.reimbursement_guidance(query)
    if repeated and issue.kind == "fallback":
        return ("The key uncertainty is how much completed coursework would count locally. Ask for a written "
                "credit mapping, remaining semesters and revised tuition before committing to the overseas route.")
    return " ".join(filter(None, [fact, issue.gap()]))


def remaining_checks(asks: list[str], missed: list[int], passages: str, *, verified=None) -> str:
    """Don't silently drop a part when a rewrite could not answer it."""
    out = []
    unresolved = []
    for index in missed:
        part = asks[index - 1]
        issue = concern(part)
        if verified and verified.get(index):
            out.append(verified[index])
        elif issue:
            out.append(helpful_gap(part, passages))
        else:
            # Never echo a planner-generated question or contact details as a claim.
            labels = [name for name, terms in _TOPICS.items() if _covered(terms, understood(part).lower() + " ")]
            if labels:
                out.append("I couldn't verify the " + " and ".join(labels[:2]) +
                           " details. Check the current notice for the relevant programme or facility.")
            else:
                unresolved.append(str(index))
    if unresolved:
        label = "part" if len(unresolved) == 1 else "parts"
        out.append(f"I couldn't verify {label} {' and '.join(unresolved)}. "
                   "Which programme or specific policy should I use to check?")
    return "\n\n".join(dict.fromkeys(out))
