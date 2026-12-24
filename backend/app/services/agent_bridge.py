"""Bridge callbacks wiring the SRU agent to PostgreSQL persistence, leads, and knowledge search."""

import logging
import uuid
from datetime import datetime, timedelta, timezone

from app.db.grouped import Grouped
from app.db.session import saving_place

logger = logging.getLogger(__name__)

_known_conversations: dict = {}    # (session_id, conversation_id) -> True, for this server process
_creating_conversations: dict = {}  # conversation_id -> task creating its database row


async def agent_lead_saver(lead_data: dict) -> dict:
    """Persist a lead from the agent (callback, visit, or a mobile number the student shared), waiting for any
    in-flight conversation creation."""
    from sqlalchemy import select

    from app.db.session import async_session_factory
    from app.schemas.lead import LeadCreate
    from app.services import lead_service

    lead_data = dict(lead_data)
    owner_session = lead_data.pop("session_id_check", None)
    conv_id = lead_data.get("conversation_id")
    creating = _creating_conversations.get(str(conv_id)) if conv_id else None
    if creating is not None:
        try:
            await creating
        except Exception:
            pass
    async with async_session_factory() as session:
        if conv_id and owner_session:
            # A conversation id sent by the browser (contact form) is linked only when it is this student's own
            # chat and already saved: never another student's chat, and never a missing row (foreign key).
            from app.models.conversation import Conversation
            try:
                owner = (await session.execute(select(Conversation.session_id).where(
                    Conversation.id == uuid.UUID(str(conv_id))))).scalar()
            except (TypeError, ValueError):
                owner = None
            if owner != owner_session:
                lead_data["conversation_id"] = None
        lead_obj = LeadCreate(**lead_data)
        created = await lead_service.create_lead(session, lead_obj)
        return {"id": str(created.id), "status": created.status}


def _when(value):
    try:
        return datetime.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


async def agent_hostel_syncer(profile: dict) -> int:
    """Put the student's home state / hostel interest (from the chat) on their leads (docs/74)."""
    from app.db.session import async_session_factory
    from app.schemas.lead import canonical_home_state
    from app.services import lead_service

    try:
        state = canonical_home_state(profile.get("home_state"))
    except ValueError:
        state = None
    interested = profile.get("hostel_interested")
    async with async_session_factory() as session:
        return await lead_service.sync_hostel_fields(
            session, phone=profile.get("phone"), lead_id=profile.get("last_lead_id"), home_state=state,
            hostel_interested=interested if isinstance(interested, bool) else None,
            hostel_interest_at=_when(profile.get("hostel_interest_at")),
            state_captured_at=_when(profile.get("state_captured_at")))


async def agent_language_event_recorder(session_id: str, before: dict, after: dict, source: str) -> None:
    """One row per explicit language preference change (docs/75)."""
    from app.db.session import async_session_factory
    from app.services import language_service

    async with async_session_factory() as session:
        await language_service.record_event(session, session_id, before, after, source)


async def agent_language_syncer(profile: dict) -> int:
    """Put the student's explicit language preference (and the detected language) on their leads (docs/75)."""
    from app.db.session import async_session_factory
    from app.services import language_service

    async with async_session_factory() as session:
        return await language_service.sync_lead_language(
            session, phone=profile.get("phone"), lead_id=profile.get("last_lead_id"),
            preferred_language=profile.get("preferred_language"), preferred_script=profile.get("preferred_script"),
            last_detected_language=profile.get("last_detected_language"),
            updated_at=_when(profile.get("language_preference_updated_at")))


async def agent_lead_canceller(lead_id: str, reason: str = "") -> bool:
    """Mark a lead as do-not-contact when requested by the student."""
    from app.db.session import async_session_factory
    from app.services import lead_service

    async with async_session_factory() as session:
        lead = await lead_service.cancel_lead(session, uuid.UUID(str(lead_id)), reason)
        return lead is not None


def _remember_conversation(session_id: str, conversation_id: str) -> None:
    if len(_known_conversations) > 20000:
        _known_conversations.clear()
    _known_conversations[(session_id, conversation_id)] = True


async def _create_conversation_rows(*rows: dict) -> None:
    from app.db.session import async_session_factory
    from app.models.conversation import Conversation

    async with async_session_factory() as session:
        session.add_all([Conversation(**row) for row in rows])
        await session.commit()


_new_conversations = Grouped(_create_conversation_rows, saving_place)


async def _create_conversation_row(session_id: str, conv_uuid, title: str) -> None:
    await _new_conversations({"id": conv_uuid, "session_id": session_id, "title": title})


async def agent_conversation_resolver(session_id: str, conversation_id: str | None, message: str) -> str:
    """Resolve or create a persistent conversation before streaming starts."""
    try:
        from app.sru_agent import config as agent_config, memory as agent_memory

        clean_title = (message or "").strip()
        if len(clean_title) > 50:
            clean_title = clean_title[:47].rstrip() + "..."
        if not clean_title:
            clean_title = "Chat"

        conv_uuid = None
        if conversation_id:
            try:
                conv_uuid = uuid.UUID(conversation_id)
            except (ValueError, TypeError):
                conv_uuid = None
        if conv_uuid:
            from app.config import settings
            if settings.CRM_CLEANUP:
                from app.db.session import async_session_factory
                from sqlalchemy import text
                async with async_session_factory() as check:
                    if await check.scalar(text("SELECT 1 FROM crm_retired WHERE conversation_id=:id"), {"id":conv_uuid}):
                        conv_uuid = None
        if conv_uuid and (session_id, str(conv_uuid)) in _known_conversations:
            return str(conv_uuid)

        if conv_uuid is None and agent_config.AGENT_LOCAL_CACHE and agent_config.AGENT_BACKGROUND_WRITES:
            new_id = uuid.uuid4()
            task = agent_memory.in_background(
                _create_conversation_row(session_id, new_id, clean_title), "conversation create"
            )
            if task is not None:
                _creating_conversations[str(new_id)] = task
                task.add_done_callback(lambda _t, k=str(new_id): _creating_conversations.pop(k, None))
                _remember_conversation(session_id, str(new_id))
                agent_memory.seed_new_conversation(session_id, str(new_id))
                return str(new_id)

        from app.db.session import async_session_factory
        from app.services import conversation_service

        if conv_uuid:  # its first answer may still be on its way to the database (docs/118)
            from app.sru_agent.router import turns_saved
            await turns_saved(session_id, str(conv_uuid))
        async with async_session_factory() as session:
            conv = await conversation_service.get_or_create_conversation(
                session, session_id, conv_uuid, title=clean_title
            )
            await session.commit()
            if conv_uuid is None or conv.id != conv_uuid:
                agent_memory.seed_new_conversation(session_id, str(conv.id))
            _remember_conversation(session_id, str(conv.id))
            return str(conv.id)
    except Exception as err:
        logger.warning("agent_conversation_resolver error: %s", err)
        return conversation_id or ""


async def agent_turn_logger(
    session_id: str,
    conversation_id: str | None,
    user_text: str,
    answer: str,
    tools_used: list,
    cards: list | None = None,
    suggestions: list | None = None,
    started_at=None,
    channel: str | None = None,
    sources: list | None = None,
    message_id: str | None = None,
    user_message_id: str | None = None,
    user_metadata: dict | None = None,
    telemetry: dict | None = None,
    protected: str | None = None,
    provenance: dict | None = None,
) -> None:
    """Save one agent turn (user message, assistant answer, cards, sources, and optional telemetry)."""
    try:
        from app.config import settings
        from app.db.session import saving_session
        from app.services import conversation_service
        from app.sru_agent import config as agent_config

        creating = _creating_conversations.get(str(conversation_id)) if conversation_id else None
        if creating is not None:
            try:
                await creating
            except Exception:
                pass

        async def _save(with_telemetry: bool) -> None:
            async with saving_session() as session:
                conv_uuid = uuid.UUID(conversation_id) if conversation_id else None
                if conv_uuid and settings.CRM_CLEANUP:
                    from sqlalchemy import select, text
                    from app.models.conversation import Conversation
                    # A background answer arriving after cleanup must not recreate its conversation. Only a removed
                    # one is dropped: a conversation whose first save failed is created below, so the turn is kept.
                    if not await session.scalar(select(Conversation.id).where(
                            Conversation.id == conv_uuid, Conversation.session_id == session_id).with_for_update()):
                        if await session.scalar(text("SELECT 1 FROM crm_retired WHERE conversation_id=:id"), {"id": conv_uuid}):
                            return
                clean_title = (user_text or "").strip()
                if len(clean_title) > 50:
                    clean_title = clean_title[:47].rstrip() + "..."
                conv = await conversation_service.get_or_create_conversation(
                    session, session_id, conv_uuid, title=clean_title, keep_id=True
                )
                from app.sru_agent import intents as agent_intents
                if clean_title and not agent_intents.small_talk(user_text) and (
                    conv.title in ("New conversation", "Chat", "") or agent_intents.small_talk(conv.title)
                ):
                    conv.title = clean_title
                finished_at = datetime.now(timezone.utc)
                asked_at = started_at or finished_at
                if asked_at >= finished_at:
                    asked_at = finished_at - timedelta(milliseconds=1)

                edited_from = (user_metadata or {}).get("edited_from")
                if edited_from:
                    # Dec 2026 audit (finding 7): the edited turn is archived in THIS transaction, so it stays
                    # visible until its replacement is saved; a second copy of the same edit is not saved twice.
                    from app.services import message_actions
                    archived = await message_actions.supersede_for_edit(session, conv.id, edited_from,
                                                                        replacement_id=user_message_id)
                    if not archived:
                        logger.warning("edit not saved: the edited message is no longer the latest")
                        await session.rollback()
                        return

                await conversation_service.add_message(
                    session,
                    conv.id,
                    "user",
                    user_text,
                    created_at=asked_at,
                    metadata={k: v for k, v in (user_metadata or {}).items() if v} or None,
                    message_id=uuid.UUID(user_message_id) if user_message_id else None,
                    flush=False,  # the question and its answer travel together at the commit
                )
                await conversation_service.add_message(
                    session,
                    conv.id,
                    "assistant",
                    answer,
                    model=agent_config.AGENT_MODEL,
                    metadata={
                        **{k: v for k, v in (user_metadata or {}).items() if k in ("applicant", "scenario") and v},
                        "tools_used": tools_used,
                        "cards": cards or [],
                        "suggestions": suggestions or [],
                        **({"channel": channel} if channel else {}),
                        # an approved answer is shown alone when the chat is opened again; its source is for staff
                        **({"protected": protected, "provenance": provenance} if protected else {}),
                    },
                    sources=[
                        s for s in (sources or [])
                        if isinstance(s, dict) and s.get("document_id") and s.get("title")
                    ],
                    created_at=finished_at,
                    message_id=uuid.UUID(message_id) if message_id else None,
                    flush=False,
                )
                if with_telemetry:
                    from app.sru_agent import observability as agent_observability
                    session.add(agent_observability.build_turn_telemetry_row(telemetry))
                await session.commit()

        try:
            await _save(bool(telemetry))
        except Exception as err:
            if not telemetry:
                raise
            # Never lose the chat turn if telemetry fails (e.g. unmigrated table).
            logger.warning("turn telemetry not saved, saving the turn without it: %s", err)
            await _save(False)
    except Exception as err:
        logger.warning("agent_turn_logger error: %s", err)


def wire_agent_callbacks() -> None:
    """Register persistence, retrieval, and profile callbacks on the SRU agent."""
    from app.services import agent_profile_store
    from app.services.agent_knowledge_service import agent_knowledge_search
    from app.sru_agent import hostel as agent_hostel, memory as agent_memory, tools as agent_tools
    from app.sru_agent.router import set_conversation_resolver, set_turn_logger

    set_turn_logger(agent_turn_logger)
    set_conversation_resolver(agent_conversation_resolver)
    agent_tools.set_knowledge_search(agent_knowledge_search)
    agent_tools.set_lead_saver(agent_lead_saver)
    agent_tools.set_lead_canceller(agent_lead_canceller)
    agent_tools.set_lead_updater(agent_profile_store.update_lead_contact)
    agent_hostel.set_lead_syncer(agent_hostel_syncer)
    from app.services import reviewed_answer_service
    from app.sru_agent import reviewed
    reviewed.set_loader(reviewed_answer_service.approved)
    from app.sru_agent import language_turn
    language_turn.set_event_recorder(agent_language_event_recorder)
    language_turn.set_lead_syncer(agent_language_syncer)

    agent_memory.set_profile_store(agent_profile_store.load_profile, agent_profile_store.save_profile)
    agent_memory.set_history_loader(agent_profile_store.load_history)
    agent_memory.set_state_store(agent_profile_store.load_conversation_state, agent_profile_store.save_conversation_state)
