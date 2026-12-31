"""The chat's registration form for SR University (docs/126)."""

import hashlib
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app import security
from app.api.v1.deps import get_session_id
from app.config import settings
from app.schemas.payment import Progress, ProgressRequest
from app.schemas.registration import Registration, RegistrationOptions, RegistrationRequest
from app.services import app_settings, application_payment, registration
from app.services.university_crm_lists import CITIES
from app.sru_agent import config as agent_config
from app.sru_agent import memory

router = APIRouter(prefix="/api/v1/registrations", tags=["registration"])

Session = Annotated[str, Depends(get_session_id)]
ATTEMPTS_A_DAY = 6          # per browser and per mobile number
PROGRESS_A_MINUTE = 240     # per network: an open page asks about three times a minute
TRY_LATER = ("Too many attempts. Please try again later, or call the Admissions Office on "
             f"{agent_config.ADMISSIONS_PHONE}.")


async def _limit(request: Request, *daily: str) -> None:
    """Like the lead form's limits per network, and a few a day for each browser and number. Every attempt counts
    towards SRU Buddy's daily limit in the university's CRM."""
    network = security.ip_bucket(request)
    allowed = await memory.allow_request(f"registration:{network}", limit=settings.LEAD_IP_RATE_LIMIT_PER_MIN or 30)
    if allowed and settings.LEAD_IP_DAILY_LIMIT:
        allowed = await memory.allow_in_window(f"registration:{network}", settings.LEAD_IP_DAILY_LIMIT, 86400)
    for key in daily:
        digest = hashlib.sha256(key.encode()).hexdigest()[:16]          # no mobile number in the counter's name
        allowed = allowed and await memory.allow_in_window(f"registration:{digest}", ATTEMPTS_A_DAY, 86400)
    if not allowed:
        security.audit(request, "registration", "rate_limited")
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, TRY_LATER)


@router.get("/options")
async def options() -> RegistrationOptions:
    """Whether registration is open, and the form's menus."""
    await app_settings.refresh()
    return registration.options()


@router.get("/cities/{state_code}")
async def cities(state_code: str, response: Response) -> list[str]:
    """The city names the university's CRM knows in one state."""
    if state_code not in CITIES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown state.")
    response.headers["Cache-Control"] = "public, max-age=86400"
    return CITIES[state_code]


@router.post("")
async def register(data: RegistrationRequest, request: Request, session: Session) -> Registration:
    """Register the student with SR University, with their consent."""
    await _limit(request, session, data.mobile)
    await app_settings.refresh()
    result = await registration.register(session, data)
    security.audit(request, "registration", result.status)
    return result


@router.post("/continue")
async def resume(request: Request, session: Session) -> Registration:
    """The way back to the application, for the browser that registered."""
    await _limit(request)
    result = await registration.resume(session)
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No registration from this browser.")
    return result


@router.post("/progress")
async def progress(data: ProgressRequest, request: Request, session: Session) -> Progress:
    """What there is to tell the student about the application fee, without being asked."""
    if not await memory.allow_request(f"registration-progress:{security.ip_bucket(request)}", limit=PROGRESS_A_MINUTE):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, TRY_LATER)
    return await application_payment.progress(session, data.conversation_id, data.came_back)
