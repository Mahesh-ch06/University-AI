"""Choose whose admission journey is being discussed before any flow writes to memory.

A session identifies the contact. A relation identifies a temporary applicant only inside the
authorized conversation. The working copy lets old flows, including tool calls, use the same
memory API while a comparison or scenario cannot change a confirmed application.
"""
from __future__ import annotations

import contextvars
import copy
import re
from dataclasses import dataclass

from . import comparisons, estimates, fees, guidance, programme_catalogue
from .lingo.normalize import understood

# Only these fields travel with the contact when the applicant changes.
SHARED = frozenset("""
name name_due phone city address_by_name name_asked welcome_actions_shown is_parent language
preferred_language preferred_script preferred_language_other language_onboarding
auto_language_switch language_lock language_preference_updated_at last_detected_language last_active_at no_calls
""".split())
COMMON_STATE = frozenset("""
meaningful_count messages_seen asked_before name_waits_until unanswered intro_pending intro_chips intro_about next_asked next_used next_open next_left abuse_count welcome_actions_shown videos_shown video_topics name_asked campus_links_status
language preferred_language preferred_script last_detected_language language_turn language_override
active_response_script active_conversation_language language_detection_confidence
suggestion_trail suggestion_visited chips_shown place offers_quiet update_receipts
""".split())
# Suspended academic steps can resume. Consent to act on an older request cannot.
PENDING = frozenset("""
confirm_lead pending_action pending_phone pending_name pending_turns pending_visit_date
awaiting_date_confirmation awaiting_name gate_pending gate_asked update_offer declined_offer
""".split())
MAX_APPLICANTS = 8
ROLE = {
    "son": ("son", "boy", "abbayi", "abbai", "abbayiki", "koduku", "kodukuki", "beta", "bete", "mulga",
            "mulala", "కుమారుడు", "కొడుకు", "అబ్బాయి", "बेटा", "बेटे", "मुलगा", "मुलाला", "मुलाचा", "मुलाची", "అబ్బాయికి", "కొడుక్కి", "కొడుకుకి", "కుమారుడికి", "बेटे को"),
    "daughter": ("daughter", "girl", "ammayi", "ammayiki", "kuthuru", "kooturu", "koothuru", "beti",
                 "mulgi", "mulila", "కూతురు", "అమ్మాయి", "कुमारी", "बेटी", "मुलगी", "मुलीला", "मुलीची", "मुली", "కూతురికి", "కూతురుకు", "అమ్మాయికి", "కుమార్తె", "beti ko"),
    "brother": ("brother", "bhai", "tammudu", "anna"), "sister": ("sister", "behen", "chelli", "akka"),
    "niece": ("niece",), "nephew": ("nephew",), "cousin": ("cousin",),
    "student": ("child", "kid", "student", "applicant"),
}
_ALIASES = {w: k for k, names in ROLE.items() for w in names}
_RELATION = re.compile(
    r"(?<!\w)(?P<owner>my|our|for my|na|naa|ma|maa|nanna|mera|meri|mere|majha|maza|mazi|majhi|majhya|mazya|hamara|hamari|"
    r"నా|మా|मेरा|मेरी|मेरे|माझा|माझी|माझ्या|हमारे|हमारी|हमारा|for|the|an?|another|other)\s+"
    r"(?:(?P<which>other|another|first|second|older|elder|eldest|younger|youngest|second-born|different)\s+)?"
    r"(?P<role>" + "|".join(map(re.escape, _ALIASES)) + r")(?!\w)", re.I)
_MALE = re.compile(r"(?<!\w)(?:he|him|his|vaadu|vadu|ataniki|athani|atanidi|vaadi|vadiki|uska beta|tyala|tyacha|vaadiki|అతని|వాడికి|అతనికి|त्याला|त्याची|त्याचा)(?!\w)", re.I)
_FEMALE = re.compile(r"(?<!\w)(?:she|her|hers|aame|ameki|aameki|aameku|tila|ticha|tichi|ఆమె|ఆమెకి|ఆమెకు|तिला|तिची|तिचा)(?!\w)", re.I)
_SELF = re.compile(
    r"\b(?:for myself|about myself|for me instead|my own (?:marks|fees?|application|admission)|back to me|"
    r"i (?:want|plan|would like) to (?:study|pursue|enrol in)|i(?:'m| am) interested in studying)\b", re.I)
_ACADEMIC = re.compile(r"\b(?:fee[s]?|marks?|rank|score[ds]?|study|studying|wants?|interested|apply|join|"
                       r"scholarship|eligib\w*|admission|course|program\w*|board|cbse|inter|hostel|day[ -]?scholar|transport|room|bus|accommodation|sharing)\b|%", re.I)
_CONDITIONAL = re.compile(
    r"(?<!\w)(?:what if|suppos(?:e|ing)|imagin[e]|assum(?:e|ing)|hypothetic\w*|in case|if (?:i|he|she|we|they|my|our|an? student|someone)\b|"
    r"would (?:i|he|she|we) (?:get|pay) if|let['’]?s say|projected|expected|expect(?:ing|s)?|predicted|"
    r"agar|yadi|jar|ayithe|aithe|ayite|aite|vaste|vasthe|vachina|anukunte|anukundam|mil[eia] toh?|"
    r"mila(?:le|li) tar|samjho|samja|అయితే|వస్తే|అనుకుంటే|ఒకవేళ|अगर|यदि|मान लो|जर|समजा|मिळाले तर|मिळालेत तर)(?!\w)", re.I)
_CHOICE = re.compile(
    r"(?<!\w)(?:switch|change(?:d)? (?:my |his |her )?(?:course|branch|mind|program\w*)|instead|i meant|"
    r"(?:want[s]?|prefer[s]?|choose[s]?|select(?:ed)?|opt(?:ed)? for|pursu(?:e|ing)|study|joining|interested in|"
    r"apply(?:ing)? for|admission (?:in|to))\s+(?!(?:to )?(?:know|see|visit|compare|learn about|ask|check|"
    r"information|details|directions))|kavali|chahiye|pahije|కావాలి|चाहिए|पाहिजे)(?!\w)", re.I)
_SIDE = re.compile(
    r"\b(?:where|location|block|campus|directions?|buildings?|classrooms?|labs?|laborator\w*|placements?|"
    r"companies|recruiters?|faculty|facilities|rankings?|alumni|sports?|events?|library|clubs?|fests?|"
    r"tours?|visiting|videos?|curriculum|syllabus|accreditation|internships?|students? (?:study|enrolled)|"
    r"how many|transport|bus routes?|gym|timings?)\b", re.I)
_QUESTION = re.compile(r"\?|\b(?:what|how|tell|explain|is|are|can|does|about|compare|versus|vs|difference)\b", re.I)
_COMPARISON = re.compile(r"\b(?:compar\w*|versus|vs|difference between|which is better)\b", re.I)
_RESULT = re.compile(r"\b(?:got|scored|obtained|secured|actual|correct(?:ion|ed)?|received|has|have|had)\b", re.I)
_PREFERENCE = re.compile(r"\b(?:day[ -]?scholar|no hostel|i(?:'ll| will) stay|switch|change|choose|add|remove)\b", re.I)


def _owned_relations(text: str):
    for match in _RELATION.finditer(text):
        if match["owner"].casefold() not in {"a", "an", "the", "for"} or match["which"]:
            yield match


def only_names_who(message: str) -> bool:
    """"What about my brother?", "for my sister": who it is about, and nothing else."""
    text = " ".join(understood(message).split())
    whose = list(_owned_relations(text))
    if not whose:
        return False
    for match in reversed(whose):
        text = text[:match.start()] + " " + text[match.end():]
    return not re.sub(r"(?i)\b(?:ok(?:ay)?|and|now|so|then|please|what|how|about|for|show|me|again|the|same|i|am|i['’]?m|asking|"
                      r"estimate|result|scholarship|one|s)\b|[\W_]+", "", text)


def only_goes_back(message: str) -> bool:
    """"OK, back to mine": the student's own estimate again."""
    return bool(re.fullmatch(r"(?:\W|\b(?:ok(?:ay)?|and|now|so|then|please|let['’]?s|go|come|get|what|about|show|me|again)\b)*"
                             r"(?:back\s+to\s+(?:my\s+own|mine)|my\s+own|mine)(?:\W|\b(?:one|again|now|please|then)\b)*",
                             " ".join(understood(message).split()), re.I))


def names_relative(message: str) -> bool:
    """Recognize a family question before the generic course-price shortcut."""
    return any(_owned_relations(understood(message)))


def _resolve(text: str, current: str, known: set[str]) -> tuple[str, str | None]:
    """Return an existing or new local alias, or one question when the target is ambiguous."""
    mentions = []
    for m in _owned_relations(text):
        kind = _ALIASES[m["role"].casefold()]
        owner, which = m["owner"].casefold(), m["which"]
        if kind in {"brother", "sister"} and re.search(r"\b(?:alumn\w*|studies|studying|already|concession|discount)\b", text, re.I):
            continue  # evidence for a sibling concession, not a second applicant
        if kind == "student" and not which and owner not in {"another", "other"}:
            if len(known - {"self"}) > 1:
                return current, "Which applicant do you mean?"
            if current != "self":
                continue
        alias = kind
        if which or owner in {"another", "other"}:
            order = (which or owner).lower()
            alias += "_1" if order in {"first", "older", "elder", "eldest"} else "_2"
        same = {k for k in known if k.split("_")[0] == kind}
        if alias == kind + "_1" and kind in same:
            alias = kind
        if alias == kind and not which and len(same) == 1:
            alias = next(iter(same))
        if alias == kind and not which and len(same) > 1:
            return current, f"Which {kind} do you mean, the first or the second?"
        mentions.append(alias)
    if len(set(mentions)) > 1 or re.search(r"\b(?:son and (?:my )?daughter|daughter and (?:my )?son)\b", text, re.I):
        return current, "Which applicant should we look at first?"
    if mentions:
        return mentions[0], None
    if _SELF.search(text):
        return "self", None
    if not _ACADEMIC.search(text) and not _CHOICE.search(text) and not re.search(r"\b(?:again|continue|previous|same|actually)\b", text, re.I):
        return current, None
    male, female = bool(_MALE.search(text)), bool(_FEMALE.search(text))
    if male or female:
        kinds = {"son", "nephew", "brother"} if male else {"daughter", "niece", "sister"}
        matches = [k for k in known if k.split("_")[0] in kinds]
        if len(matches) > 1 or (male and female) or (not matches and current != "self" and
                current.split("_")[0] not in {"student", "cousin"}):
            return current, "Which applicant is this for?"
        if matches:
            return matches[0], None
    if len(known - {"self"}) > 1 and re.search(r"(?<!\w)(?:their|they|both|that one|the other one|uska|uske|uski|usko|unke|unki|tanaki|tana|iddariki|उसकी|उसके|उसका|उसको|వాళ్ళకి|తనకి)(?!\w)", text, re.I):
        return current, "Which applicant should I use for this?"
    return current, None


@dataclass
class Turn:
    session: str
    conversation: str | None
    person: str
    profile: dict
    state: dict
    original_profile: dict
    original_state: dict
    archive: dict
    scenario: bool
    aside: bool
    named: str | None
    clarify: str | None = None
    open: bool = True
    pending_rank: int | None = None
    anonymous: bool = False

    @property
    def temporary(self):
        return self.scenario or self.aside or bool(self.clarify)

    @property
    def switched(self):
        """This message is about someone other than the message before it."""
        return self.person != self.original_state.get("active_applicant", "self")

    def history(self, items):
        if self.anonymous:
            return []
        # DB-loaded unlabelled messages cannot establish whose score was typed.
        return [h for h in items if h.get("applicant", "self") == self.person and not h.get("scenario")]

    def result(self):
        """Publish only the selected applicant. Preserve all other slots and the primary contact."""
        profile, state = self.profile, self.state
        if self.temporary:
            state = dict(self.original_state)
            state.pop("rank_question", None)
            # The previous card has left the screen. Only carry a fresh offer,
            # never the temporary programme or its academic details.
            state.pop("update_offer", None)
            if self.aside and self.state.get("update_offer"):
                state["update_offer"] = self.state["update_offer"]
            if self.scenario:
                state["preview_last"] = True
            if self.pending_rank and self.person == self.original_state.get("active_applicant", "self"):
                state["rank_question"] = self.pending_rank
            for k in COMMON_STATE | {"gate_pending", "gate_asked", "deferred_fee", "active_topic", "shown_chips"}:
                if k in self.state:
                    state[k] = self.state[k]
            if self.aside and self.named:
                state["discussion_program"] = self.named
        elif state.get("active_program"):
            state.pop("discussion_program", None)
        # Identity belongs to the contact, never copy another applicant's marks into Settings.
        contact = dict(self.original_profile)
        contact.update({k: self.profile[k] for k in SHARED if k in self.profile})
        if self.temporary:
            return contact, state
        if self.person == "self":
            contact = profile
        elif self.person != "self":
            state["applicant_details"] = {k: v for k, v in profile.items() if k not in SHARED}
        if self.person != "self" or self.archive:
            state.update(active_applicant=self.person, other_applicants=self.archive)
        return contact, state


_current: contextvars.ContextVar[Turn | None] = contextvars.ContextVar("applicant", default=None)


def current(session: str, conversation=...) -> Turn | None:
    t = _current.get()
    if t and t.open and t.session == session and (conversation is ... or conversation == t.conversation):
        return t
    return None


def separate_contact() -> bool:
    t = _current.get()
    return bool(t and t.open and (t.temporary or t.person != "self"))


def close():
    t = _current.get()
    if t:
        t.open = False
    _current.set(None)


def resume_rank(message, state):
    """Resolve only an immediate reply to an ambiguous what-if rank. Never treat it as an actual result."""
    rank = state.get("rank_question")
    if isinstance(rank, int) and re.fullmatch(r"(?:(?:TG|AP|TS) )?(?:EAPCET|EAMCET|JEE(?: Main)?)", message.strip(), re.I):
        return f"What if I get {message.strip()} rank {rank}?"
    return message


def separate_results(message: str, state: dict) -> list[str]:
    """Only distinct, explicitly owned result statements. Ambiguous clauses still need clarification."""
    matches = list(_RELATION.finditer(message))
    if (len(matches) != 2 or message[:matches[0].start()].strip() or _CONDITIONAL.search(message)
            or "?" in message or not re.search(r"[.!;]\s*$", message[:matches[1].start()])):
        return []
    parts = [message[:matches[1].start()], message[matches[1].start():]]
    known = set(state.get("other_applicants") or {}) | {state.get("active_applicant", "self")}
    owners = set()
    for part in parts:
        owner, clarify = _resolve(part, "self", known)
        if (clarify or owner == "self" or owner in owners or not _RESULT.search(part)
                or re.search(r"\b(?:I|me|mine|we|they|both)\b", part, re.I)
                or re.search(r"\b(?:he|him|his)\b" if "daughter" in owner else r"\b(?:she|her|hers)\b", part, re.I)
                or len(re.findall(r"\d+(?:\.\d+)?\s*%", part)) != 1 or _COMPARISON.search(part)
                or re.search(r"\b(?:scholarship|rank|fees?|callback|call|visit|apply|percentile|discount)\b", part, re.I)):
            return []
        owners.add(owner)
    return parts if len(owners | known) <= MAX_APPLICANTS else []


_MY_RESULT = re.compile(r"\bmy\s+(?:own\s+|actual\s+|original\s+|first\s+|earlier\s+|previous\s+)?"
                        r"(?:estimate|estimation|results?|scholarship|quote|calculation|award)\b", re.I)


def start(message, session, conversation, profile, state, *, source=None, form=False, switch=None, reference=None):
    """Return None for ordinary single-student turns. No model, DB or new permanent profile."""
    text = understood(message) if source == "typed" else message
    prior = state.get("active_applicant", "self")
    archive = dict(state.get("other_applicants") or {})
    known = set(archive) | {prior}
    # A server-checked reply to a particular card inherits its owner unless the user names someone else.
    ref = (reference or {}).get("applicant")
    person, clarify = (prior, None) if form else _resolve(text, ref if ref in known else prior, known)
    if (person == prior != "self" and not form and not ref and not clarify and _MY_RESULT.search(text)
            and (archive.get("self") or {}).get(estimates.KEY) and estimates.read(text) == estimates.AGAIN):
        person = "self"                  # "Go back to my estimate", said while a brother's check is open
    if person not in known and len(known) >= MAX_APPLICANTS:
        person, clarify = prior, "Which existing applicant should we continue with? You can start a new chat for another student."
    named = switch or (None if programme_catalogue.not_on_card(text) else fees.find_program(text))
    scores = bool(re.search(r"\d", message) and re.search(
        r"%|\d\s*(?:/|out of)\s*\d|\b(?:marks?|rank|per\s*cent(?:age|ile)?|eapcet|eamcet|jee|scored?)\b", text, re.I))
    # "What if I'm asking for my daughter" introduces a different person. It is
    # distinct from "what if my daughter changes course" or an imagined result.
    condition = re.sub(r"\bwhat if (?:i['’]?m|i am|we are) (?:asking|enquiring) (?:for|about)\b", "", text, flags=re.I)
    scenario = not form and bool(_CONDITIONAL.search(condition) and (
        scores or named or re.search(r"\b(?:hostel|transport|day scholar|bus|scholarship|fees?)\b", text, re.I)))
    if (not form and scores and re.search(r"\b(?:calculate|recalculate|estimate|show)\b.*\b(?:using|with|assuming)\b", text, re.I)
            and not _RESULT.search(text) and not (state.get("fee_intake") or {}).get("waiting_for")
            and (state.get("active_applicant") or profile.get("percent") is not None or state.get("last_fee_args"))):
        scenario = True
    if scores and not form and re.search(r"\b(?:would|could|might|instead of|at around|roughly|perhaps)\b", text, re.I) and not _RESULT.search(text):
        scenario = True
    if (reference or {}).get("scenario"):
        scenario = True
    base = state if prior == person else archive.get(person, {})
    selected = base.get("active_program") or (base.get("fee_eval") or {}).get("program") or (base.get("fee_intake") or {}).get("program")
    if not selected and person == "self":
        selected = profile.get("program_interest")
    shared_spec = not form and fees.unqualified_aiml(text)
    if shared_spec:
        if selected and "AIML" in fees.specialisations(selected):
            named = selected
        else:
            named = None
    transfer = guidance.transfer_risk(text)
    if transfer and not form and re.search(r"\?|\b(?:if|can|could|would|what|how|will|agar|jar)\b", text, re.I):
        scenario = True
    compare = bool(_COMPARISON.search(text) or (named and comparisons.extract_targets(text)))
    # A concession picker may contain a campus topic (e.g. sports achievers).
    # It is a decision on the current applicant, not a read-only campus detour.
    from . import fee_plan
    concession_pick = bool(re.search(r"\b(?:apply|select|choose|add|use)\b", text, re.I)
                           and re.search(r"\bconcessions?\b", text, re.I)
                           and fee_plan.find_concessions(text))
    from . import fee_journey
    transport_answer = bool((base.get("fee_eval") or {}).get("awaiting") == "transport"
                            and fee_journey.transport_choice(text) is not None)
    explore = bool(_SIDE.search(text) and not _PREFERENCE.search(text) and not concession_pick and not transport_answer)
    committed = bool(base.get("selected_program") or base.get("fee_eval") or base.get("last_fee_args")
                     or base.get("fee_intake") or base.get("applicant_details") or person != "self")
    choice = bool(switch or _CHOICE.search(text) or (named and source == "button" and not explore))
    aside = not form and not scenario and not choice and (
        (compare and bool(selected)) or (explore and bool(named or selected) and not scores
                                        and not re.search(r"\b(?:book|request|schedule|callback|register)\b", text, re.I))
        or (named and selected and named != selected and committed and not scores and _QUESTION.search(text))
    )
    capture_facts = source == "typed" and scores and bool(_RESULT.search(text) or re.search(r"\b(?:inter|cbse|icse|mpc|bipc)\b", text, re.I))
    # Anonymous examples are not corrections to the last child's profile.
    anonymous = not form and scores and re.search(r"\b(?:a|another) student (?:has|gets|scores)\b", text, re.I)
    if anonymous:
        scenario = True
        person, clarify = prior, None
    if not (shared_spec or clarify or scenario or aside or person != "self" or state.get("active_applicant") or state.get("rank_question")
            or capture_facts or (source == "typed" and named and choice)):
        return None
    local = copy.deepcopy(state)
    local.pop("rank_question", None)
    local.pop("other_applicants", None)
    local.pop("active_applicant", None)
    if person != prior:
        archive[prior] = {k: v for k, v in local.items() if k not in COMMON_STATE | PENDING}
        # Language belongs to the conversation. A saved sibling from before this change
        # may still contain a stale override, including after the user cleared it.
        restored = {k: v for k, v in archive.pop(person, {}).items() if k not in COMMON_STATE}
        local = {**restored, **{k: v for k, v in local.items() if k in COMMON_STATE | {"gate_pending", "gate_asked"}}}
    details = local.pop("applicant_details", {})
    working = copy.deepcopy(profile if person == "self" else
                            {**{k: v for k, v in profile.items() if k in SHARED}, **details, "is_parent": True})
    if anonymous:
        # Keep the parent's language and contact gate, never a sibling's result, room or course.
        working = {k: v for k, v in profile.items() if k in SHARED}
        local = {k: v for k, v in local.items() if k in COMMON_STATE | {"gate_pending", "gate_asked"}}
    t = Turn(session, conversation, person, working, local, copy.deepcopy(profile), copy.deepcopy(state),
             archive, scenario, bool(aside), named, clarify, anonymous=bool(anonymous))
    if t.temporary:
        # No old confirmation or unrelated fee step can be consumed inside a comparison.
        for k in PENDING - {"gate_pending", "gate_asked"}:
            local.pop(k, None)
        if named and named != selected:
            for k in ("fee_eval", "fee_intake", "dialogue", "last_fee_args", "offer"):
                local.pop(k, None)
        if named:
            local.update(active_program=named, active_level=fees.program_level(named))
            working["program_interest"] = named
    _current.set(t)
    return t


async def capture(message: str, turn: Turn, profile: dict, state: dict) -> dict:
    """Merge validated facts even when the typed path returns without calling a tool."""
    from . import eligibility, fee_intake, memory

    if turn.aside or turn.clarify:
        return profile
    parsed = fee_intake.parse_details(message)
    program = turn.named or state.get("active_program") or profile.get("program_interest")
    pg = fees.is_pg_program(program)
    if (turn.scenario and not pg and parsed.get("eapcet_rank") and not re.search(
            r"\b(?:eamcet|eapcet|jee|tscet|tgeapcet|apeapcet)\b", message, re.I)):
        if profile.get("admission_route") == "jee_main":
            parsed["jee_rank"] = parsed.pop("eapcet_rank")
            parsed.pop("admission_route", None)
            parsed.pop("route_label", None)
        elif profile.get("admission_route") not in ("tg_eapcet", "ap_eapcet"):
            turn.pending_rank = parsed["eapcet_rank"]
            return profile
    changes = {}
    if turn.named and not parsed.get("qualifying_degree") and not _COMPARISON.search(message):
        changes["program_interest"] = turn.named
        if _CHOICE.search(message) or _RESULT.search(message) or turn.person != "self":
            state["selected_program"] = turn.named
            await memory.update_conversation_state(turn.session, turn.conversation, selected_program=turn.named)
        if turn.named != state.get("active_program"):
            updates = {"active_program": turn.named, "active_level": fees.program_level(turn.named)}
            if (state.get("fee_eval") or {}).get("program") not in (None, turn.named):
                updates.update(fee_eval=None, last_fee_args=None)
            state.update(updates)
            await memory.update_conversation_state(turn.session, turn.conversation, **updates)
    if not pg:
        for k in ("board", "board_key", "board_label", "academic_stage", "stage_label", "admission_route",
                  "route_label", "eapcet_rank", "jee_rank", "jee_percentile", "ib_score"):
            if parsed.get(k) is not None:
                changes[k] = parsed[k]
        if parsed.get("academic_stage"):
            changes["is_projected"] = parsed["academic_stage"] != "completed"
        stream = eligibility.parse_stream(message)
        if stream and not re.search(r"\b(?:requires?|need|compulsory|mandatory)\b", message, re.I):
            changes["stream"] = stream
        # _sync_marks intentionally skips a mixed marks + rank message. Both can be real.
        if (parsed.get("percent") is not None and (parsed.get("eapcet_rank") or parsed.get("jee_percentile"))
                and re.search(r"\d\s*%(?!ile)|out of|/\s*\d+", message, re.I)
                and 0 <= parsed["percent"] <= 100):
            changes["percent"] = parsed["percent"]
            if parsed.get("raw_marks") is None:
                await memory.remove_profile_keys(turn.session, "raw_marks", "max_marks")
            else:
                changes.update(raw_marks=parsed["raw_marks"], max_marks=parsed.get("max_marks"))
    if changes:
        return await memory.update_profile(turn.session, **changes)
    return profile
