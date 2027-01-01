"""An answer that Gemini stopped at its length limit (docs/131, SB-05).

The text can end in the middle of a sentence, and until January 2027 it counted as finished. What is whole is kept, the
model writes the rest once, and when that fails the student is told that there is more."""
from __future__ import annotations

import re

from . import citations, fee_access, wording

PROMPT_NAME = "answer_rest"
MORE = "more_to_say"
_WHOLE = re.compile(r"(?<!\d)[.!?।][*_)\"”’]*(?:\s*\[[^\[\]\n]{1,300}\])*$|\|$")
_MARKS = re.compile(r"(?:\[[^\[\]\n]{1,300}\][ \t]*)+\n*")
_OWN_LINE = re.compile(r"(?:[-*•+]|\d{1,2}[.)])\s|[#|>]")


def whole(text: str) -> str:
    """The text up to its last finished sentence or line."""
    text = (text or "").rstrip()
    if _WHOLE.search(text):
        return text
    end = max((m.end() for m in citations._SENTENCE_END.finditer(text)), default=0)
    if marks := _MARKS.match(text, end):            # "... on campus. [Pa3f1] After that the men": the id stays with its sentence
        end = marks.end()
    return text[:end]


def request(language: str) -> str:
    from app.services.prompt_service import load_prompt
    return load_prompt(PROMPT_NAME).format(language=language).strip()


def joined(kept: str, rest: str | None) -> str:
    """The kept text and its continuation, without sentences the model wrote a second time."""
    rest, known = (rest or "").strip(), {citations.strip_markers(s).strip().lower() for s, _ in citations.claims(kept)}
    while rest and (first := citations.claims(rest)) and first[0][0].strip().lower() in known:
        cut = citations._SENTENCE_END.search(rest)
        rest = rest[cut.end():].lstrip() if cut else ""
    if not rest:
        return kept.rstrip()
    gap = "\n" if kept.endswith("\n") or _OWN_LINE.match(rest) else " "
    return (kept.rstrip() + ("\n\n" if kept.endswith("\n\n") else gap) + rest).strip()


def with_note(kept: str) -> str:
    """The finished part, and a line that there is more. "" when nothing was finished."""
    body = "\n".join(fee_access.without_orphans(kept.rstrip().split("\n"))).rstrip()
    return f"{body}\n\n{wording.line(MORE)[0]}" if re.search(r"\w", citations.strip_markers(body)) else ""
