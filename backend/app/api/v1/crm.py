"""First party interaction collection and staff-only admissions operations."""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app import security
from app.api.v1.deps import read_db, verify_admin_key
from app.config import settings
from app.db.session import get_db
from app.schemas.crm import (
    Batch,
    Confirm,
    Impact,
    Receipt,
    Report,
    Scope,
    Timeline,
    Update,
)
from app.services import crm_cleanup, crm_reports, crm_tracking, crm_work
from app.sru_agent import memory

StaffKey = Annotated[str, Depends(verify_admin_key)]
Database = Annotated[AsyncSession, Depends(get_db)]
Reading = Annotated[AsyncSession, Depends(read_db)]

router = APIRouter(prefix="/api/v1", tags=["Admissions CRM"])


@router.post("/engagement", status_code=204)
async def collect(batch: Batch, request: Request):
    if not settings.CRM_TRACKING:
        return
    from app.main import _origin_allowed

    origin = request.headers.get("origin", "")
    if not _origin_allowed(origin) and origin != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "Origin not allowed")
    sender = crm_tracking.host_of(origin)
    for event in batch.events:
        page = crm_tracking.host_of(event.attribution.page_url)
        if (event.kind in ("launcher", "seen") or event.attribution.channel == "page") and page != sender:
            raise HTTPException(403, "Page origin mismatch")
    if not await memory.allow_request("engagement:" + security.ip_bucket(request), limit=180):
        raise HTTPException(429, "Try later")
    await crm_tracking.record(batch)


@router.get("/admin/crm/report")
async def report(
    response: Response,
    db: Reading,
    key: StaffKey,
    start: date | None = None,
    end: date | None = None,
    group: str = "host",
    host: str = Query("", max_length=253),
) -> Report:
    response.headers["Cache-Control"] = "no-store"
    return await crm_reports.report(db, start, end, group, host)


@router.get("/admin/crm/sites")
async def sites(db: Reading, _key: StaffKey) -> list[str]:
    """The websites staff can filter by."""
    return await crm_reports.sites(db)


@router.get("/admin/crm/permissions")
async def permissions(key: StaffKey) -> dict:
    person = crm_work.staff(key)
    return {
        **({"role":key.role,"permissions":sorted(key.grants),"owner":key.primary} if settings.CRM_EMAIL_AUTH else {}),
        "actor": crm_work.actor(key),
        "private": crm_work.can_export_private(key),
        "cleanup": bool(settings.CRM_CLEANUP and person and person[1] == "admin" and len(person[2]) >= 32),
    }


@router.get("/admin/crm/students/{lead_id}")
async def student(lead_id: UUID, db: Reading, key: StaffKey) -> Timeline:
    return await crm_work.history(db, lead_id)


@router.post("/admin/crm/students/{lead_id}/contact")
async def contact(lead_id: UUID, response: Response, db: Database, key: StaffKey) -> dict[str, str]:
    response.headers["Cache-Control"] = "no-store"
    return await crm_work.reveal(db, lead_id, crm_work.actor(key))


@router.patch("/admin/crm/students/{lead_id}")
async def save(lead_id: UUID, change: Update, db: Database, key: StaffKey) -> Timeline:
    return await crm_work.update(db, lead_id, change, crm_work.actor(key))


@router.patch("/admin/crm/reviews/{feedback_id}", status_code=204)
async def review(feedback_id: UUID, done: bool, db: Database, key: StaffKey):
    await crm_work.review(db, feedback_id, crm_work.actor(key), done)


async def cleanup_key(request: Request, key: StaffKey):
    if security.is_production() and request.url.scheme != "https":
        raise HTTPException(403, "Use HTTPS for data controls.")
    who, _ = crm_cleanup.identity(key)
    if not await memory.allow_request("cleanup:" + who, limit=10):
        raise HTTPException(429, "Too many attempts. Wait one minute.")
    return key


@router.post("/admin/crm/cleanup/preview")
async def preview(scope: Scope, db: Database, key: Annotated[str, Depends(cleanup_key)]) -> Impact:
    return await crm_cleanup.preview(db, scope, key)


@router.post("/admin/crm/cleanup/confirm")
async def confirm(change: Confirm, db: Database, key: Annotated[str, Depends(cleanup_key)]) -> Receipt:
    return await crm_cleanup.confirm(db, change, key)
