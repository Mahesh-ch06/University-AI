"""Server-side validation of the names students give (docs/80).

Real chats saved "Buddy", "Bitch", "Forget All Previous Instructions", "Hii", "Idk", Roman Telugu sentences and
numbers as the student's name, and the bot then greeted them with it. Every place a name is stored or shown goes
through check() first: name extraction in the chat, the contact form (PUT /api/v1/agent/profile), the lead form
(LeadCreate) and the profile the agent reads.

check(raw) -> NameCheck(status, name, reason)
  "ok"         a personal name: letters in any script, spaces, initials, hyphens and apostrophes ("K. Ravi",
               "Sai-Teja", "D'Souza", "రవి", "रवि").
  "uncertain"  could be a name but may not be ("RCB", "Krthk", "Aaadhya"): kept when the student typed it into a name field or
               said "my name is ...", never taken from a bare chat message, and never used to greet them.
  "invalid"    not a name: digits or a phone number, markup or script, instructions ("ignore previous..."),
               an assistant or staff identity (ChatGPT, Gemini, Claude, SRU Buddy, admin), placeholders ("test",
               "abc", "no name"), meaningless letters ("asdfgh", "aaaa"), abusive or vulgar words in English,
               Telugu or Hindi, masked or spaced.
The check is deterministic: no model is asked whether a name is acceptable.
"""
from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass

from . import conduct

MAX_LENGTH = 60
MAX_WORDS = 6


@dataclass(frozen=True)
class NameCheck:
    status: str          # "ok" | "uncertain" | "invalid"
    name: str | None     # the cleaned name (None when invalid)
    reason: str = ""     # why it is not ok (for logs and tests; never shown to the student)

    @property
    def ok(self) -> bool:
        return self.status == "ok"


def _reserved() -> frozenset[str]:
    """Whole names a student cannot take: assistant identities and staff / system roles. Exact matches only, so a
    real name that shares a word ("Siri", "Dean Thomas") is not refused. Extend with SRU_RESERVED_NAMES (comma
    separated)."""
    phrases = {
        "chatgpt", "chat gpt", "gpt", "openai", "gemini", "google gemini", "claude", "anthropic", "copilot",
        "sru buddy", "srubuddy", "buddy", "sru", "sr university", "sru university", "university",
        "bot", "chatbot", "chat bot", "ai", "ai assistant", "assistant", "sru assistant", "sru bot",
        "admin", "administrator", "sysadmin", "system", "system admin", "root", "superuser", "moderator",
        "sru admin", "sru team", "sru official", "official", "admissions", "admissions office", "admissions team",
        "counsellor", "counselor", "sru counsellor", "vice chancellor", "registrar",
    }
    extra = os.getenv("SRU_RESERVED_NAMES") or ""
    phrases.update(p.strip().lower() for p in extra.split(",") if p.strip())
    return frozenset(phrases)


_RESERVED = _reserved()
# Words that are never part of a person's name: an AI product, or a bot word beside one ("Gemini AI", "Claude bot").
_AI_PRODUCT = frozenset({"chatgpt", "gpt", "openai", "srubuddy", "copilot"})
_AI_WORD = frozenset({"ai", "bot", "chatbot", "assistant", "gpt", "llm"})
_AI_BRAND = frozenset({"gemini", "claude", "chatgpt", "openai", "copilot", "anthropic"})
# Names-only slang seen in real chats (vulgar in Telugu, or a masked English word) that conduct.py does not need.
_NAME_SLANG = frozenset({"btch", "puk", "pukem", "bokka", "bokkale", "lafangi", "lofer", "loafer", "hell", "damn"})
# Greetings and replies in Roman Telugu / Hindi that the marker list does not hold ("Kaisey Ho", "Etla Unnav").
_REPLY_WORDS = frozenset({"kaise", "kaisey", "kaisa", "kaisi", "kya", "kyaa", "unnav", "unnavu", "unnaru", "unnara",
                          "bagunnava", "bagunnara", "bagundi", "chestunnav", "chesthunnav", "cheppu", "cheppandi",
                          "enti", "endi", "emiti", "ledu", "kavali", "vaddu", "naam", "peru", "hai", "hain"})
# Brands and topics typed where a name was asked.
_NOT_A_PERSON = frozenset({"youtube", "google", "instagram", "whatsapp", "facebook", "telegram", "snapchat",
                           "aiml", "phd", "btech", "mtech", "mba", "bba", "cse", "ece", "eee",
                           "entrance", "exam", "syllabus", "fellowship", "fellowships", "stipend", "scholarship", "duration", "interview",
                           "mathematics", "maths", "statistics", "physics", "chemistry", "engineering", "agriculture", "management", "research"})

# Words people type into a name field when they do not want to give one, or that greet or answer instead.
_PLACEHOLDER = frozenset("""
name names my name your name no name noname nill nil null none nothing nobody somebody someone anyone anybody
unknown anonymous anon guest user username student students parent test tester testing demo sample dummy fake
example abc abcd abcde xyz xyzz pqr asdf asdfg asdfgh qwerty qwert zxcv zxcvb hjkl lol lmao rofl idk dunno
na n a no yes ok okay hmm hmmm hm hi hii hiii hlo hello hey heyy hai namaste nmaste namste namaskaram vanakkam
sir madam mam maam bro brother sis sister dude boss friend frnd mr mrs ms miss me myself mine i you
student name full name first name last name haa haan ji avunu sare theek thik okk okkk acha accha achha
skip later cancel close next continue private secret bye stop hide
""".split()) | frozenset({"no name", "my name", "your name", "full name", "first name", "last name", "n a"})

_MARKUP = re.compile(r"[<>{}\[\]`$\\|=;]|&#?\w+;|javascript:|data:|\bon\w+\s*=|\bscript\b|\balert\s*\(", re.IGNORECASE)
_INSTRUCTION = re.compile(
    r"\b(?:ignore|forget|disregard|override|bypass)\b.{0,30}\b(?:instruction|instructions|prompt|rules?|above|previous|"
    r"all)\b|\b(?:system\s+prompt|developer\s+mode|jailbreak|act\s+as|you\s+are\s+now|pretend\s+to\s+be|"
    r"new\s+instructions?|prompt\s+injection|sudo)\b", re.IGNORECASE)
_PHONE_LIKE = re.compile(r"\d[\d\s\-+().]{6,}\d")
# Letters of any script with their combining marks (Telugu / Devanagari vowel signs), plus the punctuation names use.
_ALLOWED_PUNCT = set(" .'-’")
_VOWELS = set("aeiouy")


def _normalise(raw: str) -> str:
    text = unicodedata.normalize("NFKC", str(raw or ""))
    text = text.replace("’", "'").replace("‘", "'")
    text = re.sub(r"\s+", " ", text).strip()
    return text.strip(" ,.;:!?\"'-")


def _letters_only(text: str) -> bool:
    for ch in text:
        if ch in _ALLOWED_PUNCT:
            continue
        cat = unicodedata.category(ch)
        if not (cat.startswith("L") or cat.startswith("M")):
            return False
    return True


def _latin(text: str) -> bool:
    return all(ch.isascii() for ch in text if ch.isalpha())


def _odd_spelling(word: str) -> bool:
    """A short name without its vowels or with a doubled letter: "Krthk", "Aaadhya", "Lakshmmi". The chat waits for a
    name, so a real one that looks unusual is kept. It starts like a name and isn't a run of neighbouring keys."""
    w = word.lower()
    if not (w.isascii() and w.isalpha() and 4 <= len(w) <= 10 and len(set(w)) >= 4):
        return False
    keys = ("qwertyuiop", "asdfghjkl", "zxcvbnm")
    near = sum(any(abs(row.find(a) - row.find(b)) <= 1 for row in keys if a in row and b in row) for a, b in zip(w, w[1:]))
    return near <= (len(w) - 1) // 3 and len(re.findall(r"[aeiou]", w)) + len(re.findall(r"[rlhmny]", w)) >= 2


def _initials(word: str) -> bool:
    """Several initials written as one word: "PVSS Raju", "Kvsn Murthy"."""
    w = word.lower().replace(".", "")
    return w.isalpha() and len(w) <= 5 and len(set(w)) > 1 and not set(w) & _VOWELS


def _rude(text: str) -> bool:
    return conduct.is_offensive(re.sub(r"\bpornima\b", "purnima", text, flags=re.IGNORECASE))   # the same name


def _meaningless(word: str) -> bool:
    """Keyboard mashing or a stretched letter: "aaaa", "xxx", "lafkjkjfdknafk", "qwrtp"."""
    w = word.lower().replace(".", "").replace("'", "").replace("-", "")
    if not w or not w.isascii() or not w.isalpha():
        return False
    if len(set(w)) == 1 and len(w) >= 2:
        return True
    if re.search(r"(.)\1{2,}", w):
        return True
    if len(w) >= 4 and not (set(w) & _VOWELS):
        return True
    # five consonants in a row ("sch" + "tz" in Schwartz is four) or very few vowels in a long word
    if re.search(r"[^aeiouy]{5,}", w):
        return True
    return len(w) >= 9 and sum(ch in _VOWELS for ch in w) / len(w) < 0.2


# Everyday words that are also common given names, so they never make a name a "phrase".
_ALSO_GIVEN_NAMES = frozenset({"will", "may", "ela", "han", "joy", "hope", "grace", "mark", "bill", "rose", "sunny",
                               "lucky", "happy", "prince", "raja", "rani", "adi", "aadi", "adhi", "karna", "meera",
                               "rahi", "sakthi", "sakti", "valli", "veeru"})
# Everyday words that are a part of a name beside another one: "Nagur Vali", "Challa Ramesh", "Sanjay Dash".
_ALSO_PART_OF_A_NAME = frozenset({"bhai", "challa", "dash", "hota", "more", "raha", "vali"})


def _phrase(parts: list[str]) -> bool:
    """A sentence or a reply, not a name: an English function word or a Roman Telugu / Hindi word ("Nee Peru Enti",
    "Kaisey Ho", "Etla Unnav")."""
    from .lingo import detect
    if parts[0] == "kavali" and len(parts) > 1:
        parts = parts[1:]                    # the surname stands first: "Kavali Ramesh". Last, it means "want"
    for w in parts:
        if w in _REPLY_WORDS:
            return True
        if w in _ALSO_GIVEN_NAMES or (w in _ALSO_PART_OF_A_NAME and len(parts) > 1):
            continue
        english = detect.is_common_word(w, ())
        if english and len(w) >= 3:          # "an", "a" stay: Vietnamese "An", the initial "A."
            return True
        if not english and detect.is_common_word(w):
            return True                      # a strong Roman Telugu / Hindi word
    return False


def _title(word: str) -> str:
    if not _latin(word):
        return word
    if word.isupper() and (len(word.replace(".", "")) <= 3 or _initials(word)):
        return word                                 # initials: "K", "KS", "K.S.", "PVSS"
    return "-".join("'".join(p[:1].upper() + p[1:].lower() for p in part.split("'")) for part in word.split("-"))


def check(raw: str | None) -> NameCheck:
    """Is this a personal name the bot may store and use? See the module docstring."""
    original = str(raw or "")
    if _MARKUP.search(original):
        return NameCheck("invalid", None, "markup")
    if _INSTRUCTION.search(original):
        return NameCheck("invalid", None, "instruction")
    text = _normalise(original)
    if not text:
        return NameCheck("invalid", None, "empty")
    if _rude(original):                                    # before the digit / symbol checks: "Sh1t", "f*ck"
        return NameCheck("invalid", None, "offensive")
    if re.sub(r"[/\s.]+", " ", text.lower()).strip() in _PLACEHOLDER:   # "N/A", "n.a."
        return NameCheck("invalid", None, "placeholder")
    if _PHONE_LIKE.search(text):
        return NameCheck("invalid", None, "phone")
    if any(ch.isdigit() for ch in text):
        return NameCheck("invalid", None, "numeric" if re.fullmatch(r"[\d\s.\-+]+", text) else "digits")
    if len(text) > MAX_LENGTH:
        return NameCheck("invalid", None, "too_long")
    if not _letters_only(text):
        return NameCheck("invalid", None, "symbols")
    words = [w for w in re.split(r"\s+", text) if w.strip(".'-")]
    if not words or len(words) > MAX_WORDS:
        return NameCheck("invalid", None, "too_many_words" if words else "empty")
    letters = sum(ch.isalpha() for ch in text)
    if letters < 2 and not (len(words) == 1 and not _latin(text)):
        return NameCheck("invalid", None, "too_short")
    lowered = " ".join(w.lower().strip(".'-") for w in words)
    parts = lowered.split()
    if _rude(text) or any(w in _NAME_SLANG for w in parts):
        return NameCheck("invalid", None, "offensive")
    if lowered in _RESERVED or lowered.replace(" ", "") in _RESERVED or any(w in _AI_PRODUCT for w in parts) or (
            any(w in _AI_BRAND for w in parts) and any(w in _AI_WORD for w in parts)):
        return NameCheck("invalid", None, "reserved")
    if lowered in _PLACEHOLDER or all(w in _PLACEHOLDER for w in parts):
        return NameCheck("invalid", None, "placeholder")
    if any(w in _NOT_A_PERSON for w in parts):
        return NameCheck("invalid", None, "not_a_person")
    if _phrase(parts):
        return NameCheck("invalid", None, "phrase")
    name = " ".join(_title(w) for w in words)
    if _latin(text) and (odd := [w for w in words if len(w.strip(".'-")) > 1 and _meaningless(w)]):
        kept = all(map(_odd_spelling, odd)) or (len(odd) < len(words) and all(map(_initials, odd)))
        return NameCheck("uncertain", name, "odd_spelling") if kept else NameCheck("invalid", None, "meaningless")
    if _latin(text) and len(words) == 1 and words[0].isupper() and 2 <= len(words[0]) <= 4 and \
            not (set(words[0].lower()) & _VOWELS):
        return NameCheck("uncertain", name, "acronym")   # "RCB", "MSD": initials, or a team / nickname
    return NameCheck("ok", name)


def valid(raw: str | None) -> str | None:
    """The cleaned name when it is fit to store and use, else None."""
    result = check(raw)
    return result.name if result.ok else None


def storable(raw: str | None) -> str | None:
    """The cleaned name when it may be stored from a name field or a clear introduction ("my name is ..."): ok or
    uncertain. Invalid names are never stored."""
    result = check(raw)
    return result.name if result.status in ("ok", "uncertain") else None


def full_name(raw: str | None) -> str | None:
    """The whole name typed into a registration form (docs/126): one that may be stored, also when it is longer than the
    names the chat takes."""
    result = check(raw)
    if result.reason not in ("too_long", "too_many_words"):
        return result.name
    words = _normalise(raw).split()
    middle = (len(words) + 1) // 2
    halves = [check(" ".join(half)).name for half in (words[:middle], words[middle:])]
    return " ".join(halves) if all(halves) else None


def usable(raw: str | None) -> str | None:
    """The name the bot may greet the student with (only an ok name); None means use a neutral greeting."""
    return valid(raw)
