"""Public API router for prospective student lead registration and inquiries."""

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app import security
from app.config import settings
from app.db.session import get_db
from app.schemas.lead import LeadCreatedResponse, PublicLeadCreate
from app.services import lead_service
from app.sru_agent import config as _agent_config

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/leads", tags=["leads"])

# This endpoint is public (the website posts to it), so one address may only create a
# limited number of leads per minute. Stops a script from flooding the admissions team.
LEADS_PER_MINUTE = 30
# And a daily cap per network (settings.LEAD_IP_DAILY_LIMIT), so a slow script cannot fill the callback list either.
LEAD_DAILY_MESSAGE = ("We could not save more requests from this network today. Please call the Admissions Office "
                      f"on {_agent_config.ADMISSIONS_PHONE}, or try again tomorrow.")


def _client_address(request: Request) -> str:
    """The caller's network, as seen by the trusted proxy (a forged X-Forwarded-For does not change it)."""
    return security.ip_bucket(request)


@router.post(
    "",
    response_model=LeadCreatedResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a prospective student lead",
)
async def register_lead(
    data: PublicLeadCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> LeadCreatedResponse:
    """Register prospective student details (name, phone, interest) from chat or scholarship calculator.

    Answers with the lead's reference id only, never the saved record: see LeadCreatedResponse."""
    from app.sru_agent import memory

    per_min = int(getattr(settings, "LEAD_IP_RATE_LIMIT_PER_MIN", 0) or 0) or LEADS_PER_MINUTE
    if not await memory.allow_request(f"lead:{_client_address(request)}", limit=per_min):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                            detail="Too many requests. Please try again in a minute.")
    per_day = int(getattr(settings, "LEAD_IP_DAILY_LIMIT", 0) or 0)
    if per_day and not await memory.allow_in_window(f"leadday:{_client_address(request)}", per_day, 86400):
        security.audit(request, "lead_create", "rate_limited_lead_day")
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                            detail=LEAD_DAILY_MESSAGE)
    lead = await lead_service.create_lead(db, lead_service.public_submission(data))
    return LeadCreatedResponse.model_validate(lead)
