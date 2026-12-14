"""The sandbox CRM (docs/96): an isolated stand-in for SR University's CRM, for development, tests and demos only.

It implements crm/contract.py in memory so the whole journey (offer, details, OTP, application, quotation, payment,
return, confirmation) can be built and tested before the CRM team supplies its API. It is never a real integration:
  * crm.get_crm() refuses it on a production server (security.is_production()), so a real applicant never meets it;
  * everything it issues is marked SANDBOX (ids "SBX-...", application numbers "SBX27-...", a "no money moves"
    payment page), and the cards show a "Sandbox" badge;
  * its records live in this process only and vanish on restart.
Failures can be injected (fail_next) to test outages, timeouts and rejections.
"""
from __future__ import annotations

import hmac
import itertools
import secrets
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from app.sru_agent import fees, home_states

from .contract import (Applicant, CrmApplication, CrmRejected, CrmUnavailable, District, LeadInput, LeadResult, Link,
                       Offer, OtpChallenge, PaymentLink, PaymentStatus, Programme, Quotation, State)

SANDBOX_PAY_PATH = "/api/v1/applications/sandbox/pay/"
SANDBOX_RECEIPT_PATH = "/api/v1/applications/sandbox/receipt/"
SANDBOX_PORTAL_PATH = "/api/v1/applications/sandbox/portal/"

# The sandbox's application fee and SRU Buddy offer (test data, as the CRM team described the offer: ₹1,500,
# 50% for applications made through SRU Buddy). A live journey never reads these: its amounts come from the CRM.
SANDBOX_FEE_MINOR = 150_000
SANDBOX_OFFER = {"code": "SANDBOX-SRUBUDDY50", "label": "SRU Buddy exclusive: 50% off the application registration fee",
                 "percent": 50, "valid_until": datetime(2027, 8, 31, 23, 59, tzinfo=timezone.utc)}

# Telangana (33) and Andhra Pradesh (26) districts. Other states have no list in the sandbox: the details card then
# takes the district as text. The live CRM supplies the official list for every state.
_DISTRICTS = {
    "TG": ["Adilabad", "Bhadradri Kothagudem", "Hanumakonda", "Hyderabad", "Jagtial", "Jangaon",
           "Jayashankar Bhupalpally", "Jogulamba Gadwal", "Kamareddy", "Karimnagar", "Khammam",
           "Kumuram Bheem Asifabad", "Mahabubabad", "Mahabubnagar", "Mancherial", "Medak", "Medchal-Malkajgiri",
           "Mulugu", "Nagarkurnool", "Nalgonda", "Narayanpet", "Nirmal", "Nizamabad", "Peddapalli",
           "Rajanna Sircilla", "Ranga Reddy", "Sangareddy", "Siddipet", "Suryapet", "Vikarabad", "Wanaparthy",
           "Warangal", "Yadadri Bhuvanagiri"],
    "AP": ["Alluri Sitharama Raju", "Anakapalli", "Anantapur", "Annamayya", "Bapatla", "Chittoor",
           "Dr. B.R. Ambedkar Konaseema", "East Godavari", "Eluru", "Guntur", "Kakinada", "Krishna", "Kurnool",
           "Nandyal", "NTR", "Palnadu", "Parvathipuram Manyam", "Prakasam", "Sri Potti Sriramulu Nellore",
           "Sri Sathya Sai", "Srikakulam", "Tirupati", "Visakhapatnam", "Vizianagaram", "West Godavari",
           "YSR Kadapa"],
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _norm_name(name: str | None) -> str:
    return " ".join((name or "").lower().replace(".", " ").split())


class MockCrmAdapter:
    name = "mock"
    is_sandbox = True

    def __init__(self):
        self.reset()

    # ---- test controls -----------------------------------------------------------------------------------------
    def reset(self, *, offer_enabled: bool = True):
        self.offer_enabled = offer_enabled
        self._ids = itertools.count(1001)
        self._numbers = itertools.count(1)
        self.applicants: dict[str, Applicant] = {}
        self.applications: dict[str, CrmApplication] = {}
        self.app_source: dict[str, str] = {}
        self.payments: dict[str, dict] = {}            # payment_id -> {application_id, amount, status, ...}
        self.otps: dict[str, dict] = {}
        self.idempotent: dict[str, object] = {}         # idempotency key -> first result
        self.calls: list[str] = []
        self._fail: dict[str, list[Exception]] = {}

    def fail_next(self, operation: str, error: Exception | None = None, times: int = 1):
        """The next `times` calls of `operation` raise `error` (default: CrmUnavailable)."""
        self._fail.setdefault(operation, []).extend([error or CrmUnavailable("sandbox outage")] * times)

    def _enter(self, operation: str):
        self.calls.append(operation)
        queue = self._fail.get(operation)
        if queue:
            raise queue.pop(0)

    def _id(self, prefix: str) -> str:
        return f"SBX-{prefix}-{next(self._ids)}"

    # ---- master data -------------------------------------------------------------------------------------------
    async def states(self) -> list[State]:
        self._enter("states")
        return [State(s.code, s.name) for s in home_states.ALL]

    async def districts(self, state_code: str) -> list[District]:
        self._enter("districts")
        return [District(f"{state_code}-{i:02d}", n) for i, n in enumerate(_DISTRICTS.get(state_code, []), 1)]

    async def programmes(self, academic_year: str) -> list[Programme]:
        self._enter("programmes")
        data = fees.load_data()
        out = []
        for key, prog in (data.get("programs") or {}).items():
            out.append(Programme(program_key=key, crm_course_id=f"SBX-COURSE-{key.upper()}",
                                 name=fees.short_name(key) or prog.get("name") or key,
                                 level=prog.get("level", "ug"), specialisations=tuple(fees.specialisations(key)),
                                 academic_years=(data.get("academic_year") or academic_year,)))
        return out

    # ---- identity ----------------------------------------------------------------------------------------------
    async def send_otp(self, mobile: str) -> OtpChallenge:
        self._enter("send_otp")
        code = f"{secrets.randbelow(1_000_000):06d}"
        rid = self._id("OTP")
        expires = _now() + timedelta(minutes=5)
        self.otps[rid] = {"mobile": mobile, "code": code, "expires": expires, "used": False}
        return OtpChallenge(request_id=rid, expires_at=expires, sandbox_code=code)

    async def verify_otp(self, request_id: str, code: str) -> bool:
        self._enter("verify_otp")
        rec = self.otps.get(request_id)
        if not rec or rec["used"] or rec["expires"] < _now():
            return False
        ok = hmac.compare_digest(rec["code"], (code or "").strip())
        if ok:
            rec["used"] = True
        return ok

    # ---- offer -------------------------------------------------------------------------------------------------
    async def get_offer(self, course_id: str, academic_year: str, source: str) -> Offer | None:
        self._enter("get_offer")
        if not self.offer_enabled or source != "sru_buddy" or _now() > SANDBOX_OFFER["valid_until"]:
            return None
        concession = SANDBOX_FEE_MINOR * SANDBOX_OFFER["percent"] // 100
        return Offer(code=SANDBOX_OFFER["code"], label=SANDBOX_OFFER["label"], original_minor=SANDBOX_FEE_MINOR,
                     concession_minor=concession, payable_minor=SANDBOX_FEE_MINOR - concession,
                     valid_until=SANDBOX_OFFER["valid_until"])

    # ---- leads, applicants, applications -----------------------------------------------------------------------
    async def upsert_lead(self, lead: LeadInput, idempotency_key: str) -> LeadResult:
        self._enter("upsert_lead")
        if idempotency_key in self.idempotent:
            return self.idempotent[idempotency_key]
        if not lead.email or "@" not in lead.email:
            raise CrmRejected("A valid email address is required.", field="email")
        same_mobile = [a for a in self.applicants.values() if a.mobile == lead.mobile]
        # The sandbox's duplicate rule: same mobile AND same first and last name = the same person. A shared family
        # number with a different name is another applicant (never merged).
        match = next((a for a in same_mobile if _norm_name(a.first_name) == _norm_name(lead.first_name)
                      and _norm_name(a.last_name) == _norm_name(lead.last_name)), None)
        if match:
            if lead.email and not match.email:
                match.email = lead.email
            result = LeadResult(lead_id=self._id("LEAD"), applicant_id=match.applicant_id, created=False,
                                shared_mobile=len(same_mobile) > 1)
        else:
            applicant = Applicant(applicant_id=self._id("APPLICANT"), first_name=lead.first_name,
                                  last_name=lead.last_name, mobile=lead.mobile, email=lead.email)
            self.applicants[applicant.applicant_id] = applicant
            result = LeadResult(lead_id=self._id("LEAD"), applicant_id=applicant.applicant_id, created=True,
                                shared_mobile=bool(same_mobile))
        self.idempotent[idempotency_key] = result
        return result

    async def find_applicants(self, mobile: str) -> list[Applicant]:
        self._enter("find_applicants")
        return [replace(a) for a in self.applicants.values() if a.mobile == mobile]

    async def list_applications(self, applicant_id: str) -> list[CrmApplication]:
        self._enter("list_applications")
        return [replace(a) for a in self.applications.values() if a.applicant_id == applicant_id]

    async def create_application(self, applicant_id, course_id, academic_year, specialisation, source,
                                 idempotency_key) -> CrmApplication:
        self._enter("create_application")
        if idempotency_key in self.idempotent:
            return replace(self.idempotent[idempotency_key])
        if applicant_id not in self.applicants:
            raise CrmRejected("Unknown applicant.")
        existing = next((a for a in self.applications.values() if a.applicant_id == applicant_id
                         and a.course_id == course_id and a.academic_year == academic_year
                         and a.status != "cancelled"), None)
        if existing:
            raise CrmRejected("An application for this programme already exists.", field="duplicate_application")
        app = CrmApplication(application_id=self._id("APP"), applicant_id=applicant_id, course_id=course_id,
                             academic_year=academic_year, status="draft", specialisation=specialisation)
        self.applications[app.application_id] = app
        self.app_source[app.application_id] = source
        self.idempotent[idempotency_key] = app
        return replace(app)

    async def get_application(self, application_id: str) -> CrmApplication:
        self._enter("get_application")
        app = self.applications.get(application_id)
        if not app:
            raise CrmRejected("Unknown application.")
        return replace(app)

    # ---- fee and payment ---------------------------------------------------------------------------------------
    async def get_quotation(self, application_id: str) -> Quotation:
        self._enter("get_quotation")
        app = self.applications.get(application_id)
        if not app:
            raise CrmRejected("Unknown application.")
        offer = await self.get_offer(app.course_id, app.academic_year, self.app_source.get(application_id, ""))
        self.calls.pop()   # the offer check above is part of this call
        if offer:
            return Quotation(quotation_id=self._id("QUOTE"), application_id=application_id,
                             original_minor=offer.original_minor, concession_minor=offer.concession_minor,
                             payable_minor=offer.payable_minor, offer_code=offer.code, offer_label=offer.label,
                             valid_until=offer.valid_until)
        return Quotation(quotation_id=self._id("QUOTE"), application_id=application_id,
                         original_minor=SANDBOX_FEE_MINOR, concession_minor=0, payable_minor=SANDBOX_FEE_MINOR)

    def _paid(self, application_id: str) -> dict | None:
        return next((p for p in self.payments.values()
                     if p["application_id"] == application_id and p["status"] == "successful"), None)

    async def create_payment_link(self, application_id, quotation_id, return_url, idempotency_key) -> PaymentLink:
        self._enter("create_payment_link")
        if idempotency_key in self.idempotent:
            return self.idempotent[idempotency_key]
        if application_id not in self.applications:
            raise CrmRejected("Unknown application.")
        if self._paid(application_id):
            raise CrmRejected("This application fee is already paid.", field="already_paid")
        quote = await self.get_quotation(application_id)
        self.calls.pop()
        pid = self._id("PAY")
        expires = _now() + timedelta(minutes=30)
        self.payments[pid] = {"application_id": application_id, "amount": quote.payable_minor, "status": "pending",
                              "return_url": return_url, "expires": expires, "created": _now(),
                              "txn": None, "paid_at": None}
        link = PaymentLink(payment_id=pid, url=SANDBOX_PAY_PATH + pid, amount_minor=quote.payable_minor,
                           expires_at=expires)
        self.idempotent[idempotency_key] = link
        return link

    def complete_payment(self, payment_id: str, outcome: str) -> str | None:
        """The sandbox payment page's buttons: "success" | "failure" | "cancel" | "pending". Returns the return URL."""
        pay = self.payments.get(payment_id)
        if not pay:
            return None
        if pay["status"] in ("successful",):
            return pay["return_url"]
        status = {"success": "successful", "failure": "failed", "cancel": "cancelled",
                  "pending": "pending"}.get(outcome, "pending")
        pay["status"] = status
        if status == "successful":
            pay["txn"] = f"SBX-TXN-{secrets.token_hex(4).upper()}"
            pay["paid_at"] = _now()
            app = self.applications[pay["application_id"]]
            app.status = "submitted"
            app.application_number = app.application_number or f"SBX27-{next(self._numbers):06d}"
        return pay["return_url"]

    def payment(self, payment_id: str) -> dict | None:
        return self.payments.get(payment_id)

    async def get_payment_status(self, application_id: str) -> PaymentStatus:
        self._enter("get_payment_status")
        app = self.applications.get(application_id)
        if not app:
            raise CrmRejected("Unknown application.")
        mine = sorted((p for p in self.payments.values() if p["application_id"] == application_id),
                      key=lambda p: p["created"])
        paid = self._paid(application_id)
        latest = paid or (mine[-1] if mine else None)
        if latest is None:
            status = "none"
        elif latest["status"] == "pending" and latest["expires"] < _now():
            status = "expired"
        else:
            status = latest["status"]
        pid = next((k for k, v in self.payments.items() if v is latest), None)
        return PaymentStatus(application_id=application_id, payment_status=status, application_status=app.status,
                             amount_paid_minor=latest["amount"] if status == "successful" else None,
                             payment_id=pid, transaction_ref=(latest or {}).get("txn"),
                             application_number=app.application_number, paid_at=(latest or {}).get("paid_at"))

    async def get_receipt(self, application_id: str) -> Link | None:
        self._enter("get_receipt")
        return Link(url=SANDBOX_RECEIPT_PATH + application_id) if self._paid(application_id) else None

    async def portal_access(self, applicant_id: str) -> Link | None:
        self._enter("portal_access")
        return Link(url=SANDBOX_PORTAL_PATH + applicant_id) if applicant_id in self.applicants else None


SANDBOX = MockCrmAdapter()
