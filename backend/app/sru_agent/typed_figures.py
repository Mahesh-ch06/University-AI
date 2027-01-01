"""SRU figures an answer states without naming a source: ranks, packages, counts and dates (docs/127, Jan 2027).

A sentence with a passage id is checked against that passage (citations.py) and every rupee amount against the fee
engine (answer_check.py). A sentence like "SR University is ranked 45th in NIRF" or "The highest package is 65 LPA"
carried no id and no fee, so nothing compared it with anything. Here such a figure is looked up in what the answer was
built from this turn and, failing that, in SR University's approved material (handbook, verified facts, ranking and
placement data). Only figures of these few kinds are looked at; a sentence whose figure is in neither goes, the rest of
the answer stays. Rounded figures with "about", "over" or "+" count as the figure they round.

AGENT_CHECK_FIGURES=false switches it off.
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterable
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from . import config


class Wrong(NamedTuple):
    sentence: str
    kind: str            # pay | rank | count | date
    reason: str


def _plain(text: str) -> str:
    """One way of writing: no bold, one dash, no commas inside numbers."""
    text = re.sub(r"[*`]", "", text or "")
    text = re.sub(r"[–—‑−]", "-", text).replace("\u00a0", " ").replace("’", "'")
    return re.sub(r"(?<=\d),(?=\d)", "", text)


# ---- what is known -----------------------------------------------------------------------------------------------
def _lines_of(value) -> Iterable[str]:
    """Source text as lines: a list entry, a table row or a sentence. A small record ({"count": 39, "label": "clubs"})
    is one line of its own."""
    if isinstance(value, str):
        text = value.strip()
        if text[:1] in "{[":
            try:
                yield from _lines_of(json.loads(text))
                return
            except ValueError:
                pass
        for line in text.replace("\\n", "\n").split("\n"):
            yield from re.split(r"(?<=[.!?])\s+(?=[A-Z*•])", line)
    elif isinstance(value, dict):
        flat = [f"{k} {v}" for k, v in value.items() if isinstance(v, (str, int, float)) and len(str(v)) < 200]
        if flat:
            yield " ".join(flat).replace("_", " ")
        for v in value.values():
            yield from _lines_of(v)
    elif isinstance(value, (list, tuple, set)):
        for v in value:
            yield from _lines_of(v)
    elif value is not None:
        yield str(value)


def _approved_parts() -> Iterable:
    from app.services.card_service import programme_counts

    from . import fact_service, placements, rankings
    counts = programme_counts()
    yield [f"{counts['total']} programmes", *(f"{level['count']} programmes" for level in counts["levels"].values())]
    for table in rankings.tables().values():
        for row in table.rows:
            yield f"{table.body} {table.brief} {row.label} {row.value}"
    yield [[f.statement, f.metadata] for f in fact_service.get_all_facts()]
    yield {f"{label}": value for label, value in placements.published_stats().items()}
    here = Path(__file__).parent
    for path in sorted([*(here / "knowledge_base").glob("*.json"), *(here.parent / "data").glob("*.json"),
                        *here.glob("*.json")]):
        yield path.read_text(encoding="utf-8")
    from app.config import settings
    for path in sorted([*Path(settings.DATA_DIR, "handbook").glob("*.md"), *(here / "knowledge_base").glob("*.md")]):
        yield path.read_text(encoding="utf-8")
    faq = Path(settings.DATA_DIR, "SRU Agentic AI.docx")
    if faq.is_file():
        from scripts.parse_university_docx import parse_university_docx
        yield [entry.answer for entry in parse_university_docx(faq)]


@lru_cache(maxsize=1)
def _approved() -> tuple[str, ...]:
    return tuple(dict.fromkeys(line for part in _approved_parts() for raw in _lines_of(part)
                               if (line := _plain(raw).strip()) and re.search(r"\d", line)))


_COMMON = frozenset("sruniversity university universities students student campus programme programmes other their there these "
                    "through which while where about across including provide provides offering offers supported support "
                    "india indian national ranking rankings ranked ranks rank place placed position category institutions reported".split())


def _topic(text: str) -> set[str]:
    """The words a sentence is about, cut to six letters so that "seats"/"seating" and "doctoral"/"doctorate" meet."""
    return {w[:6] for w in re.findall(r"phd|[a-z]{4,}|\d{3,}", text.lower().replace("ph.d", "phd")) if w not in _COMMON}


def _beside(number: re.Pattern, text: str) -> set[str]:
    return set().union(*(_topic(number.sub(" ", text[max(0, m.start() - 70):m.end() + 70])) for m in number.finditer(text)), set())


class _Known:
    """The figures in some source lines, by kind."""

    def __init__(self, lines: Iterable[str]):
        self.lines = tuple(lines)
        self.pay: dict[tuple[float, str], bool] = {}         # (value, unit) -> also given as an average
        self.ranks: list[tuple[str, frozenset[str], str, str]] = []      # (figure, ranking bodies of its line, where, line)
        self.counts: dict[str, set[int]] = {}
        self.dates: set[tuple[int, int]] = set()
        self.full_dates: set[tuple[int, int, int]] = set()
        self.founded: set[int] = set()
        for line in self.lines:
            for p in _pay(line if _STIPEND.search(line) else line + " internship"):
                for v in p.values:
                    self.pay[(v, p.unit)] = self.pay.get((v, p.unit), False) or _is_average(line, p.start)
            bodies = frozenset(_bodies(line))
            self.ranks += [(figure, bodies, where or ("india" if bodies == {"nirf"} else ""), line) for figure, where in _places(line)
                           if bodies or where or _RANKED.search(line)]
            for c in _counts(line):
                self.counts.setdefault(c.noun, set()).add(c.value)
            for day, month, year, _ in _dates(line):
                self.dates.add((day, month))
                if year:
                    self.full_dates.add((day, month, year))
            if _FOUNDED.search(line):
                self.founded |= {int(y) for y in re.findall(r"\b(?:19|20)\d\d\b", line)}

    def says(self, number: int, sentence: str) -> bool:
        """A line that says this number about the same thing: "4,000 seating capacity" for "seats 4,000 students"."""
        at = re.compile(rf"(?<![\d.]){number}(?![\d.]*\d)")
        words = _beside(at, sentence)
        return any(len(words & _beside(at, line)) >= 2 for line in self.lines)


@lru_cache(maxsize=1)
def _approved_known() -> _Known:
    return _Known(_approved())


# ---- packages and stipends ---------------------------------------------------------------------------------------
class _Pay(NamedTuple):
    values: tuple[float, ...]
    unit: str            # "year" (LPA) | "month" (rupees)
    start: int
    end: int


_NUM = r"\d+(?:\.\d+)?"
_LPA = re.compile(rf"({_NUM})(?:\s*(?:-|to|and)\s*(?:₹\s*)?({_NUM}))?\s*\+?\s*(?:LPA\b|L\.P\.A\b|lakhs?\s+per\s+annum|lakhs?\s+p\.?a\b)", re.I)
_LAKH_PAY = re.compile(rf"({_NUM})\s*\+?\s*lakhs?\b(?=[^.\n]{{0,25}}\b(?:packages?|ctc|salary)\b)", re.I)
_MONTHLY = re.compile(rf"₹\s*({_NUM})\s*(lakhs?|L|k)?\s*\+?\s*(?:/|per\s+|a\s+)\s*(?:month|mo)\b", re.I)
_AVERAGE = re.compile(r"\b(?:average|avg|mean|median)\b", re.I)
_ANOTHER_PAY = re.compile(r"\b(?:highest|top|best|maximum|record|offers?|alongside|LPA)\b|[;|]", re.I)
_STIPEND = re.compile(r"\b(?:stipends?|internships?|interns?)\b", re.I)
_HOPES = re.compile(r"\b(?:if|want|aim\w*|target\w*|expect\w*|depend\w*|guarantee\w*|promis\w*|goal|hope\w*|hoping|looking)\b", re.I)


def _is_average(text: str, at: int) -> bool:
    """Whether the amount at this place is called an average: "average 5 LPA, highest 12 LPA" has one of each."""
    last = None
    for last in _AVERAGE.finditer(text, 0, at):
        pass
    return bool(last) and not _ANOTHER_PAY.search(text, last.end(), at)


def _pay(text: str) -> list[_Pay]:
    found = [_Pay(tuple(float(v) for v in (m[1], m[2]) if v), "year", m.start(), m.end()) for m in _LPA.finditer(text)]
    found += [_Pay((float(m[1]),), "year", m.start(), m.end()) for m in _LAKH_PAY.finditer(text)
              if not any(p.start <= m.start() < p.end for p in found)]
    if _STIPEND.search(text):                                       # the hostel or a phone bill "per month" is no pay
        for m in _MONTHLY.finditer(text):
            scale = {"l": 100_000, "k": 1_000}.get((m[2] or "")[:1].lower(), 1)
            found.append(_Pay((round(float(m[1]) * scale, 2),), "month", m.start(), m.end()))
    return found


# ---- ranks ---------------------------------------------------------------------------------------------------------
_BODY = {"nirf": r"\bNIRF\b|National Institutional Ranking", "qs": r"\bQS\b", "greenmetric": r"Green\s?Metric",
         "the": r"\bTHE\b|\bTimes Higher",
         "iirf": r"\bIIRF\b", "ariia": r"\bARIIA\b", "outlook": r"\bOutlook\b", "india today": r"\bIndia Today\b",
         "the week": r"\bThe Week\b", "careers360": r"Careers\s?360"}
_WHERE = {"india": r"\b(?:in|within|across)\s+(?:all\s+(?:of\s+)?)?india\b|\bindian\b|\bnational(?:ly)?\b|\bstate\s+private\b",
          "world": r"\b(?:world(?:wide)?|global(?:ly)?)\b", "asia": r"\basian?\b", "state": r"\b(?:telangana|andhra|telugu\s+states?|warangal)\b"}
_RANKED = re.compile(r"\b(?:rank(?:s|ed|ing|ings)?|placed|position|spot|band)\b", re.I)
_PLACE = re.compile(r"(?<![\d.#])#\s?(\d{1,4})\b|\b(\d{1,4})(?:st|nd|rd|th)\b|\b(\d{1,4}\s*(?:-|to)\s*\d{3,4}|\d{2,4}\s*(?:-|to)\s*\d{2})\b(?!\s*(?:%|LPA|marks))|"
                    r"\brank(?:ed|s)?\s*(?:is|of|at|number|no\.?|:)?\s*(\d{1,4})\b(?!\s*(?:-|to)\s*\d)(?!(?:st|nd|rd|th|%))", re.I)
_GOAL = re.compile(r"\bSDGs?\b|\bgoals?\b|\b(?:responsible|sustainab\w*|clean energy|decent work|climate action|life on land|gender equality|well-being)\b", re.I)
# "4th year", "7th semester", "12th class", "91st percentile", "1st floor", "5th May", "fourth year in a row"
_NOT_A_PLACE = re.compile(r"\s*(?:-\s*)?(?:consecutive\s+)?(?:years?|semesters?|sem|class|std|standard|percentile|floors?|blocks?|edition|week|month|day|"
                          r"january|february|march|april|may|june|july|august|september|october|november|december|century|time|marks?|grade)\b", re.I)
_ENTRANCE = re.compile(r"\b(?:\w*CET|EAMCET|JEE|CUET|GATE|NEET|CAT|MAT|percentile|merit|scholarship|cut-?off|closing rank|your rank|slab)\b")


def _bodies(text: str) -> tuple[str, ...]:
    if text == text.upper():
        text = re.sub(r"\bTHE\b(?!\s*\d)", " ", text)               # "THE BEST COLLEGE" is no ranking
    return tuple(name for name, words in _BODY.items() if re.search(words, text))


def _places(text: str) -> list[tuple[str, str]]:
    """(figure, where) for each place or band: "7th among state private universities in India" -> ("7", "india")."""
    found = []
    for m in _PLACE.finditer(text):
        figure = next(g for g in m.groups() if g)
        figure = re.sub(r"\s*(?:-|to)\s*", "-", figure)
        if _NOT_A_PLACE.match(text, m.end()):
            continue
        if "-" in figure:
            low, high = (int(v) for v in figure.split("-"))
            if high <= low or 1990 <= low <= 2100:             # "2027-28", "2025-2026"
                continue
        elif m[4] and 1990 <= int(figure) <= 2100:
            continue
        found.append((figure, m.end()))
    out = []
    for i, (figure, end) in enumerate(found):
        after = re.split(r"[.;,|]\s|\band\b", text[end:found[i + 1][1] - len(found[i + 1][0]) if i + 1 < len(found) else end + 70])[0]
        scopes = [name for name, words in _WHERE.items() if re.search(words, after, re.I)]
        out.append((figure, scopes[0] if len(scopes) == 1 else ""))
    return out


# ---- counts --------------------------------------------------------------------------------------------------------
class _Count(NamedTuple):
    value: int
    noun: str
    round_: str          # "" | "over" | "about"


_NOUNS = {"patent": r"patents?", "publication": r"(?:publications?|research papers?|papers|articles)", "startup": r"start-?\s?ups?",
          "recruiter": r"(?:recruiters?|companies|employers?|recruiting partners?)", "offer": r"(?:job |placement )?offers?",
          "internship": r"internships?", "club": r"clubs?", "faculty": r"(?:faculty|professors?|teachers?|teaching staff)",
          "partner": r"(?:universit(?:y|ies)|partners?|partnerships?|collaborations?|mous?|tie-?ups?)",
          "lab": r"(?:labs?|laborator(?:y|ies))", "book": r"(?:books?|volumes?|titles?)", "acre": r"acres?",
          "country": r"(?:countries|nations|nationalities)", "student": r"students?", "seat": r"seat(?:s|ing|er)?", "alumni": r"alumni",
          "centre": r"cent(?:re|er)s?", "scholar": r"scholars?", "programme": r"(?:programmes?|programs?|courses?)"}
_COUNT = re.compile(r"(?<![\d.,₹#%/:-])(?<!rs )(\d{2,7})(\s*\+)?\s+((?:(?!and\b|or\b|for\b|in\b|to\b|from\b|of\b|with\b|per\b|at\b|on\b|is\b|are\b|by\b|"
                    r"marks?\b|credits?\b|hours?\b|days?\b|years?\b|months?\b|minutes?\b|km\b|batch\b|lpa\b|lakhs?\b|crores?\b|baje\b|am\b|pm\b|"
                    r"gb\b|tb\b|mbps\b|band\b)[a-z][\w&'-]*[\s/]+){0,3}?)(" + "|".join(_NOUNS.values()) + r")\b", re.I)
_OVER = re.compile(r"\b(?:over|more than|above|at least|nearly over)\s*$", re.I)
_ABOUT = re.compile(r"\b(?:about|around|nearly|almost|approximately|approx\.?|roughly|close to|some)\s*$", re.I)


def _counts(text: str) -> list[_Count]:
    out = []
    for m in _COUNT.finditer(text):
        value = int(m[1])
        if value < 20 or 1990 <= value <= 2100 and not m[2]:             # a year: "the 2026 programme"
            continue
        noun = next(name for name, words in _NOUNS.items() if re.fullmatch(words, m[4], re.I))
        before = text[:m.start()]
        out.append(_Count(value, noun, "over" if m[2] or _OVER.search(before) else "about" if _ABOUT.search(before) else ""))
    return out


# ---- dates ---------------------------------------------------------------------------------------------------------
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
_MONTH = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_DAY_MONTH = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH}\b\.?,?(?:\s+((?:19|20)\d\d))?", re.I)
_MONTH_DAY = re.compile(rf"\b{_MONTH}\b\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?!\s*(?:-|to|:|\d))(?:,?\s+((?:19|20)\d\d))?", re.I)
_ISO = re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)\b")
_FOUNDED = re.compile(r"\b(?:found(?:ed|er|ing)?|establish\w*|started in|set up in|since|inception|legacy|recogni[sz]ed|became)\b", re.I)
_SINCE = re.compile(r"\b(?:founded|established|started|set up|inception|since)\b[^.;,\n]{0,40}?\b((?:19|20)\d\d)\b", re.I)


def _dates(text: str) -> list[tuple[int, int, int | None, int]]:
    def month(word: str) -> int:
        return next(i for i, name in enumerate(_MONTHS, 1) if name.startswith(word.lower()[:3]))
    out = [(int(m[1]), month(m[2]), int(m[3]) if m[3] else None, m.start()) for m in _DAY_MONTH.finditer(text)]
    out += [(int(m[2]), month(m[1]), int(m[3]) if m[3] else None, m.start()) for m in _MONTH_DAY.finditer(text)]
    out += [(int(m[3]), int(m[2]), int(m[1]), m.start()) for m in _ISO.finditer(text)]
    return [d for d in out if 1 <= d[0] <= 31 and 1 <= d[1] <= 12]


# ---- the check -----------------------------------------------------------------------------------------------------
_NEGATED = re.compile(r"\b(?:not|no|never|cannot|without|rather than|kaadu|kadu|ledu|nahi|nahin)\b|n't\b", re.I)


def _near(value: float, known: Iterable[float], round_: str) -> bool:
    for k in known:
        if k == value or round_ == "over" and value < k <= value * 1.25 or round_ == "about" and abs(k - value) <= 0.1 * k:
            return True
    return False


_AN_OFFER = re.compile(r"\b(?:offers?|offered|offering|ctc|drives?|compan(?:y|ies)|packages?)\b", re.I)


def twice_an_offer(sentence: str, said: str) -> set[str]:
    """Placement policy: a placed student may still sit for a company that pays at least double the offer in hand."""
    if not _AN_OFFER.search(sentence) or _AVERAGE.search(sentence) or re.search(r"\b(?:highest|record|maximum)\b", sentence, re.I):
        return set()
    offers = {v for text in (said, sentence) for p in _pay(_plain(text)) if p.unit == "year" for v in p.values}
    return {f"{2 * v:g}" for v in offers} & {f"{v:g}" for p in _pay(_plain(sentence)) if p.unit == "year" for v in p.values}


def _wrong_pay(sentence: str, known: list[_Known], said: str) -> str | None:
    typed, doubled = {(v, p.unit) for p in _pay(said) for v in p.values}, twice_an_offer(sentence, said)
    for p in _pay(sentence):
        if any((v, p.unit) in typed for v in p.values) and (_NEGATED.search(sentence) or _HOPES.search(sentence)):
            continue                                                # "a 12 LPA package isn't guaranteed"
        before, average = sentence[:p.start].replace("₹", " "), _is_average(sentence, p.start)
        round_ = ("over" if _OVER.search(before) or "+" in sentence[p.start:p.end] else "about" if _ABOUT.search(before) else "")
        for v in p.values:
            if f"{v:g}" in doubled:
                continue
            of = [k for src in known for (k, unit), is_average in src.pay.items() if unit == p.unit and (is_average or not average)]
            if not _near(v, [*of, *(int(k) for k in of if k >= 20)], round_):       # "46-51 LPA" for 46.38 and 51
                return f"{'average ' if average else ''}package {v:g} in no source"
    return _wrong_year(sentence)


def _wrong_year(sentence: str) -> str | None:
    """"The highest package in 2024 was 49.30 LPA": one package and one year (or company) that don't belong together."""
    from . import placements
    rows = (placements.highlights("years") or {}).get("years") or []
    value = {float(re.search(_NUM, r["package"])[0]): r for r in rows}
    pays = [v for p in _pay(sentence) if p.unit == "year" for v in p.values]
    if len(pays) != 1 or pays[0] not in value or not re.search(r"\b(?:highest|top|best|maximum|record)\b", sentence, re.I):
        return None
    row, years = value[pays[0]], {int(y) for y in re.findall(r"\b20\d\d\b(?!-)", sentence)}
    named = {r["company"] for r in rows if re.search(rf"\b{re.escape(r['company'])}\b", sentence, re.I)}
    if len(years) == 1 and not years & {int(row["year"]), int(row["year"]) + 1} and years & {int(r["year"]) for r in rows}:
        return f"package {pays[0]:g} is not from {years.pop()}"
    if len(named) == 1 and named != {row["company"]}:
        return f"package {pays[0]:g} is not from {named.pop()}"
    return None


def _wrong_rank(sentence: str, known: list[_Known], said: str) -> str | None:
    bodies = set(_bodies(sentence))
    if not (bodies or _RANKED.search(sentence)) or _ENTRANCE.search(sentence):
        return None
    from . import rankings
    if rankings._ELSEWHERE.search(rankings._OWN.sub(" ", sentence)):
        return None                                                 # another university: rankings.only_known
    denied = _NEGATED.search(sentence)                              # "No, 7th is not a world rank."
    asked = {figure for figure, _ in _places(said)} if denied else set()
    about = _topic(sentence)

    def fits(figure: str, where: str, of: frozenset[str], place: str, line: str) -> bool:
        if where and place and where != place and not denied or _GOAL.search(line) and not _GOAL.search(sentence):
            return False                                            # "12th in India" is a result for one of the SDG goals
        # a line that names no ranking backs up a sentence that does only when both are about the same result
        return not bodies or bool(of & bodies) or not of and len(about & _topic(line)) >= 2

    for figure, where in _places(sentence):
        if figure not in asked and not any(figure == f and fits(figure, where, of, place, line)
                                           for k in known for f, of, place, line in k.ranks):
            return f"rank {figure}{' in ' + '/'.join(sorted(bodies)) if bodies else ''}{' (' + where + ')' if where else ''} in no source"
    return None


def _wrong_count(sentence: str, known: list[_Known], said: str) -> str | None:
    typed = {c.value for c in _counts(said)} | {int(n) for n in re.findall(r"\b\d{2,7}\b", said)}
    for c in _counts(sentence):
        if c.value in typed and _NEGATED.search(sentence):
            continue
        if not any(_near(c.value, k.counts.get(c.noun, ()), c.round_) or k.says(c.value, sentence) for k in known):
            return f"{c.value} {c.noun} in no source"
    return None


def _wrong_date(sentence: str, known: list[_Known], today: date) -> str | None:
    near = {(d.day, d.month) for d in (today - timedelta(1), today, today + timedelta(1))}
    for day, month, year, _ in _dates(sentence):
        if (day, month) in near:
            continue
        if not any((day, month) in k.dates for k in known) or year and any(
                k.full_dates & {(day, month, y) for y in range(2000, 2100)} for k in known) and not any(
                (day, month, year) in k.full_dates for k in known):
            return f"date {day}/{month} in no source"
    for m in _SINCE.finditer(sentence):
        if not any(int(m[1]) in k.founded for k in known):
            return f"year {m[1]} in no source"
    return None


def enabled() -> bool:
    return config.AGENT_CHECK_FIGURES


def prepare() -> None:
    """Reads the approved sources once (about a second), at start-up and not during a student's question."""
    if enabled():
        _approved_known()


class Checker:
    """The figures of one turn. `sources`: what the answer was built from. `said`: the student's message. `history`:
    earlier replies, whose counts and dates may be repeated."""

    def __init__(self, sources: Iterable, *, said: str = "", history: str = "", today: date | None = None):
        self.said, self.today = _plain(said), today or date.today()
        self.known = [_Known(line for raw in _lines_of(list(sources)) if (line := _plain(raw)) and re.search(r"\d", line)),
                      _approved_known()]
        self.told = [*self.known, _Known(_plain(raw) for raw in _lines_of(history))] if history else self.known
        self.dated = [*self.told, _Known([self.said])] if self.said else self.told

    def _reason(self, sentence: str) -> tuple[str, str] | None:
        plain = _plain(sentence)
        for kind, reason in (("pay", _wrong_pay(plain, self.known, self.said)), ("rank", _wrong_rank(plain, self.known, self.said)),
                             ("count", _wrong_count(plain, self.told, self.said)), ("date", _wrong_date(plain, self.dated, self.today))):
            if reason:
                return kind, reason
        return None

    def wrong(self, sentences: Iterable[str]) -> list[Wrong]:
        """The sentences whose rank, package, count or date is in no source."""
        return [Wrong(s, *reason) for s in sentences if re.search(r"\d", s) and (reason := self._reason(s))]

    def live_cut(self, text: str, start: int, end: int, disagrees=None) -> int:
        """How much of a streamed answer can be shown. A sentence with a figure (a rank, a count, a date, a time) waits
        until it is finished. One whose figure is in no source, or that says something else than the source it names
        (`disagrees`), is not shown. So nothing appears and then disappears."""
        from . import citations
        # the digits of a source id ("[Pa3f1]") are no figure: stopping at one showed "[Pa" to the student
        figures = citations.without_marks(text)

        def past_marks(pos: int) -> int:                            # "... 45th. [Pa3f1] It has": the id is the first sentence's
            return len(figures) - len(figures[pos:].lstrip())

        at = past_marks(max((m.end() for m in _LIVE_END.finditer(text, 0, start)), default=0))
        while at < end:
            finish = _LIVE_END.search(text, max(at, start))
            stop = finish.end() if finish else len(text)
            figure = _DIGIT.search(figures, max(at, start), min(stop, end))
            if figure and not finish:
                return figure.start()
            if figure:
                stop = past_marks(stop)
                if disagrees and (stop == len(text) or text[stop] == "[" and "]" not in text[stop:]):
                    return figure.start()                           # the id of its source can still follow
                sentence = text[at:stop]
                if self._reason(citations.strip_markers(sentence)) or disagrees and disagrees(sentence):
                    return max(at, start)
            at = stop
        return end


_DIGIT = re.compile(r"\d")
_LIVE_END = re.compile(r"(?<=[.!?।])(?<!\bPh\.)(?<!\bB\.)(?<!\bM\.)\s+|\n")


def check(sentences: Iterable[str], sources: Iterable, **kw) -> list[Wrong]:
    todo = [s for s in sentences if re.search(r"\d", s)]
    return Checker(sources, **kw).wrong(todo) if todo and enabled() else []


def without_wrong(cite: dict, marked: str, sources: Iterable, **kw) -> dict:
    """The result of citations.select() with these sentences treated like one its own source contradicts."""
    from . import citations
    wrong = check([sentence for sentence, _ in citations.claims(marked)], sources, **kw)
    if not wrong:
        return cite
    gone = {w.sentence for w in wrong}
    text = cite.get("kept") or marked
    for w in wrong:
        # "SR University is ranked 45th in NIRF. It has NBA accreditation.": the second sentence is true without the first
        if re.match(r"\W*(?:SR University|SRU)\b", w.sentence):
            text = re.sub(rf"({re.escape(w.sentence)}[^\S\n]*(?:\[[^\]\n]*\][^\S\n]*)*)It (?=(?:also\s+)?(?:has|holds|is|offers|runs|provides|ranks|features)\b)",
                          r"\1SR University ", text)
    kept = citations.without(text, gone, set(cite.get("supported_claims") or []) - gone)
    return {**cite, "kept": kept,
            "contradicted": [*(cite.get("contradicted") or []), *((w.sentence[:200], "", w.reason) for w in wrong)]}
