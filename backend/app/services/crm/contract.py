"""The CRM contract SRU Buddy's online application journey is written against (docs/96).

SR University's CRM (crm.sru.edu.in) is the official source of truth for leads, applicants, applications, official
application numbers, the application fee and its SRU Buddy offer, payments (Easebuzz), receipts, admission status and
applicant portal access. SRU Buddy is only the conversational interface: it never decides an amount, a payment status
or an application number itself.

The CRM's API is not documented yet (the dashboard URL is not an API). This module states what the journey needs, as
typed operations, so that:
  * the isolated sandbox adapter (crm/mock.py) implements it for development and tests, and
  * the live adapter is written once the CRM team supplies the endpoints, schemas, credentials and a sandbox
    (until then crm/live.py refuses every call: CrmNotConfigured).

Rules every adapter keeps:
  * Writes take an idempotency key; the same key returns the first result (a retry after a timeout or a server
    restart never creates a second lead, application or payment link).
  * Amounts are integers in paise (₹1 = 100).
  * Private records (applicant lookup, existing applications, payment status, receipt, portal) are asked for only
    after the student's mobile number is verified (the service enforces this; the adapter assumes it).
  * Errors: CrmUnavailable (timeout, outage: retry later), CrmRejected (the CRM refused the data: show its reason).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol


class CrmError(Exception):
    """Any CRM failure."""


class CrmUnavailable(CrmError):
    """The CRM could not be reached or timed out. Safe to retry with the same idempotency key."""


class CrmRejected(CrmError):
    """The CRM refused the request (validation, business rule). `field` names the input it objected to, if any."""

    def __init__(self, message: str, field: str | None = None):
        super().__init__(message)
        self.field = field


class CrmNotConfigured(CrmError):
    """No usable CRM: the live contract, credentials or sandbox are not supplied yet."""


# ---- master data ----------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class District:
    code: str
    name: str


@dataclass(frozen=True)
class State:
    code: str
    name: str


@dataclass(frozen=True)
class Programme:
    """A programme the CRM accepts applications for, mapped from SRU Buddy's fee-card key."""
    program_key: str            # SRU Buddy's key (fee_policy JSON), e.g. "btech_cse"
    crm_course_id: str
    name: str
    level: str                  # "ug" | "pg"
    specialisations: tuple[str, ...] = ()
    academic_years: tuple[str, ...] = ()


# ---- leads and applicants -------------------------------------------------------------------------------------------
@dataclass
class LeadInput:
    """The lead the CRM receives. The five mandatory CRM lead fields first; everything else only when known and
    authorised (never invented). last_name may be "." where the student has no last name (the CRM's convention)."""
    first_name: str
    last_name: str
    mobile: str                 # E.164, e.g. "+919876543210"
    email: str
    state: str                  # CRM state code
    district: str | None = None
    country: str | None = None
    city: str | None = None
    course_id: str | None = None
    specialisation: str | None = None
    academic_year: str | None = None
    lead_origin: str | None = None
    lead_sub_origin: str | None = None
    marketing_opt_in: bool = False


@dataclass
class Applicant:
    applicant_id: str
    first_name: str
    last_name: str
    mobile: str
    email: str | None = None


@dataclass
class LeadResult:
    lead_id: str
    applicant_id: str
    created: bool               # False: an existing applicant was matched (no duplicate created)
    shared_mobile: bool = False  # the mobile number also belongs to another applicant (e.g. a sibling)


# ---- applications ---------------------------------------------------------------------------------------------------
@dataclass
class CrmApplication:
    application_id: str
    applicant_id: str
    course_id: str
    academic_year: str
    status: str                 # "draft" | "submission_pending" | "submitted" | "cancelled"
    application_number: str | None = None   # the official number, once the CRM issues it
    specialisation: str | None = None


@dataclass
class Offer:
    """The SRU Buddy application-fee offer as the CRM validates it. None from get_offer: no offer applies."""
    code: str
    label: str
    original_minor: int
    concession_minor: int
    payable_minor: int
    valid_until: datetime | None = None
    programmes: tuple[str, ...] = ()       # CRM course ids it applies to; empty = all


@dataclass
class Quotation:
    """The CRM's fee quotation for one application: the only amounts a payment may use."""
    quotation_id: str
    application_id: str
    original_minor: int
    concession_minor: int
    payable_minor: int
    currency: str = "INR"
    offer_code: str | None = None
    offer_label: str | None = None
    valid_until: datetime | None = None


@dataclass
class PaymentLink:
    payment_id: str
    url: str
    amount_minor: int
    expires_at: datetime | None = None


# Payment states the CRM reports (docs/96, section "Return after payment").
PAYMENT_STATES = ("none", "pending", "successful", "failed", "cancelled", "expired", "unknown")


@dataclass
class PaymentStatus:
    application_id: str
    payment_status: str                     # one of PAYMENT_STATES
    application_status: str                 # as in CrmApplication.status
    amount_paid_minor: int | None = None
    payment_id: str | None = None
    transaction_ref: str | None = None
    application_number: str | None = None
    paid_at: datetime | None = None


@dataclass
class OtpChallenge:
    request_id: str
    expires_at: datetime
    # Only the sandbox adapter fills this (so a tester can finish the journey); a live adapter never does.
    sandbox_code: str | None = None


@dataclass
class Link:
    url: str
    expires_at: datetime | None = None
    extra: dict = field(default_factory=dict)


class CrmAdapter(Protocol):
    """What the online application journey needs from SR University's CRM."""

    name: str                               # "mock" | "live"
    is_sandbox: bool

    async def states(self) -> list[State]: ...
    async def districts(self, state_code: str) -> list[District]: ...
    async def programmes(self, academic_year: str) -> list[Programme]: ...

    async def send_otp(self, mobile: str) -> OtpChallenge: ...
    async def verify_otp(self, request_id: str, code: str) -> bool: ...

    async def get_offer(self, course_id: str, academic_year: str, source: str) -> Offer | None: ...

    async def upsert_lead(self, lead: LeadInput, idempotency_key: str) -> LeadResult: ...
    async def find_applicants(self, mobile: str) -> list[Applicant]: ...
    async def list_applications(self, applicant_id: str) -> list[CrmApplication]: ...
    async def create_application(self, applicant_id: str, course_id: str, academic_year: str,
                                 specialisation: str | None, source: str, idempotency_key: str) -> CrmApplication: ...
    async def get_application(self, application_id: str) -> CrmApplication: ...

    async def get_quotation(self, application_id: str) -> Quotation: ...
    async def create_payment_link(self, application_id: str, quotation_id: str, return_url: str,
                                  idempotency_key: str) -> PaymentLink: ...
    async def get_payment_status(self, application_id: str) -> PaymentStatus: ...

    async def get_receipt(self, application_id: str) -> Link | None: ...
    async def portal_access(self, applicant_id: str) -> Link | None: ...
