"""Campus places: which one the student means, what they ask about it, and only that place's verified facts (docs/116).

SRU has a canteen, a Central Cafeteria, food kiosks and the hostel mess. They are four different places with different
facts, and they used to be one "food" topic, so a canteen question was answered with mess timings. The same went for the
library and its Reading Hall. Here a question is read as a place plus what is asked about it: a dish, a price, hours, a
day, who can order. The answer uses that place's own facts and says plainly which detail SR University hasn't confirmed.

"How much?" or "What about the canteen?" keeps the rest of the last place question (state key "place"). A message with
words this module doesn't know returns None and goes on to the model; answer(..., unavailable=True) is what can be said
for it when the model can't be reached. Canteen wording is in knowledge_base/place_phrases.json, in five languages.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

from . import campus_facts, fact_service, library, quick_facts, standing, wording
from .focused_answers import Reply, _source
from .focused_answers import read as _direct

KEY = "place"
BOOK = "place_phrases"
_HOURS_FACT = "fact.campus.schedule"
_ACTIVITIES = "15_events_clubs_and_student_life_nov2026.md"
_CAMPUS = "01_campus_life_and_facilities.md"

# ---- reading ----

_VENUES = {
    "canteen": r"\b(?:sru |campus |college )?(?:canteens?|cante?i?ns?|cantee+ns?|cantene|canteans?|cente?re+ns?|kantee?ns?|kantins?)\b|క్యాంటీన్|కాంటీన్|कैंटीन|कैन्टीन|कॅन्टीन|கேண்டீன்|கேன்டீன்|ಕ್ಯಾಂಟೀನ್|ക്യാന്റീൻ|কেন্টিন|ক্যান্টিন|કેન્ટીન|ਕੰਟੀਨ",
    "cafeteria": r"\b(?:central |campus )?(?:caf[eé]teria|cafetaria|cafetria)\b|\bcentral cafe\b",
    "kiosks": r"\b(?:food )?kiosks?\b|\bfood stalls?\b|\btasty treat\b|\bmeet (?:and|&) eat\b|\bbharat foods?\b",
    "mess": r"\b(?:hostel )?(?:mess|dining hall)\b|\bhostel (?:food|meals?|canteen)\b|మెస్|\bमेस\b",
    "reading_hall": r"\breading (?:hall|room)\b",
    "library": r"\b(?:central |sru |campus )?(?:librar(?:y|ies)|libr[ae]ry|libraly|grandhalayam)\b|లైబ్రరీ|గ్రంథాలయం|लाइब्रेरी|पुस्तकालय",
}
_FOOD = ("canteen", "cafeteria", "kiosks", "mess")
_STUDY = ("library", "reading_hall")
_NAMES = {"canteen": "the canteen", "cafeteria": "the Central Cafeteria", "kiosks": "the food kiosks", "mess": "the hostel mess",
          "library": "the Central Library", "reading_hall": "the Reading Hall"}
_NOT = re.compile(
    r"\b(?:no|not|without|never mind|forget|skip|leave|other than|except)\s+(?:in\s+|about\s+)?(?:the\s+)?"
    r"(hostel(?: mess)?|mess|dining hall|canteen|(?:central )?cafeteria|kiosks?|library|reading hall)\b", re.I)

_DAYS = {day: rf"\b{day}s?\b" for day in ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday")} | {
    "sunday": r"\bsundays?\b|\baadivaaram\b|\badivaram\b|\bravivaar\b|\britvar\b|\bitwar\b|ఆదివారం|रविवार|इतवार",
    "weekend": r"\bweek ?ends?\b", "holiday": r"\bholidays?\b|\bfestival days?\b", "weekday": r"\b(?:week|working) ?days?\b",
    "daily": r"\bevery ?day\b|\bdaily\b|\ball days\b|\broju\b|\bprathi ?roju\b|\broz(?:ana)?\b|ప్రతిరోజూ|రోజూ|हर दिन|रोज़?",
    "festival": r"\b(?:festivals?|diwali|deepavali|dussehra|dasara|sankranti|pongal(?= day)|ugadi|holi|christmas|bathukamma|ramzan|ramadan|"
                r"eid|vinayaka chavithi|ganesh chaturthi|new year(?:['’]s)?(?: (?:day|eve))?)\b|పండుగ|దీపావళి|సంక్రాంతి|त्योहार|दिवाली|होली",
    "today": r"\btoday(?:['’]s)?\b|\bee ?roju\b|\baaj\b|ఈరోజు|ఈ రోజు|आज", "tomorrow": r"\btomorrow(?:['’]s)?\b|\brepu\b|రేపు|\bकल\b",
}
_MEALS = {"breakfast": r"\bbreakfast\b|\btiffins?\b", "lunch": r"\blunch\b", "snacks": r"\b(?:evening )?snacks?\b", "dinner": r"\bdinner\b"}
_NONVEG = r"\bnon[\s-]*ve[gz](?:etarian)?\b|నాన్[\s-]*వెజ్|మాంసాహార\w*|नॉन[\s-]*वेज|मांसाहारी"
_VEG = r"\b(?:pure )?veg(?:etarian)?\b|వెజ్|శాకాహార\w*|वेज|शाकाहारी"
_BIRYANI = r"\bb[iy]+r+[iy]*y?an+[iy]+\b|బిర్యానీ?|बिरयानी"
_KIND = r"\b(chicken|mutton|veg|egg|paneer|fish|prawns?|dum|hyderabadi)\b"
_DISHES = (r"\b(coffee|chai|tea|milk|juices?|cool ?drinks?|soft drinks?|ice ?creams?|dosas?|idlis?|idly|vadas?|puris?|upma|pongal|"
           r"samosas?|puffs?|pizzas?|burgers?|sandwich(?:es)?|maggi|noodles|fried rice|shawarma|momos?|rolls?|cakes?|"
           r"rotis?|chapathi|chapatis?|parott?as?|naan|curd rice|pulao|paneer|chicken|mutton|fish|eggs?|omelett?e?s?|kebabs?)\b")
_NATIVE_DISHES = {"coffee": r"కాఫీ|कॉफ़?ी", "tea": r"టీ(?=\s|$)|चाय", "chicken": r"చికెన్|चिकन"}
_CONTEXT = r"\b(?:menu|item|dish)\b"
_ANY_FOOD = re.compile(r"\b(?:food|meals?|eating)\b", re.I)

_ASPECTS = (
    # the order matters: "till what time" is about closing, "how much" about a price
    ("order", r"\b(?:home |room |door ?step |mid ?night |late[\s-]night |night )*(?:deliver(?:y|ed|s|ing)?|orders?|ordering|ordered|parcels?)\b"),
    ("close", r"\b(?:till|until|upto|up to) (?:what|which) (?:time|hour)\b|\bclos(?:e|es|ed|ing)(?: time| timings?)?\b|"
              r"\bhow late\b|\bband\b|మూసివే\w*|बंद"),
    ("open", r"\b(?:when|what time) (?:does|do|is|are|will) (?:it|they|the)?(?=[^?]*\bopen)|\bopens\b|\bopening time\b"),
    ("hours", r"\btimings?\b|\b(?:opening |working |serving )?hours?\b|\bwhat times?\b|\bwhen\b|\btime\b|\bopen(?:ing)?\b|\beppudu\b|"
              r"\bkab\b|టైమింగ్స్|సమయ\w*|ఎప్పుడు|समय|टाइमिंग\w*|\bकब\b"),
    ("price", r"\b(?:price|cost|rate|charge)s?\b|\bhow much\b|\bcostly\b|\bexpensive\b|\bcheap\b|\b(?:y?entha|enta)\b|\bkitn[aei]\b|\bdaam\b|"
              r"ఎంత|ధర|कितन[ाीे]|कीमत|दाम|₹"),
    ("menu", r"\bmenu\b|\b(?:what|which)(?:['’]?s| is| are| all| other| kinds? of| types? of)* (?:food|items?|dishes|varieties)\b|"
             r"\bwhat (?:do(?:es)?|can) (?:they|it|we|i|you|the)\b(?=[^?]*\b(?:serve|sell|have|get|eat|offer)\b)|\bemi (?:untayi|untundi|dorukutundi)\b|మెనూ|मेन्यू"),
    ("where", r"\bwhere(?:['’]s| is| are)?\b|\blocat(?:ed|ion)\b|\bwhich block\b|\bekkada\b|\bkahan?\b|ఎక్కడ|कहाँ|कहां"),
    ("quality", r"\bhow(?:['’]s| is| are)\b(?! (?:much|many|big|large|far))|\b(?:good|nice|tasty|taste|quality|hygienic|hygiene|clean|healthy|best|famous|"
                r"special|worth)\b|\b(?:ela|yela) (?:untundi|undi)\b|\bkaisa\b|\bkaisi\b|ఎలా ఉ\w*|कैस[ाी]"),
    ("about", r"\b(?:tell me|know|details?|info(?:rmation)?|explain|describe)(?: more)?(?: about| on)?\b|\babout\b|\bgurinchi\b|గురించి|बारे"),
)
_NIGHT = r"\b(?:mid ?night|late[\s-]night|at night|nights?|raatri|raat)\b|అర్ధరాత్రి|రాత్రి|आधी रात|\bरात\b"
_DAY_SCHOLAR = r"\bday[\s-]?schol[ae]rs?\b|\bnon[\s-]?hostell?(?:er|ite)s?\b|\blocal students?\b"
_RESIDENT = r"\b(?:hostel (?:students?|residents?|boys|girls)|hostell?(?:er|ite)s?|residents?)\b"
# "Is the library open at 7 PM on Sunday?": the one clock time in it, and how the student joined it to the question.
_CLOCK = re.compile(r"(?:\b(?P<how>at|by|till|until|up ?to|before|after|around|from|past)\s+)?(?<![\d.,:₹])(?P<h>1[0-2]|0?[1-9])"
                    r"(?:[:.](?P<m>[0-5]\d))?\s*(?P<half>[ap])\.?\s?m\b\.?(?P<tak>\s+(?:tak|varaku)\b)?", re.I)
_PART_OF_DAY = r"\b(?:in the |at )?(?:morning|afternoon|evening|night)\b"
_ASKS_WHEN = re.compile(r"\b(?:when|what|which|how|why|where|who|time|timings?|hours?|kab|kitn[aei]|eppudu|eppativaraku|enni|yenni|entha|ela)\b", re.I)
_SAYS_CLOSED = re.compile(r"\b(?:close[sd]?|shut|band|bandh)\b", re.I)
_SAYS_OPEN = re.compile(r"\bopen(?:s|ed)?\b|\bkhul\w*", re.I)
_STUDYING = r"\b(?:can|could|may) (?:i|we|students?) (?:go to|use|visit|enter|(?:study|sit|read|stay)(?: in| at)?)\b"
_EXISTS = r"\b(?:is|are) there\b|\bdo(?:es)? (?:\w+ ){1,3}have\b|\b(?:unda|undha|unnaya|hai kya)\b|ఉందా|ఉన్నాయా|है क्या"
_WHERE_TO_EAT = r"\bwhere (?:can|could|do|should|to)(?: (?:i|we|you|students?|visitors?|they))? (?:eat|dine|get|have|find|buy)\b"
_ONE_OF_THEM = re.compile(r"\bit(?:['’]?s)?\b", re.I)
_MEANT = re.compile(r"\bi (?:meant|mean|asked|said|was asking|am asking|['’]?m asking)\b", re.I)

_FILLER = frozenset("""
a an the is are was be do does did can could will would should may i we you they it its their there here this that these those my me
us our u of in on at for from to by with and or also so then ok okay oh hey hi hello please pls plz just only really actually exactly
currently now right yes no not what which who about any some more much many every each all have has had having get got getting
give gives given serve serves served serving sell sells sold provide provides provided offer offers offered available availability
eat eating buy buying drink order one kind kinds type types item items food foods meal meals dish dishes option options sr sru srus
university campus college students student people know want need tell show like before after first quick question doubt bro sir madam
buddy mam maam anna brother friend friends if when how time times during between day days week lunch still even too either both s re m ll
ordered ate go going come use using usually normally generally possible allowed inside outside service facility facilities counter
lo la lona ki ku ni ga gaa undi unda undha undaa untundi untunda untundha untada untadi untayi untaya vuntunda vunda dorukutunda
dorukuthunda dorukuthundi dorukutundi telusa cheppandi cheppu andi emi em enti naaku naku kavali mein mai me ka ke ko hai hain kya milta
avutundi avuthundi avtundi avutayi ayipotundi terustaru teruchi eppativaraku mariyu untunda band
milti milte milega milegi hota hoti batao bataiye aur se par tak hi bhi ek
meant mean asked said asking mess hostel instead sorry
""".split())
_NATIVE_FILLER = re.compile(
    r"లో|నో|ఫుడ్|ఉంటుందా|ఉంటుంది|ఉంటాయా|ఉందా|ఉన్నాయా|దొరుకుతుందా|దొరుకుతుంది|కి|కు|ని|ఏమి|ఏంటి|చెప్పండి|ఆహారం|"
    r"में|मे|खाना|मिलता|मिलती|मिलते|है|हैं|क्या|की|के|का|को|और|पर|फूड|होता|होती")


@dataclass(frozen=True)
class Asked:
    """One place question. aspect None with an item, a diet or nothing else means "do they have it?"."""
    venues: tuple[str, ...] = ()
    aspect: str | None = None
    item: str | None = None          # the dish as the student named it
    diet: str | None = None          # nonveg | veg
    day: str | None = None
    meal: str | None = None
    who: str | None = None           # day_scholar | resident
    night: bool = False
    named_day: str | None = None     # "Diwali"
    every: bool = False              # "every Sunday"
    excluded: tuple[str, ...] = ()
    unknown: tuple[str, ...] = ()    # words this module doesn't know
    at: int | None = None            # library only: "7 PM", in minutes of the day
    how: str = "at"                  # at | till | before | after
    asks: str | None = None          # library only: a yes/no question, "open" or "closed"

    @property
    def says_something(self) -> bool:
        return bool(self.aspect or self.item or self.diet or self.day or self.meal or self.who or self.night or self.at is not None)

    def saved(self) -> dict:
        return {k: v for k, v in dict(venues=list(self.venues), aspect=self.aspect, item=self.item, diet=self.diet, day=self.day,
                                      meal=self.meal, who=self.who, night=self.night, named_day=self.named_day, at=self.at,
                                      how=self.how if self.at is not None else None, asks=self.asks).items() if v or k == "at" and v == 0}


def _restore(saved: dict | None) -> Asked | None:
    if not isinstance(saved, dict) or not saved.get("venues"):
        return None
    return Asked(**{**{k: v for k, v in saved.items() if k in Asked.__dataclass_fields__}, "venues": tuple(saved["venues"])})


def _clock(text: str) -> tuple[int, str, str] | None:
    """(minutes, how it is joined, the text without it) for the one clear time in a question: "till 9 PM", "7 in the evening".
    None without a time, with two of them, or for "at 7", which can be either half of the day."""
    from . import citations
    found = list(_CLOCK.finditer(text))
    if len(found) == 1:
        m = found[0]
        minutes = (int(m["h"]) % 12 + (12 if m["half"].lower() == "p" else 0)) * 60 + int(m["m"] or 0)
        how = "till" if m["tak"] else (m["how"] or "at").lower()
    elif found:
        return None
    else:
        spoken = [(m, next(iter(times))) for m in citations._SPOKEN_TIME.finditer(text) if len(times := citations.spoken_times(m[0])) == 1]
        if len(spoken) != 1:
            return None
        m, at = spoken[0]
        minutes, how = int(at[1:3]) * 60 + int(at[4:6]), (m["at"] or "at").lower()
        before = re.search(r"\b(till|until|up ?to|before|after)\s+$", text[:m.start()])
        how = before[1] if before else how
    rest = re.sub(_PART_OF_DAY, " ", text[:m.start()] + " " + text[m.end():])
    if re.search(r"\d", rest):
        return None
    how = "till" if re.match(r"till|until|up", how) else how if how in ("before", "after") else "at"
    return minutes, how, rest


def _yes_or_no(text: str) -> str | None:
    """"open" or "closed" for "Is it open …?", "Is it closed …?"; None for "When …?" and for "not open"."""
    if _ASKS_WHEN.search(text) or re.search(r"\b(?:not|never)\b|n['’]?t\b", text):
        return None
    return "closed" if _SAYS_CLOSED.search(text) else "open" if _SAYS_OPEN.search(text) or re.search(_STUDYING, text) else None


def parse(message: str, library_open: bool = False) -> Asked:
    """library_open: the chat is about the library, which this message need not name again ("And at 9 PM?")."""
    text = " " + re.sub(r"[\u200b-\u200d]", "", (message or "").casefold()) + " "
    named = {v for v, pattern in _VENUES.items() if re.search(pattern, text, re.I)}
    at, how, asks = None, "at", None
    if named <= set(_STUDY) and (named or library_open):
        clock = _clock(text)
        if clock or not re.search(r"\d", text):
            asks = _yes_or_no(text)
        if clock:
            at, how, text = clock
        if at is not None or any(re.search(pattern, text) for pattern in _DAYS.values()):
            text = re.sub(_STUDYING, " ", text)
    count = re.search(r"\bhow many\b|\bnumber of\b", text)
    in_hostel = re.search(r"\b(?:in|inside|near|at)\b[^?]*\bhostels?\b|\bhostel (?:lo|mein|me)\b", text)
    there = re.search(_EXISTS, text)
    running_one = re.search(r"\b(?:i|we) (?:want to |would like to )?(?:open|start|run|close|set up)\b", text)

    def take(pattern: str) -> list[str]:
        nonlocal text
        found = [m[0].strip() for m in re.finditer(pattern, text, re.I)]
        if found:
            text = re.sub(pattern, " ", text, flags=re.I)
        return found

    excluded = tuple(dict.fromkeys(_excluded(m[1]) for m in _NOT.finditer(text)))
    text = _NOT.sub(" ", text)
    who = "day_scholar" if take(_DAY_SCHOLAR) else "resident" if take(_RESIDENT) else None
    venues = tuple(v for v, pattern in _VENUES.items() if take(pattern))
    order = {v: i for i, v in enumerate((*_FOOD, *_STUDY))}
    venues = tuple(sorted(venues, key=order.get))
    nonveg, biryani = bool(take(_NONVEG)), bool(re.search(_BIRYANI, text))
    which = biryani and re.search(rf"\b(?:which|what)(?:\s+(?:kinds?|types?|variet(?:y|ies))(?:\s+of)?)?\s+(?:{_BIRYANI})", text)
    item = None
    if biryani:
        kinds = [k for k in re.findall(_KIND, text) if k not in ("dum", "hyderabadi")]
        take(_BIRYANI), take(_KIND)
        take(_NATIVE_DISHES["chicken"])
        item = " ".join([*kinds[:1], "biryani"])
    veg = bool(take(_VEG))
    if not item:
        dishes = take(_DISHES) or [name for name, pattern in _NATIVE_DISHES.items() if take(pattern)]
        item = {"chai": "tea", "idly": "idli"}.get(dishes[0], dishes[0]) if dishes else None
    night = bool(take(_NIGHT))
    day = named_day = None
    for name, pattern in _DAYS.items():
        if found := take(pattern):
            day = name
            named_day = found[0] if name == "festival" and re.fullmatch(r"[a-z ]+", found[0]) and "festival" not in found[0] else None
            break
    every = bool(day and re.search(r"\bevery\b", message or "", re.I))
    meal = next((m for m, pattern in _MEALS.items() if take(pattern)), None)
    aspect = "about" if take(_WHERE_TO_EAT) else None         # which places there are, not where they stand
    for name, pattern in _ASPECTS:
        if take(pattern) and aspect is None:
            aspect = name
    if which and aspect in (None, "menu"):
        aspect = "which"
    if night and not aspect:
        aspect = "order"
    if venues == ("canteen",) and not (aspect or item or nonveg or veg or day or meal):
        aspect = "where" if in_hostel else "exists" if there else None
    text = _NATIVE_FILLER.sub(" ", text)
    unknown = tuple(w for w in re.findall(r"[^\W\d_]+", text) if w not in _FILLER) \
        + (("open",) if running_one else ()) + (("many",) if count else ())
    return Asked(venues, aspect, item, "nonveg" if nonveg and not veg else "veg" if veg and not item else None, day, meal, who, night,
                 named_day, every, excluded, unknown, at, how, asks)


def _excluded(name: str) -> str:
    name = name.casefold()
    return next((v for v, pattern in _VENUES.items() if re.search(pattern, name)), "mess")     # "no hostel" is the mess


_ASIDE = re.compile(r"\W*(?:no|not now|ok(?:ay)?|thanks?|thank you|hmm+|nice|good|cool|great|got it|i see|super|sare|accha|theek hai)\b", re.I)


def _still_open(saved: dict | None, history: list) -> Asked | None:
    """The last place question, while the student is still on it: it was their previous message, or everything since
    was a short "okay" or another question that names no other subject."""
    if not isinstance(saved, dict):
        return None
    said = [h.get("text") or "" for h in history or [] if h.get("role") == "user"][-5:]
    while said and said[-1] != saved.get("said"):
        last = said.pop()
        same = parse(last)                  # "How is the quality?", "Is it open on Sunday?": still about that place
        if not (len(last.split()) <= 4 and _ASIDE.match(last) or same.says_something and not (same.venues or same.unknown)):
            return None
    return _restore(saved) if said else None


def _follow(now: Asked, before: Asked | None) -> Asked | None:
    """The question with what the last one already said: "How much?", "Every day?", "What about the canteen?"."""
    if now.venues:
        if now.says_something and now.aspect not in ("about", None) or now.item or now.diet or now.day or now.meal or now.at is not None or not before:
            return now
        same_kind = bool(set(before.venues) & set(_FOOD)) == bool(set(now.venues) & set(_FOOD))
        kept = before if same_kind else Asked(aspect=before.aspect if before.aspect in ("hours", "open", "close", "where") else None,
                                              day=before.day)
        return replace(kept, venues=now.venues, excluded=now.excluded, meal=kept.meal if now.venues == ("mess",) else None)
    if not before or not now.says_something:
        return None
    merged = replace(before, unknown=(), excluded=now.excluded)
    if now.aspect and now.aspect != "about":
        merged = replace(merged, aspect=now.aspect, night=now.night, meal=None, day=None, at=None, how="at", asks=now.asks)
    if now.item or now.diet:
        merged = replace(merged, item=now.item, diet=now.diet, day=None,
                         aspect=merged.aspect if merged.aspect in ("price",) or now.aspect else None)
    if now.meal:
        merged = replace(merged, meal=now.meal, aspect=now.aspect or "hours")
    if now.who:
        merged = replace(merged, who=now.who, aspect=now.aspect or merged.aspect)
    if now.day:
        timed = before.aspect in ("hours", "open", "close") or not set(before.venues) & {"canteen"}
        merged = replace(merged, day=now.day, named_day=now.named_day, every=now.every, aspect=now.aspect or (before.aspect if timed and before.aspect else
                                                                                    "hours" if timed else None))
    if now.at is not None:
        merged = replace(merged, at=now.at, how=now.how, asks=now.asks or merged.asks or "open", aspect=now.aspect or merged.aspect or "hours")
    return merged


# ---- answering ----

@dataclass(frozen=True)
class Answer:
    reply: Reply
    asked: Asked
    gap: str | None = None           # the unconfirmed detail as a full question, for the optional counsellor check

    def state(self, message: str) -> dict:
        return {**self.asked.saved(), "said": message}


def read(message: str, state: dict, history: list, *, source: str | None = "typed", roman: str = "",
         unavailable: bool = False) -> Answer | None:
    """The answer about the place the student means, or None when the question isn't (only) about one.
    unavailable=True: the model can't be reached, so say what is known instead of nothing."""
    if source not in ("typed", "button") or len(message or "") > 220:
        return None
    if not unavailable and source == "typed" and _last_question(history).strip().casefold() == message.strip().casefold():
        return None                      # asked again word for word: the model is told so and explains it differently
    now, before = parse(message), _still_open(state.get(KEY), history)
    if before and not now.venues and set(before.venues) <= set(_STUDY):
        now = parse(message, library_open=True)
    if now.unknown and not (unavailable and now.venues and len(now.unknown) <= 6):
        return None
    if not before and (now.venues or now.excluded):
        before = _restore(parse(_last_question(history)).saved())
        if not before and now.venues and _MEANT.search(message):
            loose = parse(_last_question(history))          # "Is non-veg available?" named no place
            before = replace(loose, venues=now.venues, unknown=()) if loose.says_something else None
    if not now.venues and not _ONE_OF_THEM.search(message) and (
            re.search(_WHERE_TO_EAT, message, re.I) or now.aspect in ("order", "close", "hours") and now.night and _names_food(replace(now, aspect="order"), message)):
        before = None                    # "Where can I eat on campus?", "Can we order food at night?": complete questions of their own
        if now.night:
            now = replace(now, aspect="order")
    if now.unknown:
        asked = replace(now, aspect="other", item=None, day=None, at=None, asks=None)
    else:
        asked = _follow(now, before)
        if asked is None and _names_food(now, message):
            asked = replace(now, venues=("canteen", "mess") if now.diet and now.aspect != "price" else ("canteen",))
        if asked is None and now.meal and now.aspect in ("hours", "open", "close"):
            asked = replace(now, venues=("mess",))           # "What time is lunch?": the one place with meal times
        if asked is None and unavailable and now.aspect in ("quality", "about") and _ANY_FOOD.search(message):
            asked = replace(now, venues=("canteen", "mess"))  # "How is the food at SRU?" when the model can't be reached
    if not asked:
        return None
    venues = tuple(v for v in asked.venues if v not in now.excluded)
    if not venues:
        return None
    asked = replace(asked, venues=venues)
    if len(venues) == 2 and not (now.venues or now.excluded or now.unknown) and _ONE_OF_THEM.search(message) and (
            asked.aspect in ("hours", "open", "close", "where", "price")):
        # "What time does it close?" after a question about two places: their answers differ, so ask which one.
        text, native = wording.line("which_place", book=BOOK, first=_place(venues[0]), second=_place(venues[1]))
        return Answer(Reply(text, (), native, tuple(_place(v)[:1].upper() + _place(v)[1:] for v in venues)), asked)
    parts = [part for venue in venues[:3] if (part := _about(venue, asked, unavailable, roman))]
    if len(parts) != len(venues[:3]):
        return None
    text = "\n\n".join(p.text for p in parts)
    native = all(p.localised for p in parts)
    if asked.aspect == "order" and _TILL_WHEN.search(message):
        text = _YES.sub("", text, count=1)                   # "Till what time can they order?" is not answered with "Yes."
    if _MEANT.search(message) and "canteen" in venues and _last_answer(history) and not _last_answer(history).rstrip().endswith("?"):
        lead, _ = wording.line("you_meant", book=BOOK, english=not native)
        text = f"{lead} {text}"
    if any(p.unnamed for p in parts):
        text += "\n\n" + standing.missing(message, english=not native)[0]          # what is confirmed, then what is not
    sources = tuple({s["document_id"]: s for p in parts for s in p.sources}.values())
    chips = tuple(dict.fromkeys(c for p in parts for c in p.chips))[:3]
    return Answer(Reply(text, sources, native, chips), asked, _gap(asked, text) if any(p.open for p in parts) else None)


_TILL_WHEN = re.compile(r"\b(?:what time|(?:till|until|by) when|how late|when)\b|\b(?:yenni|enni) gantala|\beppati varaku\b|\bkab tak\b|\bkitne baje\b|ఎప్పటి వరకు|ఎన్ని గంటల|कब तक|कितने बजे", re.I)
_YES = re.compile(r"^(?:Yes|Avunu|Haan|అవును|हाँ)[.।]\s+")


def _place(venue: str) -> str:
    """How a place is called in the student's language ("the canteen")."""
    return wording.book(BOOK)["places"].get(venue, {}).get(wording.language(BOOK)[0]) or _NAMES[venue]


def known(question: str, state: dict) -> Reply | None:
    """Only what is confirmed about the place in a question, without the part nobody could confirm."""
    venues = parse(question).venues or tuple((state.get(KEY) or {}).get("venues") or ())
    parts = [_about(v, Asked((v,), "hours" if v == "mess" else None), True, "") for v in venues[:2]]
    parts = [p for p in parts if p and not p.open]
    if not parts:
        return None
    return Reply("\n\n".join(p.text for p in parts), tuple(s for p in parts for s in p.sources), all(p.localised for p in parts), ())


def _names_food(now: Asked, message: str) -> bool:
    """A food question that names no place: "Do you offer non-veg?", "Can a day scholar get a midnight delivery?"."""
    if now.item or now.diet:
        return now.aspect in (None, "price", "about", "which") or bool(now.item) and now.aspect == "quality"
    return now.aspect == "order" and bool(now.night or now.who) and bool(
        re.search(r"\b(?:deliver|order|food|eat|snacks?|meal)", message, re.I))


def _last_question(history: list) -> str:
    return next((h.get("text") or "" for h in reversed(history or []) if h.get("role") == "user"), "")


def _last_answer(history: list) -> str:
    return next((h.get("text") or "" for h in reversed(history or []) if h.get("role") in ("model", "assistant")), "")


@dataclass(frozen=True)
class _Part:
    text: str
    sources: tuple[dict, ...] = ()
    localised: bool = False
    chips: tuple[str, ...] = ()
    open: bool = False               # a detail in it is not confirmed
    unnamed: bool = False            # the detail that was asked for is not named in it yet


def _about(venue: str, asked: Asked, unavailable: bool, roman: str) -> _Part | None:
    if venue == "canteen":
        return _canteen(asked)
    if venue in ("cafeteria", "kiosks"):
        return _served_hours(venue, asked)
    if venue == "mess":
        return _mess(asked, unavailable)
    return _library(venue, asked, unavailable, roman if asked.venues == (venue,) else "")


def _canteen(asked: Asked) -> _Part:
    facts = campus_facts.canteen_details()
    lang, native = wording.language(BOOK)
    book = wording.book(BOOK)
    base = lang.split("-")[0]
    source = (campus_facts.FOOD_SOURCE,)

    def say(key: str, *, open: bool = False, **values) -> _Part:
        text, ok = wording.line(key, book=BOOK, **values)
        return _Part(text, source, ok and native, open=open)

    if not facts.get("dishes") or not facts.get("serves"):
        return say("no_record", open=True)
    first = facts["dishes"][0]
    dish = first.get(lang) or first["name"]
    named = next((d for d in facts["dishes"] if asked.item and d["item"] in asked.item
                  and (asked.item == d["item"] or asked.item.split()[0] in d.get("kinds", ()))), None)
    item = asked.item and (book["items"].get(asked.item, {}).get(lang) or asked.item)
    day = asked.day and _day(asked, lang, book)
    if asked.aspect in ("close", "open", "hours") and not (asked.night and asked.who):
        return say("hours_day", open=True, day=day) if day else say(asked.aspect, open=True)
    if asked.aspect == "order":
        order = facts.get("order")
        if not order:
            return say("no_record", open=True)
        return say("order_day_scholar", open=True) if asked.who == "day_scholar" else say("order")
    if asked.aspect == "price":
        return say("price_item", open=True, item=item) if item else say("price", open=True)
    if asked.aspect == "where":
        return say("where", open=True)
    if asked.aspect == "other":
        return replace(say("other", open=True, dish=dish), unnamed=True)
    if item:
        if not named and asked.item != "chicken":
            return say("item_unknown", open=True, item=item, dish=dish)
        shown = (named or first).get(lang) or (named or first)["name"]
        if asked.aspect == "which" and not day:                 # "Which biryani?"
            return say("which_item", dish=shown)
        if asked.aspect == "quality" and not day:               # "How is the biryani?" is not a yes or no question
            return replace(say("about", dish=shown), text=f"{say('about', dish=shown).text} {say('taste').text}")
        return say("item_day", open=True, dish=shown, day=day) if day else say("item", dish=shown)
    if day:
        return say("menu_day", open=True, day=day, dish=dish)
    if asked.diet:
        return say(asked.diet, dish=dish) if asked.diet in facts["serves"] else say("no_record", open=True)
    if asked.aspect == "menu":
        return say("menu", open=True, dish=dish)
    if asked.aspect == "exists":
        return say("exists", dish=dish)
    about = say("about", dish=dish)
    if asked.aspect == "quality":
        about = replace(about, text=f"{about.text} {say('taste').text}")
    return about


def _day(asked: Asked, lang: str, book: dict) -> str:
    if lang == "en" and asked.every and asked.day not in ("daily", "today", "tomorrow", "weekend", "weekday", "holiday"):
        return f"every {asked.day.title()}"
    if lang == "en" and asked.named_day:
        return f"on {asked.named_day.title()}"
    return book["days"][asked.day][lang]


def _served_hours(venue: str, asked: Asked) -> _Part | None:
    fact = fact_service.get_fact(_HOURS_FACT)
    live = bool(fact and fact.verification_status == "verified" and fact_service._is_active(fact))
    hours = ((fact.metadata or {}).get("places") or {}).get(venue) if live else None
    one = venue == "cafeteria"
    name = "The **Central Cafeteria**" if one else "The **food kiosks** (Tasty Treat, Meet and Eat, and Bharat Foods)"
    short = "the Central Cafeteria" if one else "the food kiosks"
    source = (_source(_CAMPUS, "SRU campus life and facilities"),)
    if not hours:
        return _Part(f"SR University hasn’t confirmed the current hours of {short}.", source, open=True)
    span = f"{name} {'is' if one else 'are'} open from **{hours['open']} to {hours['close']}**."
    if asked.day or asked.aspect == "order":
        what = f"whether those hours change {_day(asked, 'en', wording.book(BOOK))}" if asked.day else f"whether {short} deliver{'s' if one else ''}"
        return _Part(f"{span} SR University hasn’t confirmed {what}.", source, open=True)
    if asked.aspect == "close":
        return _Part(f"{name} close{'s' if one else ''} at **{hours['close']}**.", source)
    if asked.aspect == "open":
        return _Part(f"{name} open{'s' if one else ''} at **{hours['open']}**.", source)
    if asked.aspect in (None, "hours", "about") and not (asked.item or asked.diet):
        return _Part(span, source)
    what = {"price": f"the {asked.item + ' price' if asked.item else 'current prices'} at {short}",
            "where": f"exactly where {short} {'is' if one else 'are'}",
            "menu": f"the menu at {short}", "quality": f"details about the food at {short}"}.get(asked.aspect or "")
    if asked.aspect == "other":
        return _Part(span, source, open=True, unnamed=True)
    what = what or f"whether {short} serve{'s' if one else ''} {asked.item or {'nonveg': 'non-veg food'}.get(asked.diet, 'veg food')}"
    return _Part(f"SR University hasn’t confirmed {what}. {span.replace('**', '')}", source, open=True)


def _span(times: str) -> str:
    start, end = re.split(r"[–-]", times)
    return f"{start} {end[-2:]} to {end}"


def _mess(asked: Asked, unavailable: bool) -> _Part | None:
    source = (_source(_ACTIVITIES, "Campus activities"),)
    lines = quick_facts._lines(_ACTIVITIES, "Mess timings:")
    served = dict(re.findall(r"(Breakfast|Lunch|Snacks|Dinner) ([\d:]+[–-][\d:]+ [AP]M)", lines[0])) if len(lines) == 1 else {}
    if len(served) == 4 and (asked.aspect in ("hours", "open", "close") or asked.meal and asked.aspect is None):
        change = ""
        if asked.day and asked.day != "daily":
            change = f" SR University hasn’t confirmed whether they change {_day(asked, 'en', wording.book(BOOK))}."
        if asked.meal:
            text = f"{asked.meal.title()} in the hostel mess is from **{_span(served[asked.meal.title()])}**."
            return _Part(text + change.replace("they change", "that changes"), source, chips=("Hostel life",), open=bool(change))
        meals = "\n".join(f"- **{meal}:** {span}" for meal, span in served.items())
        return _Part(f"The hostel mess serves four meals a day. These are the usual timings:\n\n{meals}" + (f"\n\n{change.strip()}" if change else ""),
                     source, chips=("Hostel life",),
                     open=bool(change))
    if asked.day and asked.day != "daily" and len(served) == 4 and asked.aspect in ("menu", None) and not asked.item:
        # "The mess menu on Diwali": which day is what matters, and nobody has published it.
        times = f"{asked.meal.title()} is usually from **{_span(served[asked.meal.title()])}**." if asked.meal else \
            "It usually serves four meals a day, veg and non-veg."
        return _Part(f"SR University hasn’t confirmed the hostel mess menu {_day(asked, 'en', wording.book(BOOK))}. {times}", source,
                     open=True)
    if asked.diet and asked.aspect is None and not asked.day:
        return _Part("The hostel mess also serves veg and non-veg meals." if len(asked.venues) > 1 else
                     "Yes. The hostel mess serves both veg and non-veg meals.", (_source(_ACTIVITIES, "Hostel meals"),))
    if unavailable and asked.aspect in ("quality", "about"):
        # An opinion is not a missing fact: say what the university says about it, and offer nobody to call.
        says = " SR University describes the meals as healthy, hygienic and nutritious." if asked.aspect == "quality" else ""
        return _Part("The hostel mess serves four meals a day, veg and non-veg, in the 4,000-seat dining hall." + says, source,
                     chips=("Mess timings",))
    if unavailable:
        return _Part("The hostel mess serves four meals a day, veg and non-veg, in the 4,000-seat dining hall.",
                     source, open=True, unnamed=True)
    return None


_EVERY_DAY = (None, "daily", "today", "tomorrow")
_QUIET = ("sunday", "saturday", "weekend", "holiday", "festival")


def _minutes(clock: str) -> int:
    hour, minute, half = re.match(r"(\d+):(\d\d) ([AP])M", clock).groups()
    return (int(hour) % 12 + (12 if half == "P" else 0)) * 60 + int(minute)


def _open_then(span: str, asked: Asked) -> bool:
    """"8:00 AM to 8:00 PM" at the time that was asked. At the closing time itself it is closed."""
    start, end = (_minutes(t) for t in span.split(" to "))
    if asked.how == "till":
        return start < asked.at <= end
    return asked.at > start if asked.how == "before" else start <= asked.at < end


def _on(asked: Asked) -> str:
    """"on Sundays". The library's own page gives one timing for all holidays, so a festival is answered with that."""
    return "on holidays" if asked.day == "festival" else _day(replace(asked, every=False), "en", wording.book(BOOK))


def _at_that_time(place: str, spans: dict[str, str], asked: Asked) -> str:
    """"Is it open at 7 PM on Sunday?": yes or no, and the hours that say so. spans: "on weekdays" -> "8:00 AM to 8:00 PM"."""
    clock = f"**{(asked.at // 60 - 1) % 12 + 1}:{asked.at % 60:02d} {'PM' if asked.at >= 720 else 'AM'}**"
    when = f"{'after' if asked.how == 'after' else 'at'} {clock}"
    found = {days: _open_then(span, asked) for days, span in spans.items()}
    is_open = all(found.values())
    lead = "" if asked.asks is None else "Yes, " if is_open == (asked.asks == "open") else "No, "
    closing = all(_minutes(span.split(" to ")[1]) == asked.at for span in spans.values())
    if asked.how in ("till", "before") or closing:            # the closing or the opening time answers it
        edge = 0 if asked.how == "before" else 1
        fact = f"{place} {'closes' if edge else 'opens'} at " + " and ".join(
            f"**{span.split(' to ')[edge]}** {days}".strip() for days, span in spans.items())
        return f"{lead if len(set(found.values())) == 1 else 'It depends on the day: ' if lead else ''}{fact}."
    if len(set(found.values())) > 1:
        open_on, closed_on = (next(d for d, o in found.items() if o is state) for state in (True, False))
        return (f"It depends on the day. {open_on[:1].upper()}{open_on[1:]}, {place} is open {when} (**{spans[open_on]}**). "
                f"{closed_on[:1].upper()}{closed_on[1:]}, it is closed at that time (**{spans[closed_on]}**).")
    if len(spans) == 1:
        (days, span), = spans.items()
        return f"{lead}{place} is {'open' if is_open else 'closed'} {when} {days}".rstrip() + f". Its hours are **{span}**."
    hours = " and ".join(f"**{span}** {days}" for days, span in spans.items())
    return f"{lead}{place} is {'open' if is_open else 'closed'} {when}. Its hours are {hours}."


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def library_hours(message: str) -> str | None:
    """The answer to a whole question about the library on a named day or at a named time; None for any other."""
    asked = parse(message)
    if asked.unknown or not asked.venues or not set(asked.venues) <= set(_STUDY) or asked.at is None and asked.day in _EVERY_DAY:
        return None
    parts = [_library(venue, asked, False, "") for venue in asked.venues]
    return "\n\n".join(p.text for p in parts) if all(parts) else None


def _library(venue: str, asked: Asked, unavailable: bool, roman: str) -> _Part | None:
    facts = library.facts()
    if not facts:
        return None
    source = (_source(library._FILE.name, library.SOURCE),)
    week, end, hall = facts["weekdays"], facts["weekends"], facts["reading_hall"]
    last = lambda span: span.split(" to ")[-1]
    first = lambda span: span.split(" to ")[0]
    clock = asked.aspect in ("hours", "open", "close") or asked.day or asked.night or asked.at is not None
    if asked.at is not None and (asked.how != "after" or asked.at >= _minutes(first(end if asked.day in _QUIET else week))):
        if venue == "reading_hall":
            return _Part(_sentence(_at_that_time("the library’s **Reading Hall**", {"": hall}, asked)), source)
        spans = {"on weekdays": week, "on Saturdays, Sundays and holidays": end}
        if asked.day not in _EVERY_DAY:
            spans = {_on(asked): end if asked.day in _QUIET else week}
        text = _sentence(_at_that_time("the Central Library", spans, asked))
        if "reading_hall" not in asked.venues and not all(_open_then(span, asked) for span in spans.values()):
            late = asked.how != "before" and _open_then(hall, replace(asked, how="at"))      # somewhere to study instead
            text += f" The Reading Hall stays open until **{last(hall)}**." if late else f" The Reading Hall is open from **{hall}**."
        return _Part(text, source)
    if venue == "reading_hall":
        if clock or asked.aspect is None:
            return _Part(f"The library’s **Reading Hall** is open from **{hall}**" + ("." if clock else f" and seats **{facts['reading_seats']}**."),
                         source)
        return _Part(f"The library’s **Reading Hall** seats **{facts['reading_seats']}** and is open from **{hall}**.", source) if unavailable else None
    if asked.item or asked.diet or asked.meal:
        return None
    if clock:
        quiet = asked.day in _QUIET
        if asked.day in _DAYS and asked.day not in ("daily", "today", "tomorrow"):
            span = end if quiet else week
            on = _on(asked)
            lead = {"open": "Yes, the", "closed": "No, the"}.get(asked.asks, "The")
            text = f"{lead} Central Library is open from **{span}** {on}." if asked.aspect != "close" or asked.asks else \
                f"The Central Library closes at **{last(span)}** {on}."
            return _Part(f"{text} The Reading Hall is open from **{hall}**.", source)
        if asked.aspect == "close" or asked.night:
            return _Part(f"The Central Library closes at **{last(week)}** on weekdays and **{last(end)}** on Saturdays, Sundays and "
                         f"holidays. The Reading Hall stays open until **{last(hall)}**.", source)
        if asked.aspect == "open":
            return _Part(f"The Central Library opens at **{first(week)}** on weekdays and **{first(end)}** on Saturdays, Sundays and "
                         "holidays.", source)
        if hours := roman and _direct("library timings", [], source="typed", roman=roman):
            return _Part(hours.text, hours.sources, hours.localised, hours.chips)
        return _Part(f"The Central Library is open **{week}** on weekdays and **{end}** on Saturdays, Sundays and holidays. "
                     f"The Reading Hall is open **{hall}**.", source, chips=("Library e-resources", "Campus tour"))
    if not unavailable:
        return None                  # "Tell me about the library": the library card with the model's own few lines
    if asked.aspect in ("other", "where"):
        what = "the rest of your question" if asked.aspect == "other" else "exactly where on campus the library is"
        return _Part(f"I can’t check {what} right now. The Central Library is open **{week}** on weekdays and **{end}** on Saturdays, "
                     "Sundays and holidays.", source, chips=("Library e-resources",))
    return _Part(f"SRU’s Central Library has **{facts['volumes']} books** on open shelves, so you can browse and pick them yourself. "
                 f"The **{facts['reading_seats']}-seat Reading Hall** is open until **{last(hall)}**, and there are "
                 f"**{facts['systems']} digital library systems** for e-journals.", source,
                 chips=("Library timings", "Library e-resources"))


def _gap(asked: Asked, text: str) -> str:
    """The unconfirmed detail as one complete question, so a counsellor can answer it without reading the chat."""
    place = " and ".join(_NAMES[v] for v in asked.venues[:2])
    day = f" {_day(asked, 'en', wording.book(BOOK))}" if asked.day else ""
    what = asked.item or {"nonveg": "non-veg food", "veg": "veg food"}.get(asked.diet or "", "")
    if asked.aspect == "price":
        return f"What is the current price of {what or 'food'} at {place}?"
    if asked.aspect in ("close", "open"):
        return f"What time does {place} {asked.aspect}{day}?"
    if asked.aspect == "hours":
        return f"What are the opening hours of {place}{day}?"
    if asked.aspect == "where":
        return f"Where on campus is {place}?"
    if asked.aspect == "order":
        return ("Can day scholars order late-night delivery from the canteen?" if asked.who == "day_scholar"
                else f"Does {place} take delivery orders{day}?")
    if asked.aspect == "other":
        return ""
    if what:
        return f"Does {place} serve {what}{day}?"
    if asked.meal and asked.venues[:1] == ("mess",):
        return (f"What is on the hostel mess menu for {asked.meal}{day}?" if asked.aspect == "menu"
                else f"Is {asked.meal} in the hostel mess at its usual time{day}?")
    return f"What is on the menu at {place}{day}?"


# ---- for the model's answers ----

def venue(message: str, state: dict | None = None) -> str | None:
    """The one food place a question names, or None."""
    now = parse(message)
    named = [v for v in now.venues if v in _FOOD and v not in now.excluded]
    return named[0] if len(named) == 1 else None


def scope_note(message: str) -> str:
    """One line for the model when the question names one food place."""
    asked = venue(message)
    if not asked:
        return ""
    others = [_NAMES[v] for v in _FOOD if v != asked]
    known = _canteen(Asked(("canteen",), "menu")).text if asked == "canteen" else ""
    return (f"PLACE: the question is about {_NAMES[asked]} only. {', '.join(others[:-1])} and {others[-1]} are different places: "
            f"do not use their food, hours, seats or prices as an answer." + (f" Confirmed for the canteen: {known}" if known else ""))


_SAID = {"canteen": r"\bcanteen\b|క్యాంటీన్|कैंटीन", "cafeteria": r"\bcafeteria\b", "kiosks": r"\bkiosks?\b|\btasty treat\b",
         "mess": r"\bmess\b|\bdining hall\b|\b4,?000[- ]seat|\bfour meals\b|\b4 meals\b"}


def wrong_place(answer: str, message: str) -> bool:
    """A model answer to a canteen question that talks only about the hostel mess (or another place)."""
    asked = venue(message)
    if not asked or re.search(_SAID[asked], answer or "", re.I):
        return False
    return any(re.search(pattern, answer or "", re.I) for name, pattern in _SAID.items() if name != asked)
