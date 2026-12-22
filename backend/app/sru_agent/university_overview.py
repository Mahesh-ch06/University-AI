"""Select evidence for broad SRU enquiries. Never take a fee, action or specific policy question."""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import fact_service, fees, programme_catalogue
from .handbook_context import _passage_block
from .policy_models import VerifiedFact

_SRU = r"(?:sru|sr university|this university|this college|your university)"
_DECISION = re.compile(
    rf"(?:why (?:(?:should|would|do) (?:i|we|you|my (?:son|daughter|child)) |(?:i|we) (?:should|would|have to) )?(?:(?:choose|join|consider|pick|prefer|select|opt for|go with|study at|study in) )?{_SRU}"
    rf"|why is {_SRU} (?:a good choice|a good option|worth joining|good for research)"
    rf"|(?:what makes|how does) {_SRU} (?:different|special|unique|stand out)"
    rf"|what sets {_SRU} apart|what(?: is|[’']s) (?:special|unique|different) about {_SRU}"
    rf"|(?:convince|persuade) me to (?:choose|join|study at) {_SRU}"
    rf"|(?:what are (?:the )?|(?:give|tell|show) me (?:\w+ )?)?(?:advantages|benefits|reasons?) "
    rf"(?:(?:of |to |why i should )?(?:studying at|study at|joining|choosing|join|choose) |of ){_SRU}"
    rf"|(?:is|how is) {_SRU}(?:(?: a)? good(?: choice)?| worth (?:it|joining))?"
    rf"|(?:tell me (?:more )?about|about|describe|introduce|(?:give me an )?overview of|what is|"
    rf"what can you tell me about|how good is|tell me why (?:i should )?(?:choose|join)) {_SRU}"
    rf"|(?:should i|would you recommend (?:that i|me to)) (?:join|choose|consider) {_SRU}"
    rf"|(?:explain |tell me about )?{_SRU}(?:[’']s)? (?:strengths|achievements|highlights|overview))")
# Exclude specific requests even if they begin with "tell me about SRU".
_FOCUS = re.compile(
    r"(?:for|in|as|with|from) (?:my (?:child|daughter|son)(?:[’']s future)?|a parent|students?|"
    r"engineering|btech|computer science|electronics|(?:btech )?(?:cse|ece|eee|civil|mechanical)|mba|bba|mca|bca|agriculture|bdes|"
    r"placements?|jobs|careers?|research|innovation|startups?|entrepreneurship|campus life|student life|"
    r"international exposure|study abroad|internships?|projects?|statistics|numbers|rankings?|achievements|campus|"
    r"practical learning|hands-on learning|global exposure|the full experience|student activities|campus facilities)")
_COUNT = re.compile(r"\b([1-6]|one|two|three|four|five|six) (lines?|sentences?|reasons?|points?|benefits?|advantages?)\b")
_MORE = re.compile(r"(?:what else|any (?:other|more) reasons|(?:give me |tell me )?more(?: reasons)?|another reason)")


def _normal(message: str) -> str:
    return " ".join((message or "").lower().replace("b.tech", "btech").replace("b.des", "bdes").strip(" .!?").split())


_INSTITUTION = r"(?:(?:a|an|the|my|your) )?(?:(?:right|good|best|suitable) )?(?:university|college)"
_CHOICE = re.compile(
    rf"(?:how (?:to|(?:do|can|should|would) (?:i|we|you)) (?:choose|pick|select|shortlist|decide on) {_INSTITUTION}"
    rf"|what (?:should|do|can) (?:i|we|you) (?:look for in|check in) {_INSTITUTION}"
    rf"|(?:what (?:(?:factors|things|criteria) )?(?:should|do|can) (?:i|we|you) (?:consider|check|look for|look at)"
    rf"|(?:things|factors|what) to (?:consider|check|look for)) (?:when|while|before) (?:choosing|selecting|joining|picking) {_INSTITUTION}"
    rf"|how (?:do|can|should) (?:i|we) compare (?:universities|colleges))"
    rf"(?: for (?:me|my (?:child|son|daughter)|engineering|btech|cse|mba|agriculture))?")
_YOUNG = re.compile(
    rf"(?:is {_SRU} (?:too |a )?(?:new|young)(?: a university| university)?(?: to (?:choose|join|trust))?"
    rf"|why (?:should i )?(?:choose|join|trust|consider) (?:a )?(?:new|young) university like {_SRU}"
    rf"|{_SRU} is (?:still )?(?:new|young)[,.]? why (?:should i )?(?:choose|join|trust) (?:it|{_SRU}))")
_CAMPUS = re.compile(
    r"(?:(?:tell me (?:more )?about|about|what about|describe|how(?: is|[’']s)|what(?: is| are|[’']s)|"
    r"give me (?:an )?overview of|what can you tell me about|what facilities (?:are there|are available|do you have) on) )?"
    r"(?:the |your )?(?:(?:sru|sr university)(?:[’']s)? )?"
    r"(?:(?:campus|student|college|university|social) (?:life|lyf|experience|culture|vibes?|environment|atmosphere)"
    r"(?: (?:and|&) (?:campus )?(?:facilities|amenities|infrastructure))?"
    r"|campus(?: facilities| infrastructure| amenities)?(?: and student life)?|(?:life|daily life|a typical day|a day) (?:like )?"
    r"(?:at sru|at sr university|on campus|in sru)"
    r"|facilities (?:on (?:the )?campus|at sru)|infrastructure at sru)"
    r"(?: like| available)?(?: (?:at|in|of) (?:sru|sr university))?(?: like| available)?(?: in (?:brief|detail))?")
_AFTER_CLASS = re.compile(
    r"(?:(?:what (?:can|do) (?:students|i|we|you) (?:even )?do|what is there to do|things to do) "
    r"(?:for fun|after class(?:es)?|outside class|beyond academics)"
    r"|how do students spend their free time|anything to do outside class)"
    r"(?: at sru| on campus| there| here)?")
_EXPERIENCE = re.compile(rf"(?:tell me about |what is |what[’']s |describe )?(?:the )?(?:full |complete ){_SRU} experience")


def _question(message: str) -> str:
    q = _normal(message)
    q = re.sub(r"^(?:please |briefly |as a parent,? |in brief,? |(?:hi|hey),? |can you |could you )+", "", q)
    return re.sub(r",? (?:please|briefly|in (?:detail|brief|short|simple words|\w+ (?:lines?|sentences?)))$", "", q)


def _campus_only(q: str) -> bool:
    return bool(_CAMPUS.fullmatch(q) or _AFTER_CLASS.fullmatch(q) or
                re.fullmatch(rf"(?:why (?:(?:should i )?(?:choose|join) )?|is ){_SRU} "
                             r"(?:good )?for (?:campus(?: life| facilities)?|student life|student activities)", q))


def matches(message: str) -> bool:
    q = _normal(message)
    if not q or len(q) > 220:
        return False
    q = _question(q)
    if _CHOICE.fullmatch(q) or _YOUNG.fullmatch(q) or _EXPERIENCE.fullmatch(q) or _campus_only(q):
        return True
    if re.search(r"^(?:can i|how (?:can|do) i) |\b(?:compare|vs|over|better than|instead of|fees?|"
                 r"scholarships?|apply|eligible|guarantee\w*)\b", q):
        return False
    head = _DECISION.match(q)
    if head:
        tail = q[head.end():].strip()
        return not tail or bool(_FOCUS.fullmatch(tail))
    return fact_service.is_join_decision(q, standalone=True)


_DEFAULT = ("academics", "placements", "innovation", "rankings", "campus", "research", "international")
_CHIPS = {
    "academics": "Explore UG & PG programmes", "innovation": "SRiX facilities",
    "placements": "Placements at SRU", "rankings": "Rankings & achievements",
    "campus": "Campus life", "research": "Research & innovation", "international": "Study abroad",
    "accreditation": "Accreditation", "about": "Rankings & achievements",
    "scholarships": "Scholarships",
}

PUBLIC_TOPICS = frozenset(_CHIPS.values())
# These three overview actions have no dedicated card. Keep the selected topic narrow.
_RELATED = {
    _CHIPS["rankings"].lower(): ["rankings"],
    _CHIPS["research"].lower(): ["research", "innovation"],
    _CHIPS["accreditation"].lower(): ["accreditation"],
}


# Six editorial priorities from the admissions drafts. Claims always come from live records.
_THEMES = {
    "general": ("academics", "rankings", "placements", "innovation", "campus", "research", "international"),
    "young": ("about", "rankings", "international", "placements", "academics"),
    "research": ("research", "innovation", "academics", "rankings", "international"),
    "rankings": ("rankings", "accreditation"),
    "career": ("academics", "placements", "innovation", "international", "scholarships"),
    "experience": ("campus", "academics", "international", "scholarships", "innovation", "research"),
}


def _theme(q: str) -> str:
    if _YOUNG.fullmatch(q):
        return "young"
    if _EXPERIENCE.fullmatch(q) or _campus_only(q):
        return "experience"
    if re.search(r"\b(?:rankings?|achievements)\b", q):
        return "rankings"
    if re.search(r"\b(?:research|innovation|startups?|entrepreneurship|unique|different|stand out|special)\b", q):
        return "research"
    if re.search(r"\b(?:careers?|jobs?|placements?|internships?|projects?|practical|hands-on)\b", q):
        return "career"
    return "general"


def _sentence(fact: VerifiedFact, *, include_high: bool = False) -> str:
    if fact.fact_id == fact_service.PLACEMENT_PACKAGES:
        value = fact_service.engineering_average(fact.metadata)
        if not value:
            return ""
        line = f"SRU reports an average package of **{value}** across engineering disciplines."
        highs = fact.metadata.get("highest_by_year")
        if include_high and highs and fact.metadata.get("top_offers_listed_including_internship"):
            year, amount = max(highs.items(), key=lambda pair: pair[1])
            line += f" Its highest listed offer was **₹{amount:g} LPA in {year}**, including the internship."
        return line
    return fact.metadata.get("overview", "")


@dataclass(frozen=True)
class Overview:
    facts: list[VerifiedFact]
    course: str
    programme: str
    style: str
    count: int
    repeat: bool
    parent: bool
    related: bool
    theme: str
    choosing: bool
    campus_only: bool

    @property
    def topic(self) -> str:
        return "campus_life" if self.campus_only else "about"

    def evidence(self) -> str:
        block = fact_service.format_facts_for_prompt(self.facts, lead_with_rank=False)
        if self.course:
            block += "\n" + _passage_block("Programme options", fees.load_data()["source_document"], self.course)
        return block

    def direction(self) -> str:
        from app.services.prompt_service import render_prompt
        focus = "campus life and facilities only" if self.campus_only else self.theme
        if self.choosing:
            focus = "how to choose a university, with SRU as an example"
        notes = [render_prompt("university_overview_v2", focus=focus, outline=self.recovery()[0])]
        if self.related:
            notes.append("Answer only the selected topic. Preserve the year, category and scope.")
        if self.programme:
            notes.append(f"Focus on {self.programme}. Keep institution-wide opportunities separate.")
        if self.parent:
            notes.append("Address the parent directly. Distinguish student support from outcomes.")
        if self.repeat:
            notes.append("Build on the last reply with a different concrete example or perspective.")
        if self.style == "lines":
            notes.append(f"Write {self.count} short sentence(s), one per line, without a heading.")
        elif self.style == "points":
            notes.append(f"Give {self.count} distinct supported reasons in a compact list.")
        elif self.style == "detail":
            notes.append("Group related evidence and explain the relevance of each point.")
        else:
            notes.append("Choose two or three useful examples. A short paragraph is often enough.")
        return "\n".join(notes)

    def recovery(self) -> tuple[str, list[dict]]:
        """Assemble only active, traceable claims when the provider cannot give a useful answer."""
        high = self.theme == "career" and self.style != "lines"
        claims = [(_sentence(f, include_high=high), f.fact_id, f.source) for f in self.facts]
        if self.course:
            policy = fees.load_data()
            course = (self.course, policy["policy_id"], policy["source"])
            if self.repeat and self.count > 1:
                claims.insert(1, course)
            else:
                claims.insert(0, course)
        claims = claims[:self.count]
        lines = [line for line, _, _ in claims]
        if self.style in {"points", "detail"}:
            text = "\n".join(f"- {line}" for line in lines)
        elif self.style == "lines":
            if self.choosing:
                lines[0] = "Compare SRU with other universities on course content, total costs, outcomes and campus life."
                if self.count > 1:
                    # Use the first selected example and cite only the examples that fit.
                    lines[1:] = [line for line, _, _ in claims[:-1]]
                    claims = claims[:-1]
            text = "\n".join(lines)
        else:
            text = " ".join(lines[:2]) + ("\n\n" + " ".join(lines[2:]) if lines[2:] else "")
        if self.choosing and self.style != "lines":
            text = ("Compare the same course at each university. Check the syllabus, practical work, total cost "
                    "after scholarships, placement results for your branch and daily life on campus."
                    "\n\n" + text)
        return text, [{"document_id": key, "title": title} for _, key, title in claims]

    def remember(self, state: dict, sources: list[dict]) -> list[str]:
        # Persist IDs only. Prefer sources actually used over the entire candidate set.
        used = {s["document_id"].removeprefix("fact:") for s in sources if s.get("document_id")}
        picked = [f.fact_id for f in self.facts if f.fact_id in used]
        if not picked:
            picked = [f.fact_id for f in self.facts[:self.count]]
        return ([fid for fid in state.get("facts_shown") or [] if fid not in picked] + picked)[-30:]

    def chips(self, answer: str = "") -> list[str]:
        if self.campus_only:
            return ["Student clubs", "Events at SRU", "Sports facilities", "Hostel life"]
        topics = [f.metadata["aspect"] for f in self.facts]
        mentioned = [a for a in fact_service.detect_aspects(answer) if a in topics]
        suggestions = list(dict.fromkeys(_CHIPS[key] for key in [*mentioned, *topics, *_DEFAULT]))
        if self.programme:
            suggestions = [f"{self.programme} placements", f"{self.programme} eligibility",
                           *[s for s in suggestions if s not in {_CHIPS["academics"], _CHIPS["placements"]}]]
        return suggestions


def _priorities(q: str, previous: str, key: str | None, parent: bool) -> list[str]:
    # Explicit interests outweigh earlier turns. Never let an unrelated policy crowd out a reason to join.
    interests = [a for a in fact_service.detect_aspects(q) if a in _DEFAULT and "worth" not in q]
    if not interests and not matches(previous):
        interests = [a for a in fact_service.detect_aspects(previous) if a in _DEFAULT][:1]
    if re.search(r"\b(?:careers?|jobs?)\b", q):
        interests.insert(0, "placements")
    if parent:
        interests += ["placements", "campus", "academics"]
    if key == "bsc_agri" or "agriculture" in q:
        interests.insert(0, "accreditation")
    elif key or "engineering" in q or "btech" in q:
        interests += ["accreditation", "academics", "placements"]
    elif "research" in interests:
        interests += ["innovation", "rankings", "campus"]
    elif "innovation" in interests:
        interests += ["academics", "research", "campus"]
    elif re.search(r"\b(?:special|stand out|sets|different|unique)\b", q):
        interests += ["innovation", "research", "campus"]
    elif re.search(r"\b(?:achievements|statistics|numbers|convince|persuade)\b", q):
        interests += ["rankings", "placements", "research"]
    elif re.search(r"\b(?:about|describe|overview|introduce|what is)\b", q):
        interests += ["campus", "academics", "innovation"]
    elif re.search(r"\b(?:placements?|careers?|jobs?|worth|recommend|join|consider)\b", q):
        interests += ["placements", "academics", "rankings"]
    return list(dict.fromkeys([*interests, *_DEFAULT]))


def prepare(message: str, state: dict, history: list, *, parent: bool = False,
            button: bool = False) -> Overview | None:
    q = _normal(message)
    related = _RELATED.get(q) if button else None
    more = bool(_MORE.fullmatch(q))
    if not (more or related or matches(q)):
        return None
    previous = next((h["text"] for h in reversed(history) if h.get("role") == "user" and h.get("text")
                     and not _MORE.fullmatch(_normal(h["text"]))), "")
    if more:
        q = _normal(previous)
        if not matches(q):
            return None
    question = _question(q)
    choosing = bool(_CHOICE.fullmatch(question))
    campus_only = _campus_only(question)
    theme = _theme(question)
    if programme_catalogue.not_on_card(q):
        return None
    key = fees.find_program(q)
    if not key and not re.search(r"\b(?:agriculture|engineering|btech)\b", q):
        key = state.get("active_program")
    policy = fees.load_data()
    if key not in policy["programs"] or not policy.get("verified"):
        key = None
    programme = fees.short_name(key) if key else ""
    specs = fees.specialisations(key) if key else []
    course = ""
    if related or campus_only:
        programme = ""
        key = None
    elif specs:
        course = f"**{programme}** at SRU offers tracks such as " + programme_catalogue.join_names(specs[:3]) + "."
    elif key and (years := policy["programs"][key].get("duration_years")):
        course = f"SRU offers **{programme}** as a {years}-year programme."

    parent = parent or bool(re.search(r"\b(?:parent|my child|my son|my daughter)\b", q))
    count, style = 3, "prose"
    requested = _COUNT.search(q)
    if requested and not more:
        word = requested[1]
        count = int(word) if word.isdigit() else "zero one two three four five six".split().index(word)
        style = "lines" if requested[2].startswith(("line", "sentence")) else "points"
    elif re.search(r"\b(?:briefly|brief|short)\b", q) or q in {"why sru", "why sr university"}:
        count, style = 2, "lines"
    elif re.search(r"\b(?:convince|persuade|advantages|benefits)\b", q):
        count, style = 3, "points"
    elif re.search(r"\b(?:detail|statistics|numbers|achievements)\b", q):
        count, style = 5, "detail"

    if related:
        count, style = 3, "detail"
    elif style == "prose" and (choosing or campus_only or theme != "general" or not (programme or parent)):
        count, style = (3 if campus_only or choosing else 4), "detail"
    elif style == "prose" and state.get("facts_shown") and (more or matches(previous)):
        last = next((h["text"] for h in reversed(history) if h.get("role") in {"model", "assistant"}), "")
        if not re.search(r"^(?:[-•*]|\d+[.)]) ", last, re.M):
            style = "points"
    priorities = _priorities(q, previous, key, parent)
    if related:
        aspects = related
    elif campus_only:
        aspects = ["campus"]
    elif theme == "rankings":
        aspects = list(_THEMES[theme])
    else:
        # Retain a named programme, parent or previously expressed interest.
        order = _THEMES[theme]
        if key or parent or (theme == "general" and not choosing and priorities != list(_DEFAULT)):
            order = priorities
        elif theme in {"career", "research"} and priorities[0] in order:
            order = [priorities[0], *order]
        aspects = list(dict.fromkeys([*order, *_DEFAULT]))
    records = fact_service.retrieve(q, k=24, aspects=aspects)
    seen = state.get("facts_shown") or []
    recent = {fid: i for i, fid in enumerate(seen)}
    eligible = []
    for f in records:
        if not _sentence(f):
            continue
        if f.fact_id == fact_service.PLACEMENT_PACKAGES and (key or parent):
            continue
        if (f.fact_id == "fact.rankings.icar_accreditation" and not related and theme != "rankings"
                and "agriculture" not in q and key != "bsc_agri"):
            continue
        if f.fact_id == "fact.rankings.accreditations_charter" and key not in {
                "btech_cse", "btech_ece", "btech_eee", "btech_mech", "btech_civil"} and "engineering" not in q and not related and theme != "rankings":
            continue
        if f.fact_id in {"fact.international.iep", "fact.scholarships.merit_summary"}:
            if f.fact_id == "fact.international.iep" and key not in {None, "btech_cse", "btech_ece", "btech_iep"}:
                continue
            # Keep scholarship amounts and pathway tuition in the fee flow.
            f = f.model_copy(update={"statement": _sentence(f)})
        eligible.append(f)
    # After excluding inapplicable claims, interleave subjects again. Keep a directly requested
    # subject in scope on repeats, choosing its least recently used evidence first.
    primary = aspects[0] if re.search(r"\b(?:research|innovation|startups?|placements?|careers?|"
                                        r"rankings|campus life|study abroad|internships?)\b", q) else None
    if theme in {"young", "experience", "career"}:
        # Programme-specific international pathways stay with study abroad questions.
        eligible = [f for f in eligible if f.fact_id != "fact.international.iep"]
    if theme == "research" and "research" in q:
        # The THE record also carries the research-quality rank.
        eligible.sort(key=lambda f: f.fact_id != "fact.rankings.the_2027_research")
    eligible.sort(key=lambda f: recent.get(f.fact_id, -1))
    first = {}
    for fact in eligible:
        first.setdefault(fact.metadata["aspect"], fact.fact_id)
    eligible.sort(key=lambda f: (
        f.metadata["aspect"] != primary if primary else False,
        f.fact_id in recent, first[f.metadata["aspect"]] != f.fact_id,
        recent.get(f.fact_id, -1), aspects.index(f.metadata["aspect"]),
    ))
    if campus_only:
        facilities = bool(re.search(r"facilit|infrastructure|amenities", question))
        order = ["fact.campus.life", "fact.campus.sports", "fact.campus.everyday",
                 "fact.campus.projects", "fact.infrastructure.laboratories_count", "fact.campus.schedule"]
        if facilities:
            order.insert(0, "fact.infrastructure.laboratories_count")
        elif _AFTER_CLASS.fullmatch(question):
            order.insert(0, "fact.campus.projects")
        elif re.search(r"\b(?:typical day|daily life|a day)\b", question):
            order.insert(0, "fact.campus.schedule")
        # Rotate on a repeat, but keep a new, specific request (e.g. class hours) first.
        rotate = more or _question(previous) == question
        eligible.sort(key=lambda f: (f.fact_id in recent if rotate else False,
                                     order.index(f.fact_id) if f.fact_id in order else len(order)))
    if theme == "career" and not (key or parent or related) and primary == "placements":
        if (rate := fact_service.reported_campus_rate()) and rate.fact_id not in recent:
            eligible.insert(1, rate)
    if not eligible:
        return None
    count = min(count, len(eligible) + bool(course))
    return Overview(eligible[:max(count, 4)], course, programme, style, count, bool(seen), parent, bool(related),
                    theme, choosing, campus_only)


_FIGURES = re.compile(
    r"\b([0-9][0-9,]*)\+?[ -]+(?:(?:student|research|patent|green) )?"
    r"(clubs?|events?|papers?|publications?|applications?|acres?|startups?)\b"
)


def _figures(body: str) -> set[tuple[str, str]]:
    """Keep the subject with its count so that swapped club and event totals fail validation."""
    return {(n.replace(",", ""), subject.replace("publications", "papers"))
            for n, subject in _FIGURES.findall(body.lower())}


_APPROXIMATE_CLUBS = re.compile(
    r"\b(?:(?:over|more than|at least|around|about|nearly)\s+\d+|\d+\s*(?:\+|plus))"
    r"\s+(?:student(?:-run)?\s+)?clubs?\b", re.I)
# Do not let two facilities share a location, and never place the gym or sports area at Block 1 (the old handbook
# line; SRU, 22 Dec 2026: the sports area is beside Block 3). A correct location between them ends the match, so
# "gym beside Block 3 and badminton beside SRiX" stays valid.
_GYM = r"\b(?:gym(?:nasium)?s?|sports\s+(?:area|complex|facilities))\b"
_COURT = r"\bbadminton(?:\s+courts?)?\b"
_BLOCK_ONE = r"\b(?:block[- ]?(?:1|i|one)|first\s+block)\b"
_BLOCK_THREE = r"\bblock[- ]?(?:3|iii|three)\b"
_SRIX = r"\bsrix\b"
_LOCATION = r"\s+(?:is |are )?(?:located )?(?:beside|by|near|behind|at|in|next to)\s+(?:the )?"
_WRONG_VENUE = re.compile(
    rf"(?:{_GYM}(?:\s+(?:and|&)\s+(?:the )?{_COURT})?{_LOCATION}(?:{_SRIX}|{_BLOCK_ONE})"
    rf"|{_COURT}(?:\s+(?:and|&)\s+(?:the )?{_GYM})?{_LOCATION}(?:{_BLOCK_ONE}|{_BLOCK_THREE}))", re.I)


def needs_recovery(text: str, overview: Overview) -> bool:
    """A clarification alone, a brochure slogan or a stale salary is not an overview."""
    plain = text.replace("*", "").strip()
    if re.search(r"\b(?:which matters most|what matters most|what are your priorities)\b.*\?$", plain, re.I):
        return True
    if not plain or (plain.endswith("?") and not re.search(r"[.!]\s", plain)):
        return True
    if _APPROXIMATE_CLUBS.search(plain) or _WRONG_VENUE.search(plain):
        return True
    if re.search(r"\b(?:guarantee[sd]? (?:(?:a|all|your|every) )?(?:jobs?|admission|placements?)|100% placements?(?! assistance)|"
                 r"top-tier|premier|mobile number|apply now|admission\.sru\.edu|call you back)\b", plain, re.I):
        return True
    if re.search(r"\b(?:tuition|fees?|scholarship)\b", plain, re.I) and "₹" in plain:
        return True
    if not re.search(r"\b(?:SRiX|CSSP|NIRF|QS|THE World|research quality|ICAR|NBA|UGC|Sparkrill|Lumina|PRAGATHI|Warangal|"
                     r"mentor\w*|internships?|labs?|laborator\w*|interviews?|patents?|clubs?|coding|curriculum|"
                     r"prototyp\w*|maker spaces?|speciali[sz]ations?|accredit\w*|projects?|startups?|\d+)\b", plain, re.I):
        return True
    # Rankings, accreditation, awards and patent grants are different claims.
    if re.search(r"\b(?:won|winner of|awards?|all (?:the )?b\.?tech (?:courses|programmes|programs|branches)"
                 r"|2,?700\+? (?:patents? granted|granted patents?)|19th (?:among |in )?(?:all )?(?:india['’]s )?private universities)\b",
                 plain, re.I):
        return True
    if overview.campus_only and re.search(r"\b(?:pool|swimming|guarantee\w*)\b", plain, re.I):
        return True
    if overview.choosing and not re.search(r"\b(?:compare|check|look for|weigh|consider|ask|shortlist|start with)\b", plain, re.I):
        return True
    if overview.campus_only and (not re.search(
            r"\b(?:clubs?|sports?|events?|hostels?|gym|labs?|library|campus|festivals?|Sparkrill|Lumina|PRAGATHI|Wi-Fi)\b", plain, re.I)
            or re.search(r"\b(?:placements?|NIRF|QS|rankings?|packages?|admissions?|fees?)\b", plain, re.I)):
        return True
    # Use the complete, attributed headline or fall back to the outline. A percentage
    # in a model paraphrase can silently turn assistance into a placement outcome.
    rest = plain
    for fact in overview.facts:
        if fact.fact_id == "fact.placements.reported_campus_rate":
            rest = rest.replace(_sentence(fact).replace("*", ""), "", 1)
    if re.search(r"\d+(?:\.\d+)?\s*(?:%|percent\b)", rest, re.I):
        return True
    if reported := _figures(plain):
        supported = _figures(" ".join(f.statement + " " + _sentence(f) for f in overview.facts))
        if not reported <= supported:
            return True
    salary = re.search(r"\b(?:lpa|lakhs?)\b", plain, re.I)
    if salary and not any(f.fact_id == fact_service.PLACEMENT_PACKAGES for f in overview.facts):
        return True
    if salary and re.search(r"\b(?:average|avg|mean)\b", plain, re.I):
        amount = fact_service.engineering_average()
        actual = re.sub(r"\s*(?:–|—|-|\bto\b)\s*₹?", "–", plain.lower().replace("₹", ""))
        if not amount or amount.lstrip("₹").lower() not in actual or not re.search(r"\bengineering\b", plain, re.I):
            return True
    if salary and re.search(r"\b(?:highest|peak|maximum|top)\b", plain, re.I):
        packages = next(f for f in overview.facts if f.fact_id == fact_service.PLACEMENT_PACKAGES)
        if not re.search(r"\binternships?\b", plain, re.I):
            return True
        highs = packages.metadata.get("highest_by_year", {})
        if not any(year in plain and f"{value:g} lpa" in plain.lower() for year, value in highs.items()):
            return True
    if overview.style == "points" and len(re.findall(r"^(?:[-•*]|\d+[.)]) ", text, re.M)) != overview.count:
        return True
    if overview.style == "lines" and len([line for line in plain.splitlines() if line.strip()]) != overview.count:
        return True
    return False
