"""Per-turn conversation decisions. History has already been scoped to one applicant.

These signals refine retrieval and presentation only. They never change the saved
programme, authorize tools, or substitute a guess for university evidence.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import ai_guard, knowledge, semantic_router
from .lingo.normalize import understood

MAX_ASKS = 6
_REPAIR = re.compile(
    r"\b(?:i (?:meant|asked|mean)|you (?:missed|didn.t answer)|not what i|specifically|"
    r"to be clear|what about that|inside (?:it|the building)|in (?:simple|simpler) words|"
    r"didn.t understand|samajh nahi|samajla nahi|ardham kaaledu|artham kaledu|ante enti|"
    r"nenu adigindi|mera matlab|mhanje|matlab|are you sure|exactly where)\b|"
    r"समझ नहीं|म्हणजे|మళ్లీ చెప్ప|అర్థం కాలే|^no[, ]+(?:the |inside|specifically)", re.I)
_RETURN = re.compile(r"\b(?:same|it|(?<!is )(?<!are )there|that|those|this|then|and if|"
                     r"adi|akkada|usme|usmein|wahan|tithe|tyat)\b|అక్కడ|అది|वहाँ|तिथे", re.I)
_INTEREST = re.compile(r"\b(?:library|hostels?|gyms?|campus|fees?|scholarship|courses?|accommodation|"
                       r"attendance|exams?|rooms?|transport|bus(?:es)?|timings?|placements?|atm|wi-?fi|"
                       r"eligibility|visits?|labs?|reimbursement|loans?|iep|visa|transfer|admission)\b", re.I)
_BOUNDARY = re.compile(
    r"\s+(?:mariyu|inka|alage|aur|aani|ani|మరియు|ఇంకా|और|आणि|also|plus|and)\s+"
    r"(?=\S)", re.I)
_SENSITIVE = re.compile(r"\b(?:my|our|your|we|me|i|son|daughter|applicant|apply|admission|visit|book|"
                        r"callback|contact|reimbursement|pay|fees?|price|loan|scholarship|eligib\w*|"
                        r"marks?|rank|cost|compare|vs|which is better|except|if|without|instead)\b|[%@₹\d]", re.I)


# "Say the first part more simply", "malli cheppu", "aasan bhasha mein samjhao": about Buddy's last answer. Its words
# name no subject of their own, so they are never searched for ("first part" once found "1st private university").
_RESTATE = re.compile(
    r"^(?:simpl\w*|eas(?:y|ier|ily)|short\w*|brief\w*|summar\w*|rephrase|clear(?:er|ly)|clarify|again|repeat|understand|understood|"
    r"confus\w*|mean|means|malli|inkosari|ardham\w*|artham\w*|phir|fir|dobara|samajh\w*|samjh\w*|aasan|asaan|aasaan|saral|"
    r"మళ్లీ|మళ్ళీ|మరోసారి|ఇంకోసారి|సులభంగా|సింపుల్‌గా|సరళంగా|అర్థం|అర్ధం|క్లుప్తంగా|फिर|दोबारा|आसान|सरल|समझ\w*|समझा\S*|संक्षेप)$", re.I)
_RESTATE_WORDS = frozenset("""
    say tell explain put write give show make break describe can could would will you please pls plz kindly i me my to
    didn't didnt did not don't dont do does is are was what get got it that this these those the a an your of in with for
    as into and but so ok okay sorry hmm still first 1st second 2nd third 3rd last final top next other whole full
    previous above earlier part parts point points line lines sentence sentences paragraph bit section half bullet bullets
    table row answer reply response message one two how more less much very bit little too long simply plain normal
    everyday even basic words word language terms way once just better like im i'm
    ga cheppu cheppandi cheppava cheppara cheppagalara naku naaku nenu kaledu kaaledu kaledhu kaale ayyela ayyetattu
    inka konchem modati rendo rendava chivari bhagam mata lo ni idi adi se samjhao batao bataiye bataye bolo boliye kaho
    bhasha shabdon mein me main thoda pehla pehle doosra dusra hissa wala nahi nahin aaya aya hua mujhe mujhko ko karo
    kijiye dijiye kar ke yeh ye woh
    చెప్పండి చెప్పు చెప్పవా చెప్పగలరా నాకు కాలేదు మొదటి రెండో చివరి భాగం భాగాన్ని లో అది ఇది ఇంకా కొంచెం మాటల్లో భాషలో అయ్యేలా
    से बताओ बताइए बोलो कहो मुझे नहीं आया भाषा शब्दों में थोड़ा पहला पहले दूसरा हिस्सा भाग वाला को यह ये वह करो कीजिए दो
""".split())
_DETAILS = frozenset("girl boy girls boys women men campus building department cse bba ece mechanical "
                     "weekend hostel gymnasium transfer international engineering reimbursement".split())


def _key(text: str) -> str:
    return re.sub(r"[\s?!.;,]+", " ", text.casefold()).strip()


def parts(message: str) -> list[str]:
    """Keep comparisons together. Split distinct asks even without English punctuation."""
    items = []
    for part in semantic_router.decompose_multi_questions(message):
        pieces = _BOUNDARY.split(part)
        if len(pieces) > 1 and not re.search(r"\b(?:between|compare|vs|difference)\b", part, re.I):
            # A conjunction inside a course name or a shared noun phrase is not a question boundary.
            if all(_INTEREST.search(understood(p)) for p in pieces) and all(
                    re.search(r"\?|\b(?:are|is|can|when|what|how|where|which|does|do|available|"
                              r"open|timings?|how much|kya|unda|unnaya|hai|aahe|eppudu|entha)\b",
                              understood(p), re.I) for p in pieces):
                items.extend(p.strip(" ,") for p in pieces)
                continue
        items.append(part)
    seen = {}
    for question in items:
        seen.setdefault(_key(question), question)
    return list(seen.values())


def _topics(text: str) -> set[str]:
    return set(t for t in knowledge._tokens(understood(text[:450])) if not t.isdigit() and len(t) > 2)


def restates(message: str) -> bool:
    """Is this only a request to say the last answer again, more simply or more briefly?"""
    words = [w for w in re.split(r"[\s,.?!;:।()\"“”*/-]+", (message or "").casefold().replace("’", "'")) if w]
    about = [w for w in words if _RESTATE.match(w)]
    return bool(about) and len(words) <= 14 and all(w in _RESTATE_WORDS for w in words if w not in about)


@dataclass(frozen=True)
class Turn:
    asks: list[str]
    repeat: bool
    refine: bool
    prior: str
    restate: bool = False      # about the last answer itself; prior is then the question that answer was for

    @property
    def multi(self) -> bool:
        return len(self.asks) > 1

    def search(self, text: str) -> str:
        if not self.prior:
            return text
        if self.restate:
            return understood(self.prior)
        # Only topic words enter retrieval. Never send an earlier person's details
        # or a full turn to a vector service to disambiguate a pronoun.
        known = _topics(text)
        terms = [t for t in knowledge._tokens(understood(self.prior))
                 if t not in known and (_INTEREST.fullmatch(t) or t in _DETAILS)
                 and t.isalpha() and len(t) >= 3]
        terms = [{"girl": "girls", "boy": "boys"}.get(t, t) for t in terms]
        return " ".join([text, *list(dict.fromkeys(terms))[:6]])

    def brief(self, *, has_plan: bool) -> str:
        notes = []
        if self.restate:
            notes.append("They ask about YOUR LAST ANSWER, not a new subject. Say the part they point to again (its first "
                         "part is how it opened) in plain, everyday words, shorter than before. Keep its facts exactly. "
                         "Add no new fact, subject, table or offer, and ignore passages about anything else.")
        elif self.refine:
            notes.append("Repair the previous answer. Start with the narrower condition or a simpler explanation. "
                         "Distinguish the exact location, group, year or rule from broader evidence.")
        elif self.repeat:
            notes.append("They asked again. Answer the unresolved detail first in different words. "
                         "If still unknown, explain what would settle it. No repeated overview or referral.")
        if self.multi and not has_plan:
            notes.append(f"Cover all {len(self.asks)} parts in order, with shared details once. "
                         "Give each available answer even if one part needs clarification.")
        return " ".join(notes)


def read(message: str, history: list) -> Turn:
    previous = [h.get("text") or "" for h in history[-12:] if h.get("role") == "user" and h.get("text")]
    last = previous[-1] if previous else ""
    if last and restates(message) and (about := next((q for q in reversed(previous) if not restates(q)), "")):
        prior = "" if ai_guard.passage_is_suspicious(about) else about[:400]
        return Turn([message], True, True, prior, restate=bool(prior))
    exact = bool(last and any(_key(message) == _key(q) for q in previous))
    refine = bool(last and _REPAIR.search(message))
    asks = parts(message)
    # A question about the partner or transfer often omits "IEP". Bind it
    # only to a recent international discussion, never a new domestic course.
    pathway = re.compile(r"\b(?:iep|international engineering|2\s*\+\s*2|3\s*\+\s*1)\b", re.I)
    transfer = re.compile(r"\b(?:visa|usa|the us|partner|transfer|abroad|overseas|backlogs?|balance proof|"
                          r"awards? the degree|credits?)\b", re.I)
    unrelated = re.compile(r"\b(?:hostel|placement|library|domestic|credit card|bba|mba|mca|bca|lateral entry)\b", re.I)
    related = False
    if transfer.search(message) and not unrelated.search(message):
        for q in reversed(previous[-3:]):
            if ai_guard.passage_is_suspicious(q) or unrelated.search(q):
                break
            if pathway.search(q):
                related = True
                break
            if not transfer.search(q):
                break
    follow = related or _RETURN.search(message) or (
        re.match(r"^(?:and |what about |how about )", message, re.I) and not _INTEREST.search(understood(message)))
    refer = bool(last and len(asks) == 1 and (refine or (len(message.split()) <= 14 and follow)))
    similar = False
    if last and not exact and not refine:
        before, now = _topics(last), _topics(message)
        similar = len(before & now) >= 2 and len(before & now) / len(before | now) >= .7
        if re.findall(r"\d+", last) != re.findall(r"\d+", message):
            similar = False
    prior = last[:400] if refer and not exact and not ai_guard.passage_is_suspicious(last) else ""
    if prior and related and not pathway.search(prior):
        prior = "IEP " + prior
    return Turn(asks, exact or refine or similar, refine, prior)


def selected_history(history: list, message: str, *, budget: int = 3600) -> list:
    """Preserve whole exchanges, the latest turn, and one relevant older pair on long chats.

    The full history remains available for tools, validation, and the applicant state.
    """
    if sum(len(h.get("text") or "") for h in history) <= budget:
        return history
    groups = []
    for h in history:
        if not groups or h.get("role") == "user":
            groups.append([])
        groups[-1].append(h)
    if not groups:
        return []
    terms = _topics(message)
    def score(i):
        return len(terms & _topics(groups[i][0].get("text") or "")), i
    order = [len(groups)-1, *sorted(range(len(groups)-1), key=score, reverse=True)]
    kept = {}
    for i in order:
        turns = groups[i]
        size = sum(len(h.get("text") or "") for h in turns)
        if size > budget and kept:
            continue
        if size > budget:
            # A single pasted conversation can itself exceed the context budget.
            limit = max(1, budget // len(turns))
            turns = [{**h, "text": _clip(h.get("text") or "", limit)} for h in turns]
        kept[i] = turns
        budget -= sum(len(h.get("text") or "") for h in turns)
    return [h for i in sorted(kept) for h in kept[i]]


def _clip(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    if limit < 12:
        return value[:limit]
    half = (limit - 5) // 2
    return value[:half] + " […] " + value[-half:]


_TIME_WORDS = frozenset("open closes close opens hours timings weekend weekends saturday sunday holidays".split())
_HOUR_WORDS = _TIME_WORDS | frozenset(
    "what about are the is when does library access on at time eppudu avutundi avuthundi "
    "kab khulti hai hoti kitne baje kiti vajta ughadte aahe".split())
_AMENITY_WORDS = frozenset(
    "is there a the in hostel hostels have has gym gymnasium available do does lo unda undi unnaya "
    "kya mein me hai madhe aahe ka".split())


_LEANS_ON_CONTEXT = re.compile(
    r"^(?:and|also|what about|how about|so)\b|\b(?:it|its|that|this|these|those|they|them|their|there|he|she|him|her|one|same|"
    r"instead|again|my|our|other)\b", re.I)


def answered_before(message: str, history: list) -> str:
    """The answer this chat already gave to exactly this question, for when no new one can be written.

    Only for a question that stands on its own: "What time does it close?" may be about another place by now."""
    from . import wording
    key = _key(message)
    if len(key.split()) < 3 or _LEANS_ON_CONTEXT.search(message):
        return ""
    for asked, reply in zip(reversed(history[:-1]), reversed(history[1:])):
        if asked.get("role") == "user" and reply.get("role") != "user" and _key(asked.get("text") or "") == key:
            text = (reply.get("text") or "").strip()
            if text and not wording.from_book(text) and "interrupted" not in text:
                return text
    return ""


def independent_fact(part: str, profile: dict, state: dict) -> str:
    """Return only self-contained public facts from the existing verified handlers."""
    from . import quick_facts
    if _SENSITIVE.search(understood(part)) or _RETURN.search(part) or not part.isascii():
        return ""
    # Restrict these shortcuts to plain availability and opening hours.
    # A modifier like "girls", "inside", "visitors" or "exam week" needs its own evidence.
    words = set(_key(part).split())
    if "library" in words and words <= _HOUR_WORDS and words & _TIME_WORDS:
        from . import library
        hours = library.facts() or {}
        if hours.get("weekends") and hours.get("weekdays"):
            if words & {"weekend", "weekends", "saturday", "sunday", "holidays"}:
                return f"Library hours on Saturdays, Sundays and holidays are **{hours['weekends']}**."
            return (f"The library is open **{hours['weekdays']}** on weekdays and "
                    f"**{hours['weekends']}** on Saturdays, Sundays and holidays.")
    if words & {"gym", "gymnasium"} and words & {"hostel", "hostels"} and words <= _AMENITY_WORDS:
        if quick_facts._lines("04_hostels_rules_and_discipline_code.md", "dedicated gymnasium with fitness trainers"):
            return "SRU lists a gym with fitness trainers among its hostel amenities."
    fact = quick_facts.answer(part, profile, conv_state=state)
    if (not fact or fact.cards or not quick_facts._covers_question(part, fact.text)
            or len(fact.text) > 460 or fact.text.endswith("?")):
        return ""
    return fact.text


def quick_parts(turn: Turn, profile: dict, state: dict) -> list[str]:
    """Only combine independent, exact, read-only facts. Never answer just a prefix."""
    if not 2 <= len(turn.asks) <= MAX_ASKS or turn.repeat or state.get("pending_action"):
        return []
    answers = []
    for part in turn.asks:
        answer = independent_fact(part, profile, state)
        if not answer or answer in answers:
            return []
        answers.append(answer)
    return answers if sum(len(t.split()) for t in answers) <= 150 else []
