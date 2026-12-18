"""Unresolved university questions. An offer is distinct from a confirmed callback."""
from __future__ import annotations

import re
from uuid import uuid4

from . import case_summary, memory, names, tools

CARD = "counsellor_update"
MISSING = "We don’t have a confirmed update from SR University on this yet."
# Keep source commentary and unearned promises off the screen even when split across tokens.
HOLD = re.compile(r"\b(?:official|sources?|records|handbook|documents?|materials?|provided|"
                  r"i have|i will|i['’](?:ve|ll)|unable|cannot|can['’]t|couldn['’]t|don['’]t|escalat\w*|forwarded|"
                  r"we['’](?:ve|ll)|we will|you will|you['’]ll|counsell?or)\b", re.I)
_SOURCE = re.compile(r"\b(?:sources?|records?|materials?|documents?|documentation|handbook|database|"
                     r"knowledge base|passages?|retrieved (?:data|information)|official (?:data|information|pages?|website|site))\b", re.I)
_UNKNOWN = re.compile(
    r"\b(?:(?:cannot|can['’]t|couldn['’]t|could not|unable to|wasn['’]t able to) (?:currently |yet |still )?"
    r"(?:confirm|verify|find|locate)|(?:don['’]t|do not|doesn['’]t|does not|didn['’]t) "
    r"(?:currently |yet |explicitly |specifically )?(?:contain|mention|list|cover|provide|state|include|specify|"
    r"have (?:a |an |any |that |the |this |those |current |exact |specific |confirmed |updated |latest |verified |mess |opening )*"
    r"(?:information|data|details?|answer|update|figure|menu|timetable|schedule|dates?|timings?|hours|confirmation))|"
    r"(?:not|isn['’]t|aren['’]t) (?:yet |currently |explicitly |specifically |clearly |publicly )?"
    r"(?:confirmed|detailed|specified|documented|stated|mentioned|disclosed|verified|published|found)|"
    r"no (?:official |confirmed |verified |specific )?(?:information|details|data|update|source|confirmation)|"
    r"(?:information|details?|data|answer|figure|timings?|hours|schedule|dates?|policy|source|update) "
    r"(?:(?:is|are) )?(?:(?:not|isn['’]t|aren['’]t) (?:yet |currently )?(?:provided|available|listed)|unavailable|missing)|"
    r"(?:still )?(?:needs?|requires?|awaiting|pending|awaits?) (?:a |further |university |SR University )?confirmation|"
    r"(?:have|has) (?:not|yet to) (?:yet )?(?:confirm|confirmed|announced|announce|released|release|published|publish)|"
    r"(?:hasn['’]t|haven['’]t) (?:yet )?(?:confirmed|released|announced|published|shared)|"
    r"(?:still )?waiting for (?:an? |the )?(?:university )?(?:confirmation|update)|"
    r"(?:don['’]t|do not) (?:yet |currently )?know (?:the |which|if|when|whether)|"
    r"unconfirmed|nakki saangta yet nahi|"
    r"confirm (?:cheyyalenu|nahi|kaaledu)|samacharam ledu|maloom nahi)\b"
    r"|(?:जानकारी|पुष्टि).{0,38}नहीं|(?:సమాచారం|వివరాలు).{0,30}లేదు", re.I)
_FALSE_PROMISE = re.compile(
    r"\b(?:(?:we|i)(?:['’]ve|['’]ll| have| will| are| am)? (?:already )?(?:escalat|forward|submit)(?:e|ed|ted|ing)?"
    r"|(?:has|have|was) (?:already )?been (?:escalated|forwarded)|"
    r"(?:you['’]ll|you will) (?:soon )?(?:get|receive) (?:an? )?(?:update|email|call|callback)"
    r"(?! (?:after|once|with (?:a )?(?:link|code|verification)|containing|to verify))|"
    r"(?:our (?:team|counsell?ors?)|a counsell?or) will (?:call|reach out|email|contact))\b", re.I)
_GENERIC = re.compile(
    r"\b(?:i|we) (?:still )?(?:can['’]t|cannot|couldn['’]t) (?:verify|confirm) "
    r"(?:that detail|this detail|this information|that information|this|it)(?: yet)?\.", re.I)
_EXCLUDE = re.compile(
    r"\b(?:don['’]t|do not|never|no) (?:want (?:a )?|need (?:a )?)?(?:call|callback|contact|updates?|counsell?or)"
    r"\b|\b(?:my password|my otp|reset my|cancel (?:the |my )?(?:callback|request))\b", re.I)


def polish(text: str) -> str:
    """Only replace the missing-source sentence. Keep grounded details, links and tables."""
    text = _GENERIC.sub(MISSING, text or "")
    if not (_SOURCE.search(text) or _FALSE_PROMISE.search(text)):
        return text
    # Split at the source clause without changing paragraph or list formatting elsewhere.
    clauses = re.sub(r",\s+but\s+(?=(?:the |our )?(?:official |available )?(?:source|document|record))",
                     ". ", text, flags=re.I)
    parts = re.split(r"((?<=[.?!])\s+|\n+)", clauses)
    changed = False
    for i in range(0, len(parts), 2):
        part = parts[i]
        disclaimer = _SOURCE.search(part) and (_UNKNOWN.search(part) or re.search(
            r"\b(?:lacks?|missing|unavailable|not (?:currently |yet )?(?:in|on|listed|available|provided|present)|"
            r"doesn['’]t say|not enough|no mention)\b", part, re.I))
        if disclaimer or _FALSE_PROMISE.search(part):
            parts[i] = "" if changed or MISSING in text else MISSING
            if not parts[i] and i:
                parts[i - 1] = ""
            changed = True
    return "".join(parts).strip() if changed else text


def _contact(profile: dict) -> tuple[str | None, str | None]:
    name = names.storable(profile.get("name"))
    if len(name or "") < 2 or tools.is_placeholder_name(name):
        name = None
    return name, tools.clean_phone(profile.get("phone"))


def _card(offer: dict, profile: dict) -> dict:
    name, phone = _contact(profile)
    return {"type": CARD, "offer_id": offer["id"],
            "missing": [k for k, v in (("name", name), ("phone", phone)) if not v],
            "phone_last4": phone[-4:] if phone else None}


def needs_update(text: str) -> bool:
    return MISSING in text or bool(_UNKNOWN.search(text))


async def offer_for(done: dict, question: str, session: str, conv, *, unresolved=False) -> dict | None:
    answer = done.get("answer") or ""
    state = await memory.get_conversation_state(session, conv)
    previous = state.get("update_offer") or {}
    # The UI shows only the latest offer. Retire it on the next question, including topic switches.
    if previous:
        await memory.update_conversation_state(session, conv, update_offer=None)
    if not (unresolved or needs_update(answer)) or _EXCLUDE.search(question):
        return None
    if any(t.get("is_action") for t in done.get("tools_used", [])):
        return None
    if any(c.get("type", "").endswith("_form") or c.get("type", "").startswith("counsellor_")
           for c in done.get("cards") or [] if isinstance(c, dict)):
        return None
    if state.get("pending_action") or state.get("confirm_lead") or state.get("gate_pending"):
        return None
    profile = await memory.get_profile(session)
    # Bind this offer to the student's actual question. The client never supplies its topic.
    question = re.sub(r"\S+@\S+", "[email]", case_summary._mask(question))
    question = " ".join(question.split())[:500]
    if not question:
        return None
    # A short refinement of the immediately preceding unresolved question needs its subject.
    prior = previous.get("question", "")
    if (prior and question.casefold() != prior.casefold() and len(question.split()) <= 6
            and re.match(r"^(?:during |for (?:the year )?\d{4}\b|in \d{4}\b|and (?:for |during )|what about )",
                         question, re.I)):
        question = f"{prior[:390]} — {question[:105]}"
    offer = {"id": uuid4().hex, "question": question}
    await memory.update_conversation_state(session, conv, update_offer=offer)
    return _card(offer, profile)


async def submit(data: dict, session: str, conv) -> tuple[str, list, list]:
    """Only a deliberate form submission can create this request, never a model turn or a bare 'yes'."""
    state = await memory.get_conversation_state(session, conv)
    offer = state.get("update_offer") or {}
    if not data.get("offer_id") or offer.get("id") != data["offer_id"] or data.get("consent") is not True:
        return "This request is no longer active. Please ask your question again for a new follow-up option.", [], []
    if offer.get("saved"):
        return "Your question is already with the admissions team. No additional call was requested.", [], []
    profile = await memory.get_profile(session)
    name, phone = _contact(profile)
    card = _card(offer, profile)
    if card["phone_last4"] != data.get("phone_last4"):
        return "Your saved number has changed. Please review it before requesting a call.", [card], []
    name = name or names.storable(data.get("name"))
    phone = phone or tools.clean_phone(data.get("phone"))
    if len(name or "") < 2 or tools.is_placeholder_name(name) or not phone:
        return "Please check your name and 10-digit mobile number. Your request hasn’t been sent.", [card], []
    ctx = {"session_id": session, "conversation_id": conv, "profile": profile, "conv_state": state,
           "history": [], "lead_confirmed": True}
    result = await tools.save_question_callback(name, phone, offer["question"], ctx)
    if result.get("status") != "saved" or not result.get("reference"):
        return "I couldn’t save your request just now. Please try again.", [card], []
    await memory.update_conversation_state(session, conv, update_offer={"id": offer["id"], "saved": True})
    return ("Your question is with **SR University Admissions**. A counsellor will call you on the number "
            f"ending in **{phone[-4:]}** when the university has an update.", [],
            [{"name": "request_counsellor_callback", "status": "saved", "is_action": True}])
