"""What Buddy says about a student's own application at SR University and its fee (docs/126).

services/application_payment.py has the facts, as the university's CRM reported them. Here they become a normal chat reply:
the receipt, or how far the payment is. The words are reviewed lines (knowledge_base/application_fee.json), so that no
model writes an amount or a payment reference. A detail that was not reported is left out.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from . import config, conversation, fees, wording

BOOK = "application_fee"
IST = timezone(timedelta(hours=5, minutes=30))
# The page shows "Continue my application" under a reply that carries this (frontend/src/utils/messageActions.ts).
BUTTON = {"type": "application", "data": {}}


@dataclass(frozen=True)
class Application:
    """One registration and the latest report about its fee."""
    number: str | None
    course: str
    connected: bool                     # the CRM reports payments to SRU Buddy at all
    status: str | None = None           # "paid", "failed", "cancelled", "pending" or nothing reported
    amount: Decimal | None = None
    reference: str | None = None
    method: str | None = None
    paid_at: datetime | None = None
    mailed_to: str | None = None        # where the receipt really went

    def receipt(self) -> list[tuple[str, str]]:
        """(what it is, its value) for everything the CRM reported, in the order of a receipt."""
        rows = (("number", self.number), ("programme", self.course), ("amount", self.amount and rupees(self.amount)),
                ("reference", self.reference), ("method", self.method), ("date", self.paid_at and when(self.paid_at)))
        return [(key, value) for key, value in rows if value]


def rupees(amount: Decimal) -> str:
    whole, paise = divmod(amount, 1)
    return fees.inr(whole) + (f".{int(paise * 100):02d}" if paise else "")


def when(moment: datetime) -> str:
    """In Indian time. Midnight stands for a report that named the day only."""
    local = moment.astimezone(IST)
    day = f"{local.day} {local:%B %Y}"
    if (local.hour, local.minute, local.second) == (0, 0, 0):
        return day
    return f"{day}, {local.hour % 12 or 12}:{local:%M %p}"


def masked(email: str) -> str:
    """Enough for the student to notice a wrong address."""
    user, _, domain = email.partition("@")
    return f"{user[:2 if len(user) > 3 else 1]}•••@{domain}"


def reply(own: Application, *, name: str | None = None, asked: bool = False) -> tuple[str, bool]:
    """(the reply, whether it is in the student's language already). asked: it answers a question. Otherwise Buddy
    speaks up by itself, and `name` opens the message."""
    native: list[bool] = []

    def line(key: str, **values) -> str:
        text, known = wording.line(key, book=BOOK, **values)
        native.append(known)
        return text

    phone = {"phone": config.ADMISSIONS_PHONE}
    saved = [line("saved", number=own.number)] if own.number else []
    if own.status == "paid":
        mailed = [line("mailed", email=masked(own.mailed_to))] if own.mailed_to else []
        paragraphs = [[line("receipt" if asked else "paid")],
                      ["\n".join(f"- **{line(key)}:** {value}" for key, value in own.receipt())],
                      [*mailed, line("official")], [] if asked else [line("paid_next")]]
    elif own.status in ("failed", "cancelled"):
        paragraphs = [[line(own.status), *saved], [line(f"{own.status}_next", **phone)]]
    elif own.connected:
        paragraphs = [[line("pending"), *saved], [line("pending_next", **phone)]]
    else:
        paragraphs = [[line("elsewhere_asked"), *saved] if asked else [*saved, line("elsewhere")], [line("elsewhere_next")]]
    text = "\n\n".join(" ".join(sentences) for sentences in paragraphs if sentences)
    if name:
        text = f"{name}, {text[:1].lower()}{text[1:]}"
    return text, all(native)


def note(own: Application) -> str:
    """The same facts for the model, for every question this module does not answer. No amounts: the receipt is ours."""
    state = {
        "paid": "SR University has confirmed the payment of their application fee: never ask them to pay it again",
        "failed": "their last payment of the application fee failed, so it is still unpaid",
        "cancelled": "their payment of the application fee was cancelled, so it is still unpaid",
    }.get(own.status or "") or (
        "SR University has not confirmed their application fee yet: never say it is paid, and never say it is not"
        if own.connected else
        "whether they have paid the application fee can only be seen on SR University's application page: never guess it")
    number = f" (application number {own.number})" if own.number else ""
    return (f"- This student has registered with SR University from this chat for {own.course}{number}; {state}. They pay "
            f"and complete the application with the \"Continue my application\" button. Asked for the receipt or the "
            f"payment status, say they can type \"payment status\"")


# ---- questions about the student's own payment -------------------------------------------------------------------
# Asked only in a chat with a registration. Anything unclear goes to the model, which has the note above.
_NEAR = r"\W+(?:\w+\W+){0,4}?"
_STATE = (r"(?:status|done|complet\w*|success\w*|receiv\w*|confirm\w*|pending|fail\w*|cancel\w*|through|process\w*|verif\w*|"
          r"reflect\w*|updated?|stuck|declined|deducted|debited|problem|issue|error|"
          r"a[yi]+n[dt]h?[aiu]\w*|aipo\w+|ayipo\w+|avv?a?ledu|avvale|kaa?ledu|chesa\w*|chese\w*|andind\w+|enti|"
          r"ho\W?ga?y[aie]\w*|ho\W?chuk\w+|hua|hui|huwa|kar\W?d[iy]\w*|kiya|mila|mil\W?ga?y\w*)")
_OWN = re.compile("|".join((
    rf"\b(?:payment|transaction)s?\b{_NEAR}{_STATE}\b",
    rf"\b{_STATE}\b{_NEAR}(?:payment|transaction)\b",
    r"\b(?:check|track|see|show|know)\b\W+(?:\w+\W+){0,2}?my\W+(?:\w+\W+)?payment\b",
    r"\b(?:i|we|my\W+(?:father|mother|dad|mom|parents?|uncle|husband|wife))\W+(?:(?:ve|have|has|had|already|just|now)\W+)*paid\b",
    r"^\W*(?:already\W+)?paid\b.{0,30}$",
    r"\b(?:application|registration)\W+fees?\W+(?:\w+\W+){0,3}?(?:paid|done|receiv\w*|confirm\w*|status|pending|complet\w*)\b",
    r"\b(?:receipt|invoice)\b",
    r"\b(?:application|registration)\W+(?:number|no|id|status)\b|\bstatus\W+of\W+(?:my|the)\W+(?:application|registration)\b",
    r"\b(?:money|amount|rupees|dabb?ulu|paise|paisa)\W+(?:\w+\W+){0,4}?(?:debited|deducted|cut|gone|kat\W?ga?y\w+)\b",
    r"\b(?:pay|fees?)\W+(?:\w+\W+){0,2}?(?:chesa(?:nu|mu|m)?|chesesa\w*|katta(?:nu|mu|m)|kattesa\w*|"
    r"kar\W?diya|kar\W?di|kar\W?chuk\w+|bhar\W?d[iy]\w*|jama\W+(?:kar|ho)\W+\w+)\b",
    r"(?:పేమెంట్|చెల్లింపు|లావాదేవీ)\S*\s+(?:\S+\s+){0,3}?(?:అయ|పూర్త|కాలేదు|అవ్వలేదు|అవలేదు|చేశా|చేసా|అందింద|విఫల|రద్ద|"
    r"ఫెయిల్|క్యాన్స|పెండింగ్|స్టేటస్|స్థితి|నిర్ధార|కన్ఫర్మ్)",
    r"ఫీజు\S*\s+(?:\S+\s+){0,3}?(?:కట్టా(?:ను|ము|ం)|కట్టేశా|చెల్లించా(?:ను|ము)|చెల్లించేశా)",
    r"డబ్బు\S*\s+(?:\S+\s+){0,3}?(?:కట్|పోయా|డెబిట్)|రసీదు|రిసీట్|రిసీప్ట్|ఇన్వాయిస్|అప్లికేషన్\s+(?:నంబర్|నెంబర్|స్టేటస్|స్థితి)",
    r"(?:पेमेंट|पेमेन्ट|भुगतान|ट्रांज़?ै?े?क्शन)\s+(?:\S+\s+){0,3}?(?:हो\s?ग|हो\s?चुक|हुआ|हुई|कर\s?दिया|कर\s?दी|कर\s?चुक|मिला|मिल\s?ग|स्टेटस|"
    r"स्थिति|पेंडिंग|फेल|असफल|सफल|रद्द|कैंस|कन्फर्म)",
    r"(?:फीस|फ़ीस|पैसे|पैसा)\s+(?:\S+\s+){0,3}?(?:जमा\s+कर\s+दी|जमा\s+हो|भर\s+दी|भर\s+दिया|दे\s+दी|दे\s+दिया|कट\s+ग)|रसीद|इनवॉ[इय]स|"
    r"(?:एप्लीकेशन|एप्लिकेशन|आवेदन)\s+(?:नंबर|नम्बर|संख्या|स्टेटस|की\s+स्थिति|स्थिति)",
)), re.I)
# Other money, other people, what something costs, and how or when to pay.
_NOT_THIS = re.compile("|".join((
    r"\b(?:tuition|hostel|mess|food|canteen|bus|transport|exams?|sem(?:ester)?s?|college|admissions?|seat|library|caution|"
    r"deposit|refund\w*|scholarships?|concessions?|loans?|emi|instal\w*|placements?|packages?|salary|stipend|ctc|lpa|"
    r"internships?|documents?|certificates?|friends?|cousin|brother|sister|how\W+much|deadline|last\W+date|kitni|kitna|entha)\b",
    r"\b(?:how|where|when|which|can|should|must|need|ela|ekkada|kaise|kahan)\b[^.?!]{0,30}\bpay\b(?!\W+(?:chesa|kar\W?di))|\bbe\W+paid\b",
    r"హాస్టల్|ట్యూషన్|బస్సు|మెస్|రీఫండ్|స్కాలర్|లోన్|సెమిస్టర్|ఎంత|ఎలా",
    r"हॉस्टल|ट्यूशन|बस|मेस|रिफंड|स्कॉलर|लोन|सेमेस्टर|किस्त|कितन|कैसे",
)), re.I)


def asks(message: str) -> bool:
    """"Is my payment done?", "I have paid", "send my receipt", "what is my application number?" """
    message = message or ""
    return bool(len(message) <= 200 and _OWN.search(message) and not _NOT_THIS.search(message)
                and len(conversation.parts(message)) == 1)
