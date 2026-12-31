"""What SR University's CRM reports about an application fee, and what the chat gets of it (docs/126)."""

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.chat import MessageResponse

logger = logging.getLogger(__name__)

PaymentStatus = Literal["pending", "failed", "cancelled", "paid"]
IST = timezone(timedelta(hours=5, minutes=30))

# The names a CRM or a payment gateway gives these fields, without spaces and signs; the first one found counts.
# "application_fee" is not among them: with a discount it is not what the student paid.
_FIELDS = {
    "payment_status": ("paymentstatus", "applicationfeestatus", "applicationpaymentstatus", "feestatus",
                       "transactionstatus", "txnstatus"),
    "status": ("status",),
    "payment_reference": ("paymentreference", "transactionid", "txnid", "paymentid", "easepayid", "transactionnumber",
                          "transactionno", "bankreference", "bankrefnum"),
    "amount": ("amountpaid", "paidamount", "paymentamount", "transactionamount", "txnamount", "amount"),
    "payment_method": ("paymentmethod", "paymentmode", "modeofpayment"),
    "paid_at": ("paidat", "paidon", "paymentdatetime", "paymentdate", "transactiondatetime", "transactiondate",
                "paymenttime"),
}
# In a group these say nothing about the payment: {"course": {"status": "open"}}
_VAGUE = {"status", "amount"}
_WORDS: dict[PaymentStatus, set[str]] = {
    "paid": {"paid", "success", "successful", "succeeded", "captured", "completed", "complete", "settled", "received",
             "paymentreceived", "paymentsuccess", "paymentsuccessful", "feepaid"},
    "pending": {"pending", "initiated", "preinitiated", "processing", "inprogress", "inprocess", "created", "awaiting",
                "unpaid", "notpaid", "due"},
    "failed": {"failed", "failure", "fail", "declined", "error", "paymentfailed", "autorefunded"},
    "cancelled": {"cancelled", "canceled", "usercancelled", "usercanceled", "paymentcancelled", "dropped", "bounced",
                  "aborted", "abandoned"},
}
_NUMBER = re.compile(r"[A-Z]{2,6}\d{4,12}", re.I)
_DATES = ("%d %b %Y", "%d %B %Y", "%d %b %Y %I:%M %p", "%d %b %Y %I:%M:%S %p", "%d %b %Y %H:%M", "%d %b %Y %H:%M:%S",
          "%d-%b-%Y", "%d-%b-%Y %H:%M:%S")


class PaymentReport(BaseModel):
    """One message from the CRM, reduced to what is needed. The field names are the CRM's own, so the usual ones are
    understood. Everything else in it is dropped unread, and an error names fields only, never what they hold: these
    are personal details, also of applicants SRU Buddy never spoke to."""

    model_config = ConfigDict(extra="ignore", hide_input_in_errors=True, json_schema_extra={"example": {
        "system_id": "SRU12345678", "payment_status": "paid", "amount_paid": "1500.00", "transaction_id": "E2612310ABCD",
        "payment_mode": "UPI", "payment_date": "2026-12-31T15:45:00"}})

    application_numbers: list[str] = Field(
        description="Every value with the form of an application number (SRU…), whatever its field is called")
    payment_status: PaymentStatus | None = Field(None, description="paid, pending, failed or cancelled")
    status: PaymentStatus | None = Field(None, description="A plain status, which may also be the application's")
    payment_reference: str | None = Field(None, description="The transaction number")
    amount: Decimal | None = Field(None, description="What was paid, in rupees")
    payment_method: str | None = None
    paid_at: datetime | None = Field(None, description="Indian time when it names no time zone")

    @model_validator(mode="before")
    @classmethod
    def _read(cls, sent):
        if isinstance(sent, bytes):                     # JSON that was not announced as JSON
            try:
                sent = json.loads(sent)
            except ValueError:
                sent = None
        while isinstance(sent, (list, dict)) and len(sent) == 1:                            # [{…}] or {"data": {…}}
            inner = next(iter(sent.values() if isinstance(sent, dict) else sent))
            if not isinstance(inner, (list, dict)):
                break
            sent = inner
        if not isinstance(sent, dict):
            raise ValueError("Send one application as a JSON object.")
        found: dict[str, set[str]] = {}
        _collect(sent, "", found, 0)
        said = {field: _one(found, names) for field, names in _FIELDS.items()}
        numbers = {v.upper() for values in found.values() for v in values if _NUMBER.fullmatch(v)}
        if not numbers:
            raise _unclear("The application number (SRU…) is missing.", found)
        status = _status(said["payment_status"])
        if said["payment_status"] and status is None:
            raise _unclear("Unknown payment status. Use paid, pending, failed or cancelled.", found)
        rupees = _one(found, ("currency", "paymentcurrency")) in (None, "INR", "Rs", "₹")
        return {
            "application_numbers": sorted(numbers)[:50],
            "payment_status": status,
            "status": _status(said["status"]),
            "payment_reference": _short(said["payment_reference"], 80),
            "amount": _amount(said["amount"]) if rupees else None,
            "payment_method": _short(said["payment_method"], 40),
            "paid_at": _time(said["paid_at"]),
        }


def _unclear(problem: str, found: dict) -> ValueError:
    """The names of the fields help to agree on them with the CRM team. What they hold is not written down."""
    logger.warning("Payment report not understood: %s Fields: %s", problem, ", ".join(sorted(found)[:60]))
    return ValueError(problem)


def _collect(value, name: str, found: dict[str, set[str]], depth: int) -> None:
    """Every value by its field's name, and by its group and name: {"payment": {"id": …}} is also "paymentid"."""
    if depth > 6 or len(found) > 600:
        return
    if isinstance(value, dict):
        for key, inner in value.items():
            plain = re.sub(r"[^a-z0-9]", "", str(key).lower())[:60]
            grouped = isinstance(inner, (dict, list))
            if grouped or not (name and plain in _VAGUE):
                _collect(inner, plain, found, depth + 1)
            if name and not grouped:
                _collect(inner, name + plain, found, depth + 1)
    elif isinstance(value, list):
        for inner in value[:20]:
            _collect(inner, name, found, depth + 1)
    elif isinstance(value, (str, int, float)) and not isinstance(value, bool) and str(value).strip():
        found.setdefault(name, set()).add(str(value).strip()[:200])


def _one(found: dict[str, set[str]], names: tuple[str, ...]) -> str | None:
    """The first of these fields that is there. Two different values under one name say nothing for sure."""
    for name in names:
        if values := found.get(name):
            return next(iter(values)) if len(values) == 1 else None
    return None


def _status(word: str | None) -> PaymentStatus | None:
    plain = re.sub(r"[^a-z]", "", (word or "").lower())
    return next((status for status, words in _WORDS.items() if plain in words), None)


def _short(value: str | None, length: int) -> str | None:
    """Letters, digits and plain signs only: it is shown to the student as it is."""
    value = " ".join((value or "").split())
    return value if value and len(value) <= length and re.fullmatch(r"[\w .,:;/()&+-]+", value) else None


def _amount(value: str | None) -> Decimal | None:
    plain = re.sub(r"(?:₹|\bINR\b|\bRs\b\.?|,|\s)", "", value or "", flags=re.I)
    try:
        amount = Decimal(plain)
        return amount.quantize(Decimal("0.01")) if 0 < amount < 10_000_000 else None
    except InvalidOperation:
        return None


def _time(value: str | None) -> datetime | None:
    """Only a date that can be read in one way: 03/04/2027 is left out."""
    value = " ".join((value or "").replace(",", " ").split())
    moment = None
    if re.match(r"\d{4}-\d{2}-\d{2}", value):
        try:
            moment = datetime.fromisoformat(value)
        except ValueError:
            return None
    for shape in () if moment else _DATES:
        try:
            moment = datetime.strptime(value, shape)
            break
        except ValueError:
            continue
    if moment is None:
        return None
    moment = moment if moment.tzinfo else moment.replace(tzinfo=IST)
    now = datetime.now(timezone.utc)
    return moment if now - timedelta(days=400) < moment < now + timedelta(days=1) else None


class PaymentReceived(BaseModel):
    """recorded: new, and saved. already_recorded: nothing new in it; sending it again is safe.
    not_ours: this applicant did not register through SRU Buddy, and nothing about them was kept."""

    status: Literal["recorded", "already_recorded", "not_ours"]


class ProgressRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: UUID | None = None
    came_back: bool = Field(False, description="The student is back from the university's page")


class Progress(BaseModel):
    """What Buddy says about the application fee without being asked. No message: there is nothing new to say."""

    registered: bool = Field(description="Whether a student registered from this chat. If not, there is nothing to ask for")
    paid: bool = False
    ask_again: bool = Field(False, description="The payment is there and its message follows in a few seconds")
    conversation_id: UUID | None = None
    message: MessageResponse | None = None
