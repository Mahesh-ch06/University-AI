"""Unresolved university questions. An offer is distinct from a confirmed callback."""
from __future__ import annotations

import re
from uuid import uuid4

from . import case_summary, followup_topics, memory, names, tools

CARD = "counsellor_update"
MISSING = "This information needs confirmation from SR University."
# Only a standalone request. Questions about callbacks, visits, cancellations and
# messages with further instructions still go through the conversation manager.
_DIRECT = re.compile(
    r"(?:(?:please|pls|can you|could you|can someone|could someone)\s+)*"
    r"(?:(?:can i |could i |i want to )?(?:get|request) (?:a counsell?or update|an update from (?:a |the )?counsell?or)|"
    r"(?:call|ring|phone) me(?: back)?|(?:i(?:'d like| want| need) |request )?(?:a )?call[ -]?back)"
    r"(?: please| pls)?[.!?]*", re.I)
# A request about a pending subject is an offer to submit that question.
# Never let the model attempt an action or ask for contact details in free text.
_PENDING_UPDATE = re.compile(
    r"(?:can i|could i|please) (?:get|request) (?:a counsell?or update|an update from a counsell?or) "
    r"(?:if|when|about|on) [^.!?@\n]{2,180} (?:is|are) (?:still )?(?:pending|unconfirmed)[.?!]*", re.I)
# Keep source commentary and unearned promises off the screen even when split across tokens.
HOLD = re.compile(r"\b(?:official|sources?|records|handbook|documents?|materials?|provided|"
                  r"evidence|context|knowledge|database|references?|available|information|website|"
                  r"please share|please provide|your email|your mobile|i have|i will|i['’](?:ve|ll|m)|"
                  r"unable|cannot|can['’]t|couldn['’]t|don['’]t|escalat\w*|forwarded|"
                  r"we['’](?:ve|ll|re)|we will|we are|our team|admissions|email|e-mail|we do|we don|"
                  r"callback|scheduled|you will|you['’]ll|counsell?or)\b", re.I)
_SOURCE = re.compile(r"\b(?:sources?|records?|materials?|documents?|documentation|handbook|database|"
                     r"knowledge base|references?|evidence|provided context|available information|provided information|"
                     r"passages?|retrieved (?:data|information)|official (?:data|information|pages?|website|site))\b", re.I)
_UNKNOWN = re.compile(
    r"\b(?:(?:cannot|can['’]t|couldn['’]t|could not|unable to|wasn['’]t able to) (?:currently |yet |still )?"
    r"(?:confirm|verify|find|locate)|(?:don['’]t|do not|doesn['’]t|does not|didn['’]t) "
    r"(?:currently |yet |explicitly |specifically )?(?:mention|specify|"
    r"have (?:a |an |any |that |the |this |those |current |exact |specific |confirmed |updated |latest |verified |mess |opening |sign-up )*"
    r"(?:information|data|details?|answer|updates?|response|figure|menu|timetable|schedule|dates?|timings?|hours|confirmation|list))|"
    r"(?:not|isn['’]t|aren['’]t) (?:yet |currently |explicitly |specifically |clearly |publicly )?"
    r"(?:confirmed|detailed|specified|documented|stated|mentioned|disclosed|verified|published|found)|"
    r"no (?:official |confirmed |verified |specific )?(?:information|details|data|update|source|confirmation)|"
    r"(?:information|details?|data|answer|figure|timings?|hours|schedule|dates?|policy|source|update) "
    r"(?:(?:is|are) )?(?:(?:not|isn['’]t|aren['’]t) (?:yet |currently )?(?:provided|available|listed)|unavailable|missing)|"
    r"(?:still )?(?:needs?|requires?|awaiting|pending|awaits?) (?:a |further |university |SR University )?confirmation|"
    r"(?:waiting for |awaiting )(?:the |an? )?(?:university|SR University|department) to confirm|"
    r"(?:have|has) (?:not|yet to) (?:yet )?(?:confirm|confirmed|announced|announce|released|release|published|publish)|"
    r"(?:hasn['’]t|haven['’]t) (?:yet )?(?:confirmed|released|announced|published|shared)|"
    r"(?:i|we) (?:still )?(?:don['’]t|do not) have (?:that|this|it) (?:right now|yet|at the moment)|"
    r"(?:details?|dates?|information|update) (?:is |are )?(?:still )?pending|"
    r"(?:inka |ippudu )?(?:confirm (?:avvaledu|kaledu)|vivaralu levu)|(?:jaankari|jankari|pata) nahi|"
    r"(?:still )?waiting for (?:an? |the )?(?:university )?(?:confirmation|update)|"
    r"(?:don['’]t|do not) (?:yet |currently )?know (?:the |which|if|when|whether)|"
    r"unconfirmed|nakki saangta yet nahi|"
    r"confirm (?:cheyyalenu|nahi|kaaledu)|samacharam ledu|maloom nahi)\b"
    r"|(?:जानकारी|पुष्टि).{0,38}नहीं|(?:సమాచారం|వివరాలు).{0,30}లేదు", re.I)
_FALSE_PROMISE = re.compile(
    r"\b(?:(?:we|i)(?:['’]ve|['’]ll|['’]m|['’]re| have| will| are| am)? (?:already )?(?:escalat(?:e|ed|ing)|forward(?:ed|ing)?|submit(?:ted|ting)?)"
    r"|(?:we|i|our team|admissions)(?:['’]ll| will| shall) (?:email|e-mail|call|notify|update|contact) you"
    r"|(?:we|i)(?:['’]ll| will) send you (?:an? )?(?:e-?mail|update)|"
    r"(?:your (?:question|query|request|enquiry) (?:is|was) (?:being )?(?:escalated|forwarded|submitted))"
    r"|(?:has|have|was) (?:already )?been (?:escalated|forwarded)|"
    r"(?:call[ -]?back|call) (?:is |was |has been )?(?:already )?(?:scheduled|booked|arranged|confirmed)|"
    r"(?:scheduled|arranged|booked) (?:a |your )?call[ -]?back|"
    r"(?:you['’]ll|you will) (?:soon )?(?:get|receive) (?:an? )?(?:update|e-?mail|call|callback)"
    r"(?! (?:with (?:a )?(?:link|code|verification)|containing|to verify|(?:after|once) (?:you |your |registration|payment)))|"
    r"(?:our |a |an |the )?(?:admissions? )?(?:team|counsell?ors?) will (?:call|reach out|email|contact|update|notify))\b", re.I)
_GENERIC = re.compile(
    r"\b(?:i|we) (?:still )?(?:can['’]t|cannot|couldn['’]t) (?:verify|confirm) "
    r"(?:that detail|this detail|this information|that information|this|it)(?: yet)?\.", re.I)
_EXCLUDE = re.compile(
    r"\b(?:don['’]t|do not|never|no) (?:want (?:a )?|need (?:a )?)?(?:call|callback|contact|updates?|counsell?or)"
    r"\b|\b(?:my password|my otp|reset my|cancel (?:the |my )?(?:callback|request))\b", re.I)


_CONTACT_ASK = re.compile(
    r"\b(?:share|provide|enter|send|give|type|leave|need|may i have|what is|what['’]s)\b"
    r"[^.!?\n]{0,70}\b(?:e-?mail|mobile|phone|your (?:full )?name|contact details)\b", re.I)
_SOURCE_GAP = re.compile(
    r"\b(?:lack[s]?|missing|unavailable|not (?:currently |yet )?(?:in|on|listed|available|provided|present|covered)|"
    r"(?:do not|does not|doesn['’]t|don['’]t) (?:explicitly |specifically |currently )?"
    r"(?:contain|list|cover|provide|state|include|say|show|address|confirm|indicate|give|have|offer)|"
    r"not enough|no mention|no reference|no details|silent on|insufficient|nothing (?:in|about)|"
    r"(?:mein|me|lo) (?:nahi|ledu|levu)|(?:nahi|ledu|levu) (?:hai|andi))\b", re.I)


# Preserve the actual question. A pending answer is not a submitted callback.
_CONFIRMATION = re.compile(
    r"(^|(?<=[.?!]) |\n|, but )(?:I|we) (?:still )?(?:can['’]t|cannot|couldn['’]t) (?:confirm|verify) "
    r"(?!your (?:identity|password|OTP|request|booking|payment)\b)(?=\S)", re.I)


def polish(text: str) -> str:
    """Remove source excuses first so a polished gap never exposes a missing source."""
    text = _clean_sources(text)

    def pending(match: re.Match) -> str:
        rest = text[match.end():match.end() + 48]
        if re.match(r"that (?:the|this|you|we|it|your|a)\b", rest, re.I):
            connector = ""
        elif re.match(r"(?:whether|who|when|where|how|which|if|what)\b", rest, re.I):
            connector = " on"
        else:
            connector = " about"
        subject = "we’re" if match[1] == ", but " else "We’re"
        return match[1] + subject + " awaiting confirmation from SR University" + connector + " "

    text = _CONFIRMATION.sub(pending, text)
    text = re.sub(r"(confirmation from SR University on (?:whether|which startups)) SR University ",
                  r"\1 it ", text)
    return re.sub(r"(awaiting confirmation from SR University[^!?\n]{0,180}?) yet(?=[.,])", r"\1", text)


def _clean_sources(text: str) -> str:
    """Only replace the missing-source sentence. Keep grounded details, links and tables."""
    text = _GENERIC.sub(MISSING, text or "")
    if not (_SOURCE.search(text) or _FALSE_PROMISE.search(text) or _CONTACT_ASK.search(text)):
        return text
    # Split at the source clause without changing paragraph or list formatting elsewhere.
    clauses = re.sub(r"(?:,?\s+but|;)\s+(?=(?:the |our )?(?:(?:official|available|provided) )*"
                     r"(?:source|document|record|information|handbook|website|reference|material|context))",
                     ". ", text, flags=re.I)
    parts = re.split(r"((?<=[.?!])\s+|\n+)", clauses)
    replace, asks = [], []
    for i in range(0, len(parts), 2):
        plain = re.sub(r"[*_]", "", parts[i])
        disclaimer = _SOURCE.search(plain) and (_UNKNOWN.search(plain) or _SOURCE_GAP.search(plain))
        if disclaimer or _FALSE_PROMISE.search(plain):
            replace.append(i)
        elif _CONTACT_ASK.search(plain):
            asks.append(i)
    if not replace and not (asks and needs_update(text)):
        return text
    # The form owns contact collection. A model request for email or a second
    # contact form should never accompany a missing-detail offer.
    remove = set(replace + asks)
    has_gap = any(needs_update(parts[i]) for i in range(0, len(parts), 2) if i not in remove)
    if replace and not has_gap:
        parts[replace[0]] = MISSING
        remove.remove(replace[0])
    for i in remove:
        parts[i] = ""
        if i:
            parts[i - 1] = ""
    return "".join(parts).strip() or MISSING


def _contact(profile: dict) -> tuple[str | None, str | None]:
    name = names.storable(profile.get("name"))
    if len(name or "") < 2 or tools.is_placeholder_name(name):
        name = None
    return name, tools.clean_phone(profile.get("phone"))


def _card(offer: dict, profile: dict) -> dict:
    name, phone = _contact(profile)
    return {"type": CARD, "offer_id": offer["id"],
            **({"requested": True} if offer.get("requested") else {}),
            **({"callback_only": True} if offer.get("callback_only") else {}),
            "missing": [k for k, v in (("name", name), ("phone", phone)) if not v],
            "phone_last4": phone[-4:] if phone else None}


def needs_update(text: str) -> bool:
    return MISSING in text or bool(_UNKNOWN.search(text.replace("**", "")))


async def direct_offer(message: str, session: str, conv, state: dict, profile: dict) -> dict | None:
    """A request for a call still needs explicit submission. Retain a pending university question."""
    text = " ".join(message.split())
    subject = _PENDING_UPDATE.fullmatch(text) and not _EXCLUDE.search(text)
    from . import details_forms
    if (state.get("pending_action") or state.get("confirm_lead")
            or details_forms.refuses_contact(text) or not (subject or _DIRECT.fullmatch(text))):
        return None
    previous = {} if subject else state.get("update_offer") or {}
    prior = case_summary._mask(text) if subject else previous.get("question")
    offer = {"id": uuid4().hex, "question": prior or "General admissions callback"}
    offer["topic"] = previous.get("topic") or followup_topics.classify(offer["question"])
    offer["requested"] = True
    if not prior or previous.get("callback_only"):
        offer["callback_only"] = True
    await memory.update_conversation_state(session, conv, update_offer=offer)
    return _card(offer, profile)


async def offer_for(done: dict, question: str, session: str, conv, *, unresolved=False) -> dict | None:
    answer = done.get("answer") or ""
    state = await memory.get_conversation_state(session, conv)
    previous = state.get("update_offer") or {}
    # The UI shows only the latest offer. Retire it on the next question, including topic switches.
    if previous:
        await memory.update_conversation_state(session, conv, update_offer=None)
    from . import details_forms
    if details_forms.refuses_contact(question):
        return None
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
    prior = "" if previous.get("callback_only") else previous.get("question", "")
    if (prior and question.casefold() != prior.casefold() and len(question.split()) <= 6
            and re.match(r"^(?:during |for (?:the year )?\d{4}\b|in \d{4}\b|and (?:for |during )|what about )",
                         question, re.I)):
        question = f"{prior[:390]} — {question[:105]}"
    topic = followup_topics.classify(question, state.get("active_topic"), answer)
    offer = {"id": uuid4().hex, "question": question, "topic": topic}
    await memory.update_conversation_state(session, conv, update_offer=offer)
    return {**_card(offer, profile), "gap_topic": topic}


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
           "history": [], "lead_confirmed": True, "followup_topic": offer.get("topic")}
    result = await tools.save_question_callback(name, phone, offer["question"], ctx)
    if result.get("status") != "saved" or not result.get("reference"):
        return "I couldn’t save your request just now. Please try again.", [card], []
    await memory.update_conversation_state(session, conv, update_offer={"id": offer["id"], "saved": True})
    if offer.get("callback_only"):
        message = ("**SR University Admissions** has received your request. "
                   f"A counsellor will call you on the number ending in **{phone[-4:]}**.")
    else:
        message = ("Your question is with **SR University Admissions**. A counsellor will call you on the number "
                   f"ending in **{phone[-4:]}** as soon as the university has an update.")
    return message, [], [{"name": "request_counsellor_callback", "status": "saved", "is_action": True}]
