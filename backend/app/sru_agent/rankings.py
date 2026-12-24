"""SR University's ranking results, each with its scope and its exact category (docs/121).

Until 24 Dec 2026 a result could read "THE World University Rankings 2027: 7th among private universities in India;
801-1000 band", and students took the 7th for a place in the world. Every answer now takes the results from one place,
`metadata.ranks` of the ranking facts in knowledge_base/verified_facts.json, and shows a global (or Asia) result and a
national one on lines of their own. `by_sru` marks a result only SR University reports: the answer says so.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

REPORTED = "as reported by SR University"
MAIN = ("nirf", "the_world", "qs_asia")            # the answer to "SRU rankings"


@dataclass(frozen=True)
class Row:
    label: str            # "National category ranking"
    value: str            # "7th among state private universities in India"
    by_sru: bool = False

    @property
    def abroad(self) -> bool:
        return self.label.startswith(("Global", "Asia"))


@dataclass(frozen=True)
class Table:
    key: str
    body: str             # the ranking's full name and year
    brief: str
    rows: tuple[Row, ...]
    fact_id: str
    source: str

    @property
    def reported(self) -> bool:
        return all(row.by_sru for row in self.rows)


@lru_cache(maxsize=1)
def tables() -> dict[str, Table]:
    from . import fact_service
    found = {}
    for fact in fact_service.get_all_facts():
        for entry in fact.metadata.get("ranks") or []:
            rows = tuple(Row(r["label"], r["value"], bool(r.get("by_sru"))) for r in entry["rows"])
            found[entry["key"]] = Table(entry["key"], entry["body"], entry["brief"], rows, fact.fact_id, fact.source)
    return found


def _active(keys) -> list[Table]:
    from . import fact_service
    known = tables()
    return [known[k] for k in keys if k in known and fact_service._is_active(fact_service.get_fact(known[k].fact_id))]


def _row(row: Row, *, said: bool = False) -> str:
    return f"{row.value}, {REPORTED}." if row.by_sru and not said else f"{row.value}."


def block(table: Table) -> str:
    """The ranking's full name and year, then one line per result."""
    if len(table.rows) == 1:
        return line(table.key)
    lead = (f"SR University reports these results in the **{table.body}**:" if table.reported
            else f"According to the **{table.body}**:")
    return lead + "\n\n" + "\n".join(f"- **{r.label}:** {_row(r, said=table.reported)}" for r in table.rows)


def line(key: str) -> str:
    """One bullet of a longer answer: every result in a sentence of its own."""
    table = tables()[key]
    name = f"**{table.brief}{f' ({REPORTED})' if table.reported and len(table.rows) > 1 else ''}:** "
    if len(table.rows) == 1:
        return name + _row(table.rows[0])
    return name + " ".join(f"{r.label}: {_row(r, said=table.reported)}" for r in table.rows)


def _several(chosen: list[Table]) -> str:
    return "SR University’s results in each ranking:\n\n" + "\n\n".join(
        f"**{t.body}**\n\n" + "\n".join(f"- **{r.label}:** {_row(r)}" for r in t.rows) for t in chosen)


# ---- a plain question about a rank ---------------------------------------------------------------------------------
# Only a message whose every word is understood is answered here. "Why is the rank low?" or a comparison goes to the
# model, with the same results in its facts.
_ASKS = frozenset("rank ranks ranked ranking rankings position standing band".split())
_PLAIN = frozenset(
    "a about all an and any are as at by can current did do does for from get give got has have how in is it its latest list "
    "many me of official on our overall please s show sr sru srus standings tell the their to university "
    "universitys was what whats where which with you your placed results result "
    "enta entha emiti enti cheppandi cheppu ela undi unnayi lo ki yokka "
    "kya hai kitna kitni ka ke ko mein batao bataiye".split())
_BODIES = {"nirf": ("nirf",), "qs": ("qs_asia",), "times": ("the_world",), "greenmetric": ("greenmetric",),
           "impact": ("the_impact",), "sdg": ("the_impact",), "sustainability": ("the_impact", "greenmetric"),
           "subject": ("the_subjects",), "computer": ("the_subjects",), "research": ("the_research_quality",)}
_SCOPES = {"world": ("the_world",), "worldwide": ("the_world",), "global": ("the_world",), "globally": ("the_world",),
           "international": ("the_world", "qs_asia"), "internationally": ("the_world", "qs_asia"),
           "asia": ("qs_asia", "the_asia"), "asian": ("qs_asia", "the_asia"),
           "private": ("the_world", "qs_asia"),
           "national": MAIN, "nationally": MAIN, "india": MAIN, "indian": MAIN}
_ABROAD = frozenset("world worldwide global globally international internationally asia asian".split())
_WITH = {"times": {"higher", "education", "world", "global"}, "qs": {"asia", "asian", "world", "global"}, "nirf": {
    "engineering", "category", "national", "india", "categories"}, "subject": {"computer", "science", "engineering", "wise"},
         "computer": {"science", "subject"}, "greenmetric": {"ui", "green", "world"}, "impact": {
    "ratings", "rating", "sustainability", "times", "higher", "education"}, "research": {"quality", "india", "national"},
         "sustainability": {"impact", "ratings", "rating"}, "sdg": {"impact"}}


def asked(message: str) -> tuple[list[Table], str] | None:
    """The rankings a plain question asks about ("What is SRU's world ranking?") and the place it names ("Is SRU 7th in
    the world?" -> "7th"), or None."""
    text = (message or "").strip()
    if not 0 < len(text) <= 160:
        return None
    # "the" is the ranking only when it is written as the acronym, or as "THE ranking" beside another "the"
    text = re.sub(r"\bT\.?H\.?E\b\.?(?=\s+(?:world|ranking|rank|impact|asia|subject|global)|\s*[?.!]*$)",
                  "times", text) if text != text.upper() else text
    text = re.sub(r"['’`]s?\b|[\"“”]", " ", text.lower())
    if re.search(r"[^\x00-\x7f]", text):
        return None
    words = re.findall(r"[a-z]+|\d+\w*|[^\s\w?.!,:;()/-]", text)
    said = set(words)
    bodies = [w for w in _BODIES if w in said]
    places = {w for w in said if re.fullmatch(r"\d+(?:st|nd|rd|th)", w)}
    if not said & _ASKS and "nirf" not in said and not (places and said & _ABROAD):
        return None
    if len(places) > 1 or said & _ASKS <= {"position", "standing", "band"} and not said & {"sru", "sr", "srus", "nirf"}:
        return None                                    # "position?" alone may be about anything
    if "computer" in said and "science" not in said or "research" in said and "quality" not in said:
        return None
    allowed = _PLAIN | _ASKS | set(bodies) | places | (set() if bodies else set(_SCOPES))
    if "private" in said and not bodies:
        allowed |= {"state", "among", "amongst", "category", "universities"}
    for body in bodies:
        allowed |= _WITH.get(body, set())
    years = {w for w in said if re.fullmatch(r"20\d\d", w)}
    if said - allowed - years:
        return None
    if bodies:
        keys = [k for body in bodies for k in _BODIES[body]]
        if "times" in bodies and said & {"asia", "asian"}:
            keys = ["the_asia"]
        if "times" in bodies and said & {"impact", "subject", "computer"}:
            keys = [k for k in keys if k != "the_world"]
    elif "private" in said:
        keys = list(_SCOPES["private"])                # "among private universities in India"
    else:
        keys = [k for w in _SCOPES if w in said for k in _SCOPES[w]] or list(MAIN)
    chosen = _active(dict.fromkeys(keys))
    if years and not all(any(y in t.body for y in years) for t in chosen):
        return None                                    # another edition: the model looks it up
    if places:                                         # a national place taken for a world or Asia rank
        place = places.copy().pop()
        chosen = [t for t in chosen if any(not r.abroad and r.value.startswith(place + " ") for r in t.rows)]
        if not said & _ABROAD:
            return None
        return (chosen, place) if len(chosen) == 1 else None
    return (chosen, "") if chosen else None


def answer(message: str) -> tuple[str, list[Table]] | None:
    found = asked(message)
    if not found:
        return None
    chosen, place = found
    text = block(chosen[0]) if len(chosen) == 1 else _several(chosen)
    if place:
        area = "an Asia" if chosen[0].key == "qs_asia" else "a world"
        text = f"{place} is SR University’s place in a category within India, not {area} rank.\n\n{text}"
    return text, chosen


# ---- a sentence of the model that puts a national place where it reads like a world rank ---------------------------
_ORDINAL_WORDS = {"7": "seventh", "19": "nineteenth"}
_NAME = r"(?:(?i:university rankings?(?:\W+asia)?|higher education(?:\W*\(the\))?)|\bTHE\b|\bQS\b(?:\W+Asia)?)"


def _place(row: Row) -> str | None:
    found = re.match(r"(\d+)(?:st|nd|rd|th)\b", row.value)
    if not found:
        return None
    number = found[1]
    word = _ORDINAL_WORDS.get(number)
    return rf"(?:#\s?{number}\b|\b{number}(?:st|nd|rd|th)\b" + (rf"|\b{word}\b" if word else "") + ")"


def _band(row: Row) -> str | None:
    found = re.match(r"(\d+)[–-](\d+)", row.value)
    return rf"\b{found[1]}\s*(?:[–—-]|to)\s*{found[2]}\b" if found else None


def _misplaced(sentence: str, table: Table) -> bool:
    """Whether a sentence names this ranking and gives its national place without keeping it apart."""
    abroad = next((r for r in table.rows if r.abroad), None)
    national = next((r for r in table.rows if not r.abroad), None)
    place = _place(national) if abroad and national else None
    if not place or not re.search(place, sentence, re.I):
        return False
    band = bool(re.search(_band(abroad) or r"(?!)", sentence))
    named = r"times higher|\bTHE\b" if table.key == "the_world" else r"\bQS\b"
    if not band and not re.search(named, sentence, re.I if table.key != "the_world" else 0) and not (
            table.key == "the_world" and re.search(r"times higher|world university rankings", sentence, re.I)):
        return False
    beside = re.search(rf"{_NAME}\W*(?:20\d\d)?\W{{0,4}}(?i:ranks?\W+|ranked\W+)?(?i:{place})", sentence)
    alone = not re.search(rf"{place}\W*(?:rank |place |position |spot )?(?:among|amongst|in india|of (?:the )?(?:state )?private)",
                          sentence, re.I)
    return band or bool(beside) or alone


def separate(text: str) -> str:
    """The model's answer with every such sentence replaced by the results on lines of their own. A sentence that also
    carries another figure is left as it is: nothing the student asked for is dropped."""
    checked = [t for t in _active(("the_world", "qs_asia"))]
    if not text or not checked or not re.search(r"\b(?:7th|19th|seventh|nineteenth)\b|#\s?(?:7|19)\b", text, re.I):
        return text
    known = list(tables().values())
    shown: set[str] = set()
    out = []
    for raw in text.split("\n"):
        plain = raw.replace("*", "")
        if raw.lstrip().startswith("|") or not any(_misplaced(plain, t) for t in checked):
            out.append(raw)
            continue
        bullet = re.match(r"\s*(?:[-•*]|\d+[.)])\s+", raw)
        head = bullet[0] if bullet else ""
        parts = []
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z*#])", raw[len(head):]):
            bare = sentence.replace("*", "")
            faulty = [t for t in checked if _misplaced(bare, t)]
            if not faulty:
                parts.append(sentence)
                continue
            told = [t for t in known if t in faulty or any(
                re.search(p, bare) for r in t.rows for p in (_place(r), _band(r)) if p) and re.search(
                    re.escape(t.brief.split()[0]), bare)]
            rest = re.sub(r"\b20\d\d\b", " ", bare)
            for pattern in (p for t in told for r in t.rows for p in (_place(r), _band(r)) if p):
                rest = re.sub(pattern, " ", rest, flags=re.I)
            if re.search(r"\d", rest):
                parts.append(sentence)
                continue
            fresh = [t for t in told if t.key not in shown]
            shown.update(t.key for t in fresh)
            if bullet:
                parts += [line(t.key) for t in fresh]
            else:
                parts += ["\n\n" + (block(fresh[0]) if len(fresh) == 1 else _several(fresh)) + "\n\n"] if fresh else []
        if parts:
            out.append(head + " ".join(parts).strip())
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+\n", "\n", "\n".join(out))).strip()
