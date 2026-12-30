"""Super-admin administration and restricted, assignment-scoped counsellor work."""

import re

from fastapi import HTTPException
from sqlalchemy import text

from app.config import settings
from app.services import crm_work
from app.services import staff_access as access
from app.services import staff_delivery as delivery


async def rows(db, sql, **params):
    return [dict(r) for r in (await db.execute(text(sql), params)).mappings()]


async def log(db, who, all_staff=False):
    return await rows(
        db,
        """SELECT coalesce(a.handle,'System') actor, t.handle target,
                  e.action,e.occurred_at FROM crm_security_events e
                  LEFT JOIN crm_users a ON a.id=e.actor LEFT JOIN crm_users t ON t.id=e.target
                  WHERE :all_staff OR e.actor=:id OR e.target=:id ORDER BY e.occurred_at DESC LIMIT 100""",
        id=who.uid,
        all_staff=all_staff,
    )


async def panel(db, who):
    return {
        "users": await rows(
            db,
            """SELECT id,email,display_name AS name,handle,team,role,phone,
                     primary_owner,status,created_at,last_login,
                     (SELECT count(*) FROM crm_work WHERE assignee_id=u.id) assigned
                     FROM crm_users u ORDER BY primary_owner DESC,created_at""",
        ),
        "roles": await rows(
            db,
            "SELECT name,permissions,built_in FROM crm_roles ORDER BY built_in DESC,name",
        ),
        "invitations": await rows(
            db,
            """SELECT u.handle,i.kind,i.delivery,i.email_id,i.created_at,i.expires_at,
                     i.used_at FROM crm_invitations i JOIN crm_users u ON u.id=i.user_id
                     ORDER BY i.created_at DESC LIMIT 100""",
        ),
        "events": await log(db, who, True),
        "permissions": sorted(access.PERMISSIONS),
        "sender": settings.RESEND_FROM_EMAIL,
        "configured": delivery.email_ready(),
        "provider": delivery.provider_ready(),
        "cleanup": settings.CRM_CLEANUP,
    }


async def directory(db):
    return await rows(
        db,
        """SELECT handle,display_name AS name FROM crm_users u JOIN crm_roles r ON r.name=u.role
        WHERE status='active' AND (r.permissions && ARRAY['assigned','students']) ORDER BY handle""",
    )


async def revoke(db, uid):
    await access.expire(db, uid)
    await db.execute(text("DELETE FROM crm_sessions WHERE user_id=:id"), {"id": uid})
    await access.forget_browsers(db, uid)


async def authorize(db, who, code, ip):
    await access.throttle(db, "staff_change", ip, str(who.uid), 15)
    await db.execute(text("SELECT pg_advisory_xact_lock(48530112)"))
    # Recheck after serializing promotions/suspensions.
    current = await db.scalar(
        text("""SELECT 1 FROM crm_users u JOIN crm_sessions s ON s.user_id=u.id
                WHERE u.id=:id AND role='Super Admin' AND status='active'
                AND s.digest=:d AND expires_at>now()"""),
        {"id": who.uid, "d": access.digest(who)},
    )
    problem = (
        await access.spend(db, who.actor, access.decrypt(who.encrypted), code)
        if current
        else "Your access has changed. Sign in again."
    )
    if problem:
        await access.event(db, "staff_change_denied", who.uid)
        await db.commit()
        raise HTTPException(403, problem)
    await access.not_a_failure(db, "staff_change", ip, str(who.uid))


async def manage(db, who, data, ip, tasks):
    await authorize(db, who, data.code, ip)
    action = data.action
    uid = who.uid if action == "test" else data.user_id
    params = {
        "name": data.name.strip(),
        "team": data.team.strip(),
        "phone": data.phone.strip(),
        "role": data.role.strip(),
        "handle": data.handle,
        "email": str(data.email or "").lower(),
        "id": uid,
    }
    if action == "role":
        grants = set(data.permissions)
        if (
            not re.fullmatch(r"[A-Za-z][A-Za-z0-9 _-]{1,39}", params["role"])
            or not grants
            or not grants <= access.PERMISSIONS
            or grants == {"exports"}
            or ("assigned" in grants and len(grants) > 1)
            or ("exports" in grants and not grants & {"students", "chats"})
        ):
            raise HTTPException(
                422, "Choose a valid role name and compatible permissions."
            )
        saved = await db.scalar(
            text("""INSERT INTO crm_roles(name,permissions) VALUES(:role,:grants)
               ON CONFLICT (name) DO UPDATE SET permissions=excluded.permissions
               WHERE NOT crm_roles.built_in RETURNING name"""),
            dict(params, grants=sorted(grants)),
        )
        if not saved:
            raise HTTPException(409, "Built-in roles cannot be edited.")
        await db.execute(
            text("""DELETE FROM crm_sessions WHERE user_id IN
                 (SELECT id FROM crm_users WHERE role=:role)"""),
            params,
        )
        await access.event(db, "role_updated " + saved, who.uid)
        await db.commit()
        return {"status": "saved"}
    if action in ("invite", "edit") and (
        not params["name"]
        or not await db.scalar(text("SELECT 1 FROM crm_roles WHERE name=:role"), params)
    ):
        raise HTTPException(422, "Enter a display name and select an existing role.")
    if action == "invite":
        if (
            not data.email
            or not data.handle
            or not delivery.email_ready()
            or not delivery.provider_ready()
        ):
            raise HTTPException(
                422, "Check the email, staff handle and email service configuration."
            )
        target = (
            await db.execute(
                text("""INSERT INTO crm_users(email,display_name,handle,role,team,phone)
                  VALUES(:email,:name,:handle,:role,:team,:phone) ON CONFLICT DO NOTHING RETURNING *"""),
                params,
            )
        ).first()
        if not target:
            raise HTTPException(409, "Email or staff handle already registered.")
        return {"status": await access.issue(db, target, who.uid)}
    target = (
        await db.execute(
            text("SELECT * FROM crm_users WHERE id=:id FOR UPDATE"), params
        )
    ).first()
    if not target:
        raise HTTPException(404, "Select a staff member.")
    if action in ("details", "notice", "test"):
        if target.status != "active":
            raise HTTPException(409, "Select an active staff member.")
        if not delivery.email_ready():
            raise HTTPException(
                503, "Check the Resend key, sender and staff login URL in Render."
            )
        if action == "notice" and (
            not data.message.strip()
            or re.search(
                r"[<>@]|://|www[.]|\b[\w-]+[.][a-z]{2,}\b|\b[0-9]{6}\b",
                data.message,
                re.IGNORECASE,
            )
        ):
            raise HTTPException(
                422, "Use plain text without email addresses, links, codes or markup."
            )
        return {
            "status": await access.send_notice(
                db, target, action, who.uid, data.message.strip(), data.test_template
            )
        }
    if action in ("resend", "reset"):
        if target.status != ("pending" if action == "resend" else "active"):
            raise HTTPException(
                409, "Refresh the account status before sending this email."
            )
        if not delivery.email_ready() or not delivery.provider_ready():
            raise HTTPException(503, "Check staff email and authentication settings.")
        return {"status": await access.issue(db, target, who.uid)}
    if action == "transfer":
        recipient = await db.scalar(
            text("""SELECT handle FROM crm_users u JOIN crm_roles r ON r.name=u.role
           WHERE id=:id AND status='active' AND r.permissions && ARRAY['students','assigned']"""),
            {"id": data.recipient_id},
        )
        if not recipient or data.recipient_id == uid:
            raise HTTPException(
                422, "Select another active team member with student access."
            )
        result = await db.execute(
            text("""UPDATE crm_work SET assignee_id=:new,owner=:handle,version=version+1,
                 updated_at=now() WHERE assignee_id=:old"""),
            {"old": uid, "new": data.recipient_id, "handle": recipient},
        )
        await access.event(db, "transferred_to " + recipient, who.uid, uid)
        await db.commit()
        if result.rowcount:
            access.queue_notification(tasks, "transfer", data.recipient_id, who.uid)
        return {"status": f"Transferred {result.rowcount} students"}
    if (target.primary_owner or uid == who.uid) and (
        action == "suspend" or (action == "edit" and params["role"] != target.role)
    ):
        raise HTTPException(403, "The primary owner and your own access are protected.")
    if action == "edit":
        await db.execute(
            text(
                "UPDATE crm_users SET display_name=:name,team=:team,phone=:phone,role=:role WHERE id=:id"
            ),
            params,
        )
    elif action in ("suspend", "restore"):
        if (target.status == "suspended") != (action == "restore"):
            raise HTTPException(409, "Refresh the staff list before continuing.")
        state = (
            "suspended"
            if action == "suspend"
            else ("active" if target.auth_id else "pending")
        )
        await db.execute(
            text("UPDATE crm_users SET status=:s WHERE id=:id"), dict(params, s=state)
        )
    await revoke(db, uid)
    await access.event(
        db, action + (" · " + params["role"] if action == "edit" else ""), who.uid, uid
    )
    await db.commit()
    if target.auth_id:
        access.queue_notification(tasks, action, uid, who.uid)
    return {"status": "saved"}


async def assigned(db, who):
    return await rows(
        db,
        """SELECT l.id,l.name,l.program_interest,l.status,w.due_at,w.next_action
                FROM prospective_leads l JOIN crm_work w ON w.lead_id=l.id
                WHERE w.assignee_id=:id ORDER BY w.due_at ASC NULLS LAST,l.created_at DESC""",
        id=who.uid,
    )


async def task(db, who, lead_id, note=None):
    member = await db.scalar(
        text("""SELECT 1 FROM crm_work WHERE lead_id=:lead
              AND assignee_id=:id FOR SHARE"""),
        {"lead": lead_id, "id": who.uid},
    )
    if not member:
        raise HTTPException(404, "Assignment unavailable.")
    if note:
        await crm_work.activity(db, lead_id, who.actor, "Follow-up", note)
        await access.event(db, "assigned_note", who.uid)
    timeline = await crm_work.history(db, lead_id)
    messages = await rows(
        db,
        """SELECT role,content,created_at FROM messages
            WHERE conversation_id=:id AND role IN ('user','assistant') AND metadata->>'superseded' IS DISTINCT FROM 'true'
            ORDER BY created_at DESC LIMIT 100""",
        id=timeline.work.get("conversation_id"),
    )
    return {"timeline": timeline, "messages": list(reversed(messages))}
