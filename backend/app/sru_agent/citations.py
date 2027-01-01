"""Source references that the answer's claims are actually supported by (Dec 2026 audit, finding 8).

The old selection cited any passage that shared three words with the answer, so a passage saying the library
CLOSES on Sunday evenings was cited for an answer saying it OPENS, a different amount or date still got the
citation, and an answer in Telugu (no English words) lost every citation.

Now:
  * every retrieved passage has a short id (`passage_id`), shown to the model with the passage;
  * the model ends each sentence that uses a passage with its id, e.g. "... on Sunday evenings [Pa3f1]", and keeps
    the ids when it answers in Telugu or Hindi, so the evidence id travels through generation and translation;
  * the ids are removed before the student sees the text (`strip_markers`, also while streaming);
  * a passage is cited only when it SUPPORTS the sentence that names it (`supports`): every amount, number, time,
    date and weekday in the sentence appears in the passage, and the two do not disagree on open / closed,
    available / not available, allowed / not allowed or a negated statement (English, Telugu, Hindi);
  * an answer without ids falls back to sentence-by-sentence matching with the same support check (English);
  * a sentence the model tagged with a passage that does not support it is still supported when this turn's tool
    result or fee card (data the code computed, which has no id) does (13 Dec 2026, hostel fees);
  * when the model cites a source for a claim that the source contradicts (the opposite statement, another
    amount / date / day) and nothing else read this turn supports it, that sentence is removed. The rest of the reply
    keeps its layout (`without`), and guidance.conflict_reply names the gap only when the student asked about it;
  * the model may also cite a verified fact by its id ("[fact.rankings.the_2027_research]") or a handbook file
    ("[12_strengths_faculty_and_visits_nov2026.md]"): those count as citations and are never shown to the student.
"""
from __future__ import annotations

import hashlib
import re

CITE_RULE = ("Each passage has an id. After a sentence that uses a passage, add its id in square brackets, e.g. "
             "\"... on Sunday evenings [Pa3f1].\" Keep the ids when you answer in Telugu or Hindi. Never put an id "
             "after a sentence the passage does not say (the student never sees the ids). A tool result has no id: "
             "write no tag or bracket after its sentences.")
# 23 Dec 2026 (500 real questions): with no passage about it, the model described how colleges usually work as if it
# were an SRU rule (an entrance exam called SRUEEE, parent-teacher meetings, a pet ban, the month admissions open).
UNSTATED_RULE = ("When a rule, date, refund, document, exam, duty or service is in no passage, fact or tool result, name it, say SR "
                 "University hasn’t confirmed it and who can. Never describe what colleges usually do as SRU's practice. "
                 "The months of a semester are not the dates admissions open or close. You have read no online reviews: never "
                 "guess why one is good or bad; say so, and give a verified fact about what worries the student. "
                 "Never say another university is weaker or has less of something unless a passage says it. "
                 "Take a bad experience or review seriously: say you understand the concern, never dismiss it. "
                 "To a student worried about money, name the merit scholarships, special category concessions and education loans "
                 "through banks (subject to approval), without amounts. "
                 "Never give a bus time or bus fee, not even an estimate: the transport department confirms the schedule and "
                 "charges at the time of joining. Never say how fast seats fill. Never copy a passage heading or its id into the answer. "
                 "Totals of the SR group (185 institutions, 5 lakh alumni) are the group's, not the university's.")
# Legacy transcript marker only. Never append this to a new answer.
INSUFFICIENT_NOTE = ("I couldn't verify this in SR University's official sources, so please confirm it with the "
                     "Admissions Office (833 100 3030).")

# Dec 2026 (11 Dec chat export): students saw "[Pa4253]" (the model copies the "a" of the example id "Pa3f1" in
# CITE_RULE onto a real id such as "P4253"), "[fee_policy_2027_28.json]" (the fee data file) and tool names such as
# "[find_faculty]" or "[need_marks]". All of these are ids too: never shown, never a source on their own.
_ID = r"P[0-9a-f]{4,6}"
# 12 Dec: the model also shortens "fact." to "f." ("[f.campus.life]"). 23 Dec: it writes "Pfact.", like a passage id.
_FACT_ID = r"P?f(?:act)?(?:\.[a-z0-9_]+)+"
_FILE_REF = r"[a-z0-9][a-z0-9_.-]*\.(?:md|json|txt|csv|ya?ml|docx?|pdf)"
_TOOL_REF = r"[a-z][a-z0-9]*(?:_[a-z0-9]+)+"          # a tool or status name: snake_case with at least one "_"
# 15 Dec: the model also copies a fact's status after its id ("[fact.campus.life | verified]"): a status word inside
# the brackets is part of the marker.
_STATUS = r"(?:verified|unverified|confirmed|reported|university\s+reported)"
# 23 Dec: a handbook record number ("[Pdce6, HST-003]") reached a student: one unknown id kept the whole tag visible.
_RECORD = r"[A-Z]{2,5}-\d{3}"
_ANY_ID = rf"(?:{_ID}|{_FACT_ID}|{_FILE_REF}|{_TOOL_REF}|{_RECORD}|{_STATUS})"
# "(?!\()": the text of a markdown link ("[apply_online](https://...)") is never a marker.
_ANY_MARKER = re.compile(rf"[ \t]?\[(?:source:\s*)?({_ANY_ID}(?:\s*[,;|]\s*(?:source:\s*)?{_ANY_ID})*)\](?!\()",
                         re.IGNORECASE)
_MARKER = _ANY_MARKER
# Some replies copy the complete fact header, including a free-text source title.
# A fact's display label is prose (and may be translated), not the status enum.
# Treat the whole bounded header as one reference, retaining only its id for
# claim matching. Keep links and ordinary square brackets intact.
_FACT_HEADER = re.compile(
    rf"\[({_FACT_ID})[ \t]*\|[^\[\]\n]{{1,500}}\](?!\()", re.I)
_FACT_TAIL = re.compile(rf"{_FACT_ID}[ \t]*(?:\|[^\[\]\n]{{0,510}})?", re.I)
# What may follow an unfinished "[" at the end of the live text ("[P3f", "[fact.rank", "[12_strengths_fa",
# "[Pa3f1, P"): ids separated by , ; | with an optional "source:" before each. It is held back until it closes.
# Dec 2026: the old form "\[(?:source:\s*)?(?:[a-z0-9_.\-]+(?:SEP)?)*$" could split a long id in every possible way
# before failing, so one cited handbook file name such as "[12_strengths_faculty_and_visits_nov2026.md]" in a streamed
# answer kept the event loop busy for hours and froze the server for every student. Here an id can only end at a
# separator or at the end of the text, so each character is read one way; it matches exactly what the old form did
# ("\n?": the old "$" also matched before one final newline).
_TAIL_ID = r"[a-z0-9_.\-]+"
_TAIL_SEP = r"\s*[,;|]\s*(?:source:\s*)?"
_OPEN_BRACKET_TAIL = re.compile(rf"(?:source:\s*)?(?:{_TAIL_ID}(?:{_TAIL_SEP}{_TAIL_ID})*(?:{_TAIL_SEP})?)?\n?",
                                re.IGNORECASE)


def passage_id(title: str, text: str) -> str:
    """A short stable id for one passage (the same passage always gets the same id)."""
    return "P" + hashlib.sha1(f"{title or ''}\n{text or ''}".encode("utf-8")).hexdigest()[:4]


# 12 Dec 2026: the model sometimes cites in words ("[eligibility check result]", "[verified facts]", "[handbook]").
# Removed like an id; a markdown link ("[official data](https://...)") is never touched.
_WORDED_TAG = re.compile(
    r"[ \t]?\[(?:[a-z][a-z-]*\s+){0,3}(?:results?|sources?|passages?|facts?|data|handbook|tool\s+output|evidence|"
    r"check|calculation|calculator|lookup)\](?!\()", re.IGNORECASE)


# 23 Dec 2026: "... beside Block 3 [10]." A passage's position in the list, never a word of the answer.
_NUMBERED_TAG = re.compile(r"(?<=[\w)%*.!?])[ \t]?\[\d{1,2}(?:\s*,\s*\d{1,2})*\](?!\()(?=[\s.,;:!?*]|$)")


# 24 Dec 2026: the model copies the whole heading of a passage, "[10. Sports & Recreation Facilities | id: P1ab7]", or only
# its title, "[10. Sports & Recreation Facilities]". Any bracket that names an id is a reference; so is a numbered title.
_PASSAGE_HEADER = re.compile(rf"\[[^\[\]\n]{{1,300}}?[|,;][ \t]*(?:(?:source|id)[ \t]*:[ \t]*)?({_ID})[ \t]*\](?!\()", re.I)
_OTHER_BRACKETS = re.compile(rf"[(\[【]\s*(?:(?:source|passage|id)\s*:?\s*)+({_ID})\s*[)\]】]|【\s*({_ID})\s*】", re.I)
_TITLE_TAG = re.compile(r"[ \t]?\[(?:\d{1,2}(?:\.\d{1,2})*\.?[ \t]+[A-Z][^\[\]\n|]{2,120}|[^\[\]\n|]{2,160}\|[ \t]*(?:source|id)[ \t]*:[^\[\]\n]{0,200})\](?!\()")


def _short_tags(text: str) -> str:
    """Every way of writing a reference as its id alone: "[P1ab7]"."""
    text = _FACT_HEADER.sub(r"[\1]", text or "")
    return _OTHER_BRACKETS.sub(lambda m: f"[{m[1] or m[2]}]", _PASSAGE_HEADER.sub(r"[\1]", text))


def strip_markers(text: str) -> str:
    return _NUMBERED_TAG.sub("", _WORDED_TAG.sub("", _TITLE_TAG.sub("", _ANY_MARKER.sub("", _short_tags(text)))))


# "[10. Sports & Recr", "[Transport | source: 01_cam": a copied heading that is still being written.
_HEADER_TAIL = re.compile(r"(?:\d[^\[\]\n]{0,400}|[^\[\]\n|]{1,160}\|[^\[\]\n]{0,300})?")


def without_marks(text: str) -> str:
    """The text with a blank for every character of a source mark, so that positions stay the same."""
    return _BRACKET.sub(lambda m: m[0] if strip_markers(m[0]).strip() else " " * len(m[0]), text)


_BRACKET = re.compile(r"[\[【][^\[\]【】\n]{1,500}[\]】](?!\()")


def safe_stream_cut(text: str, limit: int) -> int:
    """Where live text may be cut so a half-written [Pxxxx] marker is never shown."""
    head = text[:limit]
    # Only the last "[" can open a tail that runs to the end ("[" is not an id character), so check just that one.
    start = head.rfind("[", max(0, limit - 512))
    if start >= 0 and (_FACT_TAIL.fullmatch(head, start + 1) or _HEADER_TAIL.fullmatch(head, start + 1) or
                       (limit - start <= 160 and _OPEN_BRACKET_TAIL.fullmatch(head, start + 1))):
        return start
    return limit


# ---- claims ---------------------------------------------------------------------------------------------------
# Not after an initial, a title or a degree: "J.P. Morgan", "Dr. Rao", "B.Sc. (Hons.) Agriculture".
_WITHIN_LINE = re.compile(r"(?<=[.!?।])(?<!\b[A-Z]\.)(?<!\bDr\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bProf\.)(?<!\bRs\.)(?<!\.Sc\.)(?<!\.Com\.)(?<!\.Des\.)(?<!\bNo\.)(?<!\bHons\.)\s+(?!\()")
_SENTENCE_END = re.compile(_WITHIN_LINE.pattern + r"|\n+")
_LIST_MARK = re.compile(r"^[ \t]*(?:>[ \t]*)*(?:(?:[-*•+]|\d{1,2}[.)])[ \t]+)?", re.M)


def claims(text: str) -> list[tuple[str, list[str]]]:
    """(sentence without markers, the passage ids it names) for each sentence; a marker placed right after the
    sentence's full stop ("... evenings. [Pa3f1]") belongs to that sentence."""
    out: list[tuple[str, list[str]]] = []
    for raw in _SENTENCE_END.split(_LIST_MARK.sub("", _short_tags(text))):
        raw = raw.strip()
        if not raw:
            continue
        if out and (first := re.match(rf"(?:{_MARKER.pattern}\s*)+(?=\S)", raw, _MARKER.flags)):
            # "... marks. [Pa3f1] Meeting this ...": the id closes the sentence before it, not the one after it
            out[-1][1].extend(i.lower() for i in re.findall(_ANY_ID, first[0], re.IGNORECASE))
            raw = raw[first.end():]
        ids = [i.lower() for m in _MARKER.finditer(raw) for i in re.findall(_ANY_ID, m.group(1), re.IGNORECASE)]
        clean = strip_markers(raw).strip()
        if not clean and ids and out:               # a marker alone on its "sentence": the previous one's
            out[-1][1].extend(ids)
            continue
        if clean:
            out.append((clean, ids))
    return out


# Also "While meeting this minimum ...", when the sentence that gave the minimum is gone.
_LEANS_BACK = re.compile(r"\W*(?:(?:this|that|these|those|it|they|such|so|therefore|hence|which)\b|"
                         r"(?:while|since|as|because|although|though|with|by|after|once|if)\b[^.,;]{0,30}\b(?:this|these|those)\b|"
                         r"\w+ing\s+(?:this|these|those)\b)|"
                         r"[^.!?\n]{0,200}\b(?:address|e-?mail|number|link|steps?|details?|figures?|minimum)\s+(?:\w+\s+)?above\b", re.I)
# The same over a line break: a new line that only says "it" or "they" can still stand on its own.
_POINTS_BACK = re.compile(r"\W*(?:this|these|those|such)\b|\W*\w+ing\s+(?:this|these|those)\b|[^.!?\n]{0,200}\b\w+\s+above\b", re.I)
_ONLY_A_LABEL = re.compile(r"[\s>*•+_-]*(?:\d{1,2}[.)])?\s*(?:\*\*[^*\n]{1,60}\*\*)?\s*:?\s*")


def without(text: str, wrong: set[str], supported: set[str] = frozenset()) -> str:
    """The reply without these sentences, in the layout it was written in (lists, tables, paragraphs). A sentence that
    leans on a removed one ("This is the highest in ...") goes with it unless it is supported on its own."""
    from .fee_access import renumbered, without_orphans
    out, last = [], False
    for line in _short_tags(text).split("\n"):
        mark = _LIST_MARK.match(line)[0]
        kept, cut, new_line = [], False, True
        if not re.search(r"\w", re.sub(r"\[!\w+\]", "", line)):      # a blank line or a "[!NOTE]": the next one can still lean back
            out.append(line)
            continue
        for piece in _WITHIN_LINE.split(line[len(mark):]):
            clean = strip_markers(piece).strip()
            if clean in wrong or last and (not clean or clean not in supported and (
                    _POINTS_BACK if new_line else _LEANS_BACK).match(clean)):
                cut, last, new_line = True, True, False
                continue
            last = new_line = False
            kept.append(piece)
        rest = " ".join(kept)
        if cut and (line.lstrip().startswith("|") or _ONLY_A_LABEL.fullmatch(strip_markers(rest))):
            continue
        out.append(mark + rest if cut else line)
        last = last and not kept
    clean = "\n".join(without_orphans(out))
    clean = re.sub(r"(?m)^\|.*\|\n\|[\s:|-]+\|(?:\n(?!\|)|\Z)", "", clean)       # a table with no row left
    return renumbered(re.sub(r"\n{3,}", "\n\n", strip_markers(clean)).strip()).strip()


# ---- support ---------------------------------------------------------------------------------------------------
_WEEKDAYS = {
    "monday": "mon", "tuesday": "tue", "wednesday": "wed", "thursday": "thu", "friday": "fri", "saturday": "sat",
    "sunday": "sun",
    "సోమవారం": "mon", "మంగళవారం": "tue", "బుధవారం": "wed", "గురువారం": "thu", "శుక్రవారం": "fri",
    "శనివారం": "sat", "ఆదివారం": "sun",
    "सोमवार": "mon", "मंगलवार": "tue", "बुधवार": "wed", "गुरुवार": "thu", "शुक्रवार": "fri", "शनिवार": "sat",
    "रविवार": "sun",
}
_MONTHS = {m: i for i, m in enumerate(
    ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
     "december"), 1)}
_MONTHS.update({m[:3]: i for m, i in list(_MONTHS.items())})

# concept -> (positive forms, negative forms); a negation word just before a form flips it
_POLARITY = {
    "open": (r"open(?:s|ed|ing)?\b|తెరిచి|తెరుచు|తెరవ|తెరుస్త|खुल",
             r"clos(?:e|es|ed|ing)\b|shut\b|మూసి|మూసే|మూసివే|బంద్|बंद"),
    "available": (r"available\b|offered\b|provided\b|అందుబాటులో|उपलब्ध",
                  r"unavailable\b|not\s+available\b|అందుబాటులో\s*లేదు|उपलब्ध\s*नहीं"),
    "allowed": (r"allowed\b|permitted\b|can\s+(?:bring|use|stay|keep)\b|అనుమతి\s*ఉంది|अनुमति\s*है",
                r"not\s+allowed\b|prohibited\b|banned\b|forbidden\b|not\s+permitted\b|అనుమతి\s*లేదు|अनुमति\s*नहीं"),
}
_NEGATION = re.compile(r"\b(?:not|never|no|isn't|aren't|doesn't|don't|won't|can't|cannot|nor)\b|లేదు|కాదు|నహీం|नहीं",
                       re.I)
_STOP = set("""about above after again against also among and any are because been before being below between both
but can could does doing down during each few for from further have having here into itself just more most other
our ours over same should some such than that their theirs them then there these they this those through under
until very what when where which while will with would your yours university students student campus sru""".split())


def _numbers(text: str) -> set[str]:
    """Amounts, counts, percentages and times in comparable form: '₹1,15,000' -> '115000', '6 PM' / '6:00 pm' -> 't18:00'."""
    t = (text or "").lower().replace("₹", " ").replace("rs.", " ")
    out: set[str] = set()
    for m in re.finditer(r"\b(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)(?![a-z])", t):
        h, mm = int(m.group(1)) % 12, int(m.group(2) or 0)
        if m.group(3).startswith("p"):
            h += 12
        out.add(f"t{h:02d}:{mm:02d}")
    t = re.sub(r"\b\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)(?![a-z])", " ", t)
    for m in re.finditer(r"\b(\d{1,2}):(\d{2})\b", t):
        out.add(f"t{int(m.group(1)):02d}:{m.group(2)}")
    t = re.sub(r"\b\d{1,2}:\d{2}\b", " ", t)
    for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", t):
        n = m.group(0).replace(",", "")
        if n.endswith(".0"):
            n = n[:-2]
        out.add(n)
    for word, month in _MONTHS.items():
        if re.search(rf"\b{word}\b", t):
            out.add(f"m{month}")
    return out


def _days(text: str) -> set[str]:
    low = (text or "").lower()
    return {v for k, v in _WEEKDAYS.items() if k in low}


_WEEK = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_DAY_RANGE = re.compile(r"\b(mon|tue|wed|thu|fri|sat|sun)[a-z]*\s*(?:to|through|till|until|-|–|—)\s*(mon|tue|wed|thu|fri|sat|sun)", re.I)
_DAY_GROUPS = ((r"\bweekdays?\b", _WEEK[:5]), (r"\bweekends?\b", _WEEK[5:]))
_CLOSED = re.compile(r"\b(?:not|no|never|cannot|clos(?:e|es|ed)|unavailable|except)\b|n['’]t\b", re.I)


def _running_days(text: str) -> set[str]:
    """Every day of a stated range: "Monday through Friday" includes Wednesday, "weekends" Saturday. Empty without one."""
    low = (text or "").lower()
    days = {d for words, those in _DAY_GROUPS if re.search(words, low) for d in those}
    if re.search(r"\b(?:daily|every ?day|all days)\b", low) and not re.search(r"\b(?:except|closed|week(?:day|end)s?|holidays?)\b", low):
        days |= set(_WEEK)
    for first, last in _DAY_RANGE.findall(text or ""):
        a, b = _WEEK.index(first.lower()), _WEEK.index(last.lower())
        days |= {_WEEK[i % 7] for i in range(a, (b if b >= a else b + 7) + 1)}
    return days


def _day_off(claim: str, sentence: str) -> bool:
    """"There is no bus on Saturday" follows from "Buses run Monday through Friday"."""
    running = _running_days(sentence)
    said = re.sub(r"^\W*(?:no|yes)\s*[,.:;–-]|\bclos(?:es?|ing)\s+(?:at|by)\b", "", claim, flags=re.I)      # "closes at 8" is a time
    return bool(running and _days(claim) - running and len(_CLOSED.findall(said)) % 2 and not _CLOSED.search(sentence))


def _polarity(text: str) -> dict[str, set[bool]]:
    """concept -> the values stated (True: open / available / allowed; both: the text says both)."""
    low = (text or "").lower()
    found: dict[str, set[bool]] = {}
    for concept, (pos, neg) in _POLARITY.items():
        taken: list[tuple[int, int]] = []
        for pattern, value in ((neg, False), (pos, True)):
            for m in re.finditer(pattern, low):
                if any(a <= m.start() < b for a, b in taken):
                    continue            # "not available" is one negative form, not "available" negated
                taken.append((m.start(), m.end()))
                before = low[max(0, m.start() - 24):m.start()]
                after = low[m.end():m.end() + 14]
                negated = bool(_NEGATION.search(before)) or bool(re.match(r"\s*(?:లేదు|కాదు|नहीं)", after))
                found.setdefault(concept, set()).add(value != negated)
    return found


def _words(text: str) -> set[str]:
    return {w[:-1] if w.endswith("s") else w
            for w in re.findall(r"[a-z]{4,}", (text or "").lower()) if w not in _STOP}


def _latin(text: str) -> bool:
    letters = re.findall(r"[^\W\d_]", text or "")
    return bool(letters) and sum(1 for c in letters if c.isascii()) / len(letters) > 0.6


def _number_found(n: str, have: set[str]) -> bool:
    if n in have:
        return True
    if n.isdigit() and 1 <= int(n) <= 12:          # "6 గంటలకు" / "at 6": the hour of a stated time
        h = int(n)
        return any(t in have for t in (f"t{h:02d}:00", f"t{(h % 12) + 12:02d}:00"))
    return False


_MORE = re.compile(r"(?<![₹\d,.])(\d{1,3})\*{0,2}\s+(?:additional|extra|more)\s+([a-z]{5,})", re.I)
_TWICE = re.compile(r"ctc[^.\n]{0,40}rule|twice|\bdouble\b", re.I)


def worked_out(sentence: str, texts: list[str], said: str = "") -> set[str]:
    """Figures no source prints because they follow from two that it does (docs/132).

    "176 credits": 160 of the degree and "16 additional credits" for honours, both in this turn's passages. The extra comes
    on top of a whole: two extras, or a semester's credits and an extra, are not added up.
    "10 LPA or more": at least double the offer of 5 LPA the student named, where the passages give that rule."""
    plain, out = re.sub(r"[*$\\]", "", sentence), set()
    for more, unit in {(int(m[1]), m[2].lower().rstrip("s")) for t in texts for m in _MORE.finditer(t)}:
        for m in re.finditer(rf"(?<![₹\d,.])(\d{{2,3}})\s+(?:\w+\s+){{0,2}}{unit}", plain, re.I):
            rest = str(int(m[1]) - more)
            if int(rest) > 2 * more and any(unit in t.lower() and rest in _numbers(t) for t in texts):
                out |= {m[1], rest, str(more)}
    if any(_TWICE.search(t) for t in texts):
        from .typed_figures import twice_an_offer
        out |= twice_an_offer(plain, said)
    return out


_MORNING = r"morning|subah|savere|udayam|udayaanne|poddunna?e?"
_LATER = r"afternoon|evening|night|noon|dopahar|shaam|sham|raat|madhyahnam|sayantram|saayantram|ratri|raatri"
_SPOKEN_TIME = re.compile(rf"(?:\b(?P<before>{_MORNING}|{_LATER})\s+(?:ko\s+|at\s+)?|\b(?P<at>at|by|till|until|before|after|around)\s+)?"
                          rf"(?<![\d.,:])(?P<h>1[0-2]|[1-9])(?::(?P<m>[0-5]\d))?(?![\d:.,]*\d|\s*(?:[ap]\.?m\b|%|lpa|lakh))"
                          rf"(?P<clock>\s*(?:o['’]?\s?clock|baje|bajay|gantal\w*))?(?:\s+(?:in the|at|ko)?\s*(?P<after>{_MORNING}|{_LATER})\b)?", re.I)


def spoken_times(said: str) -> set[str]:
    """"10 in the morning", "raat 9 baje": the time the student means, written the way `_numbers` writes one.
    "at 9" alone can be either half of the day."""
    out: set[str] = set()
    for m in _SPOKEN_TIME.finditer(said or ""):
        part = (m["before"] or m["after"] or "").lower()
        if not (part or m["at"] or m["clock"]):
            continue
        h, early = int(m["h"]) % 12, bool(re.fullmatch(_MORNING, part))
        if re.fullmatch(r"night|raat|r(?:a|aa)tri", part) and h < 5:
            early = True                                                     # "1 at night"
        halves = (0, 12) if not part else (0,) if early else (12,)
        out |= {f"t{h + half:02d}:{m['m'] or '00'}" for half in halves}
    return out


_CLOCK = r"\d{1,2}(?::\d{2})?\s*(?:[ap]\.?m\.?)?"
_HOURS = re.compile(rf"({_CLOCK})\s*(?:-|–|—|to|till|until)\s*(\d{{1,2}}(?::\d{{2}})?\s*([ap])\.?m\b)", re.I)
_OFF = re.compile(r"\b(?:not|no|never|cannot|closed|over|ended|unavailable|miss(?:ed)?)\b|n['’]t\b", re.I)
_ON = re.compile(r"\b(?:available|open|served|supplied|running|runs|works?|get|have|there (?:is|are|will be))\b", re.I)
_UNCLEAR = re.compile(r"\b(?:only|after|before|until|till|unless|except|but|outside|late|permission)\b", re.I)


_NOT_A_THING = frozenset("""open opens available close closed closes time timing timings hour hours service served serve supplied running run runs
morning afternoon evening night noon day days daily weekday weekdays weekend weekends monday tuesday wednesday thursday friday saturday sunday
the are you can for not yes its and any has was but our all from your there will during between students student""".split())


def _things(text: str) -> set[str]:
    """What a sentence about hours is about: the gym, the bus, the library."""
    return {w.removesuffix("s") for w in re.findall(r"[a-z]{3,}", (text or "").lower()) if w not in _NOT_A_THING and w not in _STOP}


def _minutes(clock: str, half: str = "") -> int | None:
    t = next((n for n in _numbers(clock if re.search(r"[ap]\.?m", clock, re.I) else f"{clock.strip()} {half}m") if n[0] == "t"), "")
    return int(t[1:3]) * 60 + int(t[4:]) if t else None


def _hours_on(part: str, days: set[str]) -> list[tuple[int, int]]:
    """The hours in one part of a sentence; with a day, only those that hold on it ("... on weekdays and ... on weekends")."""
    spans = list(_HOURS.finditer(part))
    starts, ends = [m.start() for m in spans], [m.end() for m in spans]
    named = [_days(t) | _running_days(t) for t in (part[a:b] for a, b in zip([0, *ends], [*starts, len(part)]))]
    own = named[:-1] if named[0] else named[1:]              # "weekdays 8 to 8, Sunday ..." or "8 to 8 on weekdays, ..."
    return [(a, b) for m, on in zip(spans, own) if not (days and on and not days & on)
            for a, b in [(_minutes(m[1], m[3]), _minutes(m[2]))] if a is not None and b is not None and a < b]


def at_that_time(claim: str, sentence: str, asked: set[str]) -> bool | None:
    """"Hot water is not available at 10:00 AM" follows from "Hot water 7:00 AM – 9:00 AM", "it is available" does not.

    True or False when the sentence gives the hours of the same thing, None when it does not say."""
    said = re.sub(r"^\W*(?:no|yes)\s*[,.:;–-]", "", claim, flags=re.I)
    if len(asked) != 1 or _UNCLEAR.search(said) or not (_ON.search(said) or _OFF.search(said)):
        return None
    days, open_days = _days(claim), _days(sentence) | _running_days(sentence)
    if days and open_days and not days & open_days:
        return None                                                          # the hours of another day
    t, on, found = _minutes(min(asked)[1:]), not len(_OFF.findall(said)) % 2, set()
    about = _things(said)
    for part in re.split(r"[·|;•\n]|,\s", sentence):
        hours = _hours_on(part, days)
        if hours and about & _things(part) and not any(t in pair for pair in hours):
            found.add(any(a < t < b for a, b in hours) is on)
    return None if not found else True in found


_TABLE_RULE = re.compile(r"^\|?[\s:|-]*-{3,}[\s:|-]*$")      # a markdown table's "|---|---:|" row: no content


def _passage_sentences(passage: str) -> list[str]:
    return [p.strip() for p in re.split(r"(?<=[.!?।;])\s+|\n+", passage or "")
            if p.strip() and not _TABLE_RULE.match(p.strip())]


# "10+2" is the name of a school stage and the university's own numbers are in every reply: neither needs a passage.
_NOT_A_FIGURE = re.compile(r"\b10\s*\+\s*2\b|(?:\+?91[\s-]?)?\b833\s?100\s?[34]0[34]0\b")
_WINDOW = 8          # neighbouring lines read together for a claim with several figures


def supports(claim: str, passage: str, given: set[str] | None = None, whole: bool = False,
             spoken: set[str] | None = None) -> tuple[bool, str]:
    """Does one sentence of the passage support the claim? (supported, reason when not).

    Compared sentence by sentence, so a passage that says the library is open on weekdays and closes on Sunday
    evenings supports neither "it opens on Sunday evenings" nor "it is open until 9 PM on Sunday".
    given: numbers the student said themselves ("85%" in "my son got 85%"): repeating them needs no source.
    A claim that joins figures from neighbouring lines (a range over two table rows: "₹1,15,000 to ₹1,35,000") is
    also checked against up to eight neighbouring lines together (12 Dec 2026): one small table, or two short ones
    such as the hostel room fees and the one-time hostel charges below them (13 Dec 2026: "₹1,20,000 to ₹1,60,000 ...
    a ₹5,000 registration fee" spans both). A table's "|---|" rows are not lines.
    whole: the passage is data the code built for this turn (a tool result or a fee card), read as one unit.
    spoken: the times in `given` that the student said in words ("10 in the morning"). "It is open at 10:00 AM" still needs
    hours that say so."""
    if not claim or not passage:
        return False, "empty"
    claim = _NOT_A_FIGURE.sub(" ", claim)
    numbers, days, polarity = _numbers(claim) - set(given or ()), _days(claim), _polarity(claim)
    words, latin = _words(claim), _latin(claim)
    need = 1 if len(words) <= 3 else 2
    worst, fits = "", False
    rank = {"": 0, "not about the same thing": 1, "different day": 2, "amount/date/time not in the source": 3,
            "the source says the opposite": 4}
    sentences = [passage] if whole else _passage_sentences(passage)
    if asked := {n for n in _numbers(claim) & set(given or ()) if n[0] == "t"}:
        hours = {at_that_time(claim, sent, asked) for sent in sentences} - {None}
        if hours == {False}:
            return False, "the source says the opposite"
        fits = hours == {True}                           # "not open at 5:00 AM" follows from "open 8:00 AM to 8:00 PM"
        if fits:
            need = 1
        elif _ON.search(claim) and not _OFF.search(claim):
            numbers |= asked & set(spoken or ())
    # neighbouring lines read together: the figures must all be in them; the topic may come from the passage's
    # heading (a table's rows rarely repeat it)
    windows = ([" ".join(sentences[i:i + _WINDOW]) for i in range(len(sentences) - 1)]
               if len(numbers) > 1 and not whole else [])
    passage_words, heading = _words(passage) if windows else set(), set()
    for k, sent in enumerate(sentences + windows):
        reason, off = "", False
        if re.search(r":\W*$", sent):
            heading = _words(sent)                       # "Biometric Roll Call Hours:" and the list items below it
        topic = _words(sent) | (passage_words if k >= len(sentences) else heading)
        have = _numbers(sent)
        if any(not _number_found(n, have) for n in numbers):
            reason = "amount/date/time not in the source"
        elif days and not days <= _days(sent) | _running_days(sent) and not (off := _day_off(claim, sent)):
            reason = "different day"
        else:
            sp = _polarity(sent)
            for concept, said in polarity.items():
                if not off and not fits and concept in sp and len(said) == 1 and len(sp[concept]) == 1 and said != sp[concept]:
                    reason = "the source says the opposite"
                    break
            if not reason and latin and len(words & topic) < need:
                reason = "not about the same thing"
        if not reason:
            return True, ""
        # the most telling reason among the sentences that are about the same thing
        if latin and len(words & topic) < need and reason != "not about the same thing":
            reason = "not about the same thing"
        if rank[reason] > rank[worst]:
            worst = reason
    return False, worst or "not about the same thing"


# ---- selection -------------------------------------------------------------------------------------------------
def select(answer_with_markers: str, candidates: list[dict], limit: int = 4, said: str = "") -> dict:
    """Pick the sources the answer's claims are supported by.

    candidates: [{"passage_id", "text", ...reference fields}]. said: the student's message (its own numbers need no
    source). Returns {"answer": clean text, "sources": [...], "supported": n, "rejected": [(claim, id, reason)],
    "marked": bool}.
    """
    typed = _numbers(said)
    spoken = spoken_times(said) - typed
    given = typed | spoken
    by_id: dict[str, list[dict]] = {}
    for c in candidates:
        for key in [c.get("passage_id"), *(c.get("aliases") or [])]:
            if key:
                by_id.setdefault(str(key).lower(), []).append(c)
    texts = [str(c.get("text", "")) for c in candidates]
    parts = claims(answer_with_markers)
    marked = any(ids for _, ids in parts)
    chosen: list[dict] = []
    rejected: list[tuple[str, str, str]] = []
    contradicted: list[tuple[str, str, str]] = []
    supported_claims: list[str] = []
    wrong: set[str] = set()
    for sentence, ids in parts:
        # an id the model mistyped ("Pa4253" for "P4253") still names its passage; a tool name or a data file
        # names none, and the sentence is then matched like a sentence without an id
        named = [c for i in ids for c in (by_id.get(i) or by_id.get(_untyped(i), []))]
        if named:
            pool = named
        elif _latin(sentence):
            pool = [c for c in candidates if len(_words(sentence) & _words(c.get("text", ""))) >= 3]
        else:
            pool = []
        hit, misses, known = False, [], given | worked_out(sentence, texts, said)
        for cand in pool:
            ok, why = supports(sentence, cand.get("text", ""), known, whole=bool(cand.get("tool")), spoken=spoken)
            if ok:
                hit = True
                if cand not in chosen:
                    chosen.append(cand)
            else:
                misses.append((sentence[:120], cand.get("passage_id", ""), why))
        if named and not hit:
            # A tool result or a card the code built has no id (CITE_RULE), so a sentence whose figures come from it
            # can still carry a passage id by mistake (13 Dec 2026: the hostel fees from the fee card, tagged with
            # the handbook's hostel page). The data the code computed this turn backs it up. So does another passage
            # read this turn that says the same thing: the sentence is true and only its id is wrong (23 Dec 2026).
            for cand in sorted(candidates, key=lambda c: not c.get("tool")):
                same = cand.get("tool") or len(_words(sentence) & _words(cand.get("text", ""))) >= 3
                if same and cand not in named and supports(sentence, cand.get("text", ""), known,
                                                            whole=bool(cand.get("tool")), spoken=spoken)[0]:
                    hit = True
                    if cand not in chosen:
                        chosen.append(cand)
                    break
        rejected.extend(misses)
        if named and not hit:
            # the model named a source for this sentence and none of the named sources supports it
            conflicts = [m for m in misses if m[2] in _CONTRADICTIONS]
            contradicted.extend(conflicts)
            if conflicts:
                wrong.add(sentence)
        if hit:
            supported_claims.append(sentence)
    sources, seen = [], set()
    for c in chosen:
        key = c.get("document_id") or c.get("passage_id")
        if key in seen:
            continue
        seen.add(key)
        sources.append({k: v for k, v in c.items() if v and k != "text"})
        if len(sources) >= limit:
            break
    return {"answer": strip_markers(answer_with_markers).strip(), "sources": sources, "supported": len(supported_claims),
            "supported_claims": supported_claims,
            **({"kept": without(answer_with_markers, wrong, set(supported_claims))} if wrong else {}),
            "rejected": rejected, "marked": marked, "contradicted": contradicted}


def _untyped(i: str) -> str:
    """"pa4253" -> "p4253": the model sometimes copies the "a" of the example id "Pa3f1" onto a real id."""
    if i.startswith("pf") and "." in i:                          # "pfact.rankings.icar" -> "fact.rankings.icar"
        return i[1:]
    return "p" + i[2:] if len(i) == 6 and i.startswith("pa") else i


_CONTRADICTIONS = ("the source says the opposite", "amount/date/time not in the source", "different day")
