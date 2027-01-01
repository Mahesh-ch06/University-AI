"""SR University's ranking results, each with its scope and its exact category (docs/121).

Until 24 Dec 2026 a result could read "THE World University Rankings 2027: 7th among private universities in India;
801-1000 band", and students took the 7th for a place in the world. Every answer now takes the results from one place,
`metadata.ranks` of the ranking facts in knowledge_base/verified_facts.json, and shows a global (or Asia) result and a
national one on lines of their own. `by_sru` marks a result only SR University reports: the answer says so.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from functools import lru_cache

REPORTED = "as reported by SR University"
BOOK = "ranking_phrases"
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
        return _line(table)
    lead = (f"SR University reports these results in the **{table.body}**:" if table.reported
            else f"According to the **{table.body}**:")
    return lead + "\n\n" + "\n".join(f"- **{r.label}:** {_row(r, said=table.reported)}" for r in table.rows)


def line(key: str) -> str:
    """One bullet of a longer answer: every result in a sentence of its own."""
    return _line(tables()[key])


def _line(table: Table) -> str:
    name = f"**{table.brief}{f' ({REPORTED})' if table.reported and len(table.rows) > 1 else ''}:** "
    if len(table.rows) == 1:
        return name + _row(table.rows[0])
    return name + " ".join(f"{r.label}: {_row(r, said=table.reported)}" for r in table.rows)


def official(question: str) -> str:
    """SR University's results in the ranking a question names, or in the main ones: in place of a rank no source has."""
    named = [k for word, keys in _BODIES.items() if re.search(rf"\b{word}\b", question, re.I) for k in keys]
    return "\n".join(f"- {_line(t)}" for t in _active(dict.fromkeys(named or MAIN)))


def _several(chosen: list[Table]) -> str:
    return "SR University’s results in each ranking:\n\n" + "\n\n".join(
        f"### {t.body}\n\n" + "\n".join(f"- **{r.label}:** {_row(r)}" for r in t.rows) for t in chosen)


# ---- a plain question about a rank ---------------------------------------------------------------------------------
# Only a message whose every word is understood is answered here. "Why is the rank low?" or a comparison goes to the
# model, with the same results in its facts.
_ASKS = frozenset("rank ranks ranked ranking rankings position standing band".split())
_PLAIN = frozenset(
    "a about all an and any are as at by can current did do does for from get give got has have how in is it its latest list "
    "many me of official on our overall please s show sr sru srus standings tell the their to university "
    "universitys was what whats where which with you your placed results result "
    "enta entha enno emiti enti cheppandi cheppu gurinchi ela undi unnayi lo ki yokka "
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


# The same questions in Telugu and Hindi letters, and the few Roman words of those languages that name a scope.
_NATIVE = {word: english for english, words in {
    "rank": "ర్యాంక్ ర్యాంకు ర్యాంకా ర్యాంకేనా ర్యాంకులు స్థానం स्थान रैंक नंबर", "ranking": "ర్యాంకింగ్ ర్యాంకింగ్స్ रैंकिंग रैंकिंग्स",
    "world": "ప్రపంచ ప్రపంచంలో ప్రపంచవ్యాప్తంగా వరల్డ్ दुनिया विश्व वर्ल्ड duniya prapancham prapanchamlo", "global": "గ్లోబల్ ग्लोबल",
    "india": "ఇండియా ఇండియాలో భారతదేశంలో దేశంలో भारत इंडिया देश bharat desh", "asia": "ఆసియా ఆసియాలో एशिया",
    "sru": "ఎస్ఆర్యూ ఎస్ఆర్యు एसआरयू", "sr": "ఎస్ఆర్ एसआर",
    "university": "యూనివర్సిటీ యూనివర్శిటీ విశ్వవిద్యాలయం యూనివర్సిటీకి यूनिवर्सिटी विश्वविद्यालय", "7th": "ఏడవ ఏడో 7వ सातवें सातवां सातवाँ सातवीं 7वें 7वां 7वीं",
    "19th": "19వ 19वें 19वां", "91st": "91వ 91वें 91वां",
    "is": "ఎంత ఏంటి ఏమిటి ఎన్నో ఉంది ఉందా ఉన్నాయి ఉన్నది గురించి చెప్పండి చెప్పు కి కు లో యొక్క అన్ని "
          "है हैं क्या की का के को में पर कितना कितनी कितने कौन सा सी से बताओ बताइए बताएं सभी सब बारे",
}.items() for word in words.split()}


def _in_english(text: str) -> str:
    return re.sub(r"[^\s?.!,:;()।/\"“”-]+", lambda m: _NATIVE.get(re.sub(r"[\u200b-\u200d]", "", m[0]), m[0]), text).replace("।", ".")


def asked(message: str) -> tuple[list[Table], str] | None:
    """The rankings a plain question asks about ("What is SRU's world ranking?") and the place it names ("Is SRU 7th in
    the world?" -> "7th"), or None."""
    text = (message or "").strip()
    if not 0 < len(text) <= 160:
        return None
    # "the" is the ranking only when it is written as the acronym, or as "THE ranking" beside another "the"
    text = re.sub(r"\bT\.?H\.?E\b\.?(?=\s+(?:world|ranking|rank|impact|asia|subject|global)|\s*[?.!]*$)",
                  "times", text) if text != text.upper() else text
    text = _in_english(re.sub(r"['’`]s?\b|[\"“”]", " ", text.lower()))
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


_NAMED = {"the_world": r"\bTHE\b|(?i:times higher|world university rankings)", "qs_asia": r"(?i:\bqs\b)", "the_subjects": r"(?i:subject)",
          "the_impact": r"(?i:impact)", "greenmetric": r"(?i:greenmetric)"}


def _by_topic(table: Table) -> list[Table]:
    """The subject ranking holds a pair of results for each subject: each pair is looked at, and shown, on its own."""
    topics = list(dict.fromkeys(r.label.partition(", ")[2] for r in table.rows if r.abroad))
    return [table] if len(topics) < 2 else [
        replace(table, key=f"{table.key}:{topic}", rows=tuple(r for r in table.rows if r.label.endswith(topic))) for topic in topics]


def _misplaced(sentence: str, table: Table) -> bool:
    """Whether a sentence names this ranking and gives its national place without keeping it apart."""
    abroad = next((r for r in table.rows if r.abroad), None)
    national = next((r for r in table.rows if not r.abroad), None)
    place = _place(national) if abroad and national else None
    if not place or not re.search(place, sentence, re.I):
        return False
    band = bool(re.search(_band(abroad) or _place(abroad) or r"(?!)", sentence))
    if table.key not in ("the_world", "qs_asia"):
        return band                                    # their places are not mistaken for a world rank by the name alone
    if not band and not re.search(_NAMED[table.key], sentence):
        return False
    beside = re.search(rf"{_NAME}\W*(?:20\d\d)?\W{{0,4}}(?i:ranks?\W+|ranked\W+)?(?i:{place})", sentence)
    alone = not re.search(rf"{place}\W*(?:rank |place |position |spot )?(?:among|amongst|in india|of (?:the )?(?:state )?private)",
                          sentence, re.I)
    return band or bool(beside) or alone and not _CREDIT.search(sentence)      # "SR University reports that 7th rank"


def _apart(sentence: str, table: Table) -> str:
    """For a sentence that also holds other figures: its national place starts a sentence of its own."""
    band = _band(table.rows[0]) or _place(table.rows[0])
    place = _place(next(r for r in table.rows if not r.abroad))
    return re.sub(rf"({band}[^.\n]*?)(?:\s*,)?\s+(?:and|with|as well as)\s+(?:is\s+)?(?:ranks\s+|ranked\s+|placed\s+)?(?=\**{place})",
                  r"\1. Within India, it is ", sentence, count=1, flags=re.I)


def _repeats(sentence: str, table: Table) -> bool:
    """A sentence that only says the band again, right after the lines that gave it."""
    band = _band(table.rows[0])
    return bool(band and re.search(band, sentence)) and len(sentence.split()) <= 14 and not re.search(
        r"\d", re.sub(band + r"|\b20\d\d\b", " ", sentence))


def separate(text: str) -> str:
    """The model's answer with every such sentence replaced by the results on lines of their own. A sentence that also
    carries another figure is left as it is: nothing the student asked for is dropped."""
    checked = [part for t in _active(_NAMED) for part in _by_topic(t)]
    if not text or not checked:
        return text
    text = re.sub(r"\bGlobal(?= ranking\W{1,6}\d+[–-]\d+(?: rank)? band in Asia\b)", "Asia", text)
    known = checked + [t for k, t in tables().items() if k not in _NAMED]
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
            if not faulty and any(t.key in shown and _repeats(bare, t) for t in checked):
                continue
            if not faulty:
                parts.append(sentence)
                continue
            told = [t for t in known if t in faulty or ":" not in t.key and any(
                re.search(p, bare) for r in t.rows for p in (_place(r), _band(r)) if p) and re.search(
                    re.escape(t.brief.split()[0]), bare)]
            rest = re.sub(r"\b20\d\d\b", " ", bare)
            for pattern in (p for t in told for r in t.rows for p in (_place(r), _band(r)) if p):
                rest = re.sub(pattern, " ", rest, flags=re.I)
            if re.search(r"\d", rest):
                for table in faulty:
                    sentence = _apart(sentence, table)
                parts.append(sentence)
                continue
            fresh = [t for t in told if t.key not in shown]
            shown.update(t.key for t in fresh)
            if bullet:
                parts += [_line(t) for t in fresh]
            else:
                parts += ["\n\n" + (block(fresh[0]) if len(fresh) == 1 else _several(fresh)) + "\n\n"] if fresh else []
        if parts:
            out.append(head + " ".join(parts).strip(" "))
    clean = re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+\n", "\n", "\n".join(out)))
    return _credited("\n".join(_with_area(ln) for ln in re.sub(r"(?m)^ (?=\S)", "", clean).strip().split("\n")))


_NIRF_PLACE = re.compile(r"\b\d{1,3}(?:st|nd|rd|th)\**(?:\s+rank)?\**(?=\s+(?:in|for)\s+(?:the\s+)?\**engineering\b)", re.I)


def _with_area(line: str) -> str:
    """"91st in Engineering" -> "91st in India in Engineering", and a national and a worldwide result of two rankings in
    one sentence become two sentences."""
    about = bool(re.search(r"\bnirf\b|national institutional", line, re.I))
    ours = "|".join(p for t in _active(("nirf",)) for p in map(_place, t.rows) if p)

    def named(m: re.Match) -> str:
        near = line[max(0, m.start() - 45):m.end() + 40].replace("National Institutional", "")
        nirf = about or ours and re.match(ours, m[0], re.I)
        return m[0] + " in India" if nirf and not re.search(r"\bIndian?\b|\bnational(?:ly)?\b", near, re.I) else m[0]

    line = _NIRF_PLACE.sub(named, line)
    # "Globally, it is in the 801–1000 band in THE and the 701–710 band in the QS ...": the QS band is for Asia only
    asia = next((b for t in _active(("qs_asia",)) if (b := _band(t.rows[0]))), None)
    if asia:
        line = re.sub(rf"(\b(?:globally|worldwide|global)\b[^.\n]*?\band\s+)((?:in |placed in )?the \**(?:{asia})\**(?: rank)? band\**)"
                      r"(?!\s+in Asia)", r"\1, within Asia, \2", line, count=1, flags=re.I).replace("and , within", "and, within")
    bands = "|".join(b for t in _active(MAIN) for b in [_band(t.rows[0])] if b)
    return re.sub(rf"(\bin India\b[^.\n]*?),?\s+(?:and|while)\s+(?:is\s+)?(?:also\s+)?(placed|ranked)\s+(in the \**(?:{bands}))",
                  r"\1. It is \2 \3", line, count=1, flags=re.I) if bands else line


_GAVE = r"(?:published|publishes|given|gave|awarded|issued|released|assigned|provided|provides|announced|determined|compiled|reported)"
_PUBLISHED = re.compile(rf"\b{_GAVE}\s+by\b[^.\n]{{0,25}}(?:Times Higher|\bTHE\b|\bQS\b)|"
                        rf"(?:Times Higher|\bTHE\b|\bQS\b)[^.\n]{{0,60}}\b{_GAVE}\b", re.I)


def who_states(text: str, message: str, before: str) -> str:
    """"Who gave that rank?": the ranking is published by THE or QS, but the place within India is SR University's statement."""
    if not re.search(r"\bwho\b|\bsource\b|\bwhich (?:organi[sz]ation|agency|body)\b|\bgiven by\b", message or "", re.I) \
            or not _PUBLISHED.search(text or "") or _CREDIT.search(text):
        return text
    for table in _active(MAIN):
        for row in table.rows:
            place = _place(row)
            if not (row.by_sru and not row.abroad and place and re.search(place, (before or "").replace("*", ""))):
                continue
            said = (f"The ranking is the **{table.body}**. The place within India, {row.value}, is SR University’s own "
                    "statement, based on that ranking.")
            parts = re.split(r"(?<=[.!?])(\s+)(?=[A-Z*])", text)
            return "".join(said if _PUBLISHED.search(p) else p for p in parts)
    return text


_CREDIT = re.compile(r"\breport(?:ed|s)\b|according to SRU?\b|\bown statement\b", re.I)


def _credited(text: str) -> str:
    """A place only SR University reports says so: in its own bullet, or once after the sentence that gives it."""
    stated = [re.escape(r.value).replace(r"state\ ", r"(?:state\ )?").replace(r"\ among", r"\ (?:place\ |rank\ |position\ )?among")
              + ("" if "among" in r.value else r"(?=[^.\n]*research quality)")
              for t in tables().values() for r in t.rows if r.by_sru and not r.abroad]
    given = re.compile("|".join(stated), re.I)
    out, lead, credited = [], "", bool(_CREDIT.search(text))
    for raw in text.split("\n"):
        bullet = re.match(r"\s*(?:[-•*]|\d+[.)])\s+", raw)
        if raw.strip() and not bullet:
            lead = raw
        if given.search(raw.replace("*", "")) and not raw.lstrip().startswith("|") and not _CREDIT.search(raw):
            if bullet and not _CREDIT.search(lead) and re.search(r"(?:India|Indian \w+)\W*$", raw):
                raw = re.sub(r"[\s.]*$", f", {REPORTED}.", raw, count=1)
            elif not bullet and not credited:
                raw, credited = raw.rstrip() + " SR University reports that place within India.", True
        out.append(raw)
    return "\n".join(out)


# ---- another university's rank ---------------------------------------------------------------------------------------
# 24 Dec 2026: asked "Is SRU better than VIT in ranking?", the model gave ranks for VIT that no source here holds.
_FIGURE = re.compile(r"#\s?\d+|\b\d+(?:st|nd|rd|th)\b|\b\d+\s*(?:[–—-]|to)\s*\d+\b|\brank(?:ed|s)?\W{0,3}(?:at |number |no\.? ?)?\d+\b", re.I)
_ELSEWHERE = re.compile(r"\b(?:(?:IIT|NIT|IIIT|BITS|VIT|SRM|KLU?|KLEF|GITAM|LPU|JNTU\w*|CBIT|VNR|KITS|KMIT)\b[-–\w]*(?: [A-Z][a-z]+)?|"
                        r"(?:[A-Z][\w.&'’-]+ )+(?:University|Institute|College|Vidyapeeth\w*)\b(?! (?i:rankings?|category)))")
_ABSENT = re.compile(r"(?:n['’]t|\bnot|\bno)\b[^.\n]*\b(?:figures?|data|details?|information|update|ranks?|rankings?|positions?|bands?)\b|"
                     r"\b(?:figures?|data|details?|information|ranks?|rankings?|positions?|bands?)\b[^.\n]*(?:n['’]t|\bnot|\bun)(?:\b|available)",
                     re.I)
_OWN = re.compile(r"\b(?:SR University|SRU|Sri Raj[ea]sh?wara University)\b", re.I)
_VERSUS = re.compile(r"\b(?:than|vs\.?|versus|or|with|to|and)\s+([a-z][\w&.-]{2,})", re.I)
_TESTS = re.compile(r"\b(?:\w*CET|EAMCET|JEE|CUET|GATE|NEET|CAT|MAT|SAT|SR ?SAT)\b")
_JOIN = re.compile(r"(\s*(?:[,;]\s*)?\b(?:whereas|while|but|and|compared (?:to|with))\b\s+|;\s+)", re.I)


def _others(clause: str, named: set[str]) -> list[str]:
    bare = _OWN.sub(" ", clause)
    found = [m[0].strip() for m in _ELSEWHERE.finditer(bare)]
    return found or [w for w in re.findall(r"\b[A-Z][\w&.-]+", bare) if w.lower() in named]


def only_known(text: str, message: str, evidence: list) -> tuple[str, list[str]]:
    """The answer without a rank of another university that is not in this turn's sources, and the names it was given for."""
    if not text or not re.search(r"\brank|nirf|times higher|\bqs\b", f"{message} {text}", re.I):
        return text, []
    from . import wording
    named = {w.lower().strip(".") for w in _VERSUS.findall(message)} - {"sru", "sr", "the", "other", "nirf", "india", "world"}
    lines = [ln for part in evidence if part for ln in str(part).split("\n")]

    def known(name: str, figures: list[str]) -> bool:
        return any(name.lower() in ln.lower() and all(f.lower() in ln.lower() for f in figures) for ln in lines)

    gone: list[str] = []
    out = []
    told = False
    for raw in text.split("\n"):
        head = re.match(r"\s*(?:(?:[-•*]|\d+[.)])\s+)?", raw)[0]
        kept = []
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z*])", raw[len(head):]):
            absent = _others(sentence.replace("*", ""), named) if _ABSENT.search(sentence) else []
            if absent and not _FIGURE.search(sentence):            # one plain line, and no call offered about another university
                gone += [absent[0]] if absent[0] not in gone else []
                if not told:
                    label = re.match(r"\*\*[^*\n]{2,60}:?\*\*:?\s+", sentence)
                    kept.append((label[0] if label else "") + wording.line("other_ranks", book=BOOK, names=absent[0])[0])
                told = True
                continue
            pieces = _JOIN.split(sentence)
            result, dropping, cut = "", False, False
            for i in range(0, len(pieces), 2):
                clause, joint = pieces[i], pieces[i - 1] if i else ""
                bare = clause.replace("*", "")
                figures = _FIGURE.findall(bare)
                others = _others(bare, named) if figures and not _TESTS.search(bare) else []
                unknown = [] if any(known(name, figures) for name in others) else others
                if unknown:
                    gone += [name for name in unknown[:1] if name not in gone]
                dropping = bool(unknown) or dropping and bool(figures) and not _OWN.search(bare)
                cut = cut or dropping
                if not dropping:
                    result += (joint if result else "") + clause
            result = result.strip()
            if not cut:
                kept.append(sentence)
            elif _FIGURE.search(result) or len(result.split()) > 4:
                result = result[:1].upper() + result[1:] + ("**" if result.count("**") % 2 else "")
                kept.append(result if result.endswith((".", "!", "?", ":")) else result + ".")
        if kept or not raw.strip():
            out.append(head + " ".join(kept) if kept else raw)
    if not gone:
        return text, []
    rest = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    # "While VIT holds higher ranks, SR University ...": without its figures that is not known either
    rest = re.sub(r"\bWhile [^,.\n]*\b(?:higher|better|stronger)\b[^,.\n]*\brank[^,.\n]*, (?=\**(?:SR University|SRU)\b)", "", rest)
    if not told:
        rest += "\n\n" + wording.line("other_ranks", book=BOOK, names=" / ".join(gone))[0]
    return rest, gone
