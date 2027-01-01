"""What waits for a mobile number, and what does not (docs/116).

The rule is unchanged (FEE_CONTACT_POLICY=strict): no SRU course, hostel or transport price and no scholarship or
concession figure leaves the server before a number is saved. This module applies it to the part it is about:

* ``split``     one message can ask something public and something protected. The public part is answered now and only
                the protected part is held.
* ``withhold``  one reply can hold both kinds of figure. A stipend stays, a tuition amount goes, sentence by sentence.
* ``ready``     how much of a reply that is still being written can already be shown.

A figure is judged by what it is a figure *of*. A rupee sign alone says nothing, and the word "stipend" elsewhere in
the reply does not make a price public. Anything unclear stays protected.
"""
from __future__ import annotations

import functools
import re
from dataclasses import dataclass

# ------------------------------------------------------------------------------------------ figures
_MONEY = re.compile(
    r"(?:₹|\b(?:inr|rs\.?)\s*)\s*\d[\d,]*(?:\.\d+)?(?:\s*[-–]\s*(?:₹|inr|rs\.?)?\s*\d[\d,.]*)?"
    r"(?:\s*\+?\s*(?:lpa|lpm|lakhs?|lacs?|crores?|cr|k|l)\b)?"
    r"|\b\d[\d,]*(?:\.\d+)?\s*(?:INR|rupees|रुपये|रुपए|రూపాయలు|ரூபாய்)\b", re.I)
_PAY_UNIT = re.compile(r"\b(?:lpa|lpm)\b", re.I)
_ROUND_UNIT = re.compile(r"\b(?:crores?|cr)\b|\b(?:lakhs?|lacs?|l)\s*(?:/|per|a)\s*month", re.I)
# What a public amount is an amount of: pay, money raised or granted, a family income limit, food.
_PAY = re.compile(r"\b(?:stipends?|fellowships?|salar(?:y|ies)|packages?|ctc|lpa|lpm|funds?|funding|funded|raised|grants?|invest\w*|"
                  r"turnover|revenue|income)\b|स्टाइपेंड|स्टाइपंड|वेतन|पैकेज|స్టైపెండ్|జీతం|ప్యాకేజీ", re.I)
_FOOD = re.compile(r"\b(?:coffee|tea|meals?|snacks?|biryani|dosa|idli|juice|canteen|cafeteria|menu)\b", re.I)
_FEE = re.compile(r"\b(?:fees?|tuition|scholar\s*ships?|concessions?|waivers?|discounts?|charges?|payable|costs?|costing|"
                  r"price[ds]?|semesters?|instal+ments?|hostel|mess|rooms?|transport|bus|deposit|enrol+ment|first[- ]year|"
                  r"saving|savings|due|loans?)\b|ఫీజు|ఫీస్|రుసుము|స్కాలర్|రాయితీ|फीस|फ़ीस|शुल्क|छात्रवृत्ति|रियायत|கட்டண|உதவித்தொகை", re.I)
_MONTHLY = re.compile(r"\s*(?:/|per|a|every)\s*month", re.I)          # nothing on the fee card is charged by the month
# "First year: 3,65,000", with no rupee sign and nothing counted after it.
_INDIAN = re.compile(r"(?<![\d,.])\d{1,2},\d{2},\d{3}(?![\d,])(?!\s*\+?\s*[^\W\d_])")
_COUNTED = re.compile(r"\b(?:ranks?|books?|volumes?|students?|alumni|visitors?|followers|citations?|area|sq|members?)\b", re.I)
_BARE = re.compile(r"\s*(?:[-*•]\s+)?[-+−]?\s*(?:\d{1,3}(?:,\d{2,3})+|\d{4,7}|\d{1,3}(?:\.\d+)?\s*%)(?:\s*/-)?\s*\.?\s*")
_CLAUSE = re.compile(r",\s+|[;:()|]|\s+[-–—]\s+|\s+(?:and|while|whereas|but|vs\.?|versus|against|compared\s+(?:to|with)|plus)\s+", re.I)
_SENTENCE = re.compile(r"(?<=[.!?।])(?<![Rr]s\.)(?<!\s[A-Z]\.)(?<!\bPh\.D\.)(?<!\b[BM]\.Sc\.)\s+(?=\S)")


# A fine is a rule and not a price: the owner lets Buddy state it without a number (1 Jan 2027, docs/133).
_FINE = re.compile(r"\b(?:fines?|fined|penalt(?:y|ies)|penali[sz]ed|jurmana|jarimana)\b|జరిమానా|जुर्मान|அபராத", re.I)
_ALL_RIGHT = re.compile(r"(?:\b(?:is|it|are|be|am|all|doing|looks?|sounds?)|['’]s)\W*$", re.I)                # "that is fine"
_A_FINE = re.compile(r"\s*(?:(?:of|for(?!\s+(?:you|me|us)\b)|amount|up\s+to|enth?a|kitna|₹|rs))", re.I)            # "what is fine for ..."
_FINE_ARTS = re.compile(r"\s*[,!](?!\s*₹)|\s*(?:arts?|print|dining|tun\w+|with\s+(?:you|me|us)|for\s+(?:you|me|us))\b", re.I)
_PRICE_WORD = re.compile(r"\b(?:fees?|tuition|scholar\s*ships?|concessions?|waivers?|discounts?|charges|payable|costs?|costing|price[ds]?|"
                         r"rent|instal+ments?|deposits?|enrol+ment|savings?|loans?|payments?|dues?|annual\w*|per\s+(?:year|semester)|"
                         r"a\s+(?:year|semester))\b|ఫీజు|ఫీస్|రుసుము|స్కాలర్|రాయితీ|फीस|फ़ीस|शुल्क|छात्रवृत्ति|रियायत|கட்டண|உதவித்தொகை", re.I)
_NO_REFUND = re.compile(r"\b(?:without|no|loss\s+of|forfeit\w*(?:\s+of)?)\s+(?:[\w/]+\s+){0,3}?(?:refunds?|fees?|deposits?)"
                        r"(?:\s+of\s+(?:[\w/]+\s+){0,3}?fees?|\s+refunds?)?(?:\s*(?:/|and)\s*deposits?)?\b", re.I)
_HIGHEST_FINE = 100_000                  # the ragging rules; no fine in the handbook is higher


@functools.lru_cache(maxsize=1)
def _prices() -> frozenset[int]:
    """Every amount on the fee card, in full, by semester and after each scholarship step."""
    from . import fees
    found: set[int] = set()

    def walk(value):
        if isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, int) and not isinstance(value, bool) and value >= 1000:
            found.add(value)
    data = fees.load_data()
    for part in ("programs", "charges", "hostel", "special_concessions"):
        walk(data.get(part))
    for programme in (data.get("programs") or {}).values():
        tuition = programme.get("tuition_per_year")
        if isinstance(tuition, int):
            for step in range(0, 100, 5):
                found |= {tuition * (100 - step) // 100, tuition * (100 - step) // 200}
    return frozenset(found)


def _on_the_card(figure: str) -> bool:
    if re.search(r"lakhs?|lacs?|cr|k\b|\bl\b", figure, re.I):
        return False
    digits = re.sub(r"\.\d+$", "", re.sub(r"[^\d.]", "", figure.split("–")[0].split("-")[0]).strip("."))
    return bool(digits) and int(digits) in _prices()


def _fines(text: str) -> list[int]:
    """Where the word "fine" ends, when it means money: not "that is fine" or "fine arts"."""
    return [m.end() for m in _FINE.finditer(text) if not _FINE_ARTS.match(text[m.end():])
            and (_A_FINE.match(text[m.end():]) or not _ALL_RIGHT.search(text[:m.start()]))]


def _rupees(figure: str) -> float:
    unit = 100_000 if re.search(r"lakhs?|lacs?|\bl\b", figure, re.I) else 10_000_000 if re.search(r"cr", figure, re.I) else \
        1_000 if re.search(r"\dk\b", figure, re.I) else 1
    return max((float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", figure)), default=0) * unit


# What was done wrong, and which time it is: the words that stand beside a fine.
_MISDEED = re.compile(r"\b(?:smok\w*|alcohol|drunk\w*|drinking|drugs?|tobacco|gutk\w*|ragging|fight\w*|cook(?:ing|ed)|(?:loud\s+)?music|nois[ey]|"
                      r"damag\w*|vandal\w*|theft|steal\w*|violations?|offen[cs]es?|misconduct|misbehav\w*|malpractice|absen\w*|litter\w*|spitting|"
                      r"gambling|trespass\w*|late\s+(?:arrivals?|entry|entries|coming|return\w*)|(?:com\w*|arriv\w*|return\w*|enter\w*)\s+(?:back\s+)?late|"
                      r"late\s+ga)\b", re.I)
_NTH = (r"\b(?:first|second|third|fourth|last|next|1st|2nd|3rd|4th|modati|modatisari|rendo|rendosari|moodo|pehli|pahli|dusri|doosri|teesri)\b"
        r"(?!\W*(?:year|sem|instal|child|floor|room))")
# All that may stand between two fines: "₹100 for the first violation, ₹500 for the second", "₹100 to ₹500".
_NEXT_FINE = re.compile(rf"(?:[\s,;:+*/()–-]|{_NTH}|\b(?:times?|violations?|offen[cs]es?|instances?|levels?|occasions?|repeat(?:ed)?|again|later|"
                        r"then|after|that|for|the|an?|on|of|is|are|and|or|to|up|each|every|per|day|another|if|it|happens|as|in|sari|saari|"
                        r"baar|bar|aur|mariyu|untundi|lagta|lagega|hai|fines?|fined|penalt(?:y|ies)|jurmana|jarimana)\b|"
                        r"మొదటిసారి|రెండోసారి|మూడోసారి|మరియు|ఉంటుంది|జరిమానా|पहली|दूसरी|तीसरी|बार|और|जुर्माना|लगता|है)*", re.I)
_THEN_FINE = re.compile(r"\s*(?:/-)?[*_\s]*(?:(?:as|in|is|ka|ki|का|की)\s+)?(?:an?\s+|the\s+)?(?:(?:late|hostel|cash)\s+)?", re.I)
_COSTS_A = re.compile(r"\bcosts?\s+(?:you\s+)?an?\s*$", re.I)                               # "the first costs a ₹100 fine"
_OWN_AMOUNT = re.compile(r"\s*(?:of|is|[:=–-])?\s*(?:₹|rs\b|inr\b)", re.I)
_APART = re.compile(r"[,;|(\n]|\b(?:and|but|while|whereas|plus|with|besides|excluding|including|or|so|because|kuda|aur)\b|మరియు|और", re.I)
# "cooking in the hostel room": only where it happened. "the hostel is ..." is something with a price.
_PLACE = re.compile(r"\b(?:in|inside|at|to|into|within|near)\s+(?:(?:the|a|an|any|your|their|his|her|our)\s+)?(?:hostel\s+|mess\s+)?(?:hostels?|rooms?|mess|bus)\b"
                    r"|\bhostel\s+(?:lo|ki|mein|me)\b", re.I)


def _names_a_price(text: str) -> bool:
    """A word for a price, a course, or a place that is charged for."""
    from . import fees
    text = _PLACE.sub(" ", text)
    return bool(_PRICE_WORD.search(text) or _FEE.search(text) or re.search(r"\bsaved?\b", text, re.I) or fees.find_program(text))


def without_fines(text: str, heading: str = "") -> str:
    """One sentence without the amounts that are fines. What is left is judged as before.

    An amount is a fine only when the sentence says so: it is joined to the word ("fine of ₹100", "₹5,000 fine"), it
    follows such an amount as the next step ("and ₹500 the second time"), or a sentence or heading about fines gives it
    beside what was done wrong. No price, course or charged place may be named anywhere beside it, whatever joins the
    two: "tuition is ₹65,000 and a fine of ₹500 applies" keeps the tuition protected."""
    clean = _NO_REFUND.sub(" ", text)
    words = _fines(clean)
    listed = any(not _FINE_ARTS.match(heading[m.end():]) for m in _FINE.finditer(heading)) and not _PRICE_WORD.search(heading)
    if not (words or listed):
        return text
    starts = {m.end(): m.start() for m in _FINE.finditer(clean)}
    money = list(_MONEY.finditer(clean))
    ends = [m.start() + len(m[0].rstrip(" ,.")) for m in money]                     # "₹65,000," ends before the comma
    out, last, was_fine = [], 0, False
    for i, m in enumerate(money):
        start, end = ends[i - 1] if i else 0, money[i + 1].start() if i + 1 < len(money) else len(clean)
        before, after = clean[start:m.start()], clean[ends[i]:end]
        sums = [float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", m[0].rstrip(" ,."))]
        on_card = _rupees(m[0]) > 10_000 or any(n in _prices() for n in sums)
        # "₹5,000 fine", and not the first amount of "hostel ₹65,000 fine ₹100"
        joined = any(w > ends[i] and _THEN_FINE.fullmatch(clean[ends[i]:starts[w]]) and not _OWN_AMOUNT.match(clean[w:]) for w in words)
        word = max((w for w in words if start <= w <= m.start()), default=None)
        between = clean[word:m.start()] if word is not None else ""
        said = word is not None and len(between.split()) <= 14 and not _APART.search(between) and not _names_a_price(between)
        tail = re.split(r"[,;|(]|\s(?:and|but|while|plus|with)\s", after)[0]
        was_fine = _rupees(m[0]) <= _HIGHEST_FINE and sums == sorted(sums) and not _PAY_UNIT.search(m[0]) and (
            joined and not _names_a_price(_COSTS_A.sub(" ", before))
            or said and not _names_a_price(tail)
            or not _names_a_price(before + " " + after) and (
                was_fine and bool(_NEXT_FINE.fullmatch(before)) or listed or bool(_MISDEED.search(before + " " + after))
                or not on_card and not _names_a_price(heading)))
        out += [clean[last:m.start()], "" if was_fine else m[0]]
        last = m.end()
    return "".join([*out, clean[last:]])


def only_a_fine(message: str) -> bool:
    """"Hostel late fine entha?": the question is about a fine, and no part of it about a fee."""
    from . import details_forms
    parts = [p for p in _JOIN.split(_NO_REFUND.sub(" ", message or "")) if p and re.search(r"\w", p)]
    return any(map(_fines, parts)) and not any(_PRICE_WORD.search(p) or not _fines(p) and (
        details_forms._FEE_WORDS.search(p) or details_forms._HOW_MUCH.search(p)) for p in parts)


def priced(text: str, heading: str = "") -> bool:
    """Does this sentence, table cell or label state a protected figure? heading: what it stands under."""
    from . import details_forms
    clean = without_fines(re.sub(r"[*_~]+", "", text or "").strip(), heading).strip()
    figures = [m for m in _MONEY.finditer(clean) if not _PAY_UNIT.search(m[0])]
    without_pay = _MONEY.sub(lambda m: "" if _PAY_UNIT.search(m[0]) else m[0], clean)
    if figures and (_FEE.search(clean) or _PAY.search(clean)):
        both = bool(_FEE.search(clean))
        for clause in _CLAUSE.split(clean):
            for figure in _MONEY.finditer(clause):
                if _PAY_UNIT.search(figure[0]):
                    continue
                # "Regular Fellowship: ₹40,000 a month": the word stands in the clause before, and no fee is charged by the month.
                own = (_PAY.search(clause) or _PAY.search(clean) and _MONTHLY.match(clause[figure.end():])) and not _FEE.search(clause)
                if not own and (both or _on_the_card(figure[0])):
                    return True
        return False if not both else _percent_or_label(clean)
    if figures:
        if all(_ROUND_UNIT.search(clean[m.start():m.end() + 12]) for m in figures):
            return False
        if heading and _PAY.search(heading) and not _FEE.search(heading):
            return any(_on_the_card(m[0]) and not _MONTHLY.match(clean[m.end():]) for m in figures)
        return not _FOOD.search(clean)
    if _INDIAN.search(clean) and not _COUNTED.search(clean + " " + heading) and not _PAY.search(clean + " " + heading):
        return True
    return details_forms.contains_fee_amount(without_pay) or bool(
        heading and _FEE.search(heading) and _BARE.fullmatch(clean) and not re.fullmatch(r"(?:19|20)\d\d", clean))


def _percent_or_label(clean: str) -> bool:
    """"30% scholarship", "Tuition: 340000" beside a public amount."""
    from . import details_forms
    return any(details_forms.contains_fee_amount(clause) for clause in _CLAUSE.split(_MONEY.sub("", clean)))


# ------------------------------------------------------------------------------------------ replies
def _cells(row: str) -> list[str]:
    return [c.strip() for c in row.strip().strip("|").split("|")]


def _table(rows: list[str]) -> tuple[list[str], bool]:
    """A table without its protected column, or without its protected rows, or nothing."""
    head, body = _cells(rows[0]), [r for r in rows[1:] if not re.fullmatch(r"[\s|:-]+", r)]
    grid = [_cells(r) for r in body]
    hidden = {(i, j) for i, row in enumerate(grid) for j, cell in enumerate(row)
              if priced(cell, " ".join([head[j] if j < len(head) else "", row[0] if j else ""]))}
    if not hidden:
        return rows, False
    columns = {j for _, j in hidden}
    whole = {j for j in columns if all((i, j) in hidden or not re.search(r"\d", row[j]) for i, row in enumerate(grid) if j < len(row))}
    drop_rows = {i for i, j in hidden if j not in whole}
    keep = [j for j in range(len(head)) if j not in whole]
    left = [row for i, row in enumerate(grid) if i not in drop_rows]
    if len(keep) < 2 or not left:
        return [], True
    line = lambda row: "| " + " | ".join(row[j] if j < len(row) else "" for j in keep) + " |"
    return [line(head), "|" + "---|" * len(keep), *map(line, left)], True


_WORTH = re.compile(r"\s+worth\s+(?:₹|rs\.?\s*)\s*[\d,]+(?:\.\d+)?(?:\s*(?:lakhs?|crores?))?(?!\s*(?:lpa|per|/|a\s+month))\b", re.I)


def withhold(text: str, paid: tuple[int, ...] = ()) -> tuple[str, bool]:
    """The reply without its protected figures, and whether there were any.

    paid: amounts this answer states as paid to the student (a Ph.D. fellowship). They are public in every language."""
    if paid:
        figures = "|".join(f"{a:,}|{a}|" + (f"{a // 100000},{a % 100000 // 1000:02d},{a % 1000:03d}" if a >= 100000 else f"{a:,}") for a in paid)
        held: list[str] = []
        marked = re.sub(rf"(?:₹|\b(?:inr|rs\.?))\s*(?:{figures})(?![\d,]*\d)", lambda m: held.append(m[0]) or f"\ue000{chr(len(held) - 1 + 0xE100)}\ue001", text or "", flags=re.I)
        public, cut = withhold(marked)
        return re.sub("\ue000(.)\ue001", lambda m: held[ord(m[1]) - 0xE100], public, flags=re.S), cut
    valued = _WORTH.sub("", text or "")
    lines, out, removed, heading, gap, i = valued.split("\n"), [], valued != (text or ""), "", True, 0
    while i < len(lines):
        line = lines[i]
        if line.lstrip().startswith("|"):
            end = i
            while end < len(lines) and lines[end].lstrip().startswith("|"):
                end += 1
            rows, cut = _table(lines[i:end])
            out += rows
            removed |= cut
            i = end
            continue
        i += 1
        plain = re.sub(r"[*_#>\s]+$|^[*_#>\s]+", "", line)
        item = bool(re.match(r"\s*(?:[-*•]|\d+[.)])\s", line))
        if not plain:
            gap = True
        elif not item and (gap or plain.endswith(":")):
            heading = plain if plain.endswith(":") or line.lstrip().startswith("#") else ""
        gap = gap and not plain
        pieces = _SENTENCE.split(line)
        kept = [p for p in pieces if not priced(p, heading)]
        if len(kept) == len(pieces):
            out.append(line)
            if plain and not item and len(plain.split()) <= 6 and not re.search(r"[.!?]$", plain):
                heading = plain                   # "Merit scholarship" with "30%" on the next line
            continue
        removed = True
        kept = [q for p in pieces if (q := p if not priced(p, heading) else _public_clauses(p))]
        if kept and re.search(r"[^\W\d_]{2}", " ".join(kept)):
            out.append(" ".join(kept))
    if removed:
        out = without_orphans(out)
    result = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() if removed else text or ""
    from . import details_forms
    if details_forms._PLAIN_PRICE.search(re.sub(r"[*_~]+", "", result)):
        return "", True                       # a label on one line and its figure on the next
    return result, removed


def _public_clauses(sentence: str) -> str:
    """"The stipend is ₹1.25 lakh a month and tuition is …" keeps its first half."""
    kept = [c.strip() for c in _CLAUSE.split(sentence)
            if _MONEY.search(c) and _PAY.search(c) and not priced(c) and len(re.findall(r"\w+", c)) >= 3]
    text = "; ".join(re.sub(r"^\W*(?=\w|\*\*|₹)|[\s.]+$", "", c) for c in kept)
    return text and text[0].upper() + text[1:] + "."


_NUMBERED = re.compile(r"^(\s*)(\d{1,2})([.)])(\s+)")


def renumbered(text: str) -> str:
    """"1. 2. 4." counts 1, 2, 3 again, a list whose first item went starts at 1, and a "[!NOTE]" with nothing in it is gone."""
    out, last, step, begun = [], {}, None, set()
    lines = (text or "").split("\n")
    for n, line in enumerate(lines):
        if re.fullmatch(r"\s*>\s*\[!\w+\]\s*", line):
            below = next((x for x in lines[n + 1:n + 2]), "")
            if not re.sub(r"^\s*>\s*", "", below).strip():
                continue
        found = _NUMBERED.match(line)
        if found:
            indent, number = len(found[1]), int(found[2])
            before = last.get(indent)
            step = before + 1 if before is not None and number > before + 1 else 1 if indent not in begun and number in (2, 3) else (
                before + 1 if before is not None and number == before + 1 else number)
            begun.add(indent)
            last = {k: v for k, v in last.items() if k < indent} | {indent: step}
            line = f"{found[1]}{step}{found[3]}{found[4]}{line[found.end():]}" if step != number else line
        elif line.strip() and not line.startswith((" ", "\t")) and not re.match(r"[-*•>|]", line):
            last = {}
        out.append(line)
    return "\n".join(out)


def without_orphans(lines: list[str]) -> list[str]:
    """Drop "The fees are:" when nothing is left below it."""
    kept: list[str] = []
    for line in reversed(lines):
        plain = re.sub(r"[*_\s]+$", "", line)
        below = next((k for k in reversed(kept) if k.strip()), "")
        if (plain.endswith(":") or line.lstrip().startswith("#")) and (
                not below or below.lstrip().startswith("#") or kept and not kept[-1].strip()
                and not re.match(r"\s*(?:[-*•|]|\d+[.)])", below)):
            continue
        kept.append(line)
    return kept[::-1]


def says_something(text: str) -> bool:
    """Is there still an answer here, and not only a greeting, a lead-in or a closing question?"""
    told = [s for line in (text or "").split("\n") for s in _SENTENCE.split(line)
            if s.strip() and not s.rstrip(" *").endswith(("?", ":"))]
    return len(re.findall(r"\w+", " ".join(told))) >= 5


def without_closing_question(text: str) -> str:
    """The answer without a last "Would you like ...?" of its own. A reply that is only a question stays."""
    body, _, last = text.rstrip().rpartition("\n\n")
    return body.rstrip() if body.strip() and last.rstrip(" *").endswith("?") and "\n" not in last else text


def ready(shown: str, buffered: str) -> int:
    """How many characters of buffered can be shown now: whole sentences and lines, up to the first protected one."""
    last = max((m.end() for m in re.finditer(r"[.!?।](?:\*\*)?\s+(?=\S)|\n", buffered)), default=0)
    if not last:
        return 0
    text = shown + buffered[:last]
    if "|" in text or text.rstrip().endswith(":") or withhold(text)[1]:
        return 0
    return last


# ------------------------------------------------------------------------------------------ questions
@dataclass(frozen=True)
class Split:
    public: str          # answered now
    held: str            # waits for the number


_JOIN = re.compile(r"[?!.;]+\s+(?:(?:and|also|plus)\s+)*|\s*,?\s+(?:and\s+also|and|also|plus|as\s+well\s+as|along\s+with|"
                   r"mariyu|inka|alage|aur|aani|మరియు|ఇంకా|और|आणि|with(?=(?:\s+\w+){1,5}?\s+fines?\b))\s+|,\s+|\n+", re.I)
_HEAD = re.compile(r"^\s*((?:(?:can|could|will|would)\s+you\s+(?:please\s+)?|please\s+)?"
                   r"(?:what(?:\s+is|\s+are|['’]s)|tell\s+me(?:\s+about)?|show(?:\s+me)?|give(?:\s+me)?|explain|compare|"
                   r"i\s+(?:want|need|would\s+like)(?:\s+to\s+know(?:\s+about)?)?))\s+(?:the\s+)?", re.I)
_ASK = re.compile(r"^\s*(?:what|which|who|when|where|why|how|is|are|do|does|did|can|could|will|would|should|has|have|"
                  r"tell|show|give|explain|list|describe|compare|share)\b|"
                  r"\b(?:enti|enta|entha|eppudu|ekkada|ela|evaru|unda|undha|unnaya|untundi|untaya|kya|kab|kahan|kaise|kaun|kitn[aie]|hai|hain|milta|milti)\b|"
                  r"ఉందా|ఉన్నాయా|ఎంత|ఎప్పుడు|ఎక్కడ|ఎలా|ఏమిటి|क्या|कब|कहाँ|कैसे|कितन", re.I)
_BACK_TO_IT = re.compile(r"\b(?:it|its|that|this|them|those|these|they|pay|paid|refund\w*|instal\w*|loan|due)\b", re.I)
_SHARES_THE_WORD = re.compile(r"\b(?:hostel|mess|transport(?:ation)?|bus|exam(?:ination)?|application|admission|registration|enrol\w*|"
                              r"lab(?:oratory)?|rooms?|food|annual|yearly|semester|first[- ]year|total|ug|pg|undergraduate|postgraduate)$", re.I)
_JUDGED = re.compile(r"\b(?:low|lower|lowest|high|higher|highest|less|least|cheap\w*|affordable|reasonable|good|best|better)\s+(?:\w+\s+)?"
                     r"(?:fees?|costs?|price|scholarships?)\b", re.I)
_OF_A_COURSE = re.compile(r"\b(?:placements?|recruit\w*|compan\w*|packages?|eligib\w*|syllabus|subjects?|curriculum|"
                          r"duration|years?|seats?|intake|labs?|careers?|jobs?|roles?|scope|specialisations?|specializations?)\b", re.I)


def split(message: str) -> Split | None:
    """The public and the protected part of one message. None when it is all one thing, or one personal check."""
    from . import details_forms, fee_intake, fees, intents, tools
    text = " ".join((message or "").split())
    if (not text or len(text) > 500 or not details_forms.needs_phone(text) or worries_about_cost(text)
            or any(not key.startswith(("program", "level", "special")) for key in fee_intake.parse_details(text))
            or tools.find_phone(text) or intents.is_callback_request(text) or details_forms.requested_topic(text) != text):
        return None
    clauses = [c.strip(" ,") for c in _JOIN.split(text) if c and re.search(r"\w", c)]
    if len(clauses) < 2:
        return None
    named = fees.find_program(text)
    head = _HEAD.match(clauses[0])
    fee = [details_forms.needs_phone(c) for c in clauses]
    if all(fee) or not any(fee):
        return None
    public, held, courses = [], [], ""
    for n, clause in enumerate(clauses):
        body = _HEAD.sub("", clause)
        if fee[n]:
            if _JUDGED.search(clause):
                return None                                   # "good placements and low fees": one opinion, one question
            held.append(courses + clause)
            courses = ""
            continue
        if _names_courses(body) and (n and fee[n - 1] or fee[n + 1:n + 2] == [True]):
            if n and fee[n - 1]:
                held[-1] += f", {clause}"                     # "Which fee is less, CSE or ECE?"
            else:
                courses = f"{clause}, "                       # "CSE or ECE, which is cheaper?"
            continue
        if held and _BACK_TO_IT.search(clause) and not re.search(r"\bpaid\s+intern", clause, re.I):
            held.append(clause)                               # "… and when should I pay it?"
            continue
        nxt = clauses[n + 1] if n + 1 < len(clauses) else ""
        if nxt and fee[n + 1] and not _ASK.match(nxt) and (_SHARES_THE_WORD.search(clause) or _only_a_course(body)) \
                and len(_HEAD.sub("", nxt).split()) <= 4 and re.search(r"\w+\s+(?:fees?|charges?|costs?|price)\b", nxt, re.I):
            return None                                       # "hostel and mess fees", "CSE and ECE fees"
        public.append(clause)
    asked = [c for c in public if _ASK.search(c) or not re.match(r"\s*(?:i|my|we|our|he|she|his|her)\b", c, re.I)]
    asked = [c for c in asked if not _only_a_course(_HEAD.sub("", c)) and re.search(r"\w{3,}", _HEAD.sub("", c))]
    if not asked or not held:
        return None
    course = f" for {fees.short_name(named)}" if named else ""

    def question(parts: list[str], about_course) -> str:
        words = []
        for part in parts:
            own = _HEAD.match(part)
            verb = (own or head)[1] if own or head else ""
            if re.match(r"compare", verb, re.I):
                part, verb = _HEAD.sub("", part), "What is"    # half of a comparison is a plain question
            elif not own and head and not _ASK.search(part):
                part = re.sub(r"^the\s+", "", part, flags=re.I)
            else:
                verb = ""
            if verb:
                part = f"{verb} {'' if re.match(r'(?:my|our|his|her)', part, re.I) else 'the '}{part}"
            if course and not fees.find_program(part) and about_course(part):
                part = part.rstrip(" ?.") + course
            words.append(part.rstrip(" ?.,"))
        return " ".join(w[0].upper() + w[1:] + ("." if re.match(r"(?:tell|show|give|explain|list|describe)\b", w, re.I) else "?")
                        for w in words)
    return Split(question([c for c in public if c in asked], _OF_A_COURSE.search),
                 question(held, lambda part: not _SHARES_THE_WORD.search(part) and not re.search(
                     r"\b(?:hostel|mess|bus|transport)\b", part, re.I)))


def _only_a_course(text: str) -> bool:
    from . import fees
    if not fees.find_program(text):
        return False
    return not re.sub(r"\b(?:the|for|of|in|b\.?\s?tech|m\.?\s?tech|b\.?\s?sc|cse|ece|eee|mba|bba|bca|mca|civil|mech\w*|"
                      r"ai|ml|aiml|data|science|cyber|security|agriculture|engineering|computer|course)\b|[\W\d_]+", "", text, flags=re.I)


def _names_courses(text: str) -> bool:
    """"CSE or ECE", "CSE vs ECE": two or more courses and nothing else. What is asked about them stands beside it."""
    from . import fee_statements
    return len(fee_statements.courses_in(text)) > 1 and _only_a_course(re.sub(r"\b(?:or|vs|versus|and)\b", " ", text, flags=re.I))


# ------------------------------------------------------------------------------------------ what a question wants
_WORRY = re.compile(r"\b(?:can\s?not|can['’]?t|could\s?n['’]?t|unable\s+to|not\s+able\s+to|won['’]?t\s+be\s+able\s+to|hard\s+to|"
                    r"difficult\s+to|struggl\w+\s+to|scared|afraid|worried|worry|tension)\b[^.?!]{0,50}"
                    r"\b(?:afford|pay|fees?|money|expens\w*|cost)\b|"
                    r"\b(?:fees?|cost|it|that)\b[^.?!]{0,25}\b(?:too|very|so)\s+(?:high|expensive|costly|much)\b[^.?!]{0,30}"
                    r"\b(?:for\s+(?:us|me|my\s+family)|family)\b|"
                    r"\b(?:not|isn['’]?t)\s+(?:be\s+)?(?:too|very|so|that)\s+(?:costly|expensive)\b|"
                    r"\b(?:poor|low[- ]income|middle[- ]class)\s+family\b|\bfinancial(?:ly)?\s+(?:problems?|weak|difficult\w*|issues?|help|support|aid|assistance)\b|"
                    r"\b(?:help|support|assistance)\s+(?:with|for)\s+(?:the\s+|my\s+|our\s+)?(?:money|costs?|expenses?)\b|"
                    # the same worry in other words (owner, 24 Dec 2026)
                    r"\b(?:fees?|costs?|expenses?|college|university|it|that|this|sru)\b[^.?!]{0,20}\b(?:is|are|seems?|looks?|['’]s)\s+(?:too|very|so|really)\s+"
                    r"(?:high|expensive|costly|much)\b|"
                    r"\b(?:not\s+enough|no|don['’]?t\s+have(?:\s+(?:enough|that\s+much|much|any))?|less|short\s+of)\s+(?:money|funds|savings)\b|"
                    r"\bmoney\s+(?:is\s+(?:a|the)\s+)?(?:problem|issue|difficult\w*|tight)\b|\b(?:my|our)\s+(?:family|father|mother|parents?)\b[^.?!]{0,30}"
                    r"\b(?:can\s?not|can['’]?t|could\s?n['’]?t|not\s+able\s+to|unable\s+to)\s+(?:pay|afford|support)\b|"
                    r"\b(?:we|i|my\s+family|my\s+parents)\s+(?:am|are|is)\s+(?:very\s+)?poor\b|\bfinancial\s+(?:difficult\w*|crisis|trouble|situation|condition)\b|"
                    r"\b(?:too|very|so)\s+(?:costly|expensive|high|much)\s+for\s+(?:us|me|my|our)\b|\b(?:not|isn['’]?t|aren['’]?t)\s+(?:very\s+|so\s+|that\s+)?rich\b|"
                    r"\b(?:budget|finance)s?\s+(?:(?:is|are)\s+)?(?:an?\s+|the\s+|very\s+)?(?:problem|issue|tight|low|less|limited)\b|\b(?:low|tight|limited|small)\s+budget\b|"
                    r"\bdaily\s+wages?\b|\blost\s+(?:my|our|his|her)\s+(?:father|mother|parents?)\b[^.?!]{0,50}\b(?:pay|fees?|afford|study)\b|"
                    r"\b(?:help|support|assistance)\s+(?:with|for|in\s+paying)\s+(?:the\s+|my\s+|our\s+)?fees?\b|"
                    # Telugu and Hindi, in either script
                    r"\b(?:dabbu(?:lu)?|paisalu|money)\s+(?:levu|ledu|saripo\w*)|\b(?:fees?|kharchu)\s+(?:chala\s+)?(?:ekkuva|jaasti)\b|"
                    r"\bkatta\s?(?:lenu|lemu|leka\w*|galama?|leru)\b|\bafford\s+(?:chey\w*|nahi|kar\s+nahi)|"
                    r"\b(?:paisa|paise)\s+(?:nahi|nahin|kam)\b|\b(?:mehe?ng[ai]|maha?ng[ai]|garee?b)\b|\bfees?\s+(?:bahut\s+)?(?:zyada|jyada)\b|"
                    r"డబ్బు\S*\s+(?:లేవు|లేదు|సరిపో\S*)|ఫీజు\S*\s+(?:చాలా\s+)?ఎక్కువ|కట్టలే\S*|భరించలే\S*|ఆర్థిక\S*\s*(?:ఇబ్బంది|సమస్య|సహాయ)\S*|పేద|"
                    r"पैसे\s+(?:नहीं|कम)|महंग\S*|महँग\S*|फीस\s+(?:बहुत\s+)?(?:ज्यादा|ज़्यादा)|गरीब|ग़रीब|आर्थिक\s*(?:मदद|समस्या|सहायता|परेशानी|तंगी|स्थिति)", re.I)
_FIGURE = re.compile(r"ఎంత|कितन|\b(?:entha|kitn[aei]|how\s+much|what\s+(?:is|are)\s+the\s+(?:\w+\s+){0,3}(?:fees?|tuition|cost)|calculate|estimate|breakdown|"
                     r"structure|total|exact|amount|per\s+(?:year|semester))\b|₹|\b(?:rs\.?|inr)\s*\d|\d,\d{2,3}|"
                     r"\b\d+(?:\.\d+)?\s*(?:lakhs?|lacs?|k|rupees|rs)\b", re.I)


# "ECE kanna CSE fee ekkuva na" (is the CSE fee more than ECE's): "ekkuva" compares two courses, it is no worry.
_DEARER_THAN = re.compile(r"\b(?:kanna|kante|vs)\b|\bse\b.{0,25}\b(?:mehe?ng[ai]|maha?ng[ai]|zyada|jyada)|కంటే|కన్నా|से\s", re.I)


def worries_about_cost(message: str) -> bool:
    """Afraid of the cost, without asking for a figure: a question about support, not about a price."""
    from . import fee_statements
    return (bool(_WORRY.search(message or "")) and not _FIGURE.search(message or "")
            and not (_DEARER_THAN.search(message) and fee_statements.courses_compared(message)))


_CONCESSIONS = re.compile(
    r"^\W*(?:(?:what|which)\s+(?:are\s+the\s+|is\s+(?:the\s+)?|kinds?\s+of\s+|types?\s+of\s+)?|tell\s+me\s+(?:more\s+)?about\s+(?:the\s+)?|explain\s+(?:the\s+)?|"
    r"show\s+(?:me\s+)?(?:the\s+)?)?(?:special\s+)?(?:category\s+)?(?:considerations?|concessions?)"
    r"(?:\s+categor(?:y|ies))?(?:\s+(?:are|is)\s+(?:there|available|offered))?(?:\s+(?:at|in|by)\s+(?:sru|sr\s+university))?\W*$", re.I)


_BASIS = re.compile(
    r"^\W*(?:(?:so\s+)?(?:how|on\s+what\s+basis|based\s+on\s+what)\s+(?:is|are|do|does|did|will|can)\s+(?:the\s+|they\s+|you\s+|sru\s+|i\s+get\s+(?:a\s+|the\s+)?)?"
    r"(?:(?:decide|give|calculate|award)\s+(?:the\s+)?)?(?:merit\s+)?scholarships?(?:\s+(?:is|are|be))?"
    r"(?:\s+(?:decided|calculated|given|awarded|determined|worked\s+out|fixed|based|work|works))?|"
    r"what\s+(?:is|are)\s+the\s+(?:basis|criteria|criterion|rules?)\s+(?:for|of)\s+(?:the\s+|getting\s+(?:a\s+|the\s+)?)?(?:merit\s+)?scholarships?|"
    r"(?:merit\s+)?scholarships?\s+(?:criteria|basis|rules?))(?:\s+(?:at|in|by)\s+(?:sru|sr\s+university))?\W*$", re.I)


def asks_how_scholarships_are_decided(message: str) -> bool:
    """The basis, not an amount: "How is the scholarship decided?". "How is my scholarship calculated?" is personal."""
    return bool(_BASIS.match(message or ""))


def asks_about_concessions(message: str) -> bool:
    """The Special Consideration tile, or the same question typed: what is it, and who is it for?"""
    return bool(_CONCESSIONS.match(message or ""))
