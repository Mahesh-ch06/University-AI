"""Named staff, optimistic lead updates and the admissions timeline."""

import hashlib
import json
import re
import secrets
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, text

from app.config import settings
from app.models.lead import ProspectiveLead
from app.schemas.crm import Timeline, Update


def staff(key: str) -> tuple[str, str, str] | None:
    """Server-only registry of independent high-entropy keys (SHA-256 digests) and TOTP seeds."""
    from app.services.staff_access import Principal, decrypt
    if isinstance(key,Principal):
        return (key.actor, "admin" if key.superuser else "staff",
                decrypt(key.encrypted) if key.superuser else "")
    if settings.CRM_EMAIL_AUTH:
        return None
    if not settings.CRM_STAFF or not key or len(key) < 32 or key == settings.ADMIN_API_KEY:
        return None
    try:
        registry = json.loads(settings.CRM_STAFF)
        digest = hashlib.sha256(key.encode()).hexdigest()
        for actor, record in registry.items():
            if (
                re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", actor)
                and secrets.compare_digest(digest, record["key_sha256"])
                and record["role"] in ("admin", "staff")
            ):
                seed = record.get("totp") or ""
                return actor, record["role"], seed if re.fullmatch("[A-Z2-7]{32,128}", seed) else ""
    except (ValueError, AttributeError, TypeError, KeyError):
        return None
    return None


def actor(key):
    return (staff(key) or ("Shared admin",))[0]


def can_export_private(key):
    return (staff(key) or ("", ""))[1] == "admin"


async def audit(db, who, action, outcome, counts, op=None):
    await db.execute(
        text("""INSERT INTO crm_audit(operation_id,actor,action,outcome,counts)
        VALUES(:op,:actor,:action,:outcome,cast(:counts as jsonb))"""),
        {
            "op": op or uuid4(),
            "actor": who,
            "action": action,
            "outcome": outcome,
            "counts": json.dumps(counts),
        },
    )


async def history(db, lead_id):
    row = (
        (
            await db.execute(
                text("""SELECT w.*, l.created_at captured, l.status, l.conversation_id, r.status registration,
            r.system_id, r.course, r.reason registration_reason
          FROM prospective_leads l LEFT JOIN crm_work w ON w.lead_id=l.id
          LEFT JOIN university_registrations r ON r.lead_id=l.id WHERE l.id=:id
          ORDER BY r.updated_at DESC LIMIT 1"""),
                {"id": lead_id},
            )
        )
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(404, "Lead not found")
    events = (
        (
            await db.execute(
                text("""
        SELECT actor,kind,detail,created_at FROM crm_activity WHERE lead_id=:id
        UNION ALL SELECT coalesce(owner,'Unassigned'),'Follow-up',question,created_at
          FROM counsellor_followups WHERE lead_id=:id
        UNION ALL SELECT coalesce(e.staff,'Staff'),'Callback · '||e.action,
            coalesce(e.note,e.new_value,f.topic),e.created_at FROM counsellor_followup_events e
            JOIN counsellor_followups f ON f.id=e.task_id WHERE f.lead_id=:id
        UNION ALL SELECT 'Student','Enquiry',coalesce(metadata->>'request_type',source),created_at
          FROM prospective_leads WHERE id=:id
        UNION ALL SELECT 'Student','Chat',left(m.content,160),m.created_at
          FROM messages m JOIN prospective_leads l ON l.conversation_id=m.conversation_id
          WHERE l.id=:id AND m.role='user' AND m.metadata->>'superseded' IS DISTINCT FROM 'true'
        ORDER BY created_at DESC LIMIT 100"""),
                {"id": lead_id},
            )
        )
        .mappings()
        .all()
    )
    return Timeline(work=dict(row), items=[dict(x) for x in events])


async def activity(db, lead_id, who, kind, detail):
    await db.execute(
        text("""INSERT INTO crm_activity(lead_id,actor,kind,detail)
        VALUES(:id,:who,:kind,:detail)"""),
        {"id": lead_id, "who": who, "kind": kind, "detail": detail},
    )


def contactable(lead):
    meta = lead.metadata_ or {}
    flags = [meta[k] for k in ("consent", "consent_given") if k in meta]
    return (
        lead.status != "do_not_contact"
        and "cancelled_at" not in meta
        and bool(flags)
        and all(flag is True for flag in flags)
    )


async def reveal(db, lead_id, who):
    lead = await db.get(ProspectiveLead, lead_id)
    if not lead or not contactable(lead):
        raise HTTPException(409, "Contact permission unavailable. Refresh this record.")
    await activity(db, lead_id, who, "Contact", "Viewed contact details")
    return {"phone": lead.phone, "email": lead.email or ""}


async def update(db, lead_id, change: Update, who: str):
    lead = await db.scalar(select(ProspectiveLead).where(ProspectiveLead.id == lead_id).with_for_update())
    if not lead:
        raise HTTPException(404, "Lead no longer available")
    if (change.due_at or change.next_action) and not contactable(lead):
        raise HTTPException(409, "Contact permission is missing or withdrawn. Clear the reminder.")
    existing = await db.scalar(text("SELECT version FROM crm_work WHERE lead_id=:id"), {"id": lead_id})
    assignee = None
    if settings.CRM_EMAIL_AUTH and change.owner:
        assignee = await db.scalar(text("""SELECT u.id FROM crm_users u JOIN crm_roles r ON r.name=u.role
            WHERE u.status='active' AND u.handle=:owner AND r.permissions && ARRAY['assigned','students']"""),
            {"owner": change.owner})
        if assignee is None:
            raise HTTPException(422, "Select an active lead owner or clear the assignment.")
    if change.version != (existing or 0):
        raise HTTPException(409, "Another counsellor changed this record. Reopen it before saving.")
    await db.execute(
        text("""INSERT INTO crm_work(lead_id,owner,next_action,due_at,country,timezone,hours)
        VALUES (:id,nullif(:owner,''),:next_action,:due_at,:country,:timezone,:hours)
        ON CONFLICT(lead_id) DO UPDATE SET owner=excluded.owner,next_action=excluded.next_action,
        due_at=excluded.due_at,country=excluded.country,timezone=excluded.timezone,hours=excluded.hours,
        updated_at=now(),version=crm_work.version+1"""),
        dict(id=lead_id, **change.model_dump()),
    )
    if settings.CRM_EMAIL_AUTH:
        await db.execute(text("UPDATE crm_work SET assignee_id=:uid WHERE lead_id=:id"),
                         {"uid":assignee, "id":lead_id})
    await activity(
        db,
        lead_id,
        who,
        "Assignment",
        f"{change.owner or 'Unassigned'} · {change.next_action or 'No reminder'}",
    )
    if change.note:
        await activity(db, lead_id, who, "Note", change.note)
    return await history(db, lead_id)


async def review(db, feedback_id, who, done):
    if done:
        await db.execute(
            text("""INSERT INTO crm_reviews(feedback_id,actor)
            SELECT id,:who FROM feedback WHERE id=:id ON CONFLICT DO NOTHING"""),
            {"id": feedback_id, "who": who},
        )
    else:
        await db.execute(text("DELETE FROM crm_reviews WHERE feedback_id=:id"), {"id": feedback_id})
