"""The scholarship estimate a student already has, and what they say about it next (docs/116).

"Sorry, 895." "What changed?" "Recalculate." "What if I scored 950 instead?" "Show my actual result again."

Each applicant has one current estimate, kept in the conversation state under "estimate". Only the details it was
worked out from are stored, never an amount: every figure is asked of the fee calculator at the moment it is shown.
So a corrected mark replaces the result, and the marks before it stay only to answer "what changed?".
"""
from __future__ import annotations

import re

from . import eligibility, fee_intake, fee_plan, fees
from .lingo.normalize import english_gloss

KEY = "estimate"             # one applicant's own: never add it to applicants.COMMON_STATE

CORRECTED = "corrected"      # the marks on file were just replaced
CHANGED = "changed"          # what did that change?
AGAIN = "again"              # recalculate; show my result again
WHAT_IF = "what_if"          # a score they did not get

_INPUTS = ("percent", "raw_marks", "max_marks", "board", "degree_percent", "eapcet_rank", "jee_percentile",
           "jee_rank", "ib_score", "is_projected")

# ---- reading the message ----------------------------------------------------------------------------------------
_RESULT = r"(?:results?|estimates?|estimation|scholarships?|quotes?|awards?|calculations?|assessments?)"
_MINE = r"(?:(?:my|the|that|our)\s+)?(?:(?:actual|real|original|own|current|latest|updated|correct|saved|last|previous)\s+)?"
_LEAD = (r"(?:(?:ok(?:ay)?|so|now|and|then|wait|but|please|pls|hey|can\s+you|could\s+you|can\s+i|could\s+i|"
         r"i\s+want\s+(?:to|you\s+to)|let(?:['’]?s|\s+us|\s+me))[\s,.]+)*")
_TAIL = r"(?:\s+(?:again|now|please|pls|once\s+more|for\s+me|(?:for|to|on|with)\s+(?:it|me|this|that|(?:my\s+)?(?:new|corrected|updated)\s+marks)))*[\s.!?]*"
_CHANGED = re.compile(
    rf"{_LEAD}(?:what(?:['’]?s|\s+is|\s+has|\s+have|\s+all|\s+exactly)*\s+(?:changed?|different|the\s+(?:change|difference))|"
    rf"what\s+(?:difference|change)\s+(?:does|did|will)\s+(?:it|that|this)\s+make|"
    rf"(?:how|why)\s+(?:did|has|does|is)\s+(?:it|that|this|{_MINE}{_RESULT})\s+(?:changed?|different)|"
    rf"(?:did|has|does|will)\s+(?:it|that|this|{_MINE}{_RESULT})\s+changed?)"
    rf"(?:\s+(?:in|with|to|for)\s+(?:it|that|this|{_MINE}{_RESULT}))?{_TAIL}", re.IGNORECASE)
_AGAIN = re.compile(
    rf"{_LEAD}(?:(?:re-?\s?(?:calculate|compute|check|do|run|estimate)|(?:calculate|compute|estimate|check|work)(?=.*\bagain\b))"
    rf"(?:\s+(?:it|that|this|{_MINE}{_RESULT}))?(?:\s+out)?|update\s+{_MINE}{_RESULT}|"
    rf"(?:show|see|give|tell|repeat|display|bring\s+back|go\s+back\s+to|return\s+to|back\s+to)(?:\s+me)?\s+"
    rf"(?:it(?=.*\bagain\b)|{_MINE}{_RESULT})|"
    rf"what\s+(?:is|was|were)\s+{_MINE}(?:results?|estimates?|quotes?|calculations?))(?:\s+(?:amount|details?|figures?))?{_TAIL}",
    re.IGNORECASE)
# Words that may stand around a score without asking anything else.
_AROUND = fee_intake.FIX_WORDS | frozenset("""
recalculate recompute recheck calculate estimate estimated scholarship result quote then so again total final out if
suppose supposing imagine assume assuming say hypothetically what were was had would will be get getting change changes
different happen happens how about much do did does i'd id me 12th 10+2 inter intermediate class board exam exams ok okay
""".split())


def only_marks(message: str) -> bool:
    """The message is about the student's score and nothing else."""
    words = re.sub(r"\d+(?:\.\d+)?|%", " ", (message or "").replace("’", "'").lower())
    return all(w.replace("'", "") in _AROUND or w in _AROUND
               for w in re.findall(r"[^\s.,!?;:()/\"–—-]+", words))


def read(message: str, *, corrected: bool = False, scenario: bool = False) -> str | None:
    """Which of the four this message is, or None when it is about anything else."""
    text = " ".join((message or "").split())
    if not text or len(text) > 140:
        return None
    if scenario:
        return WHAT_IF if re.search(r"\d", text) and only_marks(text) else None
    if corrected and only_marks(text):
        return CORRECTED
    said = [text] + ([gloss] if (gloss := english_gloss(text)) else [])
    if any(_CHANGED.fullmatch(t) for t in said):
        return CHANGED
    return AGAIN if any(_AGAIN.fullmatch(t) for t in said) else None


# ---- the estimate on file ---------------------------------------------------------------------------------------
def inputs(profile: dict | None) -> dict:
    return {k: profile[k] for k in _INPUTS if (profile or {}).get(k) not in (None, "", False)}


def remember(state: dict, program: str | None, profile: dict) -> dict:
    """The record to keep when an estimate is shown. The one it replaces stays as "before"."""
    kept = state.get(KEY) or {}
    last, now = kept.get("now"), {"program": program, **inputs(profile)}
    if last == now:
        return kept
    return {"now": now, "before": last if last and last.get("program") == program else None}


def program_of(state: dict, profile: dict) -> str | None:
    """The programme the student's estimate is for."""
    running = state.get("fee_eval") or {}
    for value in (running.get("program") if running.get("active") else None, state.get("active_program"),
                  ((state.get(KEY) or {}).get("now") or {}).get("program"), profile.get("program_interest")):
        if value and (key := fees.find_program(str(value))) in fees.load_data()["programs"]:
            return key
    return None


def before(state: dict, program: str | None, profile: dict) -> dict | None:
    """The details an earlier estimate for this programme used, when they were not today's."""
    kept, now = state.get(KEY) or {}, {"program": program, **inputs(profile)}
    last = kept.get("now") or {}
    if last.get("program") == program and last != now:
        return last                       # corrected in this turn: the last result shown is already the old one
    return kept.get("before") if last == now else None


def quote(program: str | None, details: dict) -> dict | None:
    """What the calculator says for these details; None when it has no answer. Merit bands differ by board, so marks
    without a board give none either."""
    merit = fee_plan._merit_args(details, program=program) if program else {}
    entrance = any(merit.get(k) for k in ("eapcet_rank", "jee_percentile", "jee_rank", "ib_score"))
    if not merit or not (fees.is_pg_program(program) or merit.get("board") or entrance):
        return None
    result = fees.calculate_fee(program, board=merit.get("board") or "state_board",
                                **{k: v for k, v in merit.items() if k != "board"})
    return result if result.get("status") == "ok" else None


# ---- the words --------------------------------------------------------------------------------------------------
def marks(details: dict) -> str | None:
    """"895/1000 (89.5%)", or "89.5%" when only a percentage was given."""
    percent = details.get("percent")
    if percent is None:
        degree = details.get("degree_percent")
        return eligibility.show_percent(degree) if degree is not None else None
    raw, total, shown = details.get("raw_marks"), details.get("max_marks"), eligibility.show_percent(percent)
    return f"{raw:g}/{total:g} ({shown})" if raw and total and float(total) > 100 else shown


def short_of_minimum(program: str | None, details: dict) -> dict | None:
    """The eligibility verdict when this score is below the programme's own minimum, else None."""
    percent = details.get("degree_percent") if program and fees.is_pg_program(program) else details.get("percent")
    if not program or percent is None:
        return None
    verdict = eligibility.assess(program, float(percent), details.get("stream"))
    return verdict if verdict.get("status") == eligibility.BELOW else None


def _tuition(result: dict) -> str:
    """"₹2,38,000 (₹1,19,000 a semester)", as the calculator prints it."""
    return f"**{result['tuition_first_year_after_scholarship']}** (**{result['per_semester_after_scholarship']}** a semester)"


def _course(program: str) -> str:
    return f"**{fees.short_name(program)}**"


def difference(old: dict, new: dict) -> str:
    """What a changed score did to the result, from two calculator answers for the same programme."""
    course, was, now = _course(new["program_key"]), old["scholarship_percent"], new["scholarship_percent"]
    if was == now:
        return (f"The estimated scholarship for {course} stays at **{now}%**, so first-year tuition is still "
                f"{_tuition(new)}.")
    return (f"The estimated scholarship for {course} changes from **{was}%** to **{now}%**, so first-year tuition goes "
            f"from **{old['tuition_first_year_after_scholarship']}** to {_tuition(new)}.")


def summary(program: str | None, profile: dict, *, owner: str = "your") -> str | None:
    """The current estimate in two sentences. None when there is nothing to estimate from."""
    details = inputs(profile)
    if short := short_of_minimum(program, details):
        return eligibility.explain(short)
    result, score = quote(program, details), marks(details)
    if not result or not score:
        return None
    if not result["scholarship_percent"]:
        return (f"With {owner} **{score}**, no merit scholarship applies for {_course(program)}. First-year tuition is "
                f"{_tuition(result)}.")
    return (f"With {owner} **{score}**, the estimated scholarship for {_course(program)} is "
            f"**{result['scholarship_percent']}%**. That brings first-year tuition to {_tuition(result)}.")


def change(program: str | None, old: dict, profile: dict, *, owner: str = "your", asked: bool = False) -> str | None:
    """The new result beside the one it replaces. asked=True: the student asked what changed."""
    new = inputs(profile)
    if short := short_of_minimum(program, new):
        return eligibility.explain(short)
    before_result, now = quote(program, old), quote(program, new)
    if not before_result or not now:
        return None
    text = difference(before_result, now)
    if not asked:
        return f"{text} This replaces the earlier estimate."
    if marks(old) == marks(new):
        return None
    lead = f"{owner[:1].upper()}{owner[1:]} score changed from **{marks(old)}** to **{marks(new)}**."
    return f"{lead} {text} That is the current estimate."


def what_if(program: str | None, actual: dict, imagined: dict, *, owner: str = "your") -> str | None:
    """A score the student did not get, next to the one they did. Nothing about it is saved."""
    tried, real = marks(imagined), marks(actual)
    if not tried:
        return None
    you = "you" if owner == "your" else f"{owner} score"
    lead = f"If you scored **{tried}**" if you == "you" else f"If {owner} score was **{tried}**"
    if short := short_of_minimum(program, imagined):
        return f"{lead}, this would apply: {eligibility.explain(short)}"
    result = quote(program, imagined)
    if not result:
        return None
    text = (f"{lead}, the scholarship for {_course(program)} would be **{result['scholarship_percent']}%** and first-year "
            f"tuition {_tuition(result)}.")
    if real and (current := quote(program, actual)):
        if current["scholarship_percent"] == result["scholarship_percent"]:
            text += f" That is the same as with {owner} actual **{real}**."
        text += f" {owner[:1].upper()}{owner[1:]} current estimate still uses **{real}**."
    return text
