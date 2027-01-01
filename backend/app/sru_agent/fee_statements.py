"""What an answer says about scholarships and course prices, checked against the fee card (docs/127, Jan 2027).

answer_check.check() compares every rupee amount with the fee engine. Two kinds of sentences need more than that:
  * a scholarship percentage for OTHER marks ("with 90% you would get 30%") was rewritten to the student's own result.
    The pair (marks, percentage) is now looked up in the official slab table: right stays, wrong is corrected;
  * the price of one course passed when it was any amount on the fee card ("B.Tech ECE costs ₹2,10,000", the B.Des
    price). An amount must belong to the course its sentence names.
Nothing here calculates: percentages come from the slab table and amounts from the fee engine (fees.py).
"""
from __future__ import annotations

import re
from collections.abc import Callable
from functools import lru_cache
from itertools import combinations

from . import fees

_SENTENCE_GAP = re.compile(r"((?<=[.!?।])\s+)")
_NOT_AN_END = re.compile(r"(?:\b(?:B|M|Ph)\.\s?[A-Z][a-z]*\.|\bHons\.|\b(?:Rs|Dr|Prof|No|approx|e\.g|i\.e|vs)\.)\**$", re.I)
_NO_WORDS = re.compile(r"[\W_]*(?:\d{1,2}[.)])?[\W_]*")
_CALLOUT = re.compile(r"^\s*>\s*\[![A-Za-z]+\]\s*$")


def _sentences(line: str) -> list[str]:
    """[sentence, gap, sentence, gap, ...]; "B.Sc. (Hons.) Computer Science" and "Rs. 5,000" are not cut in two."""
    if line.lstrip().startswith("|"):
        return [line]
    pieces = _SENTENCE_GAP.split(line)
    out = pieces[:1]
    for i in range(1, len(pieces) - 1, 2):
        if _NOT_AN_END.search(out[-1]):
            out[-1] += pieces[i] + pieces[i + 1]
        else:
            out += pieces[i:i + 2]
    return out


def edit_sentences(text: str, edit: Callable[[str], str | None]) -> str:
    """The text with every sentence passed through `edit`; None removes it. A list line or table row that loses its
    only sentence goes with it, and so does a "> [!NOTE]" with nothing under it."""
    lines = []
    for line in text.split("\n"):
        if not line.strip():
            lines.append(line)
            continue
        pieces = _sentences(line)
        kept, cut = [], False
        for i in range(0, len(pieces), 2):
            new = edit(pieces[i])
            if new is None:
                cut = True
                if not i and (mark := re.match(r"\s*(?:>\s*)*(?:(?:[-*•]|\d{1,2}[.)])\s+)?", pieces[i])[0]):
                    kept.append(mark)                       # the sentence after it keeps the bullet
                continue
            kept += [new, pieces[i + 1] if i + 1 < len(pieces) else ""]
        if not cut:
            lines.append("".join(kept))
        elif not _NO_WORDS.fullmatch("".join(kept)):
            lines.append("".join(kept).rstrip())
    out = [ln for i, ln in enumerate(lines)
           if not (_CALLOUT.match(ln) and not (i + 1 < len(lines) and lines[i + 1].lstrip().startswith(">")))]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out))


# ---- scholarship percentages -------------------------------------------------------------------------------------
_PERCENT = r"(?:%|percent\b(?!ile)|per\s+cent\b)"
_SCHOLARSHIP = re.compile(
    rf"(?<![\d.])(?P<a>\d{{1,3}})\s?{_PERCENT}\**\s*(?:(?:merit|tuition|fee|academic)\s+){{0,2}}(?:scholarship|waiver)"
    rf"|\bscholarship\s+(?:of|is)\s+\**(?P<b>\d{{1,3}})\s?{_PERCENT}"
    # "You get 25%.": only when nothing says what the 25% is
    rf"|(?<!if )(?<!when )(?<!once )\byou(?:['’]?ll|\s+will|\s+would|\s+can)?\s+(?:get|earn|receive|qualify\s+for)\s+(?:an?\s+)?"
    rf"\**(?P<c>[1-4]\d|100)\s?{_PERCENT}\**(?=\s*(?:[.,;!)]|$|on\s+(?:the\s+|your\s+)?tuition))", re.I)
_NO_CLAIM = re.compile(r"\b(?:not|isn't|no longer|never|neither|nor)\b|n['’]t\b|\b(?:maximum|up\s+to)\b", re.I)
# The sentence is about another band than the student's: the percentage must be one the fee card has.
_OTHER_BAND = re.compile(
    r"\b(?:higher|highest|better|improv\w*|next|another|other|reach\w*|cross\w*|more|miss\w*|short\s+of|away\s+from|unlock\w*|"
    r"upgrade\w*|move\s+up|above|below|slabs?|bands?|tiers?|ranges?|between|toppers?|students?\s+(?:with|who|scoring)|"
    r"(?:others?|those|anyone)\s+(?:with|who|scoring)|friend\w*|from\s+\d+\s?%)\b", re.I)
_SCORE = re.compile(
    r"\brank\w*\b\W{0,4}(?:(?:of|is|are|under|within|below|up\s+to|between|from|in|the|top|inside)\s+){0,3}(?P<rank>\d[\d,]*)"
    r"|\btop\s+(?P<top>\d[\d,]*)(?=[^.\n]{0,25}\brank)"
    r"|\bIB\b[^.\n%]{0,25}?(?P<ib>\d{2})\b(?!\s?%)"
    r"|(?P<marks>\d{3,4}(?:\.\d+)?)\s*(?:/|marks\s+out\s+of|out\s+of)\s*1,?000"
    rf"|(?P<low>\d{{2,3}}(?:\.\d+)?)\s*(?:%ile|percentile|{_PERCENT})?\s*(?:-|–|—|to\b|and\b)\s*(?P<high>\d{{2,3}}(?:\.\d+)?)\s*(?P<u1>%ile|percentile|{_PERCENT})"
    rf"|(?P<one>\d{{2,3}}(?:\.\d+)?)\s*(?P<u2>%ile|percentile|{_PERCENT})", re.I)
# A percentage that is not a score: "75% attendance", "100% of tuition", "20% discount".
_NOT_A_SCORE = re.compile(r"\+?\**\s*(?:(?:merit|tuition|fee|academic)\s+){0,2}(?:scholarship|waiver|attendance|off\b|discount|concession|placement|"
                          r"tuition|of\s+(?:the\s+|your\s+)?(?:tuition|fees?|seats?)|on\s+(?:the\s+|your\s+)?tuition)", re.I)
_LINKS = re.compile(r"\b(?:at|for|with|needs?|requires?|if|when|from|by|once|starts?|applies|scoring)\b|[:(=|]", re.I)
_BELOW = re.compile(r"\b(?:below|under|less\s+than|lower\s+than)\s+\**$", re.I)


@lru_cache(maxsize=32)
def _tables(key: str | None) -> dict:
    data = fees.load_data()
    program = data["programs"].get(key or "") or {}
    return data["slab_sets"].get(program.get("slab_set", "ug")) or {}


def _scores(sentence: str) -> list[dict]:
    """The marks and ranks in a sentence: {start, end, value, kinds}. `kinds`: the slab tables it can mean, None when the
    sentence does not say which board."""
    found = []
    for m in _SCORE.finditer(sentence):
        around = sentence[max(0, m.start() - 30):m.end() + 14]
        near = sentence[max(0, m.start() - 30):m.start()]
        number = next(v for v in (m["rank"], m["top"], m["ib"], m["marks"], m["low"], m["one"]) if v)
        value = float(number.replace(",", ""))
        if m["rank"] or m["top"]:
            jee = re.search(r"\bJEE\b", around, re.I) and not re.search(r"E[AP][MP]?CET", around, re.I)
            kinds = ("jee_rank",) if jee else ("eapcet_rank",)
        elif m["ib"]:
            kinds = ("ib",)
        else:
            if m["marks"]:
                value /= 10
            if not 35 <= value <= 100 or _NOT_A_SCORE.match(sentence, m.end()):
                continue
            if _BELOW.search(near):
                value -= 0.01
            percentile = re.match(r"%ile|percentile", m["u1"] or m["u2"] or "", re.I)
            kinds = (("jee_percentile",) if percentile or re.search(r"\bJEE\b[^,;|]*$", near, re.I) else
                     ("cbse",) if re.search(r"\b(?:CBSE|ICSE)\b", around, re.I) else
                     ("state_board",) if re.search(r"\b(?:state|inter(?:mediate)?|IPE|telangana|andhra|TS|AP)\b", around, re.I) else None)
        found.append(dict(start=m.start(), end=m.end(), value=value, kinds=kinds))
    return found


def _official(score: dict, tables: dict, board: str | None) -> set[int]:
    """What the fee card gives for this score; two values when the board is not known."""
    kinds = score["kinds"] or ((board,) if board else ("state_board", "cbse"))
    if kinds == ("jee_rank",):
        return {fees.jee_rank_tuition_percent(score["value"])}
    return {fees._match_slab(tables[kind], score["value"]) for kind in kinds if tables.get(kind)}


def scholarships(text: str, fee: dict) -> tuple[str, list[str]]:
    """(text, problems). `fee`: this turn's calculation. A percentage said about the student's own marks is the
    calculator's; one said about other marks is the fee card's for those marks."""
    if not _SCHOLARSHIP.search(text):
        return text, []
    own = int(fee.get("scholarship_percent") or 0)
    key = fees.find_program(str(fee.get("program_key") or fee.get("program") or ""))
    tables = _tables(key)
    printed = {s["percent"] for table in tables.values() for s in table}
    basis = str(fee.get("scholarship_basis") or "")
    board = next((k for k in ("state_board", "cbse") if basis.startswith(k.replace("_", " "))), None)
    if board is None and not tables.get("cbse"):
        board = "state_board"
    mine = {float(n.replace(",", "")) for s in fee.get("scores_considered") or [] if isinstance(s, dict)
            for n in re.findall(r"\d[\d,]*(?:\.\d+)?", str(s.get("score") or ""))}
    problems: list[str] = []

    def edit(sentence: str) -> str | None:
        mentions = list(_SCHOLARSHIP.finditer(sentence))
        if not mentions:
            return sentence
        scores, taken, changes = _scores(sentence), set(), []
        for i, m in enumerate(mentions):
            group = next(g for g in "abc" if m[g])
            said, begin = int(m[group]), mentions[i - 1].end() if i else 0
            stop = mentions[i + 1].start() if i + 1 < len(mentions) else len(sentence)
            clause = sentence[begin:min(stop, m.end() + 45)]
            if said == own or _NO_CLAIM.search(clause):
                continue
            if re.search(rf"\d\s?{_PERCENT}?\s*(?:-|–|—|to|and|or)\s*\**$", sentence[:m.start(group)], re.I) and said in printed:
                continue                                                     # "from 10% to 40% scholarship"
            after = next((s for s in scores if m.end() <= s["start"] < min(stop, m.end() + 45)
                          and not re.search(r"[.;,]\s", gap := sentence[m.end():s["start"]]) and _LINKS.search(gap)), None)
            before = next((s for s in reversed(scores) if begin <= s["start"] < m.start() and s["start"] not in taken), None)
            other = _OTHER_BAND.search(clause)
            score = after or before
            if score and not after and other and score["value"] in mine:
                score = None                       # "with your 75% you are 5% short of the 25% scholarship"
            if after:
                taken.add(after["start"])
            if score:
                right = _official(score, tables, board)
                if said in right:
                    continue
                if score["value"] in mine and own and not after:
                    right = {own}
                if len(right) != 1 or right == {0}:
                    problems.append(f"no {said}% scholarship on the fee card for {score['value']:g}")
                    return None
                right = right.pop()
            elif other or said == 100 and re.search(r"chancellor|\bJEE\b", sentence, re.I):
                if said in printed or said == 100 and re.search(r"chancellor|\bJEE\b", sentence, re.I):
                    continue
                problems.append(f"no {said}% scholarship on the fee card")
                return None
            elif own:
                right = own
            else:
                continue
            problems.append(f"scholarship {said}% -> {right}%")
            changes.append((m.start(group), m.end(group), str(right)))
        for start, end, new in reversed(changes):
            sentence = sentence[:start] + new + sentence[end:]
        return sentence

    out = edit_sentences(text, edit)
    return (out, problems) if problems else (text, [])


# ---- the price of a named course ---------------------------------------------------------------------------------
# A whole-rupee price of a course: not "₹51 LPA", "₹8-8.5 LPA", "₹39 crore" or a monthly amount.
_RUPEES = re.compile(r"(?:₹|\brs\.?|\binr)\s?(\d{1,2}(?:,\d{2})*,\d{3}|\d{4,8})(?![\d,.]*\d)(?!\**\s*(?:\+\s*)?(?:lpa\b|lakhs?\b|lacs?\b|crores?\b|"
                     r"/\s*mo|(?:a|per|each|every)\s+month\b|monthly\b))", re.I)
_TALKS_MONEY = re.compile(r"\b(?:fees?|fess|tuition|costs?|cheap(?:er|est)?|costl\w*|expensive|price\w*|charges?|pay|afford\w*|how\s+much|"
                          r"sasta|mehe?nga)\b|₹|ఫీజు|ఖర్చు|फीस|सस्त|महंग", re.I)
_NOT_THE_FEE = re.compile(r"\b(?:packages?|salar\w+|lpa|placements?|stipends?|loans?|hostel|mess|bus|transport)\b", re.I)
# An amount that is no course price even beside a course name.
_OTHER_MONEY = re.compile(r"\b(?:fellowships?|stipends?|funding|funded|grants?|packages?|salar\w+|loans?|laptops?|prizes?|awards?|income)\b", re.I)


def _named(text: str) -> tuple[str, list[tuple[int, int, str]]]:
    """(normalised text, [(start, end, programme)]) for the courses a text names, in order."""
    flat = fees._normalise(text)
    found, used = [], [False] * len(flat)
    names = sorted(((alias, key) for key, p in fees.load_data()["programs"].items() for alias in p["aliases"]),
                   key=lambda pair: -len(pair[0]))
    for alias, key in names:
        for m in re.finditer(rf"(?<= ){re.escape(alias)}(?= )", flat):
            if any(used[m.start():m.end()]) or not fees._alias_counts(alias, text):
                continue
            used[m.start():m.end()] = [True] * len(alias)
            found.append((m.start(), m.end(), key, alias in fees._SPECIALISATION_ONLY_ALIASES))
    found.sort()
    courses: list[tuple[int, int, str]] = []
    for start, end, key, narrow in found:
        # "ECE (AI & ML)", "M.Tech CSE", "MBA with data science": one course, the one named first
        if courses and re.fullmatch(r" (?:(?:with|in|specialisations?|specializations?) )?", flat[courses[-1][1]:start]) and (
                narrow or courses[-1][2] in ("mtech", "msc", "mba", "bca", "mca")):
            # ... unless the second name says which kind: "MBA in Agri Business Management"
            courses[-1] = (courses[-1][0], end, key if key.startswith(courses[-1][2]) else courses[-1][2])
            continue
        courses.append((start, end, key))
    return flat, courses


def courses_in(text: str) -> list[str]:
    """The courses a text names, each once, in order."""
    return list(dict.fromkeys(key for _, _, key in _named(text or "")[1]))


# "cheaper than", "difference between", "vs", "which": the courses are set side by side.
_COMPARES = re.compile(r"\b(?:cheap(?:er|est)|costl(?:y|ier|iest)|(?:more|less|higher|lower|highest|lowest|difference|compar\w*|than|vs\.?|versus|"
                       r"which|between|both|each|kanna|kante|ekkuva|takkuva|sasta|mehe?nga|zyada|jyada))\b|కంటే|కన్నా|ఎక్కువ|తక్కువ|सस्त|महंग|ज्यादा|ज़्यादा", re.I)
_LISTED = re.compile(r"[\s,/&]*(?:\b(?:and|or|vs|aur|mariyu|btech|fees?)\b[\s,/&]*)*")
# "After BBA, what is the MBA fee?": the first course is what they have studied.
_STUDIED = re.compile(r"\b(?:after|completed|finished|studied|done|did|doing|pursuing|graduat\w*|passed|from|have\s+an?)\b", re.I)


def courses_compared(message: str) -> list[str]:
    """The courses whose prices a question sets side by side ("Is ECE cheaper than CSE?", "CSE and ECE fees"), or []."""
    if not _TALKS_MONEY.search(message or "") or _NOT_THE_FEE.search(message) or _STUDIED.search(message):
        return []
    flat, named = _named(message)
    keys = list(dict.fromkeys(key for _, _, key in named))
    listed = all(_LISTED.fullmatch(flat[a[1]:b[0]]) for a, b in zip(named, named[1:]))
    return keys if len(keys) > 1 and (listed or _COMPARES.search(message)) else []


_HOSTEL = re.compile(r"\b(?:hostel|mess|rooms?|sharing|stay\w*|accommodation|campus living)\b", re.I)
_BUS = re.compile(r"\b(?:bus|transport\w*|shuttle)\b", re.I)


def _prices(key: str, context: str = "") -> frozenset[int]:
    """Every amount the fee engine can give for one course, at any slab. Totals with a hostel room or the bus count only
    when the talk is about them: a first year with a room can equal another course's tuition."""
    from .answer_check import engine_amounts
    return engine_amounts(key, hostel=bool(_HOSTEL.search(context)), bus=bool(_BUS.search(context)))


@lru_cache(maxsize=1)
def _shared() -> frozenset[int]:
    """Amounts on the fee card that belong to no course: charges, hostel rooms, concessions."""
    from .answer_check import amounts_in
    return amounts_in({k: v for k, v in fees.load_data().items() if k != "programs"})


@lru_cache(maxsize=512)
def _gap_between(a: str, b: str) -> frozenset[int]:
    found = set()
    for percent in sorted({0} | {s["percent"] for table in _tables(a).values() for s in table}):
        one, two = fees.fee_schedule(a, percent), fees.fee_schedule(b, percent)
        first, second = one["years"][0], two["years"][0]
        found |= {abs(first["annual_tuition"] - second["annual_tuition"]), abs(first["total"] - second["total"]),
                  abs(first["semesters"][0]["total"] - second["semesters"][0]["total"]),
                  abs(first["semesters"][1]["total"] - second["semesters"][1]["total"])}
        if one["course_total"] and two["course_total"]:
            found.add(abs(one["course_total"] - two["course_total"]))
    return frozenset(found - {0})


def differences(courses: list[str]) -> set[int]:
    """How much more one named course costs than another: the fee engine's figures, one taken from the other."""
    return {d for a, b in combinations(list(courses)[:5], 2) for d in _gap_between(*sorted((a, b)))}


def _wrong_in(part: str, courses: list[str], allowed: set[int], context: str) -> bool:
    """True when an amount in this sentence or cell is the price of another course than the one it is said of."""
    if _OTHER_MONEY.search(part):
        return False
    marked = _RUPEES.sub(lambda m: f" zq{int(float(m[1].replace(',', '')))}zq ", part)
    flat, named = _named(marked)
    amounts = [(m.start(), int(m[1])) for m in re.finditer(r"zq(\d+)zq", flat)]
    keys = [key for _, _, key in named] or courses
    if not amounts or not keys:
        return False
    extra = differences(list(dict.fromkeys([*keys, *courses]))) | allowed | _shared()
    order = "".join(kind for _, kind in sorted([(s, "C") for s, _, _ in named] + [(s, "A") for s, _ in amounts]))
    for at, amount in amounts:
        if amount in extra or not any(amount in _prices(key) for key in fees.load_data()["programs"]):
            continue                                                # no course's price: answer_check looks at those
        of = keys
        if re.fullmatch(r"(?:CA+){2,}", order):                     # "CSE is ₹.. and ECE is ₹.."
            of = [next(k for s, _, k in reversed(named) if s < at)]
        elif re.fullmatch(r"(?:A+C){2,}", order):                   # "₹.. for CSE and ₹.. for ECE"
            of = [next(k for s, _, k in named if s > at)]
        if not any(amount in _prices(key, context) for key in of):
            return True
    return False


def course_prices(text: str, said: str, allowed: set[int]) -> tuple[str, list[str]]:
    """(text without the sentences that give a course another course's price, the courses they were about).
    `allowed`: amounts the student typed. Amounts on no fee card at all are answer_check's work."""
    if not _RUPEES.search(text):
        return text, []
    asked, context = courses_in(said), f"{said}\n{text}"
    about, columns, wrong = list(asked), [], []
    lines = []
    for line in text.split("\n"):
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.lstrip().startswith("|") else []
        named = courses_in(line)
        if cells:
            if not _RUPEES.search(line):
                if named:
                    columns = [courses_in(c) for c in cells]        # the header row of a comparison
            elif any(_wrong_in(c, courses_in(cells[0]) or (columns[i] if i < len(columns) else []) or about, allowed, context)
                     for i, c in enumerate(cells)):
                wrong += named or [k for c in columns for k in c] or about
                continue
            lines.append(line)
            continue
        columns = []
        if named and not _RUPEES.search(line):
            about = named                                            # a heading: the lines under it are about this course
        elif not line.strip() and not asked:
            about = []
        current = named or about

        def edit(sentence: str, current=current) -> str | None:
            own = courses_in(sentence)
            if _RUPEES.search(sentence) and _wrong_in(sentence, own or current, allowed, context):
                wrong.extend(own or current)
                return None
            return sentence

        new = edit_sentences(line, edit)
        if new.strip() or not line.strip():
            lines.append(new)
    if not wrong:
        return text, []
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip(), list(dict.fromkeys(wrong))


def price_line(courses: list[str]) -> str:
    """The fee card's yearly tuition of these courses, in one sentence."""
    rows = [fees.calculate_fee(key) for key in courses[:4]]
    rows = [(fees.short_name(key), row["tuition_first_year"]) for key, row in zip(courses, rows) if row.get("status") == "ok"]
    if not rows:
        return ""
    said = [f"**{name}** is **{price} a year**" for name, price in rows]
    listed = said[0] if len(said) == 1 else ", ".join(said[:-1]) + " and " + said[-1]
    return f"Tuition for {listed}, before any scholarship."


def comparison(courses: list[str]) -> dict | None:
    """The fee card's prices of the courses a question compares, and the difference, before any scholarship. The model
    gets these instead of remembering a price or working one out."""
    rows = [row for row in map(fees.calculate_fee, courses[:5]) if row.get("status") == "ok"]
    if len(rows) < 2:
        return None
    yearly = [int(re.sub(r"\D", "", row["tuition_first_year"])) for row in rows]
    out = {"status": "ok", "before_scholarship": True,
           "courses": [{"program": row["program"], "tuition_per_year": row["tuition_first_year"],
                        "tuition_per_semester": row["per_semester_after_scholarship"],
                        "first_year_total_with_charges": row["first_year_total_payable"]} for row in rows],
           "lowest_tuition": [row["program"] for row, amount in zip(rows, yearly) if amount == min(yearly)]}
    if len(rows) == 2:
        out["tuition_difference_per_year"] = fees.inr(abs(yearly[0] - yearly[1]))
    return out
