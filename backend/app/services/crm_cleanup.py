"""Bounded, transactional data controls. No client-supplied identifiers in SQL text."""

import hashlib
import json
import secrets
from datetime import UTC, datetime, time, timedelta
from uuid import uuid4

import pyotp
from fastapi import HTTPException
from sqlalchemy import text

from app.config import settings
from app.schemas.crm import Confirm, Impact, Receipt, Scope
from app.services.crm_reports import IST
from app.services.crm_work import audit, staff

# Foreign keys with SET NULL can silently retain copied content. Exclude linked records instead.
ROOTS = {
    "chats": ("conversations", "updated_at"),
    "lost_leads": ("prospective_leads", "created_at"),
    "events": ("crm_events", "occurred_at"),
}
RULES = {
    "chats": """
        NOT EXISTS (SELECT FROM feedback f WHERE f.conversation_id=r.id AND f.created_at>=:cut)
        AND NOT EXISTS (SELECT FROM crm_reviews v JOIN feedback f ON v.feedback_id=f.id
              WHERE f.conversation_id=r.id AND v.reviewed_at>=:cut)
        AND NOT EXISTS (SELECT FROM prospective_leads l WHERE l.conversation_id=r.id
            OR l.metadata->>'repeat_conversation_id'=r.id::text)
        AND NOT EXISTS (SELECT FROM evaluation_records e WHERE e.conversation_id=r.id OR
            e.message_id IN (SELECT id FROM messages WHERE conversation_id=r.id))
        AND NOT EXISTS (SELECT FROM pending_agent_tasks t WHERE t.conversation_id=r.id AND t.status='pending')
        AND NOT EXISTS (SELECT FROM messages m WHERE m.conversation_id=r.id AND m.created_at>=:cut)
        AND NOT EXISTS (SELECT FROM user_memories u WHERE u.session_id=r.session_id
            AND u.memory_key LIKE 'cstate.'||r.id::text||'%' AND u.updated_at>=:cut)
    """,
    "lost_leads": """
        r.status='lost' AND NOT (coalesce(r.metadata,'{}'::jsonb) ?| array['cancelled_at','retention_hold'])
        -- A closed task can still have an offer receipt, notes or an approved answer.
        AND NOT EXISTS (SELECT FROM counsellor_followups f WHERE f.lead_id=r.id)
        AND NOT EXISTS (SELECT FROM crm_work w WHERE w.lead_id=r.id AND
            (w.due_at IS NOT NULL OR w.updated_at>=:cut))
        AND NOT EXISTS (SELECT FROM crm_activity a WHERE a.lead_id=r.id AND a.created_at>=:cut)
        AND NOT EXISTS (SELECT FROM conversations c WHERE c.id=r.conversation_id AND c.updated_at>=:cut)
        AND NOT (coalesce(r.metadata,'{}'::jsonb) ?| array['last_requested_at','retention_hold','suppressed','withdrawn'])
        AND NOT (coalesce(r.metadata,'{}'::jsonb) @> '{"consent": false}' OR coalesce(r.metadata,'{}'::jsonb) @> '{"consent_given": false}')
    """,
    "events": "TRUE",
}
CHILDREN = {
    "chats": {
        **{
            t: "conversation_id=ANY(:ids)"
            for t in (
                "messages",
                "feedback",
                "agent_runs",
                "calculation_scenarios",
                "conversation_summaries",
                "pending_agent_tasks",
            )
        },
        "crm_reviews": "feedback_id IN (SELECT id FROM feedback WHERE conversation_id=ANY(:ids))",
        "turn_telemetry": "conversation_id=ANY(:str_ids)",
        "user_memories": """EXISTS (SELECT FROM conversations c WHERE c.id=ANY(:ids)
            AND c.session_id=user_memories.session_id AND (memory_key='cstate.'||c.id::text
            OR memory_key LIKE 'cstate.'||c.id::text||'#%'))""",
    },
    "lost_leads": {t: "lead_id=ANY(:ids)" for t in ("counsellor_followups", "crm_work", "crm_activity")},
    "events": {},
}


def identity(key):
    person = staff(key)
    if not settings.CRM_CLEANUP or not person or person[1] != "admin" or len(person[2]) < 32:
        raise HTTPException(403, "Cleanup requires a named administrator with an enrolled authenticator.")
    return person[0], person[2]


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


async def inventory(db, scope: Scope):
    table, column = ROOTS[scope.resource]
    cut = datetime.combine(scope.before, time.min, IST)
    if cut > datetime.now(UTC) or (scope.conversation_id and scope.resource != "chats"):
        raise HTTPException(422, "Choose a valid cutoff through today. The cutoff day is retained.")
    base = f"r.{column}<:cut"
    params = {"cut": cut}
    if scope.conversation_id:
        base += " AND r.id=:target"
        params["target"] = scope.conversation_id
    rule = RULES[scope.resource]
    protected = await db.scalar(text(f"SELECT count(*) FROM {table} r WHERE {base} AND NOT ({rule})"), params)
    rows = (
        await db.execute(
            text(f"""SELECT id, r.xmin::text AS version FROM {table} r
        WHERE {base} AND ({rule}) ORDER BY r.{column}, id LIMIT 100"""),
            params,
        )
    ).all()
    ids = [r.id for r in rows]
    counts = {table: len(ids)}
    signature = [scope.model_dump_json(), [(str(r.id), r.version) for r in rows]]
    keys = {"ids": ids, "str_ids": [str(i) for i in ids]}
    if ids:
        for name, condition in CHILDREN[scope.resource].items():
            # xmin changes on every UPDATE. ctid also detects replacements within the same table.
            count, fingerprint = (
                await db.execute(
                    text(f"""SELECT count(*),
                md5(string_agg(ctid::text||'/'||xmin::text,',' ORDER BY ctid))
                FROM {name} WHERE {condition}"""),
                    keys,
                )
            ).one()
            if count:
                counts[name] = count
                signature.append((name, count, fingerprint))
    return keys, counts, protected, digest(json.dumps(signature))


def phrase(scope, n):
    return f"DELETE {n} {scope.resource.upper().replace('_', ' ')}"


async def preview(db, scope, key):
    who, _ = identity(key)
    keys, counts, protected, fingerprint = await inventory(db, scope)
    token, op = secrets.token_urlsafe(32), uuid4()
    expiry = datetime.now(UTC) + timedelta(minutes=5)
    await db.execute(text("DELETE FROM crm_previews WHERE expires_at<now()-interval '1 day'"))
    await db.execute(
        text("""INSERT INTO crm_previews(id,actor,digest,token_digest,expires_at)
                VALUES(:id,:who,:digest,:token,:expiry)"""),
        {"id": op, "who": who, "digest": fingerprint, "token": digest(token + key), "expiry": expiry},
    )
    await audit(db, who, "preview", "previewed", counts, op)
    return Impact(
        id=op,
        token=token,
        counts=counts,
        expires=expiry,
        protected=protected,
        phrase=phrase(scope, len(keys["ids"])),
    )


async def confirm(db, data: Confirm, key):
    who, seed = identity(key)
    args = {"id": data.id, "who": who}
    row = (
        (await db.execute(text("SELECT * FROM crm_previews WHERE id=:id AND actor=:who FOR UPDATE"), args))
        .mappings()
        .first()
    )
    if not row or not secrets.compare_digest(row["token_digest"], digest(data.token + key)):
        raise HTTPException(403, "Invalid preview.")
    if row["consumed"]:
        counts = await db.scalar(
            text("""SELECT counts FROM crm_audit WHERE operation_id=:id
            AND actor=:who AND outcome='committed'"""),
            args,
        )
        if counts:
            return Receipt(id=data.id, counts=counts, outcome="committed")
        raise HTTPException(409, "Preview expired. Review again.")
    now = datetime.now(UTC)
    if row["expires_at"] <= now or row["attempts"] >= 3:
        raise HTTPException(409, "Preview expired. Review again.")
    try:
        verified = pyotp.TOTP(seed).verify(data.code, for_time=now)
    except (TypeError, ValueError):
        verified = False
    if verified:
        counter = int(now.timestamp()) // 30
        verified = await db.scalar(
            text("""INSERT INTO crm_mfa VALUES (:who,:counter)
             ON CONFLICT (actor) DO UPDATE SET last_counter=excluded.last_counter
             WHERE crm_mfa.last_counter<excluded.last_counter RETURNING true"""),
            {"who": who, "counter": counter},
        )
    if not verified:
        await db.execute(text("UPDATE crm_previews SET attempts=attempts+1 WHERE id=:id"), args)
        await audit(db, who, "cleanup", "denied", {}, data.id)
        await db.commit()
        raise HTTPException(403, "Enter a fresh authenticator code.")
    await db.execute(text("UPDATE crm_previews SET consumed=true WHERE id=:id"), args)
    scope = data.scope
    table = ROOTS[scope.resource][0]
    # Only one short, bounded maintenance transaction. Fail rather than wait behind a writer.
    await db.execute(text("SET LOCAL lock_timeout='2s'"))
    await db.execute(text("SET LOCAL statement_timeout='8s'"))
    lock = {table, *CHILDREN[scope.resource]}
    if scope.resource != "events":
        lock.update({"conversations", "prospective_leads", "evaluation_records"})
    await db.execute(text("LOCK TABLE " + ", ".join(sorted(lock)) + " IN SHARE ROW EXCLUSIVE MODE"))
    keys, counts, _, fingerprint = await inventory(db, scope)
    ids = keys["ids"]
    if (
        not ids
        or row["digest"] != fingerprint
        or data.phrase != phrase(scope, len(ids))
        or row["expires_at"] <= datetime.now(UTC)
    ):
        await audit(db, who, "cleanup", "changed", {}, data.id)
        await db.commit()
        raise HTTPException(409, "The records or confirmation changed. Review again.")
    sessions = []
    if scope.resource == "chats":
        sessions = (
            await db.execute(text("SELECT id, session_id FROM conversations WHERE id=ANY(:ids)"), keys)
        ).all()
        await db.execute(
            text("INSERT INTO crm_retired SELECT id,now() FROM conversations WHERE id=ANY(:ids)"), keys
        )
        for name in ("turn_telemetry", "user_memories"):
            condition = CHILDREN["chats"][name]
            result = await db.execute(text(f"DELETE FROM {name} WHERE {condition}"), keys)
            if result.rowcount != counts.get(name, 0):
                raise HTTPException(409, "Data changed. Nothing removed.")
    result = await db.execute(text(f"DELETE FROM {table} WHERE id=ANY(:ids)"), keys)
    if result.rowcount != len(ids) or await db.scalar(
        text(f"SELECT count(*) FROM {table} WHERE id=ANY(:ids)"), keys
    ):
        raise HTTPException(409, "Data changed. Nothing removed.")
    for name, condition in CHILDREN[scope.resource].items():
        if name in ("crm_reviews", "user_memories"):
            continue  # their parent no longer exists. The FK or explicit delete was checked above.
        if await db.scalar(text(f"SELECT EXISTS(SELECT FROM {name} WHERE {condition})"), keys):
            raise HTTPException(409, "Dependent rows remain. Nothing removed.")
    await audit(db, who, scope.resource + "_" + scope.reason, "committed", counts, data.id)
    await db.commit()
    if sessions:
        from app.services import agent_bridge
        from app.sru_agent import memory

        for cid, session in sessions:
            agent_bridge._known_conversations.pop((session, str(cid)), None)
            await memory.evict_conversation(session, str(cid))
    return Receipt(id=data.id, counts=counts, outcome="committed")
