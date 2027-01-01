"""Unresolved university questions. An offer is distinct from a confirmed callback."""
from __future__ import annotations

import hashlib
import logging
import re
import time
from uuid import uuid4

from . import case_summary, followup_topics, language_turn, memory, names, tools

log = logging.getLogger("sru_agent")

CARD = "counsellor_update"
OFFER_SECONDS = 2 * 3600     # an offer nobody answered is not valid for longer than this
QUIET_QUESTIONS = 5          # after "Not now", this many questions pass before a call is offered again
MISSING = "This information needs confirmation from SR University."
# Only a standalone request. Questions about callbacks, visits, cancellations and
# messages with further instructions still go through the conversation manager.
_DIRECT = re.compile(
    r"(?:(?:please|pls|can you|could you|can someone|could someone)\s+)*"
    r"(?:(?:can i |could i |i want to )?(?:get|request) (?:a counsell?or update|an update from (?:a |the )?counsell?or)|"
    r"(?:call|ring|phone) me(?: back)?|(?:i(?:'d like| want| need) |request )?(?:a |the )?call[ -]?back|"
    r"(?:i(?:'d like| want| need) |request |get )(?:a |the )?(?:phone )?call)"
    r"(?: please| pls)?[.!?]*", re.I)
# A request about a pending subject is an offer to submit that question.
# Never let the model attempt an action or ask for contact details in free text.
_PENDING_UPDATE = re.compile(
    r"(?:can i|could i|please) (?:get|request) (?:a counsell?or update|an update from a counsell?or) "
    r"(?:if|when|about|on) [^.!?@\n]{2,180} (?:is|are) (?:still )?(?:pending|unconfirmed)[.?!]*", re.I)
_CALL_ABOUT = re.compile(
    r"(?:(?:please|pls|can you|could you|can i|could i|i want to|i would like to|i['’]d like to)\s+)*"
    r"(?:(?:(?:request|arrange|get|have|book|schedule|want|need)\s+|i\s+(?:want|need)\s+|i['’]d\s+like\s+)(?:me\s+)?(?:a\s+|the\s+)?"
    r"(?:phone\s+)?call(?:[ -]?back)?(?:\s+from\s+(?:a\s+|the\s+|your\s+)?(?:counsell?or|university|admissions(?:\s+team)?|sru))?|"
    r"(?:call|ring|phone)\s+me(?:\s+back)?)\s+"
    r"(?:about|regarding|on|to\s+(?:discuss|know\s+about))\s+(?P<subject>[^@\n]{3,300})", re.I)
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
_ABOUT_A_CALL = re.compile(r"\bcall\s?back\b|\bcounsell?or update\b", re.I)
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


def polish(text: str, question: str = "", *, single: bool = False) -> str:
    """Remove source excuses first so a polished gap never exposes a missing source.

    question: what the student asked; it names a gap that the reply leaves nameless. single: it is one question, so a
    nameless gap under a complete answer says nothing and goes."""
    text = _clean_sources(text)
    if question and MISSING in text:
        text = _named_gap(text, question, single=single)

    # Honest wording (decision D1): say plainly that the university has not confirmed the detail.
    # "Awaiting confirmation" would imply a question was sent to the university, which it was not.
    text = _CONFIRMATION.sub(lambda match: match[1] + "SR University hasn’t confirmed ", text)
    return re.sub(r"(SR University hasn’t confirmed (?:whether|if|which startups)) SR University ", r"\1 it ", text)


_LEAD = re.compile(r"\s*(?:>\s*)?(?:(?:[-*•]|\d{1,2}[.)])\s+)?")
_NOT_MENTIONED = re.compile(
    r"\b(?:do|does|did)(?: not|n['’]t) (?:explicitly |specifically |currently |yet )*"
    r"(?:mention|specify|state|list|include|cover|provide|give|contain|confirm|indicate|address|show|say)\s+(?P<what>[^.!?\n]{3,140})", re.I)
_ABOUT_IT = re.compile(r"^(?:any |an? |the |more |further )?(?:specific |exact |explicit |detailed |official )*"
                       r"(?:information|details?|data|mention|references?|update)\s+(?:about|on|of|regarding|for|concerning)\s+", re.I)
_THEIRS = {"i": "you", "we": "you", "me": "you", "us": "you", "my": "your", "our": "your", "myself": "yourself", "am": "are"}


def _named(sentence: str) -> str:
    """"The passages do not mention pets" as what the university has not confirmed: pets."""
    found = _NOT_MENTIONED.search(re.sub(r"[*_]", "", sentence))
    what = found["what"].strip(" ,;:") if found else ""
    if not what or _SOURCE.search(what) or re.match(r"(?:it|this|that|them|these|those|so)\b(?!\s+\w+\s+\w)", what, re.I):
        return MISSING
    about = _ABOUT_IT.sub("", what)
    a_detail = any(words.search(what) for words in _DETAIL.values())
    if about == what and (a_detail or re.match(r"(?:whether|if|how|when|where|what|which|who|the|its|your|any|an?)\b", what, re.I)):
        return f"SR University hasn’t confirmed {what}."
    return f"SR University hasn’t confirmed anything about {about}."


_DOES = re.compile(
    r"(?:and |but |so |then )?(?:do|does)\s+(?P<who>(?!(?:i|we|you|it|they|this|that|he|she)\b)[\w&.'’-]+(?:\s+[\w&.'’-]+){0,3}?)\s+"
    r"(?P<verb>come|visit|recruit|hire|offer|have|accept|allow|provide|give|include|cover|need|require|support|run|open|close|start|"
    r"end|work|help|charge|count|matter|teach|conduct|take|issue|pay)\b(?P<rest>[^?.!,\n]{0,80})\??", re.I)
_SRU = re.compile(r"(?:the\s+)?(?:sru|sr\s+university|university|college)", re.I)


def _asked_does(q: str) -> str | None:
    """"Does Google come for placements?" as "whether Google comes for placements"."""
    m = _DOES.fullmatch(q)
    if not m or len(q.split()) > 14:
        return None
    who, verb = m["who"], m["verb"].lower()
    if q.lower().split("do", 1)[1].startswith("es"):
        verb = {"have": "has"}.get(verb) or verb + ("es" if re.search(r"(?:ch|sh|ss|o)$", verb) else "s")
    who = "it" if _SRU.fullmatch(who) else who
    return f"whether {who} {verb}{' '.join(('', *(_THEIRS.get(w.lower(), w) for w in m['rest'].split())))}"


def _asked_whether(question: str) -> str | None:
    """"Can I do an internship abroad?" as "whether you can do an internship abroad"."""
    q = " ".join((question or "").split())
    if does := _asked_does(q):
        return does
    m = re.fullmatch(r"(?:and |but |so |then )?(?P<aux>can|could|may|should|must|will|do|is|are)\s+(?P<who>i|we|there|students?|parents?|"
                     r"(?:my|our)\s+\w+)\s+(?P<rest>[^?.!\n]{3,90})\??", q, re.I)
    if not m or len(q.split()) > 14:
        return None
    turned = " ".join(_THEIRS.get(w.lower(), w) for w in f"{m['who']} | {m['rest']}".split())
    who, rest = (part.strip() for part in turned.split("|", 1))
    aux = m["aux"].lower()
    if aux == "do" and who.split()[0] not in ("you", "students", "parents"):
        return None
    return f"whether {who.lower()} {rest}" if aux == "do" else f"whether {who.lower()} {aux} {rest}"


_WH = r"(?P<wh>when|where|how(?:\s+(?:many|much|long|often|far)(?:\s+\w+)?)?|(?:which|what)\s+\w+)"
_ASKED_WH = re.compile(rf"(?:and |but |so |then )?{_WH}\s+(?:do|(?P<aux>can|could|will|should|must|may))\s+"
                       r"(?P<who>i|we|(?:the\s+|my\s+|our\s+)?[a-z]+s|(?:my|our)\s+\w+)\s+(?P<rest>[^?.!,\n]{2,80})\??", re.I)
_ASKED_THE = re.compile(r"(?:and |but |so |then )?(?P<wh>what|which|when|where|who)\s+(?P<be>is|are)\s+(?P<rest>the\s+[^?.!,\n]{3,70})\??", re.I)
_ASKS = re.compile(r"\?|\b(?:who|what|when|where|which|why|how|is|are|do|does|did|can|could|will|would|should|tell|give|show|explain|share|"
                   r"list|need|want|compare|about|details?)\b", re.I)


def _asked_what(question: str) -> str | None:
    """"When do admissions start?" as "when admissions start", "What is the last date?" as "the last date"."""
    q = " ".join((question or "").split())
    if len(q.split()) > 14:
        return None
    theirs = lambda words: " ".join(_THEIRS.get(w.lower(), w) for w in words.split())  # noqa: E731
    if m := _ASKED_WH.fullmatch(q):
        return " ".join(filter(None, (m["wh"].lower(), theirs(m["who"]).lower(), (m["aux"] or "").lower(), theirs(m["rest"]))))
    if m := _ASKED_THE.fullmatch(q):
        rest = theirs(m["rest"][0].lower() + m["rest"][1:])
        return rest if m["wh"].lower() in ("what", "which") else f"{m['wh'].lower()} {rest} {m['be'].lower()}"
    return None


def _named_gap(text: str, question: str, *, single: bool) -> str:
    from .fee_access import says_something
    asks = bool(_ASKS.search(question))
    rest = text.replace(MISSING, "")
    if (single or not asks) and says_something(re.sub(r"[^.!?\n]*\b(?:contact|confirm|verify|check|ask|call)\b[^!?\n]*", "", rest)):
        lines = text.split("\n")
        kept = [ln.replace(MISSING, "") if MISSING in ln else ln for ln in lines]
        kept = [_unhooked(ln.rstrip(), was) if ln != was else ln for ln, was in zip(kept, lines)
                if ln == was or _LEAD.sub("", ln, count=1).strip()]
        return "\n".join(kept).strip()
    whether = _asked_whether(question) or (_asked_what(question) if single else None)
    return text.replace(MISSING, f"SR University hasn’t confirmed {whether}.", 1) if whether else text


def _unhooked(line: str, was: str) -> str:
    """The sentence after a removed gap does not open with the "However," that answered it."""
    if not _LEAD.sub("", was, count=1).startswith(MISSING):
        return line
    lead = _LEAD.match(line)[0]
    said = re.sub(r"^(?:however|but|nevertheless|that said|still|instead)\b,?\s+", "", line[len(lead):], flags=re.I)
    return lead + said[:1].upper() + said[1:]


def name_missing(text: str, question: str) -> str:
    """The last step of a reply: the bare gap sentence becomes one that says what is missing and who can confirm it."""
    from . import standing
    line, _ = standing.missing(question)
    return text.replace(MISSING, line, 1).replace(MISSING, "").strip()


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
        # In its place in the layout: a note stays a note, a list item an item.
        parts[replace[0]] = _LEAD.match(parts[replace[0]])[0].lstrip("\n") + _named(parts[replace[0]])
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


def _seal(offer_id: str, phone: str | None, applicant) -> str:
    """Ties an offer to the exact number and applicant it was reviewed with. The last four digits are not enough:
    two numbers can share them. It stays on the server."""
    return hashlib.sha256(f"{offer_id}|{phone or ''}|{applicant or 'self'}".encode()).hexdigest()


def _card(offer: dict, profile: dict, *, review: bool = False) -> dict:
    """What the page shows: the exact question, the masked number and only the details that are still missing."""
    name, phone = _contact(profile)
    return {"type": CARD, "offer_id": offer["id"],
            **({"requested": True} if offer.get("requested") else {}),
            **({"callback_only": True} if offer.get("callback_only") else {"question": offer.get("shown") or offer["question"]}),
            **({"review": True} if review or offer.get("requested") else {}),
            "missing": [k for k, v in (("name", name), ("phone", phone)) if not v],
            "phone_last4": phone[-4:] if phone else None}


async def _issue(session: str, conv, state: dict, profile: dict, *, silent: bool = False, **offer) -> dict:
    """Keep one offer for this chat, bound to the question, the contact and the applicant as they are now.
    silent: nothing is shown. The question is only kept for a student who then asks for a call themselves."""
    offer = {"id": uuid4().hex, **{k: v for k, v in offer.items() if v}}
    offer["seal"] = _seal(offer["id"], _contact(profile)[1], state.get("active_applicant"))
    offer["until"] = int(time.time()) + OFFER_SECONDS
    kept, gone = ("declined_offer", "update_offer") if silent else ("update_offer", "declined_offer")
    await memory.update_conversation_state(session, conv, **{kept: offer, gone: None})
    return offer


def _live(offer: dict) -> bool:
    return bool(offer.get("id")) and not offer.get("saved") and time.time() < (offer.get("until") or float("inf"))


def _redact(text: str) -> str:
    """The student's own words without a phone number or an email address."""
    return " ".join(re.sub(r"\S+@\S+", "[email]", case_summary._mask(text or "")).split())


def needs_update(text: str) -> bool:
    return MISSING in text or bool(_UNKNOWN.search(text.replace("**", "")))


# What a missing detail is about. "Is there a laundry?" answered with "Yes, in the hostel. SR University hasn’t confirmed
# its schedule or prices" is answered: nobody asked about a schedule or a price.
_DETAIL = {
    "time": re.compile(r"\b(?:schedules?|timings?|hours?|times?|when|open\w*|clos\w*|dates?|days?|daily|sunday|saturday|weekends?|deadline)\b", re.I),
    "price": re.compile(r"\b(?:pric\w*|costs?|fees?|charges?|rates?|how much|amounts?|free|paid|pay)\b", re.I),
    "place": re.compile(r"\b(?:locations?|where|exact block|buildings?|floors?|address|near)\b", re.I),
    "provider": re.compile(r"\b(?:vendors?|brands?|operators?|providers?|who runs)\b", re.I),
}


def only_unasked_details(question: str, answer: str) -> bool:
    """The question itself is answered, and what is missing is another detail that the reply brought up by itself."""
    sentences = [s for s in re.split(r"(?<=[.!?])\s+|\n+", (answer or "").replace("**", "")) if s.strip()]
    gaps = [s for s in sentences if needs_update(s)]
    told = [s for s in sentences if s not in gaps and not s.rstrip().endswith("?") and len(s.split()) >= 5]
    about = {name for name, words in _DETAIL.items() for s in gaps if words.search(s)}
    return bool(gaps and told and about) and not any(_DETAIL[name].search(question or "") for name in about)


_FRAGMENT = re.compile(r"^(?:and |but |i mean|i meant|just |only |(?:what|how) about )|^\S+(?: \S+){0,2}[?.! ]*$", re.I)
_MISSING = re.compile(r"hasn[’']t confirmed (?:the|an?) ((?:[^.!?\n]|\.(?=\S))*?\b(?:salary|package|rate|number|price|timings?|hours)\b"
                      r"(?:[^.!?\n]|\.(?=\S))*)[.!?]", re.I)


def complete_question(question: str, answer: str) -> str | None:
    """"What about the median?" as the question that staff can answer on its own, from what the reply says is missing."""
    missing = _MISSING.search((answer or "").replace("**", "")) if _FRAGMENT.search(question.strip()) else None
    return f"What is the {missing[1]}?" if missing else None


def subject_of_request(message: str) -> str | None:
    """"Request a call about today’s canteen menu": what the call is about. None for anything else."""
    found = _CALL_ABOUT.fullmatch(" ".join((message or "").split()))
    if not found or _EXCLUDE.search(message):
        return None
    subject = found["subject"].strip(" .?!")
    # "Call me about fees" is first a question that Buddy can answer itself, on the usual way to the fee.
    return None if re.match(r"(?:call|ring|phone)\b", message.strip(), re.I) and re.fullmatch(
        r"(?:the |my )?(?:fees?|scholarships?)(?: (?:details|structure))?", subject, re.I) else subject


async def direct_offer(message: str, session: str, conv, state: dict, profile: dict) -> dict | None:
    """A request for a call still needs explicit submission. Retain a pending university question."""
    text = " ".join(message.split())
    about = subject_of_request(text)
    subject = about or _PENDING_UPDATE.fullmatch(text) and not _EXCLUDE.search(text)
    from . import details_forms
    if (state.get("pending_action") or state.get("confirm_lead")
            or details_forms.refuses_contact(text) or not (subject or _DIRECT.fullmatch(text))):
        return None
    # Their last open question, also when they said "Not now" to the offer and have changed their mind
    previous = {} if subject else state.get("update_offer") or state.get("declined_offer") or {}
    if not _live(previous):
        previous = {}
    prior = _redact(about or text)[:500] if subject else previous.get("question")
    question = prior or "General admissions callback"
    if profile.get("no_calls"):                       # they changed their mind and asked for a call themselves
        profile = await memory.update_profile(session, no_calls=False)
    offer = await _issue(session, conv, state, profile, question=question, shown=previous.get("shown"),
                         detail=previous.get("detail"), context=previous.get("context"),
                         topic=previous.get("topic") or followup_topics.classify(question), requested=True,
                         callback_only=not prior or previous.get("callback_only"))
    return _card(offer, profile)


async def offer_for(done: dict, question: str, session: str, conv, *, unresolved: bool | str = False,
                    requested: bool = False) -> dict | None:
    """The optional counsellor check under an answer that left something open, or None.
    An everyday detail (food, laundry, the gym) brings no offer of its own: followup_topics.EVERYDAY.

    unresolved: the reply left a detail open. As text, it is that detail as one complete question.
    requested: the student asked for the call themselves, so a recent "Not now" does not hold it back.
    done gets the topic of the open question (_gap_topic) and whether an offer was really shown (_offer_shown): a
    question without an answer, an offer and a request are counted apart."""
    answer = done.get("answer") or ""
    state = await memory.get_conversation_state(session, conv)
    previous, quiet = state.get("update_offer") or {}, int(state.get("offers_quiet") or 0)
    # The UI shows only the latest offer. Retire it on the next question, including topic switches.
    changes = {**{key: None for key in ("update_offer", "declined_offer") if state.get(key)},
               **({"offers_quiet": quiet - 1} if quiet else {})}
    if changes:
        await memory.update_conversation_state(session, conv, **changes)
    from . import details_forms
    if details_forms.refuses_contact(question):
        return None
    if not (unresolved or needs_update(answer)) or _EXCLUDE.search(question):
        return None
    if not (unresolved or requested) and only_unasked_details(question, answer):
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
    asked = question = _redact(question)[:500]
    if not question:
        return None
    # A short refinement of the immediately preceding unresolved question needs its subject.
    prior = "" if previous.get("callback_only") else previous.get("question", "")
    if (prior and question.casefold() != prior.casefold() and len(question.split()) <= 6
            and re.match(r"^(?:during |for (?:the year )?\d{4}\b|in \d{4}\b|and (?:for |during )|what about )",
                         question, re.I)):
        question = f"{prior[:390]} — {question[:105]}"
    detail = unresolved if isinstance(unresolved, str) else complete_question(question, answer)
    topic = followup_topics.classify(detail or question, None if detail else state.get("active_topic"), answer)
    short = len(asked.split()) <= 6
    if topic == followup_topics.OTHER and (said := followup_topics.classify(answer)) in followup_topics.EVERYDAY and (
            short or said == followup_topics.BUDDY):       # "Which students exactly? Tell me their names"
        topic = said                                   # "How do I join it?" is about the club the answer names
    done["_gap_topic"], done["_offer_shown"] = topic, False
    if not requested and (quiet or profile.get("no_calls")):
        return None
    turn = language_turn.current()
    silent = topic in followup_topics.EVERYDAY and not requested and not _ABOUT_A_CALL.search(question)
    offer = await _issue(
        session, conv, state, profile, silent=silent, question=asked if detail else question, detail=detail, topic=topic, requested=requested,
        # the question as the student should check it: the complete one, or their own words in their own language
        shown=detail if detail and (turn is None or turn.is_english or len(asked.split()) < 3) else None,
        context=await _said_before(session, conv, asked) if short else None)
    done["_offer_shown"] = not silent
    return None if silent else _card(offer, profile)


async def _said_before(session: str, conv, asked: str) -> str | None:
    """The student's message before a short one, so staff can read "What about Sunday?" without the whole chat."""
    said = [_redact(h.get("text")) for h in await memory.get_history(session, conv) if h.get("role") == "user"]
    while said and asked.casefold() in said[-1].casefold():         # this question itself, or "a call about" it
        said.pop()
    return said[-1][:300] if said else None


async def decline(session: str, conv, offer_id: str | None = None) -> None:
    """"Not now": the offer is gone, on every screen and after a reload, and the next few questions bring no new one."""
    state = await memory.get_conversation_state(session, conv)
    offer = state.get("update_offer") or {}
    if offer.get("saved") or offer_id and offer_id in (state.get("update_receipts") or []):
        return                             # already sent: only "please do not call me" withdraws a request
    # The offer closes. Its question stays until the next one, for a student who then asks for the call after all.
    gone = {"update_offer": None, "declined_offer": offer} if offer and (not offer_id or offer.get("id") == offer_id) else {}
    from . import interaction
    await memory.update_conversation_state(
        session, conv, offers_quiet=QUIET_QUESTIONS,
        name_waits_until=int(state.get("meaningful_count") or 0) + interaction.QUIET_AFTER_NO, **gone)


async def review(session: str, conv) -> dict | None:
    """A typed "yes" opens the open offer for review. It never sends it."""
    state = await memory.get_conversation_state(session, conv)
    offer = state.get("update_offer") or {}
    return _card(offer, await memory.get_profile(session), review=True) if _live(offer) else None


async def still_open(session: str, conv, cards: list[dict]) -> list[dict]:
    """The cards of a saved message, for a chat that is opened again: an offer that was declined, sent or replaced, or
    that has expired, is left out, and an open one shows the details as they are now."""
    if not any(c.get("type") == CARD for c in cards if isinstance(c, dict)):
        return cards
    offer = (await memory.get_conversation_state(session, conv)).get("update_offer") or {}
    current = _card(offer, await memory.get_profile(session)) if _live(offer) else {}
    return [{**current, **({"review": True} if c.get("review") else {})} if c.get("type") == CARD else c for c in cards
            if c.get("type") != CARD or c.get("offer_id") == current.get("offer_id")]


async def withdraw(session: str, conv, profile: dict) -> str:
    """"Please do not call me": no more offers, and any request that is still open is withdrawn. Returns none, done or
    failed. The saved number stays, because it opened the student's own fee details and they did not take that back."""
    await memory.update_conversation_state(session, conv, update_offer=None, declined_offer=None,
                                           offers_quiet=QUIET_QUESTIONS)
    result = await tools.tool_cancel_contact_request({"reason": "Student asked not to be called"},
                                                     {"session_id": session, "profile": profile})
    await memory.update_profile(session, no_calls=True)
    return {"nothing_to_cancel": "none", "cancelled": "done"}.get(result.get("status"), "failed")


ALREADY = "Your question is already with the admissions team. No additional call was requested."


async def submit(data: dict, session: str, conv) -> tuple[str, list, list]:
    """Only a deliberate form submission can create this request, never a model turn or a bare 'yes'."""
    state = await memory.get_conversation_state(session, conv)
    offer, wanted = state.get("update_offer") or {}, data.get("offer_id")
    receipts = state.get("update_receipts") or []
    if wanted and wanted in receipts:                    # sent twice, or the first answer never arrived
        return ALREADY, [], []
    profile = await memory.get_profile(session)
    if not wanted or offer.get("id") != wanted or data.get("consent") is not True or not _live(offer):
        # Consent for one question is never used for another one. The newer offer, if any, is shown for its own review.
        current = [_card(offer, profile)] if _live(offer) else []
        return ("That request is no longer active, so nothing was sent. "
                + ("This is the question you can send now." if current else "Please ask your question again if you would still like a call.")), current, []
    saved_name, saved_phone = _contact(profile)
    if offer.get("seal") and offer["seal"] != _seal(offer["id"], saved_phone, state.get("active_applicant")):
        keep = {k: v for k, v in offer.items() if k not in ("id", "seal", "until")}
        fresh = await _issue(session, conv, state, profile, **keep)
        return ("Your saved details have changed, so nothing was sent. Please check them before you confirm.",
                [_card(fresh, profile, review=True)], [])
    card = _card(offer, profile, review=True)
    if card["phone_last4"] != data.get("phone_last4"):
        return "Your saved number has changed. Please review it before requesting a call.", [card], []
    typed_name, typed_phone = names.storable(data.get("name")), tools.clean_phone(data.get("phone"))
    if data.get("phone") and not typed_phone:            # an unclear number is never replaced by the saved one
        return "Please check your 10-digit mobile number. Your request hasn’t been sent.", [card], []
    name, phone = typed_name or saved_name, typed_phone or saved_phone
    if len(name or "") < 2 or tools.is_placeholder_name(name) or not phone:
        return "Please check your name and 10-digit mobile number. Your request hasn’t been sent.", [card], []
    turn = language_turn.current()
    ctx = {"session_id": session, "conversation_id": conv, "profile": profile, "conv_state": state,
           "history": [], "lead_confirmed": True, "followup_topic": offer.get("topic"),
           "followup": {"offer_id": offer["id"], "detail": offer.get("detail"), "context": offer.get("context"),
                        "language": turn.language if turn else None}}
    try:
        result = await tools.save_question_callback(name, phone, offer["question"], ctx)
    except Exception:
        log.exception("callback request not confirmed")
        result = {}
    if result.get("status") != "saved" or not result.get("reference"):
        return "I couldn’t save your request, so nothing was sent. Your details are still here. Please try again.", [card], []
    await memory.update_conversation_state(session, conv, update_offer={"id": offer["id"], "saved": True},
                                           update_receipts=[*receipts, offer["id"]][-10:])
    if profile.get("no_calls"):
        await memory.update_profile(session, no_calls=False)
    if offer.get("callback_only"):
        message = ("**SR University Admissions** has received your request. "
                   f"A counsellor will call you on the number ending in **{phone[-4:]}**.")
    else:
        message = ("Your question is with **SR University Admissions**. A counsellor will call you on the number "
                   f"ending in **{phone[-4:]}** as soon as the university has an update.")
    return message, [], [{"name": "request_counsellor_callback", "status": "saved", "is_action": True}]
