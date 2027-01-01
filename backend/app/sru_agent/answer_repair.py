"""One more look when a reply to several questions may have left one out (docs/130, SB-08).

Words can show that a part was answered ("library" in the reply to "library timings?"). They can't show the opposite:
a reply in Telugu or Tamil may say it in a word this code doesn't know. So the model compares its own draft with the
parts, in any language, and completes it only when something is missing. Until now this existed for English alone."""
from __future__ import annotations

import json

from . import guidance, knowledge
from .lingo.normalize import understood

PROMPT_NAME = "answer_repair"
SCHEMA: dict = {
    "type": "object",
    "properties": {"missing": {"type": "array", "items": {"type": "integer"}}, "reply": {"type": "string"}},
    "required": ["missing", "reply"],
}
MAX_PARTS = 6
# Words that several questions share say nothing about which one was answered.
_COMMON = set(knowledge._tokens("sru sr university college campus detail details information info tell about available "
                                "availability student students there any give know want please what which when where how much many"))


def unseen_parts(asks: list[str], answer: str) -> list[int]:
    """The 1-based parts of which the answer shows no word of its own."""
    if not answer or not 2 <= len(asks) <= MAX_PARTS:
        return []
    body = guidance.plain(answer)
    said = set(knowledge._tokens(body))
    words = [set(knowledge._tokens(understood(ask))) - _COMMON for ask in asks]
    topics = [guidance.topics_of(ask) for ask in asks]
    out = []
    for i, own in enumerate(words):
        own = own.difference(*(w for j, w in enumerate(words) if j != i))
        about = topics[i].difference(*(t for j, t in enumerate(topics) if j != i))
        if (own or about) and not (own & said or guidance.mentions(about, body)):
            out.append(i + 1)
    return out


def request(asks: list[str], language: str) -> str:
    from app.services.prompt_service import load_prompt
    return load_prompt(PROMPT_NAME).format(parts="\n".join(f"{n}. {ask}" for n, ask in enumerate(asks, 1)), language=language)


def completed(raw: str | None, asks: list[str], draft: str) -> str | None:
    """The complete reply, or None to keep the draft: nothing was missing, or the new reply lost an answered part."""
    try:
        data = json.loads(raw or "")
        missing, reply = data["missing"], data["reply"]
    except (ValueError, KeyError, TypeError):
        return None
    if not isinstance(missing, list) or not isinstance(reply, str) or not reply.strip():
        return None
    missing = {n for n in missing if isinstance(n, int) and 1 <= n <= len(asks)}
    if not missing or not set(unseen_parts(asks, reply)) <= set(unseen_parts(asks, draft)):
        return None
    return reply.strip()
