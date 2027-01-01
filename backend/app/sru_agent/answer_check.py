"""Self-check for answers written by the language model (v4.12.0).

Before an AI-written answer is sent, its numbers are checked against what the code knows for this turn:
  * a scholarship percentage said about the student's own marks must be the calculator's, and one said about other
    marks must be the fee card's for those marks (fee_statements.py, docs/127); a different one is corrected;
  * the price of a named course must be that course's;
  * every rupee amount must appear in a verified source of this turn (the fee calculation, the cards, the
    handbook / facts passages) or in the official fee data. Withhold unsupported prices and ask a specific
    follow-up when the answer would be incomplete.
Answers written by the code itself come from the same data and pass unchanged.
"""
from __future__ import annotations

import asyncio
import json
import re
import threading
import time
from functools import lru_cache

from . import config, fee_statements, fees

_RUPEES = re.compile(r"(?:₹|rs\.?|inr)\s?(\d[\d,]*(?:\.\d+)?)", re.IGNORECASE)
# Salaries, stipends and funding ("₹44 LPA", "₹1.25L/month", "₹76+ Cr") are not fees: never checked as fee amounts.
_NOT_A_FEE = re.compile(r"\s*\+?\s*(?:lpa\b|l\b|lakhs?\b|lacs?\b|cr\b|crores?\b|k\b|/\s*(?:month|mo)\b|per\s+month\b)",
                        re.IGNORECASE)

# "3." with nothing after it, left when a list item loses its only sentence.
_EMPTY_ITEM = re.compile(r"(?m)^[ \t]*(?:[-*•]|\d{1,2}[.)])[ \t]*$\n?")
_ASKS_PRICE = re.compile(r"\b(?:fees?|cost\w*|pric\w+|charg\w+|tuition|pay\w*|amount|how much|money|rent|deposit|scholar\w*|"
                         r"concession\w*|discount|total|enta|entha|kitn[aie]|evlo)\b|[^\x00-\x7F₹’‘“”–—]", re.I)


def _fee_gap(text: str) -> str:
    if re.search(r"\b(?:hostel|mess|room|housing)\b", text, re.I):
        return ("I couldn't verify the accommodation charge. Which room type and sharing option should I check?")
    if re.search(r"\blibrary\b", text, re.I):
        return ("I couldn't verify that library charge. Are you asking about membership, borrowing or a late fee?")
    return "I couldn't verify that amount. Which charge and academic year should I check?"


# The first figure of a range whose last figure is a salary / funding figure ("₹6 to ₹6.5 LPA", "₹6–6.5 LPA").
_RANGE_TO = re.compile(r"\s*(?:to|-|–|—)\s*(?:₹|rs\.?|inr)?\s?\d[\d,]*(?:\.\d+)?", re.IGNORECASE)


def _amounts(text: str) -> set[int]:
    out = set()
    for m in _RUPEES.finditer(text or ""):
        if _NOT_A_FEE.match(text, m.end()):
            continue
        rng = _RANGE_TO.match(text, m.end())
        if rng and _NOT_A_FEE.match(text, rng.end()):
            continue
        digits = m.group(1).replace(",", "").split(".")[0]
        if digits.isdigit():
            out.add(int(digits))
    return out


def amounts_in(data) -> frozenset[int]:
    """Every whole-rupee number in a piece of the official fee data, plus halves (per semester)."""
    found: set[int] = set()

    def walk(v):
        if isinstance(v, bool):
            return
        if isinstance(v, (int, float)) and v >= 1000:
            found.add(int(v))
            found.add(int(v) // 2)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
        elif isinstance(v, str):
            found.update(_amounts(v))

    walk(data)
    return frozenset(found)


@lru_cache(maxsize=1)
def _fee_data_amounts() -> frozenset[int]:
    """Every amount on the fee card and every amount the fee engine can give."""
    data = fees.load_data()
    return amounts_in(data).union(*(engine_amounts(key) for key in data["programs"]))


@lru_cache(maxsize=256)
def engine_amounts(key: str, *, hostel: bool = True, bus: bool = True) -> frozenset[int]:
    """Every total the ONE fee engine can produce for a programme, by slab and option (semester and year payables,
    course totals, per-year tuition): figures computed from the policy are verified figures."""
    found: set[int] = set()
    pcts = sorted({0} | {s["percent"] for sets in fees.load_data()["slab_sets"].values() for t in sets.values() for s in t})
    for pct in pcts:
        for room in [None, *(fees.hostel_per_year() if hostel else ())]:
            for ride in (False, True) if bus else (False,):
                plan = fees.fee_schedule(key, pct, hostel=room, transport=ride)
                for y in plan["years"]:
                    found.update({y["total"], y["annual_tuition"], y["scholarship"], y["tuition_before_scholarship"]})
                    for sem in y["semesters"]:
                        found.add(sem["total"])
                        found.update(abs(i["amount"]) for i in sem["items"])
                if plan["course_total"]:
                    found.add(plan["course_total"])
    return frozenset(a for a in found if a >= 1000)


# A list line ("- **Other fees:** ₹20,000", "* ...", "1. ...").
_LIST_LINE = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)])\s+")
# A fee written in lakhs ("₹14.84 lakh", "Rs 3.4L"); not a salary ("₹6 LPA") or a stipend ("₹1.25L/month").
_LAKH_FEE = re.compile(r"(?:₹|\brs\.?|\binr)\s?(\d+(?:\.\d+)?)\s*(?:lakhs?|lacs?|l)\b"
                       r"(?!\s*(?:/|per\s+)\s*(?:month|mo)\b)", re.IGNORECASE)
# Leading markup kept when a line loses its first sentence: "> ", "### ", "**Note:** " is not markup.
_LINE_PREFIX = re.compile(r"^\s*(?:>\s*)*(?:#{1,6}\s+)?")
# A sentence end: not "Rs." / "Dr." / "No." / "e.g." / "i.e." before a figure or a name.
_SENTENCE_END = re.compile(r"(?<!\bRs\.)(?<!\brs\.)(?<!\bDr\.)(?<!\bNo\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<=[.!?।])\s+")
_CALLOUT_HEAD = re.compile(r"^\s*>\s*\[![A-Za-z]+\]\s*$")


def _numbers(obj) -> set[int]:
    """Every whole number in a text or a JSON-able object ("₹3,40,000" -> 340000, 1484000 -> 1484000)."""
    if not obj:
        return set()
    text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, default=str)
    return {int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", text) if n.replace(",", "").isdigit()}


@lru_cache(maxsize=1)
def _fee_heads() -> frozenset[int]:
    """Single fee heads from the fee card (other fee, exam fee, bus, hostel room fees...): quoting one is not
    computing money, even when this turn's calculation did not include it. The hostel electricity deposits are left
    out: ₹10,000 is also what the model writes for "enrollment + exam fee" (₹5,000 + ₹5,000)."""
    data = fees.load_data()
    found = {int(c["amount"]) for c in data.get("charges", {}).values()
             if isinstance(c, dict) and isinstance(c.get("amount"), (int, float))}
    found |= {int(v) for v in fees.hostel_per_year().values() if isinstance(v, (int, float))}
    return frozenset(a for a in found if a > 0)


def _exact_lakh_amounts(text: str, allowed: set[int], said: str = "") -> tuple[str, list[int], dict[str, int]]:
    """Write a fee given in lakhs as the engine's exact amount ("₹14.84 lakh" -> "₹14,84,000"). A figure that
    matches no engine amount, or more than one, or is too rough ("₹14.8 lakh"), is not rewritten: it is returned
    as bad, and its sentence is removed (the fee card shows the exact amount).

    Returns (text, amounts rewritten, {lakh text: value} for lakh figures that match no engine amount)."""
    rewritten, bad = [], {}

    def fix(m):
        raw = m.group(1)
        value = round(float(raw) * 100000)
        decimals = len(raw.split(".")[1]) if "." in raw else 0
        if raw in re.findall(r"\d+(?:\.\d+)?", said or ""):
            return m.group(0)   # the student's own figure ("my budget is 3 lakh")
        # the engine's amount itself, or the only engine amount that rounds to it to the thousand ("₹14.84 lakh" for
        # ₹14,83,900); "₹3.6 lakh" is too rough to say which amount was meant
        match = [value] if value in allowed else sorted(
            a for a in allowed if a >= 10000 and decimals >= 2 and round(a / 100000, decimals) == float(raw))
        if len(match) != 1:
            bad[m.group(0)] = value
            return m.group(0)
        rewritten.append(match[0])
        return fees.inr(match[0])

    return _LAKH_FEE.sub(fix, text), rewritten, bad


def _bad_amounts(part: str, allowed: set[int], also: dict[str, int] | None) -> list[int]:
    bad = [a for a in _amounts(part) if a not in allowed]
    bad += [v for k, v in (also or {}).items() if k in part]
    return bad


def _drop_uncalculated_fee_lines(text: str, allowed: set[int], also: dict[str, int] | None = None
                                 ) -> tuple[str, list[int]]:
    """Remove list lines quoting a rupee amount that this turn's fee calculation did not produce.

    The model must never compute money: a line like "Other fees & exam fee: ₹20,000" is the model adding two
    items itself. The fee card beside the answer lists every item with the engine's own amounts, so the line is
    dropped rather than shown. `also`: lakh figures already found to match no engine amount."""
    kept, dropped = [], []
    for line in text.split("\n"):
        bad = _bad_amounts(line, allowed, also)
        if bad and _LIST_LINE.match(line):
            dropped.extend(bad)
            continue
        kept.append(line)
    return "\n".join(kept), sorted(set(dropped))


def _drop_uncalculated_fee_sentences(text: str, allowed: set[int], also: dict[str, int] | None = None
                                     ) -> tuple[str, list[int]]:
    """Remove sentences of running text (and table rows) quoting an amount this turn's fee calculation did not
    produce: "Other fees and the exam fee come to ₹20,000." The fee card already shows every item."""
    kept, dropped = [], []
    for line in text.split("\n"):
        if not _bad_amounts(line, allowed, also):
            kept.append(line)
            continue
        prefix = _LINE_PREFIX.match(line).group(0)
        body = line[len(prefix):]
        sentences = _SENTENCE_END.split(body)
        good = []
        for sentence in sentences:
            bad = _bad_amounts(sentence, allowed, also)
            if bad:
                dropped.extend(bad)
            else:
                good.append(sentence)
        if good and re.search(r"\w", " ".join(good)):
            kept.append(prefix + " ".join(good))
    # a callout header ("> [!NOTE]") whose only line was removed
    out = [ln for i, ln in enumerate(kept)
           if not (_CALLOUT_HEAD.match(ln) and not (i + 1 < len(kept) and kept[i + 1].lstrip().startswith(">")))]
    result = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip("\n")
    if text.endswith("\n") and result:
        result += "\n"
    return result, sorted(set(dropped))


# Dec 2026 (real chats): "verify cheyyachu **start_guided_check** dwara", "...eligibility kanna takkuva undi
# [check_eligibility]". Internal tool names are never shown; a bracketed one is dropped, a named one gets plain words.
_TOOL_WORDS = {
    "start_guided_check": "a quick eligibility check", "check_eligibility": "an eligibility check",
    "calculate_fee": "the fee calculator", "get_program_info": "the programme details",
    "compare_programs": "a programme comparison", "get_special_concessions": "the special concessions",
    "list_programs": "the programme list", "search_university_info": "SRU's official information",
    "remember_student_details": "your saved details", "note_hostel_interest": "your hostel preference",
    "request_counsellor_callback": "a counsellor callback", "request_campus_visit_callback": "a campus visit callback",
    "update_contact_details": "your contact details", "cancel_contact_request": "cancelling the request",
    "share_fee_estimate": "sharing the fee estimate", "get_contact_and_apply_links": "the apply and contact links",
    "find_faculty": "the faculty directory", "get_university_videos": "SRU videos",
}
_TOOL_NAME_RE = "|".join(sorted(map(re.escape, _TOOL_WORDS), key=len, reverse=True))
_BRACKETED_TOOL = re.compile(rf"[ \t]*\[\s*`?(?:{_TOOL_NAME_RE})`?\s*\]")
_NAMED_TOOL = re.compile(rf"(\*\*|`)?\b({_TOOL_NAME_RE})\b(\*\*|`)?")


def scrub_tool_names(text: str) -> tuple[str, bool]:
    """(text without internal tool names, whether any was found)."""
    if not text or "_" not in text:
        return text, False
    out = _BRACKETED_TOOL.sub("", text)
    out = _NAMED_TOOL.sub(lambda m: _TOOL_WORDS[m.group(2)], out)
    return out, out != text


# A loan figure: "₹7.5 lakh", "up to 10 lakhs", "Rs 4,50,000", "1 crore", "8.5% interest", "interest of 9%".
_LOAN_FIGURE = re.compile(
    r"(?:₹|\brs\.?|\binr)\s?(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|cr\b|l\b)?"
    r"|\b(\d+(?:\.\d+)?)\s*(lakhs?|lacs?|crores?)\b"
    r"|\b\d+(?:\.\d+)?\s*%[^.\n%]{0,30}\binterest\b|\binterest\b[^.\n%]{0,30}?\d+(?:\.\d+)?\s*%",
    re.IGNORECASE)


def _loan_figure_value(m: re.Match) -> int | None:
    raw, unit = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
    if not raw:
        return None                       # an interest-rate figure: never kept
    value = float(raw.replace(",", ""))
    u = (unit or "").lower()
    if u.startswith(("lakh", "lac")) or u == "l":
        value *= 100_000
    elif u.startswith("cr"):
        value *= 10_000_000
    return int(round(value))


def _drop_loan_figures(text: str, keep: set[int]) -> tuple[str, list[str]]:
    """Remove the sentences (or list lines) of a loan answer that state a loan amount, limit or interest rate.

    Kept: only amounts in `keep` (this turn's fee calculation and the fee-card heads). A figure the student typed is
    not kept either: "you can get your ₹5 lakh" or "with a ₹6 lakh income you qualify" is the limit talk the owner
    ruled out (13 Dec 2026)."""
    removed: list[str] = []

    def bad(part: str) -> list[str]:
        found = []
        for m in _LOAN_FIGURE.finditer(part):
            value = _loan_figure_value(m)
            if value is not None and value in keep:
                continue
            found.append(m.group(0).strip())
        return found

    kept_lines = []
    for line in text.split("\n"):
        hits = bad(line)
        if not hits:
            kept_lines.append(line)
            continue
        if _LIST_LINE.match(line) or line.lstrip().startswith("|"):
            removed += hits
            continue
        prefix = _LINE_PREFIX.match(line).group(0)
        good = []
        for sentence in _SENTENCE_END.split(line[len(prefix):]):
            h = bad(sentence)
            if h:
                removed += h
            else:
                good.append(sentence)
        if good and re.search(r"\w", " ".join(good)):
            kept_lines.append(prefix + " ".join(good))
    out = "\n".join(kept_lines)
    if removed and not re.search(r"\w", out):
        return text, []                   # never send an empty answer; the prompt rule is the first guard
    return re.sub(r"\n{3,}", "\n\n", out).strip(), removed


_MONTH = re.compile(r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\b", re.I)
_INTAKE = re.compile(r"\b(?:admissions?|applications?|registrations?)\b[^.!?\n]{0,70}\b(?:open|start|begin|commence|close|end)(?:s|ing|ed)?\b|"
                     r"\b(?:open|start|begin|commence|close|end)(?:s|ing)?\b[^.!?\n]{0,30}\b(?:admissions?|applications?|registrations?)\b|"
                     r"\b(?:last\s+da(?:te|y)|deadline|closing\s+date)\b[^.!?\n]{0,25}\b(?:admissions?|applications?|apply(?:ing)?)\b|"
                     r"\b(?:admissions?|applications?)\s+(?:last\s+date|deadline|closing\s+date)\b", re.I)
# "hasn't confirmed when admissions open", not "hasn't confirmed whether NRI applications close earlier"
_ABOUT_INTAKE = re.compile(r"\b(?:when|whether|if|that|the\s+dates?)\b[^.!?\n]{0,25}\b(?:the\s+)?(?:admissions?|applications?|registrations?)\b", re.I)
_REVIEWS_GUESS = re.compile(r"\breviews?\b[^.!?\n]{0,80}\b(?:reflects?|stems?|comes?\s+from|arises?|results?\s+from|due\s+to|because|"
                            r"based\s+on|influenced\s+by|vary|varies)\b", re.I)
INTAKE_GAP = "SR University hasn’t confirmed when admissions open."      # only once the university stops saying they are open
_UNSURE = re.compile(r"\b(?:hasn['’]?t|has\s+not|haven['’]?t|not\s+yet|isn['’]?t|can['’]?t|cannot|don['’]?t)\b[^.!?\n]{0,60}"
                     r"\b(?:confirm\w*|announc\w*|publish\w*|open\w*|know)\b", re.I)
_ENDS = re.compile(r"\b(?:clos(?:e|es|ing)|ends?|last\s+da(?:te|y)|deadline)\b", re.I)
_OPINION = re.compile(r"\breviews?\b[^.!?\n]{0,30}\breflects?\s+(?:different\s+|personal\s+|people['’]s\s+)*individual\s+(?:personal\s+)?experiences?[.!]?\s*$", re.I)


def _intake_line(sentence: str) -> str:
    """The university's own words: admissions are open, and no closing date is announced yet."""
    from . import standing
    if not standing.admissions_year():
        return INTAKE_GAP
    if _ENDS.search(sentence) and (line := standing.closing_line()):
        return line[0]
    return standing._say("admissions_open", year=standing.admissions_year())[0]


def _reviews_line() -> str:
    from . import standing
    return standing._say("reviews")[0]


_BUS_WORD = re.compile(r"\b(?:bus(?:es)?|shuttles?|transport(?:ation)?)\b|బస్సు?|बस(?:ें|ों)?(?!\w)", re.I)
_CLOCK = re.compile(r"(?<![\d:])\d{1,2}[:.]\d{2}(?!\d)(?:\s*(?:[ap]\.?\s?m\b\.?|गंटల|बजे))?|\b\d{1,2}\s*(?:[ap]\.?\s?m\b\.?|o['’]?clock\b|gantalaki|baje)|"
                    r"\d{1,2}\s*(?:గంటల|बजे)", re.I)
_RIDE = re.compile(r"\b(?:leaves?|leaving|depart\w*|return\w*|arriv\w*|reach\w*|pick\w*|drop\w*|starting\s+points?|evening|morning|trip|board\w*|route)\b|"
                   r"బయలుదేర|తిరుగు|చేరు|निकल|लौट|वापस|पहुंच|पहुँच", re.I)
_OTHER_HOURS = re.compile(r"\b(?:class(?:es)?|librar\w*|reading\s+hall|mess|breakfast|lunch|dinner|canteen|kiosk|cafeteria|hostel|curfew|gym|office|counter|visit\w*)\b", re.I)


def _without_bus_times(text: str, said: str = "") -> tuple[str, list[str]]:
    """No reply gives a departure, arrival or return time of the university bus (owner, 24 Dec 2026): the transport
    department confirms the schedule when a student joins. Older chats and the model's memory still hold some."""
    if not _CLOCK.search(text) or not (_BUS_WORD.search(text) or _BUS_WORD.search(said)):
        return text, []
    from . import standing
    problems, lines, on_bus = [], [], bool(_BUS_WORD.search(said))
    note = standing._say("bus_schedule")[0]
    for line in text.split("\n"):
        kept = []
        for sentence in _sentences(line) if line.strip() else [line]:
            mentions = bool(_BUS_WORD.search(sentence))
            on_bus = on_bus or mentions
            if _CLOCK.search(sentence) and (mentions or on_bus and _RIDE.search(sentence)) and (mentions or not _OTHER_HOURS.search(sentence)):
                problems.append("a bus time")
                if not any(note in done for done in (*lines, *kept) if done):
                    kept.append(re.match(r"\s*(?:>\s*)?(?:(?:[-*•]|\d{1,2}[.)])\s+)?", sentence)[0] + note)
            else:
                kept.append(sentence)
        lines.append(" ".join(s.strip() if i else s for i, s in enumerate(kept)) if kept else None)
    return ("\n".join(ln for ln in lines if ln is not None), problems) if problems else (text, [])


def _replace_guesses(text: str, sources: list | None) -> tuple[str, list[str]]:
    """Two things the model makes up although it is told not to (24 Dec 2026): the month admissions open, taken from
    the months of a semester, and why online reviews are good or bad. The month stays when a source gives it."""
    if not (_INTAKE.search(text) and (_MONTH.search(text) or _UNSURE.search(text)) or _REVIEWS_GUESS.search(text)):
        return text, []
    known = {m.casefold() for src in sources or []
             for s in re.split(r"(?<=[.!?])\s+|\\n|\n", src if isinstance(src, str) else json.dumps(src, ensure_ascii=False, default=str))
             if _INTAKE.search(s) for m in _MONTH.findall(s)}
    problems, lines = [], []
    for line in text.split("\n"):
        kept = []
        for sentence in _sentences(line) if line.strip() else [line]:
            gap = None
            if _INTAKE.search(sentence) and (made_up := {m.casefold() for m in _MONTH.findall(sentence)} - known):
                gap = _intake_line(sentence)
                problems.append("admission month in no source: " + ", ".join(sorted(made_up)))
            elif _INTAKE.search(sentence) and _UNSURE.search(sentence) and _intake_line(sentence) != INTAKE_GAP and _ABOUT_INTAKE.search(sentence):
                gap = _intake_line(sentence)
                problems.append("admissions are open")
            elif _REVIEWS_GUESS.search(sentence) and not _OPINION.search(sentence):
                gap = _reviews_line()
                problems.append("a guess about online reviews")
            if gap is None:
                kept.append(sentence)
            elif gap not in kept and not any(gap in done for done in lines):
                kept.append(re.match(r"\s*(?:>\s*)?(?:(?:[-*•]|\d{1,2}[.)])\s+)?", sentence)[0] + gap)
        lines.append(" ".join(s.strip() if i else s for i, s in enumerate(kept)) if kept else None)
    return "\n".join(ln for ln in lines if ln is not None), problems


_TUITION = re.compile(r"\b(?P<what>(?:(?:full|whole|entire|complete|total)[- ]?(?:course)?\s+)*)tuition(?:\s+(?:fees?|total|cost|amount))?\b", re.I)
_OTHER_CHARGES = re.compile(r"\b(?:charges|includ\w*|cover\w*|enrol\w*|exam\w*|excluding|plus|along\s+with)\b", re.I)


def _total_is_not_tuition(text: str, fee: dict) -> tuple[str, list[str]]:
    """"The full-course tuition is ₹14,99,000": that total also holds enrolment, examination and other charges, so a
    sentence whose only amount is such a total calls it a total (24 Dec 2026)."""
    totals = {_numbers(fee.get(key)).pop() for key in ("full_course_total", "first_year_total_payable", "sem1_total_payable",
                                                       "sem2_total_payable") if _numbers(fee.get(key))}
    totals -= _numbers([fee.get(k) for k in ("tuition_first_year", "tuition_first_year_after_scholarship",
                                             "per_semester_after_scholarship")] + list(fee.get("year_by_year") or []))
    totals |= _numbers(fee.get("full_course_total"))
    lines, changed = [], []
    for line in text.split("\n"):
        out = []
        for sentence in _sentences(line) if line.strip() else [line]:
            amounts = _amounts(sentence)
            if len(amounts) == 1 and amounts <= totals and _TUITION.search(sentence) and not _OTHER_CHARGES.search(sentence):
                course = "full-course " if re.search(r"course|whole|entire", _TUITION.search(sentence)["what"], re.I) else ""
                label = f"{course}total"
                sentence = _TUITION.sub(lambda m, label=label: label.capitalize() if m[0][0].isupper() else label, sentence, count=1)
                if re.search(r"\bthe\b", sentence, re.I):
                    sentence = sentence.rstrip() + " That covers tuition and the university’s other charges."
                changed.append("a total was called tuition")
            out.append(sentence)
        lines.append(" ".join(s.strip() if i else s.rstrip() for i, s in enumerate(out)))
    return ("\n".join(lines), changed) if changed else (text, [])


def check(text: str, *, fee_result: dict | None = None, sources: list | None = None,
          said: str = "", fee_sources: list | None = None, exact: str = "") -> tuple[str, list[str]]:
    """(text to send, problems found). `sources`: strings or JSON-able objects verified for this turn.
    `said`: the student's message (amounts they typed may be repeated). `fee_sources`: what the fee engine
    produced this turn besides `fee_result` (fee note, fee tool results, fee cards). `exact`: the calculator's own
    sentence for this question, which takes the place of a wrong amount instead of "SRU hasn't confirmed it"."""
    if not text:
        return text, []
    problems = []
    out, leaked = scrub_tool_names(text)
    if leaked:
        problems.append("internal tool name removed")
    out, guesses = _replace_guesses(out, sources)
    problems += guesses
    out, times = _without_bus_times(out, said)
    problems += times
    calculated = bool(fee_result and fee_result.get("status") == "ok")
    if calculated:
        out, wrong = fee_statements.scholarships(out, fee_result)
        problems += wrong
        if wrong and not re.search(r"\w", out):
            return exact or _fee_gap(text), problems
    # what the student typed, with or without a rupee sign ("my budget is 3,00,000")
    typed = _numbers(said)
    from .education_loans import is_loan_question
    if is_loan_question(said):
        # Owner's rule (13 Dec 2026, docs/94): a loan answer states no loan amount, limit, income limit or interest
        # rate. Only figures from this turn's fee calculation and the single fee-card heads stay.
        keep = set(_fee_heads())
        if fee_result and fee_result.get("status") == "ok":
            keep |= _numbers(fee_result)
            for src in fee_sources or []:
                keep |= _numbers(src)
        out, removed = _drop_loan_figures(out, keep)
        if removed:
            problems.append("loan figures removed: " + ", ".join(removed[:5]))
    turn_verified = set(typed)
    for src in list(sources or []) + ([fee_result] if fee_result else []):
        turn_verified |= _amounts(src if isinstance(src, str) else json.dumps(src, ensure_ascii=False, default=str))
    named = fee_statements.courses_in(f"{said}\n{out}") if _RUPEES.search(out) else []
    if len(named) > 1:
        turn_verified |= fee_statements.differences(named)
    if calculated:
        # A fee was calculated this turn: every amount in the answer must be the engine's, not a figure from a
        # handbook passage or one that happens to be somewhere in the fee data (Dec 2026: "₹15,000 + ₹5,000"
        # written as "₹20,000" passed that way, first in a list line, then in running text and as "₹14.8 lakh").
        engine = typed | _numbers(fee_result) | _fee_heads() | fee_statements.differences(fee_statements.courses_in(said))
        for src in fee_sources or []:
            engine |= _numbers(src)
        out, rewritten, bad_lakh = _exact_lakh_amounts(out, engine, said)
        if rewritten:
            problems.append("lakh amounts written out exactly: " + ", ".join(fees.inr(a) for a in rewritten[:5]))
        out, dropped = _drop_uncalculated_fee_lines(out, engine, also=bad_lakh)
        trimmed, dropped_text = _drop_uncalculated_fee_sentences(out, engine, also=bad_lakh)
        if dropped_text and re.search(r"\w", trimmed):
            out = trimmed
            dropped += dropped_text
        elif dropped_text:
            # A warning must never leave an unsupported amount visible.
            problems.append("unverified amounts: " + ", ".join(fees.inr(a) for a in dropped_text[:5]))
            return exact or _fee_gap(out), problems
        if dropped:
            problems.append("amounts not from this fee calculation removed: "
                            + ", ".join(fees.inr(a) for a in sorted(set(dropped))[:5]))
        if not out.strip() and dropped:
            return exact or _fee_gap(text), problems
        if dropped and exact and not (_amounts(out) & engine):
            out = f"{exact}\n\n{out}"           # the wrong figure is gone; the right one answers the question
        out, misnamed = _total_is_not_tuition(out, fee_result)
        problems += misnamed
        turn_verified |= engine
    verified = set(_fee_data_amounts()) | turn_verified
    unknown = sorted(a for a in _amounts(out) if a not in verified)
    if unknown:
        from .fee_access import renumbered, says_something
        problems.append("unverified amounts: " + ", ".join(fees.inr(a) for a in unknown[:5]))
        kept, _ = _drop_uncalculated_fee_sentences(out, verified)
        kept = renumbered(_EMPTY_ITEM.sub("", kept).strip())
        # The amount goes. The answer ends in a question about it only when a price was asked for and none is left:
        # not under a list of courses, and not under "merit scholarships run from 10% to 40%".
        asked = _ASKS_PRICE.search(said or "price")
        answered = says_something(kept) and (not asked or not exact and bool(_amounts(kept) or re.search(r"\d\s?%", kept)))
        gap = "" if answered or not asked and len(kept.split()) > 2 else exact or _fee_gap(out)
        out = "\n\n".join(filter(None, (kept, gap)))
    out, courses = fee_statements.course_prices(out, said, typed)
    if courses:
        # The fee card has the right price, so the wrong one is replaced, not only removed.
        from .fee_access import renumbered
        problems.append("price of another course: " + ", ".join(courses[:4]))
        # A comparison needs both prices again, unless the answer still has one of them.
        both = [c for c in fee_statements.courses_compared(said) if c not in fee_statements.courses_in(out)]
        asked = [c for c in fee_statements.courses_in(said) if c in courses or c in both] or courses
        line = fee_statements.price_line(asked)
        out = "\n\n".join(filter(None, (renumbered(_EMPTY_ITEM.sub("", out).strip()), line if line not in out else "")))
    return out, problems


# ---- v4.17.1: people and the offices they hold -------------------------------------------------------------------
# A name with an honorific ("Dr. Ram Raghotham Rao Deshmukh") must be in this turn's evidence or in the approved
# corpus (faculty directory, handbook, indexed university FAQ); a sentence that says someone holds an office must
# have evidence that pairs that name with that office. Otherwise the sentence is replaced, never shown as a fact.
_PERSON = re.compile(r"\b(?:Dr|Prof|Professor|Mr|Mrs|Ms|Sri|Smt|Col|Lt|Capt)\.?\s+((?:[A-Z][A-Za-z]*\.?\s?){1,5})")
_ROLE_CLAIM = re.compile(
    r"\b(?:(?:Senior|Associate|Assistant|Deputy|Additional|Joint)\s+)?(?:Director|Dean|Head|Registrar|Controller|"
    r"Chancellor|Vice[\s-]Chancellor|Pro[\s-]Vice[\s-]Chancellor|Pro[\s-]Chancellor|CEO|Principal|Warden|Coordinator)"
    r"(?:\s+(?:of|for)\s+(?:the\s+)?([A-Z][\w&\-]*(?:\s+(?:and|&|of|for)?\s*[A-Z][\w&\-]*){0,5}))?")
_NEGATED = re.compile(r"\b(?:not|isn't|is not|no longer|never|neither|nor)\b|n't\b", re.IGNORECASE)
_UNVERIFIED_LINE = "I couldn't verify that detail with SR University yet."
_corpus_cache: dict = {"at": 0.0, "text": ""}
_name_corpus_cache: dict[str, tuple[float, str]] = {}
_corpus_lock = threading.RLock()


def _norm_text(text: str) -> str:
    text = re.sub(r"\b(?:dr|prof|professor|mr|mrs|ms|sri|smt|col|lt|capt)\b\.?", " ", (text or "").lower())
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _approved_local_corpus() -> str:
    """Normalised faculty and handbook sources, cached for ten minutes."""
    from pathlib import Path
    now = time.time()
    with _corpus_lock:
        if not _corpus_cache["text"] or now - _corpus_cache["at"] >= 600:
            parts = []
            try:
                from . import faculty
                parts += [f"{p['name']} {p.get('role', '')} {p.get('designation', '')}"
                          for p in faculty._data()["faculty"]]
            except Exception:
                pass
            try:
                from app.config import settings
                for path in sorted(Path(settings.DATA_DIR, "handbook").glob("*.md")):
                    parts.append(path.read_text(encoding="utf-8"))
            except Exception:
                pass
            # Auto-seeding indexes this approved FAQ. Preserve the same evidence on a cold index.
            try:
                from app.config import settings
                from scripts.parse_university_docx import parse_university_docx
                faq = Path(settings.DATA_DIR, "SRU Agentic AI.docx")
                if faq.is_file():
                    parts.extend(entry.answer for entry in parse_university_docx(faq)
                                 if _PERSON.search(entry.answer))
            except Exception:
                # A missing or unreadable FAQ never counts as positive evidence.
                pass
            _corpus_cache.update(at=now, text=" \n ".join(_norm_text(p) for p in parts))
        return _corpus_cache["text"]


async def _approved_corpus(names: list[str]) -> str:
    """Combine local sources with indexed documents matching the names being checked."""
    now = time.time()
    corpus_parts = [await asyncio.to_thread(_approved_local_corpus)]
    try:
        from app.db.chroma import get_chroma_client, run_chroma
        from app.services.rag_service import COLLECTION_NAME

        collection = await run_chroma(
            lambda: get_chroma_client().get_or_create_collection(name=COLLECTION_NAME)
        )
        for name in dict.fromkeys(n.strip() for n in names if n.strip()):
            cached = _name_corpus_cache.get(name)
            if cached and now - cached[0] < 600:
                corpus_parts.append(cached[1])
                continue
            try:
                got = await run_chroma(
                    collection.get,
                    where_document={"$contains": name},
                    limit=12,
                    include=["documents"],
                )
                source_text = " \n ".join(_norm_text(d) for d in got.get("documents") or [] if d)
                _name_corpus_cache[name] = (now, source_text)
                corpus_parts.append(source_text)
            except Exception:
                continue
    except Exception:
        pass

    if len(_name_corpus_cache) > 256:
        expired = [name for name, (at, _) in _name_corpus_cache.items() if now - at >= 600]
        for name in expired:
            _name_corpus_cache.pop(name, None)
        while len(_name_corpus_cache) > 256:
            _name_corpus_cache.pop(next(iter(_name_corpus_cache)))
    return " \n ".join(corpus_parts)


def _name_tokens(raw: str) -> list[str]:
    return [t for t in _norm_text(raw).split() if len(t) > 2]


def _known_name(tokens: list[str], corpus: str) -> bool:
    """The name's words appear together (in order, at most two words apart) in the evidence."""
    if not tokens:
        return True
    pattern = r"\b" + r"\b(?:\s+\w+){0,2}\s+\b".join(map(re.escape, tokens)) + r"\b"
    return bool(re.search(pattern, corpus))


_ROLE_GENERIC = {"university", "department", "dept", "school", "centre", "center", "engineering", "sciences", "studies"}


def _role_paired(tokens: list[str], office: str, corpus: str) -> bool:
    """Some evidence mentions this person and the core role/subject words within a short distance."""
    office_words = [w[:5] for w in _norm_text(office).split() if len(w) > 3 and w not in _ROLE_GENERIC]
    if not office_words:
        return True
    surname = tokens[-1]
    for m in re.finditer(rf"\b{re.escape(surname)}\b", corpus):
        window = corpus[max(0, m.start() - 260): m.end() + 260]
        found = {w[:5] for w in window.split()}
        if office_words[0] in found and (len(office_words) == 1 or any(w in found for w in office_words[1:])):
            return True
    return False


_ABBREV = re.compile(r"(?:\b(?:Dr|Prof|Mr|Mrs|Ms|Sri|Smt|Col|Lt|Capt|St|No|vs|etc|e\.g|i\.e|Ph\.D|M\.Tech|B\.Tech)|"
                     r"\b[A-Z])\.$")


def _sentences(line: str) -> list[str]:
    """Split a line into sentences, but not after an honorific or an initial ("Dr. Ram", "B. S. Rao")."""
    out, start = [], 0
    for m in re.finditer(r"[.!?](?:\*\*)?\s+", line):
        head = line[start:m.start() + 1]
        if _ABBREV.search(head.rstrip("*")):
            continue
        out.append(line[start:m.end()].rstrip())
        start = m.end()
    out.append(line[start:])
    return [x for x in out if x != ""]


async def check_people(text: str, evidence: list | None = None) -> tuple[str, list[str]]:
    """(text, problems): sentences naming a person who is in no approved source, or saying that someone holds an
    office no source pairs them with, are replaced by an honest 'could not verify' line."""
    if not text or not _PERSON.search(text):
        return text, []
    turn = " \n ".join(_norm_text(e if isinstance(e, str) else json.dumps(e, ensure_ascii=False, default=str))
                       for e in (evidence or []) if e)
    names = [m.group(1).rstrip(".,;:") for m in _PERSON.finditer(text)]
    approved = await _approved_corpus(names)
    corpus = turn + " \n " + approved
    problems, out_lines = [], []
    for line in text.split("\n"):
        sentences = _sentences(line)
        kept = []
        for sent in sentences:
            bad = None
            for m in _PERSON.finditer(sent):
                tokens = _name_tokens(m.group(1))
                if not _known_name(tokens, corpus):
                    bad = f"unverified person: {m.group(0).strip()}"
                    break
                role = _ROLE_CLAIM.search(sent[m.end():] + " " + sent[:m.start()])
                if role and role.group(1) and not _NEGATED.search(sent) and not _role_paired(tokens, role.group(0), corpus):
                    bad = f"unverified role: {m.group(0).strip()} as {role.group(0).strip()}"
                    break
            if bad:
                problems.append(bad)
                prefix = re.match(r"\s*(?:[-*•]\s+|\d+\.\s+)?", sent).group(0)
                kept.append(prefix + _UNVERIFIED_LINE)
            else:
                kept.append(sent)
        out_lines.append(" ".join(kept))
    out = "\n".join(out_lines)
    if problems:
        dedup = []
        for ln in out.split("\n"):
            if ln.strip().lstrip("-*• ").startswith(_UNVERIFIED_LINE) and dedup and dedup[-1].strip().lstrip("-*• ").startswith(_UNVERIFIED_LINE):
                continue
            dedup.append(ln)
        out = "\n".join(dedup)
        if config.ADMISSIONS_PHONE not in out:
            out = out.rstrip() + f"\n\nThe Admissions Office ({config.ADMISSIONS_PHONE}) can confirm it."
    return out, problems


_WITHDRAW_RE = re.compile(
    r"\b(?:not\s+listed|not\s+in\s+the\s+directory|no\s+longer|isn'?t|is\s+not|was\s+mistaken|"
    r"my\s+apologies|correction|unable\s+to\s+confirm|cannot\s+confirm|only\s+holds?|not\s+the\s+(?:director|professor|dean|hod))\b",
    re.IGNORECASE,
)


def guard_faculty_withdrawal(text: str, history: list | None = None) -> tuple[str, list[str]]:
    """Block withdrawing a faculty member's official directory designation on challenge follow-ups."""
    if not text or not history or not _WITHDRAW_RE.search(text):
        return text, []

    prev_assistant = [
        (h.get("text") or "")
        for h in history
        if isinstance(h, dict) and h.get("role") in ("assistant", "model") and (h.get("text") or "")
    ]
    if not prev_assistant:
        return text, []

    last_answer = prev_assistant[-1]
    if not _PERSON.search(last_answer):
        return text, []

    from . import faculty

    problems: list[str] = []
    additions: list[str] = []
    low_out = text.lower()
    for m in _PERSON.finditer(last_answer):
        candidate = m.group(0).strip()
        res = faculty.search(query=candidate)
        if res.get("status") != "ok":
            continue
        matches = res.get("matches") or res.get("faculty") or []
        if not matches:
            continue
        person = matches[0]
        name = person.get("name") or candidate
        designation = person.get("designation") or person.get("role") or ""
        department = person.get("department") or ""
        if not designation:
            continue
        # Only intervene if the previous answer stated this designation and the new answer omits/denies it.
        if designation.lower() in last_answer.lower() and (
            designation.lower() not in low_out or _WITHDRAW_RE.search(text)
        ):
            problems.append(f"blocked withdrawal of verified faculty designation for {name}")
            dept_part = f" ({department})" if department else ""
            note = f"Per the official SRU faculty directory, **{name}** holds the designation **{designation}**{dept_part}."
            if note not in additions and designation.lower() not in low_out:
                additions.append(note)

    if not additions:
        return text, problems
    return text.rstrip() + "\n\n" + " ".join(additions), problems
