"""Staff entry points. All management routes are covered by the same role guard as legacy handlers."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import security
from app.api.v1.deps import read_db, verify_admin_key
from app.config import settings
from app.db.session import get_db
from app.schemas.staff import (
    Activate,
    AssignedNote,
    CodeNeeded,
    Email,
    LinkInfo,
    Login,
    LoginCode,
    MailCopy,
    MailLibrary,
    MailPublish,
    MailRevision,
    SessionInfo,
    SignInMode,
    StaffChange,
    Ticket,
)
from app.services import mail_catalog, mail_versions, staff_delivery
from app.services import staff_access as access
from app.services import staff_management as management

router = APIRouter(prefix="/api/v1", tags=["Staff access"])
DB = Annotated[AsyncSession, Depends(get_db)]
Reading = Annotated[AsyncSession, Depends(read_db)]


async def require_staff(key: Annotated[str, Depends(verify_admin_key)]):
    if not isinstance(key, access.Principal):
        raise HTTPException(403, "Email authentication required.")
    return key


Staff = Annotated[access.Principal, Depends(require_staff)]


@router.get("/crm-auth/mode")
async def mode() -> SignInMode:
    return SignInMode(
        email=settings.CRM_EMAIL_AUTH, remember_days=access.REMEMBER.days
    )


@router.post("/crm-auth/login", response_model=SessionInfo, responses={428: {"model": CodeNeeded}})
async def login(request: Request, data: Login, db: DB):
    result = await access.login(db, data, security.ip_bucket(request))
    return JSONResponse(CodeNeeded(**result).model_dump(), 428) if "ticket" in result else result


@router.post("/crm-auth/code")
async def login_code(request: Request, data: LoginCode, db: DB) -> SessionInfo:
    return await access.finish_login(db, data, security.ip_bucket(request))


@router.post("/crm-auth/request", status_code=202)
async def request_link(
    request: Request, data: Email, db: DB, tasks: BackgroundTasks
) -> dict[str, str]:
    access.enabled()
    if not staff_delivery.email_ready() or not staff_delivery.provider_ready():
        raise HTTPException(503, "The email service has not been configured.")
    await access.throttle(
        db, "request_link", security.ip_bucket(request), data.email, 3
    )
    tasks.add_task(access.request_link, data.email)
    return {"status": "requested"}


@router.post("/crm-auth/link")
async def check_link(request: Request, data: Ticket, db: DB) -> LinkInfo:
    member = await access.lookup(db, data.token, security.ip_bucket(request))
    return LinkInfo(kind=member.kind, **access.enrollment(member))


@router.post("/crm-auth/activate", status_code=204)
async def activate(request: Request, data: Activate, db: DB, tasks: BackgroundTasks):
    await access.activate(db, data, security.ip_bucket(request), tasks)


@router.post("/admin/crm/session/logout", status_code=204)
async def sign_out(db: DB, who: Staff, everywhere: bool = False):
    await access.signout(db, who, everywhere)


@router.get("/admin/crm/session/log")
async def user_log(db: Reading, who: Staff) -> list[dict]:
    return await management.log(db, who)


@router.get("/admin/crm/access")
async def access_panel(db: Reading, who: Staff) -> dict:
    return await management.panel(db, who)


@router.get("/admin/crm/mail")
async def mail_library(who: Staff, db: Reading) -> MailLibrary:
    return await mail_versions.library(db)


@router.get("/admin/crm/mail/{key}/history")
async def mail_history(key: str, who: Staff, db: Reading) -> list[MailRevision]:
    return await mail_versions.history(db, key)


@router.post("/admin/crm/mail/{key}/preview")
async def mail_preview(key: str, who: Staff, content: MailCopy) -> dict[str, str]:
    mail_catalog.check(key, content)
    return {"preview": mail_catalog.preview(key, content)}


@router.put("/admin/crm/mail/{key}")
async def mail_publish(
    key: str, who: Staff, db: DB, data: MailPublish, request: Request
) -> dict[str, int]:
    return await mail_versions.publish(db, who, key, data, security.ip_bucket(request))


@router.post("/admin/crm/access")
async def manage_access(
    db: DB, who: Staff, data: StaffChange, request: Request, tasks: BackgroundTasks
) -> dict[str, str]:
    try:
        return await management.manage(
            db, who, data, security.ip_bucket(request), tasks
        )
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Role or account already exists.") from None


@router.get("/admin/crm/directory")
async def directory(db: Reading, who: Staff) -> list[dict]:
    return await management.directory(db)


@router.get("/admin/crm/assigned")
async def assigned(db: Reading, who: Staff) -> list[dict]:
    return await management.assigned(db, who)


@router.get("/admin/crm/assigned/{lead_id}")
async def assigned_detail(db: DB, who: Staff, lead_id: UUID) -> dict:
    return await management.task(db, who, lead_id)


@router.post("/admin/crm/assigned/{lead_id}")
async def assigned_note(db: DB, who: Staff, lead_id: UUID, data: AssignedNote) -> dict:
    return await management.task(db, who, lead_id, data.note)
