"""Lasting storage for what the admissions agent knows about a student.

The agent keeps profiles and recent messages in Redis (or server memory), which forget after
24 hours or a restart. These functions put the same information in PostgreSQL so that:
  * a returning student is still known (name, mobile number, course, marks),
  * Settings > My details shows the same values the chat uses,
  * a chat reopened later still has its context.

Profiles are stored in the existing `user_memories` table, one row per field, with the key
prefix "agent." (no new table, no migration).
"""
import json
import logging
import uuid

from sqlalchemy import and_, or_, select, text

from app.db.grouped import Grouped
from app.db.session import async_session_factory, only_reading, saving_place
from app.models.lead import ProspectiveLead
from app.models.memory import UserMemory
from app.sru_agent import config as agent_config

logger = logging.getLogger(__name__)

PREFIX = "agent."
# Small facts only. The last fee estimate is recalculated on demand, so it is not stored.
DURABLE_KEYS = ("name", "phone", "program_interest", "percent", "board", "board_label",
                "board_key", "academic_stage", "stage_label", "raw_marks", "max_marks",
                "is_projected", "admission_route", "route_label", "scholarship_percent",
                "last_active_at", "eapcet_rank", "jee_percentile", "ib_score", "city", "jee_rank",
                "is_parent", "language", "phone_saved", "last_lead_id", "last_lead_type",
                "last_lead_key", "open_request",
                # False in a session started with "Start afresh": the name is on file for the contact form
                # and callbacks, but the conversation does not address the student by it (v4.10.0)
                "address_by_name",
                # admission journey (see sru_agent/journey.py)
                "stream", "marks_confirmed", "degree_percent", "no_entrance", "academic_conv", "saved_academic",
                "saved_academic_conv",
                # hostel interest and regional personalization (docs/74)
                "home_state", "hostel_interested", "hostel_interest_at", "state_captured_at",
                "state_form_declined",
                # adaptive language intelligence (docs/75): explicit preferences, and apart the detected language
                "preferred_language", "preferred_script", "auto_language_switch", "language_preference_updated_at",
                "last_detected_language", "language_onboarding", "preferred_language_other",
                # Contact opt-in, pending number and delivery receipt (sru_agent/contact_leads.py)
                "contact_consent_at", "contact_lead_id", "contact_lead_phone",
                # the application number from the university's CRM: this chat may ask about its fee (docs/126)
                "application",
                # the student asked not to be called: no callback is offered again unless they ask for one
                "no_calls",
                # which of the six approved "why SRU" answers this student has still to see (sru_agent/why_sru.py)
                "why_sru_bag")
_last_saved: dict[str, dict] = {}


def _durable(profile: dict) -> dict:
    out = {}
    for key in DURABLE_KEYS:
        value = profile.get(key)
        if value in (None, ""):
            continue
        encoded = json.dumps(value, ensure_ascii=False)
        out[key] = encoded
    return out


async def load_profile(session_id: str) -> dict:
    async with async_session_factory() as db:
        await only_reading(db)
        rows = (await db.execute(
            select(UserMemory).where(UserMemory.session_id == session_id,
                                     UserMemory.memory_key.like(PREFIX + "%")))).scalars().all()
    profile = {}
    for row in rows:
        try:
            profile[row.memory_key[len(PREFIX):]] = json.loads(row.memory_value)
        except (TypeError, ValueError):
            continue
    _last_saved[session_id] = _durable(profile)
    return profile


async def _save_rows(*wanted: tuple[str, str, dict, str | None]) -> None:
    """For each (session, start of the key, {key: value}, conversation or None): the rows whose key starts like that
    become exactly these. The rows of several students go in one transaction."""
    from app.config import settings

    async with async_session_factory() as db:
        if settings.CRM_CLEANUP and (chats := [c for *_, c in wanted if c]):
            # Take the write lock before checking the retirement marker so cleanup cannot race this save.
            await db.execute(text("LOCK TABLE user_memories IN ROW EXCLUSIVE MODE"))
            retired = {str(c) for c in (await db.scalars(text(
                "SELECT conversation_id FROM crm_retired WHERE conversation_id = ANY(cast(:ids AS uuid[]))"),
                {"ids": chats})).all()}
            wanted = tuple(w for w in wanted if w[3] not in retired)
        newest = {(session_id, start): values for session_id, start, values, _ in wanted}
        if not newest:
            return
        rows = (await db.execute(select(UserMemory).where(or_(*(
            and_(UserMemory.session_id == session_id, UserMemory.memory_key.like(start + "%"))
            for session_id, start in newest))))).scalars().all()
        for (session_id, start), values in sorted(newest.items(), key=lambda item: item[0]):
            existing = {row.memory_key: row for row in rows
                        if row.session_id == session_id and row.memory_key.startswith(start)}
            for key, value in values.items():
                row = existing.pop(key, None)
                if row is None:
                    db.add(UserMemory(id=uuid.uuid4(), session_id=session_id, memory_key=key, memory_value=value,
                                      consented=True))
                elif row.memory_value != value:
                    row.memory_value = value
            for row in existing.values():
                await db.delete(row)
        await db.commit()


_save_together = Grouped(lambda *wanted: _save_rows(*wanted), saving_place)


async def save_profile(session_id: str, profile: dict) -> None:
    wanted = _durable(profile)
    before = _last_saved.get(session_id)
    if before == wanted and agent_config.AGENT_LOCAL_CACHE:
        return  # nothing changed: no database round trip (with several instances another one may have written since)
    await _save_together((session_id, PREFIX, {PREFIX + key: value for key, value in wanted.items()}, None))
    _last_saved[session_id] = wanted
    if len(_last_saved) > 5000:  # keep the change-detection cache small
        for key in list(_last_saved)[:1000]:
            _last_saved.pop(key, None)


async def load_history(session_id: str, conversation_id: str) -> list:
    """The last messages of a saved conversation, in the shape the agent's memory uses."""
    from app.models.conversation import Conversation
    from app.services import conversation_service

    try:
        conv_uuid = uuid.UUID(str(conversation_id))
    except (TypeError, ValueError):
        return []
    async with async_session_factory() as db:
        await only_reading(db)
        owner = (await db.execute(select(Conversation.session_id).where(Conversation.id == conv_uuid))).scalar()
        if owner != session_id:
            return []  # never read another student's conversation
        messages = await conversation_service.get_recent_messages(db, conv_uuid, limit=12)
    history = []
    for m in messages:
        role = "user" if m["role"] == "user" else "model"
        if not m.get("content") or (role == "model" and not history):
            continue
        if role == "model" and history[-1]["role"] == "model":      # Buddy went on by itself (memory.add_to_last_reply)
            history[-1]["text"] += "\n\n" + m["content"]
            continue
        history.append({"role": role, "text": m["content"],
                        **{k: v for k, v in (m.get("metadata") or {}).items() if k in ("applicant", "scenario") and v}})
    return history


async def update_lead_contact(lead_id: str, name: str | None = None, phone: str | None = None) -> bool:
    """The student corrected their name or mobile number: fix the saved callback / visit request too."""
    try:
        lead_uuid = uuid.UUID(str(lead_id))
    except (TypeError, ValueError):
        return False
    async with async_session_factory() as db:
        lead = await db.get(ProspectiveLead, lead_uuid)
        if lead is None:
            return False
        meta = dict(lead.metadata_ or {})
        if phone and phone != lead.phone:
            meta["previous_phone"] = lead.phone
            lead.phone = phone
        if name and name != lead.name:
            lead.name = name
        lead.metadata_ = meta
        await db.commit()
    logger.info("Lead %s contact details updated by the student", lead_id)
    return True


# ---- Conversation workflow state (v4.15.0) -------------------------------------------------------------------
# The state of one conversation (programme, marks, fee steps, selections) in `user_memories` under the session,
# key "cstate.<conversation id>", in numbered pieces of 240 characters (memory_value is VARCHAR(255)): no new
# table, no migration. Read only when the cache no longer has it (a conversation continued later).
STATE_PREFIX = "cstate."
STATE_CHUNK = 240


async def save_conversation_state(session_id: str, conversation_id: str, state: dict) -> None:
    encoded = json.dumps(state, ensure_ascii=False, default=str)
    parts = [encoded[i:i + STATE_CHUNK] for i in range(0, len(encoded), STATE_CHUNK)] or [""]
    base = f"{STATE_PREFIX}{conversation_id}"
    rows = {base: json.dumps({"__pieces__": len(parts)}), **{f"{base}#{i}": part for i, part in enumerate(parts)}}
    await _save_together((session_id, base, rows, str(conversation_id)))


async def load_conversation_state(session_id: str, conversation_id: str) -> dict:
    base = f"{STATE_PREFIX}{conversation_id}"
    async with async_session_factory() as db:
        await only_reading(db)
        rows = (await db.execute(select(UserMemory).where(
            UserMemory.session_id == session_id, UserMemory.memory_key.like(base + "%")))).scalars().all()
    values = {row.memory_key: row.memory_value for row in rows}
    try:
        n = int(json.loads(values[base])["__pieces__"])
        state = json.loads("".join(values[f"{base}#{i}"] for i in range(n)))
    except (KeyError, TypeError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}
