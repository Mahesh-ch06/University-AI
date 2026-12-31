"""Where SR University's CRM reports an application fee (docs/126).

Only the CRM calls these addresses, over HTTPS, with a user name and a long password (HTTP Basic). Until the password is
set on the server they do not exist. Every message may be sent again.
"""

import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from app import security
from app.config import settings
from app.schemas.payment import PaymentReceived, PaymentReport, PaymentStatus
from app.services import application_payment
from app.sru_agent import memory

USER = "sru-crm"
WRONG_AN_HOUR = 20          # per network


async def crm_only(request: Request, sent: Annotated[HTTPBasicCredentials | None, Depends(HTTPBasic(auto_error=False))]):
    if not security.payment_password_set():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    if sent and secrets.compare_digest(
            f"{sent.username}:{sent.password}".encode(), f"{USER}:{settings.UNIVERSITY_CRM_PAYMENT_PASSWORD}".encode()):
        return
    allowed = await memory.allow_in_window(f"crm-payment-refused:{security.ip_bucket(request)}", WRONG_AN_HOUR, 3600)
    security.audit(request, "registration_payment", "refused" if allowed else "rate_limited")
    if not allowed:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Try again in an hour.")
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong user name or password.",
                        {"WWW-Authenticate": 'Basic realm="SRU Buddy"'})


router = APIRouter(prefix="/api/v1/registrations/payments", tags=["registration payments"], dependencies=[Depends(crm_only)])


@router.post("")
async def payment(report: PaymentReport, request: Request) -> PaymentReceived:
    """The application fee of one student: paid, pending, failed or cancelled."""
    state = report.payment_status or report.status
    if state is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "The payment status is missing. Use paid, pending, failed or cancelled.")
    return await _keep(report, state, request)


@router.post("/paid")
async def paid(report: PaymentReport, request: Request) -> PaymentReceived:
    """For a message that the CRM sends for paid applications only, and that may not say so itself. A plain "status" in
    it can be the application's, so only a status that names the payment is read."""
    if report.payment_status not in (None, "paid"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "This address is for paid applications only. Send other results to /api/v1/registrations/payments.")
    return await _keep(report, "paid", request)


async def _keep(report: PaymentReport, state: PaymentStatus, request: Request) -> PaymentReceived:
    try:
        result = await application_payment.record(report, state)
    except ValueError as problem:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(problem)) from None
    security.audit(request, "registration_payment", result, state=state)
    return PaymentReceived(status=result)
