"""Words the CODE wrote (fixed replies, workflow questions, chips) in the student's language (spec section 10).

Most replies are written by the model, already in the right language (instruct.py). Some are written by the
code: workflow steps ("Which programme are you interested in?"), quick facts, confirmations and the suggestion
chips. For a student whose reply language is not English those are put into their language and script by ONE
batched call to the lite model, and:

* every amount, percentage, phone number, e-mail and link must come back exactly (quality.protected_values), or the
  English original is used;
* results are cached (this server + Redis, 30 days), so the same fixed sentence is never translated twice;
* a chip keeps its English text as its VALUE (what is sent back when it is tapped, which the fixed flows read);
  only the label shown changes. Translated labels never reach the backend as data.
* nothing is translated when the reply language is English, when the model is unavailable, or after a timeout:
  the student then sees the English text, never an empty or invented one.
* (14 Dec 2026) a translation that breaks a rule (most often one word in another Indian script, e.g. Malayalam
  letters in Roman Telugu) is asked for ONCE more with the rule spelled out, before the English text is kept: a
  Telugu student was shown a whole English reply because of one stray Malayalam word. repair_script() fixes the
  same slip in a reply the MODEL wrote.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
import unicodedata
from collections import OrderedDict
from typing import Awaitable, Callable

from . import registry
from .detect import native_share, script_counts
from .quality import broken_words, foreign_scripts, language_matches, protected_values, western_digits
from .registry import ENGLISH, LIMITED, ROMAN

log = logging.getLogger("sru_agent")

Translator = Callable[[str], Awaitable[str | None]]   # prompt -> model text

_LOCAL: OrderedDict[str, str] = OrderedDict()
_LOCAL_MAX = 5000
CACHE_SECONDS = 30 * 24 * 3600
TIMEOUT_SECONDS = 6.0
PROMPT_VERSION = "loc-2026-12-16.1"
RETRY_BUDGET_SECONDS = 4.0     # a retry is made only while this much of the turn's localisation time is left


def _key(text: str, language: str, script: str) -> str:
    h = hashlib.sha256(f"{PROMPT_VERSION}|{language}|{script}|{text}".encode()).hexdigest()[:24]
    return f"sru:loc:{h}"


def wanted(language: str | None, script: str | None) -> bool:
    return bool(language) and language != ENGLISH and registry.script_status(language, script) != LIMITED


# The usual Roman spelling of common words, shared with the reply-language instruction (14 Dec 2026 chats: "unayi"
# for unnayi, "matramu" (= only) for "and"; the lite model wrote "ఏ" for "ye" (which) inside Roman Telugu)
ROMAN_SPELLINGS: dict[str, str] = {
    "te": ("unnayi / undi (there are / there is), ye (which), mariyu (and), meeru (you), mee (your), cheyyandi "
           "(please do), kavali (need), ledu (no / is not), enni (how many), entha (how much), ekkada (where), eppudu "
           "(when), ela (how), chala (many / very)"),
    "ta": ("irukku (there is), matrum (and), neenga (you), ungal (your), venum (need), illai (no), ethanai (how "
           "many), evvalavu (how much), enga (where), eppo (when), eppadi (how)"),
    "hi": ("hai / hain (is / are), aur (and), aap (you), aapka (your), chahiye (need), nahi (no), kitne (how many), "
           "kitna (how much), kahan (where), kab (when), kaise (how)"),
}


def uncertainty_style(language: str) -> str:
    example = {
        "te": "Aa vishayam inka confirm kaaledu.",
        "hi": "Is baat ki abhi pushti nahi hui hai.",
        "mr": "Yachi ajun khatri zaleli nahi.",
    }.get(language)
    return f' For uncertainty only, use everyday phrasing like "{example}"' if example else ""


def script_rule(language: str, script: str) -> str:
    """One line that pins the letters a reply may use (shared with the reply-language instruction)."""
    lang = registry.get(language)
    name = lang.name if lang else language
    if script == ROMAN:
        return (f"Use ONLY English letters (a-z) for the {name} words; never a single letter of any Indian script "
                "(no Telugu, Tamil, Malayalam, Kannada or Devanagari letters anywhere).")
    return (f"Use ONLY {registry.script_name(script)} letters for the {name} words (names, B.Tech, CSE and similar "
            "terms may stay in English letters); never a single letter of any other Indian script (for example no "
            "Malayalam or Kannada letters or vowel signs inside Telugu or Tamil).")


def build_prompt(texts: list[str], language: str, script: str, retry_reason: str | None = None) -> str:
    lang = registry.get(language)
    name = lang.name if lang else language
    if script == ROMAN:
        how = (f"natural conversational {name} written in English letters (Roman script), the way students type on "
               f"their phones, never in {registry.script_name(lang.native_script) if lang else 'native script'}")
    else:
        how = f"natural {name} in {registry.script_name(script)}"
    again = (f"Your previous attempt was rejected ({retry_reason}). Follow every rule exactly this time.\n"
             if retry_reason else "")
    spell = ROMAN_SPELLINGS.get(language) if script == ROMAN else None
    spell_rule = f"- Use the usual spellings: {spell}.\n" if spell else ""
    return (
        "You localise short UI texts of SRU Buddy, SR University's admissions assistant, for a student.\n"
        f"{again}Rewrite each item in {how}. Rules:\n"
        f"- {script_rule(language, script)}{uncertainty_style(language) if script == ROMAN else ''}\n"
        f"{spell_rule}"
        "- Spell every word the standard way an educated native speaker writes it; no typos.\n"
        "- Keep the meaning exactly; do not add or drop information, greetings or questions.\n"
        "- Keep every number, amount (₹), percentage, date, phone number, e-mail address and URL EXACTLY as given, "
        "with Western digits and the same order and units. Keep each amount tied to the same item.\n"
        "- Keep programme and university names (SR University, B.Tech CSE, EAPCET, JEE Main, ...) and common "
        "English academic words students use as they are (admission, scholarship, hostel, fee, placement, "
        "eligibility, semester, campus).\n"
        "- Keep Markdown (**bold**, bullets, line breaks) and emoji as they are.\n"
        "- Return ONLY a JSON array of strings, the same length and order as the input.\n\n"
        f"Input: {json.dumps(texts, ensure_ascii=False)}"
    )


def why_invalid(original: str, out: str | None, script: str | None = None) -> str | None:
    """Why a localised text cannot be shown (None: it can). The reason is told to the model on the one retry."""
    if not isinstance(out, str) or not out.strip():
        return "the reply was empty"
    if script == ROMAN and native_share(out) > native_share(original):          # "Meeru ఏ program lo..."
        return ("it contained Indian-script letters; only English letters are allowed"
                + _stray_note(out, original, script))
    if script and script != ROMAN and re.search(r"[A-Za-z]{3}", original) and not script_counts(out).get(script):
        return f"it was not written in {registry.script_name(script)}"
    stray = foreign_scripts(out, script) - foreign_scripts(original, script)
    if stray:
        return ("it contained letters of another script (" + ", ".join(registry.script_name(c) for c in sorted(stray))
                + ")" + _stray_note(out, original, script))
    broken = [w for w in broken_words(out, script) if w not in broken_words(original, script)]
    if broken:
        return ("an English letter was mixed into " + registry.script_name(script) + " letters inside a word; "
                "spell these words correctly: " + ", ".join(broken))
    if protected_values(original) != protected_values(out):
        return "a number, amount, percentage, phone number, link or programme code was changed, reordered, added or dropped"
    if original.count("**") != out.count("**"):
        return "the **bold** markers were changed"
    twice = next((m[1] for m in re.finditer(r"\b(\w{4,})\s+\1\b", out, re.I) if m[1].lower() in original.lower()
                  and not re.search(rf"\b{re.escape(m[1])}\s+{re.escape(m[1])}\b", original, re.I)), None)
    if twice:                                          # "National Institutional Institutional Ranking Framework"
        return f"the word '{twice}' was written twice"
    ratio = len(out) / max(1, len(original))
    if not 0.3 <= ratio <= 3.5:
        return "the length changed too much"
    return None


def _stray_words(out: str, original: str, script: str | None) -> list[str]:
    """The words of `out` written in a script the reply may not use (and not in the original), at most five."""
    allowed = {ROMAN} if script == ROMAN else {ROMAN, script}
    keep = set(original.split())
    words = []
    for word in out.split():
        word = word.strip(".,!?;:()[]{}\"'*")
        if word and word not in keep and word not in words and any(c not in allowed for c in script_counts(word)):
            words.append(word)
    return words[:5]


def _stray_note(out: str, original: str, script: str | None) -> str:
    """'; write these words in English letters: ఏ, లో' (told to the model on the one retry)."""
    words = _stray_words(out, original, script)
    if not words:
        return ""
    target = "English letters" if script == ROMAN else registry.script_name(script)
    return f"; write these words in {target}: " + ", ".join(words)


def _plain(out: str, original: str, script: str | None) -> str:
    """Telugu or Hindi in English letters is written without marks: "unna", not "unnā"."""
    if script != ROMAN:
        return out
    bare = lambda word: "".join(c for c in unicodedata.normalize("NFD", word) if not "\u0300" <= c <= "\u036f")  # noqa: E731
    return re.sub(r"[^\W\d_]*[\u00c0-\u024f\u1e00-\u1eff][^\W\d_]*", lambda m: m[0] if m[0] in original else bare(m[0]), out)


def _valid(original: str, out: str | None, script: str | None = None) -> bool:
    return why_invalid(original, out, script) is None


def _parse(raw: str | None, n: int) -> list | None:
    if not raw:
        return None
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
    try:
        data = json.loads(raw)
    except ValueError:
        m = re.search(r"\[.*\]", raw, re.S)
        if not m:
            return None
        try:
            data = json.loads(m.group(0))
        except ValueError:
            return None
    return data if isinstance(data, list) and len(data) == n else None


async def _cache_get(key: str) -> str | None:
    if key in _LOCAL:
        _LOCAL.move_to_end(key)
        return _LOCAL[key]
    try:
        from .. import memory
        hit = await memory.get_cached_answer(key, CACHE_SECONDS)
        if isinstance(hit, dict) and isinstance(hit.get("t"), str):
            _LOCAL[key] = hit["t"]
            return hit["t"]
    except Exception:
        pass
    return None


async def _cache_put(key: str, value: str) -> None:
    _LOCAL[key] = value
    if len(_LOCAL) > _LOCAL_MAX:
        _LOCAL.popitem(last=False)
    try:
        from .. import memory
        await memory.set_cached_answer(key, {"t": value})
    except Exception:
        pass


async def localize(texts: list[str], language: str | None, script: str | None,
                   translate: Translator | None) -> list[str]:
    """The texts in the student's language and script (each falls back to its original on any doubt)."""
    texts = [t if isinstance(t, str) else str(t) for t in texts]
    if not texts or not wanted(language, script) or translate is None:
        return texts
    out = list(texts)
    indices: dict[str, list[int]] = {}
    for i, t in enumerate(texts):
        if t.strip():
            indices.setdefault(t, []).append(i)
    hits = await asyncio.gather(*(_cache_get(_key(t, language, script)) for t in indices))
    misses = []
    for (t, positions), hit in zip(indices.items(), hits):
        if hit is None or why_invalid(t, hit, script) or language_matches(hit, language, script) is False:
            misses.append(positions[0])
        else:
            for i in positions:
                out[i] = hit
    if not misses:
        return out
    started = time.monotonic()
    reason = None
    for attempt in (1, 2):        # the second attempt only for the items the first one got wrong
        batch = [texts[i] for i in misses]
        try:
            raw = await asyncio.wait_for(translate(build_prompt(batch, language, script, retry_reason=reason)),
                                         timeout=max(0, TIMEOUT_SECONDS - (time.monotonic() - started)))
        except Exception as exc:
            log.info("localisation skipped (%s)", type(exc).__name__)
            return out
        parsed = _parse(raw, len(batch))
        failed, reasons, writes = [], [], []
        if parsed is None:
            failed, reasons = list(misses), ["the reply was not a JSON array of the same length"]
        else:
            for i, translated in zip(misses, parsed):
                translated = _plain(western_digits(translated), texts[i], script) if isinstance(translated, str) else translated
                why = why_invalid(texts[i], translated, script)
                if why is None and language_matches(translated, language, script) is False:
                    why = "the answer was in a different language"
                if why is None:
                    for pos in indices[texts[i]]:
                        out[pos] = translated.strip()
                    writes.append(_cache_put(_key(texts[i], language, script), out[i]))
                else:
                    failed.append(i)
                    reasons.append(why)
        if writes:
            await asyncio.gather(*writes)
        if not failed:
            break
        log.info("localisation attempt %d rejected for %d item(s): %s", attempt, len(failed), reasons[0])
        if attempt == 2 or time.monotonic() - started > RETRY_BUDGET_SECONDS:
            break                                   # English kept for these items
        misses, reason = failed, "; ".join(dict.fromkeys(reasons))
    return out


def build_repair_prompt(text: str, language: str, script: str) -> str:
    lang = registry.get(language)
    name = lang.name if lang else language
    stray = ", ".join(registry.script_name(c) for c in sorted(foreign_scripts(text, script)))
    broken = broken_words(text, script)
    target = "English letters (Roman script)" if script == ROMAN else registry.script_name(script)
    problem = (f"a few words typed in the wrong script ({stray})" if stray else "") + (" and " if stray and broken
                                                                                       else "")
    if broken:
        problem += "an English letter mixed into these words: " + ", ".join(broken)
    return (
        f"This {name} reply, written in {target}, has {problem} by mistake.\n"
        f"Rewrite ONLY those words correctly spelled in {name}, in {target}. {script_rule(language, script)}\n"
        "Change nothing else: keep every other word, number, amount, percentage, phone number, link, Markdown mark "
        "(**bold**, bullets, line breaks) and emoji exactly as it is.\n"
        "Return ONLY a JSON array with the one corrected reply as a string.\n\n"
        f"Reply: {json.dumps([text], ensure_ascii=False)}"
    )


async def repair_script(text: str, language: str | None, script: str | None,
                        translate: Translator | None) -> str | None:
    """A reply the model wrote, with words typed in another script rewritten in the right one; None when there is
    nothing to repair or the repair is not safe (the original is then kept: a stray word beats a changed fact)."""
    if not text or not wanted(language, script) or translate is None or not (
            foreign_scripts(text, script) or broken_words(text, script)):
        return None
    try:
        raw = await asyncio.wait_for(translate(build_repair_prompt(text, language, script)), timeout=TIMEOUT_SECONDS)
    except Exception as exc:
        log.info("script repair skipped (%s)", type(exc).__name__)
        return None
    parsed = _parse(raw, 1)
    fixed = western_digits(parsed[0]).strip() if parsed and isinstance(parsed[0], str) else None
    if not fixed or foreign_scripts(fixed, script) or broken_words(fixed, script) or \
            why_invalid(text, fixed, script) is not None:
        log.info("script repair rejected; original reply kept")
        return None
    return fixed


async def translate_reply(text: str, language: str | None, script: str | None,
                          translate: Translator | None) -> str | None:
    """A whole reply the model wrote in English although the student chose another language (14 Dec 2026 live
    check: Telugu chosen, "how many courses are available?" answered in English), in that language and script.
    The same rules and checks as every localised text (numbers, amounts, names and Markdown kept; one retry);
    None when it could not be done safely, and the English reply is then kept."""
    if not text or not text.strip() or not wanted(language, script) or translate is None:
        return None
    out = (await localize([text], language, script, translate))[0]
    return out if out and out != text else None


def clear_cache() -> None:
    _LOCAL.clear()
