"""SR University's own CRM (docs/126). Not to be confused with the staff console at crm.srubuddy.in.

SRU Buddy is a "publisher" in that CRM: it may add a lead and gets back the lead's reference and the applicant's own
sign-in link, where the student finishes the application and pays. No payment passes through SRU Buddy.

  * One address only, over https, and redirects are not followed: the key and the student's details go nowhere else.
  * The key is a server setting (UNIVERSITY_CRM_TOKEN). It is never logged, returned or put in an error.
  * HTTP 200 can still mean "not saved". A lead counts as saved only when the answer says so and carries its reference.
  * A request is never repeated here. When the answer is lost the student may try again: the CRM knows a student by the
    mobile number and refuses one it already has (seen with the test lead of 31 Dec 2026), so there is no second lead.
  * The log holds the outcome only: no name, number, e-mail, reference or link.
"""

import asyncio
import logging
import re
from typing import Literal
from urllib.parse import urlsplit

import httpx

from app.config import settings
from app.schemas.university_crm import SavedLead, UniversityLead

logger = logging.getLogger(__name__)

ENDPOINT = "https://api.sru.edu.in/publisher/save-leads"
TOTAL_SECONDS = 40          # for one request, however slowly the answer arrives
_NOTHING_WAS_SENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, httpx.ProxyError)

Outcome = Literal["already_registered", "refused", "unavailable", "unclear"]


class LeadNotSaved(Exception):
    """The CRM did not confirm the lead. `reason` is for staff and holds no personal details.

    already_registered: the CRM knows this mobile number. refused: it did not take the details.
    unavailable: it takes nothing from SRU Buddy now, so nothing was saved. unclear: the answer was lost."""

    def __init__(self, outcome: Outcome, reason: str):
        super().__init__(reason)
        self.outcome, self.reason = outcome, reason


def ready() -> bool:
    return re.fullmatch(r"[\x21-\x7e]{8,200}", settings.UNIVERSITY_CRM_TOKEN) is not None


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(20, connect=6), follow_redirects=False)


async def create_lead(lead: UniversityLead) -> SavedLead:
    """Add one lead. Raises LeadNotSaved unless the CRM confirms it."""
    return await _send(lead.model_dump(exclude_none=True), (lead.email, lead.name, lead.mobile))


async def sign_in_again(reference: str) -> SavedLead:
    """The sign-in link of a lead SRU Buddy added. The CRM returns it with every change, so this one changes nothing:
    it sets the medium the lead already has."""
    return await _send({"publisher_lead_id": reference, "utm_medium": UniversityLead.model_fields["utm_medium"].default},
                       (reference,))


async def _send(payload: dict, private: tuple[str, ...]) -> SavedLead:
    if not ready():
        raise LeadNotSaved("unavailable", "The key of the university CRM is not set on the server.")
    try:
        async with asyncio.timeout(TOTAL_SECONDS), _client() as client:
            response = await client.post(ENDPOINT, json=payload, headers={"auth-token": settings.UNIVERSITY_CRM_TOKEN})
        saved = _read(response, private)
    except _NOTHING_WAS_SENT:
        problem = LeadNotSaved("unavailable", "The university CRM could not be reached. Nothing was sent.")
    except (httpx.HTTPError, TimeoutError):
        problem = _no_clear_answer()
    except LeadNotSaved as exc:
        problem = exc
    else:
        logger.info("University CRM: lead %s", saved.action)
        return saved
    logger.warning("University CRM: lead not confirmed (%s)", problem.outcome)
    raise problem from None


def _no_clear_answer() -> LeadNotSaved:
    return LeadNotSaved("unclear", "The university CRM gave no clear answer. The lead may be there: look for it by the "
                                   "mobile number.")


def _read(response: httpx.Response, private: tuple[str, ...]) -> SavedLead:
    status = response.status_code
    if status in (401, 403):
        raise LeadNotSaved("unavailable", "The university CRM refused SRU Buddy's key.")
    if status == 429:
        raise LeadNotSaved("unavailable", "The university CRM takes no more leads for now: its limit is reached.")
    if status >= 500:
        raise _no_clear_answer()
    try:
        body = response.json()
    except ValueError:
        body = None
    if not response.is_success:
        raise _not_saved(f"The university CRM refused the lead (HTTP {status}).", _why(body, private),
                         "refused" if status in (400, 409, 422) else "unavailable")
    if not isinstance(body, dict):
        raise _no_clear_answer()
    row = body.get("data")
    if isinstance(row, list) and len(row) == 1:
        row = row[0]
    row = row if isinstance(row, dict) else {}
    count, reference = str(body.get("totalSavedData")), row.get("publisher_lead_id")
    if count == "1" and not body.get("errors") and row.get("action") in ("created", "updated") \
            and isinstance(reference, str) and reference:
        number = row.get("system_id")
        return SavedLead(publisher_lead_id=reference, action=row["action"], system_id=str(number) if number else None,
                         direct_login_url=_own_link(row.get("direct_login_url")))
    if count == "0":
        raise _not_saved("The university CRM did not save the lead.", _why(body, private))
    raise _no_clear_answer()


def _not_saved(what: str, why: str, outcome: Outcome = "refused") -> LeadNotSaved:
    if "already registered" in why.lower():
        outcome = "already_registered"
    return LeadNotSaved(outcome, f"{what} It said: {why}" if why else what)


def _own_link(value) -> str | None:
    """The applicant's sign-in link, only when it is a page of the university: a student is sent there to pay."""
    try:
        parts = urlsplit(value or "")
        host = (parts.hostname or "").lower()
        if parts.scheme == "https" and not parts.username and not parts.password \
                and (host == "sru.edu.in" or host.endswith(".sru.edu.in")):
            return value
    except (ValueError, TypeError, AttributeError):
        pass
    if value:
        logger.warning("University CRM: a sign-in link with an unexpected address was left out")
    return None


def _why(body, private: tuple[str, ...]) -> str:
    """The CRM's own reason, for staff, without the student's details."""
    said: list[str] = []

    def collect(value):
        if isinstance(value, str):
            said.append(value)
        elif isinstance(value, list):
            for item in value[:5]:
                collect(item)
        elif isinstance(value, dict):
            for key in ("message", "error", "reason", "errors"):
                collect(value.get(key))

    if isinstance(body, dict):
        collect(body.get("errors") or body.get("message") or body.get("error"))
    text = " ".join(" ".join(dict.fromkeys(said)).split())
    for secret in private:
        text = re.sub(re.escape(secret), "…", text, flags=re.I)
    return re.sub(r"[^\s@]+@[^\s@]+|\d{6,}", "…", text)[:200]
