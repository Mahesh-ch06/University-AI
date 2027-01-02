"""API endpoints for the agent. Add to your FastAPI app with:

    from sru_agent.router import router as agent_router
    app.include_router(agent_router)
"""
import asyncio
import contextlib
import json
import uuid
import logging
import time
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.chat import ConversationRecoveryContext, ResetSessionRequest, ResetSessionResponse
from app.schemas.lead import LeadAttribution
from . import config, contact_leads, counsellor_updates, details_forms, fees, memory
from .agent import run_agent
from app import security
from app.security import SESSION_ID_PATTERN
from app.api.v1.deps import get_session_id  # X-Session-Id header first, ?session_id= for older pages

router = APIRouter(prefix="/api/v1/agent", tags=["agent"])
log = logging.getLogger("sru_agent")
_on_turn_complete = None
_conversation_resolver = None


def set_turn_logger(fn):
    """Optional. fn: async (session_id, conversation_id, user_text, answer, tools_used) -> None
    Use it to save agent chats in your existing conversations table."""
    global _on_turn_complete
    _on_turn_complete = fn


async def _log_turn(session_id, conv_id, message, event, started_at, channel=None):
    """Call the turn logger with the cards and suggestions too; older 5-argument loggers still work."""
    try:
        extra = {"channel": channel} if channel else {}
        for k in ("message_id", "user_message_id", "user_metadata"):
            if event.get(k):
                extra[k] = event[k]
        if event.get("telemetry"):
            extra["telemetry"] = event["telemetry"]
        if event.get("protected"):
            extra.update(protected=event["protected"], provenance=event.get("_provenance"))
        # The live invitation is separate from the answer. History restores forms from the last turn's cards.
        cards = event.get("cards") or []
        if form := event.get("name_invitation") or event.get("_open_form"):
            cards = [*cards, form]
        await _on_turn_complete(session_id, conv_id, message, event["answer"], event["tools_used"],
                                cards=cards, suggestions=event.get("suggestions") or [],
                                started_at=started_at, sources=event.get("sources") or [], **extra)
    except TypeError:
        await _on_turn_complete(session_id, conv_id, message, event["answer"], event["tools_used"])


_turn_queues: dict = {}  # conversation -> turns still to be saved, in order
_conv_locks: dict[str, asyncio.Lock] = {}  # serialize overlapping turns on the same conversation
_conv_lock_users: dict[str, int] = {}      # turns holding or waiting for each lock


@contextlib.asynccontextmanager
async def _conv_lock(key: str):
    """One turn at a time per conversation. A lock is dropped only when no turn holds or waits for it (v4.19.3:
    dropping every unlocked lock could drop one a woken waiter was about to take, letting two turns run at once)."""
    if len(_conv_locks) > 5000:
        for stale_key in [k for k in list(_conv_locks) if not _conv_lock_users.get(k)][:2500]:
            _conv_locks.pop(stale_key, None)
    lock = _conv_locks.setdefault(key, asyncio.Lock())
    _conv_lock_users[key] = _conv_lock_users.get(key, 0) + 1
    try:
        async with lock:
            # and across server instances when there are several (docs/91): two quick messages of one conversation
            # can reach different instances, and each turn reads and writes the conversation's state
            async with memory.shared_lock(f"conv:{key}"):
                yield
    finally:
        left = _conv_lock_users.get(key, 1) - 1
        if left > 0:
            _conv_lock_users[key] = left
        else:
            _conv_lock_users.pop(key, None)


async def _client_disconnected(request: Request | None) -> bool:
    if request is None:
        return False
    checker = getattr(request, "is_disconnected", None)
    if not callable(checker):
        return False
    try:
        return bool(await checker())
    except Exception:
        return False


async def turns_saved(session_id: str, conv_id: str | None = None, wait: float = 3.0) -> None:
    """Wait, briefly, for the turns of this chat that are still being saved. A turn is saved after the student has
    the answer, so a page reopened in the same instant would otherwise be shown the chat without its last answer."""
    end = time.monotonic() + wait
    while time.monotonic() < end and any(
            turns and (key == conv_id or turns[0][0] == session_id) for key, turns in list(_turn_queues.items())):
        await asyncio.sleep(0.02)


def _save_turn_later(session_id, conv_id, message, event, started_at, channel=None):
    key = conv_id or session_id
    queue = _turn_queues.setdefault(key, [])
    queue.append((session_id, conv_id, message, dict(event), started_at, channel))
    if len(queue) > 1:
        return  # the task already saving this conversation will take this turn too

    async def _drain():
        try:
            while queue:
                args = queue[0]
                try:
                    await _log_turn(*args)
                except Exception:
                    log.exception("could not save the chat turn")  # logging must never break the chat
                queue.pop(0)
        finally:
            if not queue:
                _turn_queues.pop(key, None)

    if memory.in_background(_drain(), "chat save") is None:
        _turn_queues.pop(key, None)


async def _undo_edit(session_id, conv_id, undo: dict) -> None:
    await memory.restore_turn_snapshot(session_id, conv_id, undo["live"])
    await memory.save_turn_snapshot(session_id, conv_id, undo["snapshot"])


def set_conversation_resolver(fn):
    """Optional. fn: async (session_id, conversation_id, message) -> str
    Use it to resolve or create a persistent conversation before the agent stream begins."""
    global _conversation_resolver
    _conversation_resolver = fn


class AcademicForm(BaseModel):
    """The academic details form (card type 'academic_details_form'), submitted as structured data.
    Values are validated again by the agent against the options the form offers."""
    mode: Literal["eligibility", "scholarship"] = "eligibility"
    program: Optional[str] = Field(default=None, max_length=40)
    board_key: Optional[Literal["ts_state_board", "ap_state_board", "cbse", "icse", "other_state_board", "ib"]] = None
    academic_stage: Optional[Literal["1st_year", "2nd_year", "completed"]] = None
    raw_marks: Optional[float] = Field(default=None, ge=0, le=2000)
    max_marks: Optional[float] = Field(default=None, gt=0, le=2000)
    stream: Optional[Literal["MPC", "BiPC", "MEC"]] = None
    show_stream: bool = False
    show_entrance: bool = False
    entrance_type: Optional[Literal["none", "tg_eapcet", "ap_eapcet", "jee_main"]] = None
    entrance_value: Optional[float] = Field(default=None, ge=0, le=1000000)


class HomeStateSubmit(BaseModel):
    """The home state form (card type 'home_state_form', docs/74), submitted as structured data. The state code is
    validated again by the agent against the approved list (app/sru_agent/home_states.py)."""
    choice: Literal["select", "later", "change"]
    state_code: Optional[str] = Field(default=None, max_length=16, pattern=r"^[A-Z_]{2,16}$")


class CounsellorUpdate(BaseModel):
    """Server-issued offer and explicit consent. No question or action text from the form."""
    offer_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    consent: bool = Field(strict=True)
    name: Optional[str] = Field(default=None, max_length=80)
    phone: Optional[str] = Field(default=None, max_length=18, pattern=r"^[0-9 +()-]+$")
    phone_last4: Optional[str] = Field(default=None, pattern=r"^[0-9]{4}$")


class AgentRequest(BaseModel):
    session_id: str = Field(min_length=16, max_length=64, pattern=SESSION_ID_PATTERN)
    message: str = Field(min_length=1, max_length=config.AGENT_MAX_MESSAGE_CHARS)
    conversation_id: Optional[str] = None
    # "web" (the website) or "widget" (the embeddable chat bubble); stored with the chat for staff.
    channel: Optional[str] = Field(default=None, max_length=12, pattern=r"^[a-z]+$")
    # Present only when the student submits the academic details form.
    form: Optional[AcademicForm] = None
    # Present only when the student uses the home state form (Continue / Maybe later / Change state).
    home_state: Optional[HomeStateSubmit] = None
    counsellor_update: Optional[CounsellorUpdate] = None
    # Acknowledgement only. Values come from the validated session profile, never from this flag.
    contact_action: Optional[Literal["name_saved", "name_skipped", "phone_saved", "phone_skipped"]] = None
    # "typed": the student typed the message (the model understands it). "button": the text of a chip, card
    # option or tile the bot offered (its fixed flow runs). Default "typed".
    source: Literal["typed", "button"] = "typed"
    # v4.17.1: reply to an earlier message of this conversation (its id), or edit the student's latest typed
    # message (its id; the message text is the corrected text).
    reply_to: Optional[str] = Field(default=None, pattern=r"^[0-9a-fA-F-]{36}$")
    edit_of: Optional[str] = Field(default=None, pattern=r"^[0-9a-fA-F-]{36}$")
    # One key per send, made by the page and repeated when it tries the same send again (a dropped connection, a
    # double tap): the answer that was already given is returned, never a second one (docs/116).
    turn_key: Optional[str] = Field(default=None, min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    # Dec 2026: the page the student is on (the website page around the widget), the landing page, the referring
    # site and campaign tags. Kept only on a lead saved in this turn (callback, visit, shared number).
    attribution: Optional[LeadAttribution] = None


class FeeRequest(BaseModel):
    program: str
    percent: Optional[float] = Field(default=None, ge=0, le=100)
    board: str = "state_board"
    eapcet_rank: Optional[int] = Field(default=None, ge=1)
    jee_percentile: Optional[float] = Field(default=None, ge=0, le=100)
    hostel: str = "none"
    specialization: bool = False
    ib_score: Optional[int] = Field(default=None, ge=0, le=45)
    transport: bool = False
    # Special-category concession keys from the fee policy (e.g. "sibling"); applied as annual deductions.
    concessions: list[str] = Field(default_factory=list, max_length=5)


def _sse(event: dict) -> str:
    return "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"


def _replay(event: dict):
    """The answer this send already got, once more: the same words, cards and message ids."""
    yield _sse({"type": "start", "conversation_id": event.get("conversation_id")})
    yield _sse({"type": "token", "delta": event.get("answer") or ""})
    yield _sse({**event, "replayed": True})


SSE_KEEPALIVE = ": keep-alive\n\n"   # an SSE comment: browsers and the widget's parser ignore it


async def _with_keepalive(chunks, interval: float):
    """Pass the stream's chunks on and, whenever the next one takes longer than ``interval`` seconds, send an SSE
    keep-alive comment (Dec 2026). The widget gives up on a stream that sends nothing for a while (a stalled model
    call, a restarted server, a dropped connection); the comment tells it the turn is still working.

    The stream runs in one task of its own, so its context and cleanup (the edit rollback in ``events``) behave as
    before. Its errors reach the response as before, and when the response stops early (the student left, the
    connection broke) the stream is cancelled."""
    if not interval or interval <= 0:
        async for chunk in chunks:
            yield chunk
        return
    queue: asyncio.Queue = asyncio.Queue()

    async def pump():
        try:
            async for chunk in chunks:
                queue.put_nowait(("chunk", chunk))
        except Exception as exc:   # handed to the response below, which raises it as before
            queue.put_nowait(("error", exc))
        except BaseException:      # cancelled (by the response below, or inside the turn): nothing more will come
            queue.put_nowait(("end", None))
            raise
        else:
            queue.put_nowait(("end", None))

    task = asyncio.create_task(pump())
    try:
        while True:
            try:
                kind, value = await asyncio.wait_for(queue.get(), timeout=interval)
            except asyncio.TimeoutError:
                if task.done() and queue.empty():
                    return          # the stream ended without saying so: never keep a finished turn "alive"
                yield SSE_KEEPALIVE
                continue
            if kind == "chunk":
                yield value
            elif kind == "error":
                raise value
            else:
                return
    finally:
        if not task.done():
            task.cancel()
            with contextlib.suppress(BaseException):
                await task


@router.post("/stream")
async def agent_stream(req: AgentRequest, request: Request = None):
    async def events():
        if await _client_disconnected(request):
            return
        # An edit restores the turn before it, so it is never answered from what was kept.
        turn_key = None if req.edit_of else req.turn_key
        sent = await memory.sent_turn(req.session_id, turn_key, req.message)
        if sent.get("event"):
            for chunk in _replay(sent["event"]):
                yield chunk
            return
        # Per student, per IP (minute and day) and the server's daily budget: rotating session IDs
        # cannot buy unlimited AI calls (app/security.py). Called without an HTTP request (tests,
        # internal use) only the per-student limit applies.
        if request is not None:
            refusal = await security.ai_turn_refusal(request, req.session_id)
        else:
            refusal = None if await memory.allow_request(req.session_id) else security.BUSY_MESSAGE
        if refusal:
            yield _sse({"type": "error", "detail": refusal})
            return

        if req.contact_action and (req.source != "button" or not req.conversation_id or req.form or
                                   req.counsellor_update or req.home_state or req.edit_of or req.reply_to):
            yield _sse({"type": "error", "detail": "Please use the current contact form."})
            return
        if req.counsellor_update is not None and (
                req.source != "button" or not req.conversation_id or not req.counsellor_update.consent
                or req.form or req.home_state or req.edit_of or req.reply_to):
            yield _sse({"type": "error", "detail": "Please use the follow-up form for this question."})
            return
        # A first message sent again must not open a second conversation.
        conv_id = req.conversation_id or sent.get("conversation_id")
        if _conversation_resolver:
            try:
                resolved = await _conversation_resolver(req.session_id, conv_id, req.message)
                if resolved:
                    conv_id = str(resolved)
            except Exception:
                pass  # Fall back to req.conversation_id
        if turn_key and not sent:
            await memory.keep_sent_turn(req.session_id, turn_key, req.message, conversation_id=conv_id)

        # The contact profile is shared across this session's tabs. Serialize its read-modify-write too.
        lock_key = req.session_id
        async with _conv_lock(lock_key), memory.turn_reads():
            if await _client_disconnected(request):
                return
            # The first try may have finished while this one waited for its turn.
            sent = await memory.sent_turn(req.session_id, turn_key, req.message)
            if sent.get("event"):
                for chunk in _replay(sent["event"]):
                    yield chunk
                return

            # v4.17.1: message ids known before the turn (Reply / Edit refer to them); reply and edit checked here
            from app.services import message_actions
            user_message_id, message_id = str(uuid.uuid4()), str(uuid.uuid4())
            user_metadata: dict = {"source": req.source}
            if req.attribution:
                from app.services import crm_tracking
                sender = request.headers.get("origin") if request is not None else None
                if origin := crm_tracking.origin(req.attribution, crm_tracking.host_of(sender)):
                    user_metadata["origin"] = origin
            reply_ctx = None
            edit_undo: dict | None = None   # what to put back if the edited answer is never completed
            try:
                if req.edit_of:
                    if not conv_id:
                        raise message_actions.MessageActionError("Only your latest message can be edited.")
                    snap = await message_actions.check_edit(req.session_id, conv_id, req.edit_of,
                                                            await memory.get_turn_snapshot(req.session_id, conv_id))
                    # Dec 2026 audit (finding 7): the original turn stays as it is until the replacement is saved
                    edit_undo = {"live": await memory.capture_turn_state(req.session_id, conv_id), "snapshot": snap}
                    await memory.restore_turn_snapshot(req.session_id, conv_id, snap)
                    user_metadata.update(edited=True, edited_from=req.edit_of)
                if req.reply_to:
                    if not conv_id:
                        raise message_actions.MessageActionError("That message is not in this conversation.")
                    reply_ctx = await message_actions.reply_context(req.session_id, conv_id, req.reply_to)
                    user_metadata["reply_to"] = req.reply_to
            except message_actions.MessageActionError as err:
                yield _sse({"type": "error", "detail": str(err), "code": "message_action"})
                return

            # Dec 2026: where the student is (for a lead saved this turn), and a number shared with consent that is
            # not on a lead yet (the database was briefly unavailable, a rate limit) is saved now.
            contact_leads.set_turn_attribution(req.attribution.stored() if req.attribution else None)
            await contact_leads.ensure(req.session_id, conv_id, message=req.message)

            started_at = datetime.now(timezone.utc)
            started_perf = time.perf_counter()
            first_token_perf = None
            completed = False
            try:
                async for event in run_agent(
                    req.message,
                    req.session_id,
                    conv_id,
                    require_contact_details=True,
                    form=req.form.model_dump() if req.form else None,
                    home_state=req.home_state.model_dump() if req.home_state else None,
                    **({"counsellor_update": req.counsellor_update.model_dump()} if req.counsellor_update else {}),
                    **({"contact_action": req.contact_action} if req.contact_action else {}),
                    source=req.source,
                    reply_context=reply_ctx,
                    turn_id=user_message_id,
                    **({"turn_key": turn_key} if turn_key else {}),
                ):
                    # Before the answer is complete a gone client stops the turn; a completed turn ("done") is always
                    # saved below, even if the student already left: its callback, profile and state are applied
                    # (v4.19.3 audit).
                    if event["type"] != "done" and await _client_disconnected(request):
                        return
                    if event["type"] == "token" and first_token_perf is None:
                        first_token_perf = time.perf_counter()
                    if event["type"] == "done":
                        first_token_ms = (
                            round((first_token_perf - started_perf) * 1000, 1)
                            if first_token_perf is not None
                            else None
                        )
                        total_ms = round((time.perf_counter() - started_perf) * 1000, 1)
                        event["timings"] = {
                            "first_token_ms": first_token_ms,
                            "total_ms": total_ms,
                        }
                        if isinstance(event.get("telemetry"), dict) and event["telemetry"].get("first_token_ms") is None and first_token_ms is not None:
                            event["telemetry"]["first_token_ms"] = first_token_ms
                        log.info(
                            "AGENT_SSE_TIMING: session=%s conv=%s first_token_ms=%s total_ms=%.1f",
                            (req.session_id or "")[:8],
                            str(conv_id or "")[:8],
                            first_token_ms,
                            total_ms,
                        )
                        # What the chat now knows about the student, so Settings > My details stays in step.
                        try:
                            event["profile"] = memory.public_profile(await memory.get_profile(req.session_id))
                        except Exception:
                            event["profile"] = {}
                    if event["type"] == "done":
                        user_metadata.update(event.pop("_applicant_scope", {}))
                        if topic := event.pop("_gap_topic", None):
                            user_metadata["gap_topic"] = topic
                            user_metadata["offer_held"] = not event.get("_offer_shown")
                        event.pop("_offer_shown", None)
                        event.update(message_id=message_id, user_message_id=user_message_id, user_metadata=user_metadata)
                        # a turn that completed an external action (callback / visit request) cannot be edited later
                        try:
                            profile_now = await memory.get_profile(req.session_id)
                            snap = await memory.get_turn_snapshot(req.session_id, conv_id) or {}
                            acted = any(t.get("is_action") and t.get("status") in ("saved", "ok", "cancelled")
                                        for t in event.get("tools_used") or [])
                            if acted or (profile_now.get("last_lead_id") or None) != (snap.get("lead_id") or None):
                                await memory.mark_turn_snapshot(req.session_id, conv_id, action_done=True)
                                user_metadata["action_done"] = True   # saved with the message: no Edit after a refresh
                        except Exception:
                            log.exception("turn snapshot not updated")
                    if event["type"] == "done":
                        completed = True
                    if event["type"] == "done" and _on_turn_complete:
                        # Saved after the student has the answer (it used to hold the cards back by about
                        # 1.5 seconds). In order per conversation, and a reopened chat still shows it.
                        _save_turn_later(req.session_id, conv_id, req.message, event, started_at,
                                         req.channel if req.channel in ("web", "widget") else None)
                    if event["type"] == "done":
                        # what staff count is saved with the message and is not for the page
                        event = {k: v for k, v in event.items() if k not in ("_provenance", "_open_form")}
                        event["user_metadata"] = {k: v for k, v in user_metadata.items() if k not in ("gap_topic", "offer_held")}
                        await memory.keep_sent_turn(req.session_id, turn_key, req.message, conversation_id=conv_id, event=event)
                        if await _client_disconnected(request):
                            return
                    yield _sse(event)
            finally:
                if edit_undo is not None and not completed:
                    # the new answer failed or the student left before it was complete: nothing was superseded, so
                    # put back the state after the original turn and its edit snapshot (the edit can be retried)
                    undo = memory.in_background(_undo_edit(req.session_id, conv_id, edit_undo), "edit rollback")
                    if undo is not None:
                        try:
                            await asyncio.shield(undo)
                        except BaseException:   # cancelled with the request: the rollback still finishes
                            pass

    return StreamingResponse(_with_keepalive(events(), config.AGENT_SSE_KEEPALIVE_SECONDS),
                             media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class OfferDeclined(BaseModel):
    session_id: str = Field(min_length=16, max_length=64, pattern=SESSION_ID_PATTERN)
    conversation_id: str = Field(min_length=1, max_length=64)
    offer_id: str = Field(pattern=r"^[0-9a-f]{32}$")


@router.post("/callback-offer/decline", status_code=204)
async def decline_callback_offer(req: OfferDeclined) -> None:
    """"Not now" on the card. Kept with the chat, so the offer stays away after a reload and on the other page too."""
    async with _conv_lock(req.session_id), memory.turn_reads():
        await counsellor_updates.decline(req.session_id, req.conversation_id, req.offer_id)


async def fee_profile(response: Response, x_session_id: str | None = Header(None)) -> dict:
    response.headers["Cache-Control"] = "private, no-store"
    if not x_session_id:
        return {}
    return await memory.get_profile(get_session_id(x_session_id, None))


@router.post("/calculate")
async def calculate(req: FeeRequest, profile: dict = Depends(fee_profile)):
    """Same calculation the agent uses. Point the Fee & Scholarship Calculator here
    so the chat and the calculator can never disagree."""
    if details_forms.contact_required(profile):
        raise HTTPException(status_code=403, detail="needs_mobile_number")
    return fees.calculate_fee(**req.model_dump())


@router.get("/programs")
async def programs(profile: dict = Depends(fee_profile)):
    items = fees.list_programs()
    if details_forms.contact_required(profile):
        for row in items["programs"]:
            row.pop("tuition_per_year", None)
    return items


INVALID_NAME_MESSAGE = "Please enter your own name (letters only), as the admissions team should address you."


class ContactLeadRequest(BaseModel):
    """Only sent after a student opts in to admissions contact."""
    reason: str = Field(default="question", max_length=24, pattern=r"^[a-z_]+$")
    consent: Literal[True]
    pending_question: Optional[str] = None
    conversation_id: Optional[str] = None
    attribution: Optional[LeadAttribution] = None

    @field_validator("consent", mode="before")
    @classmethod
    def explicit_consent(cls, value):
        if value is not True:
            raise ValueError("Explicit consent is required")
        return value

    @field_validator("pending_question", mode="before")
    @classmethod
    def _short_question(cls, v):
        return str(v)[:500] if v else None      # a long question never stops the number from being saved

    @field_validator("conversation_id", mode="before")
    @classmethod
    def _conversation(cls, v):
        try:
            return str(uuid.UUID(str(v))) if v else None
        except (TypeError, ValueError):
            return None


class ProfileUpdate(BaseModel):
    session_id: str = Field(..., min_length=16, max_length=64, pattern=SESSION_ID_PATTERN)
    name: Optional[str] = Field(default=None, max_length=80)
    phone: Optional[str] = Field(default=None, max_length=20)
    program_interest: Optional[str] = Field(default=None, max_length=120)
    # True when the browser copies its saved contact details into a session started with "Start afresh":
    # the details are kept for the contact form and callbacks, but the new conversation does not use the name.
    fresh_start: Optional[bool] = None
    # Present only when the student submits the contact form (not when the browser re-copies saved details)
    lead: Optional[ContactLeadRequest] = None

    @model_validator(mode="after")
    def consent_for_submitted_number(self):
        if self.lead is not None and not (self.phone or "").strip():
            raise ValueError("Contact consent requires the submitted mobile number")
        return self


async def _contact_lead_allowed(request: Request | None) -> bool:
    """The public lead form's per-network limits (api/v1/lead.py) apply to numbers saved from the contact form too.
    A number held back here keeps its consent on the profile and is saved with the student's next message."""
    if request is None:
        return True
    from app.config import settings
    bucket = security.ip_bucket(request)
    per_min = int(getattr(settings, "LEAD_IP_RATE_LIMIT_PER_MIN", 0) or 0) or 30
    if not await memory.allow_request(f"lead:{bucket}", limit=per_min):
        return False
    per_day = int(getattr(settings, "LEAD_IP_DAILY_LIMIT", 0) or 0)
    return not (per_day and not await memory.allow_in_window(f"leadday:{bucket}", per_day, 86400))


@router.get("/profile")
async def get_profile(session_id: str = Depends(get_session_id)):
    """What the agent knows about this student (name, mobile number, course, marks).
    Settings > My details shows exactly this, so the chat and the settings cannot disagree."""
    return {"status": "ok", "profile": memory.public_profile(await memory.get_profile(session_id))}


@router.put("/profile")
async def update_profile(body: ProfileUpdate, request: Request = None):
    """Save details edited in Settings > My details. The mobile number is also corrected on any
    callback / visit request already saved from this browser. With `lead` (the chat's contact form) the number is
    saved as an admissions lead too; the answer says whether it was (lead_saved)."""
    async with _conv_lock(body.session_id):
        return await _save_profile_update(body, request)


async def _save_profile_update(body: ProfileUpdate, request: Request | None):
    from . import tools

    ctx = {"session_id": body.session_id, "profile": await memory.get_profile(body.session_id)}
    if body.name or body.phone:
        result = await tools.run_tool("update_contact_details",
                                      {"name": body.name, "phone": body.phone}, ctx)
        if result.get("status") == "invalid_name":
            raise HTTPException(status_code=422, detail=INVALID_NAME_MESSAGE)
        if result.get("status") == "invalid":
            raise HTTPException(status_code=422, detail="Please enter a valid 10-digit mobile number.")
        if result.get("status") == "failed":
            raise HTTPException(status_code=503, detail="Could not save right now. Please try again.")
    if body.program_interest:
        await memory.update_profile(body.session_id, program_interest=body.program_interest.strip())
    if body.fresh_start is not None:
        # v4.15.0: "Start fresh" resets the conversation, not the student's identity: the name stays usable (a
        # shared computer uses "Not {name}?", which forgets the details instead).
        await memory.update_profile(body.session_id, address_by_name=True)
    out = {"status": "ok"}
    if body.lead is not None:
        profile = await memory.get_profile(body.session_id)
        if not profile.get("phone") or profile["phone"] != tools.clean_phone(body.phone):
            raise HTTPException(status_code=422, detail="Please confirm the mobile number to share.")
        lead_id = contact_leads.recent_receipt(profile)
        if not lead_id:
            await contact_leads.record_consent(body.session_id)
        if not lead_id and await _contact_lead_allowed(request):
            lead_id = await contact_leads.capture(
                body.session_id, conversation_id=body.lead.conversation_id, reason=body.lead.reason,
                question=body.lead.pending_question,
                attribution=body.lead.attribution.stored() if body.lead.attribution else None)
        if lead_id is None:
            # The number and the consent are on the profile, so the student's next message saves the lead
            # (contact_leads.ensure). The student is not stopped from seeing their answer.
            log.error("contact lead not saved from the contact form yet (reason=%s)", body.lead.reason)
        out["lead_saved"] = lead_id is not None
    return {**out, "profile": memory.public_profile(await memory.get_profile(body.session_id))}


@router.delete("/profile")
async def forget_profile(session_id: str = Depends(get_session_id)):
    """The 'Not {name}?' link on the welcome-back card: the agent forgets this student. Saved callback / visit
    requests stay with the Admissions Office; say 'cancel my callback' in the chat to withdraw one.
    The language preferences are part of the profile, and their change history is deleted too (docs/75). This browser
    can no longer open the application of a student who registered here (docs/126)."""
    from app.services import registration

    await memory.clear_profile(session_id)
    try:
        await registration.forget(session_id)
    except Exception as exc:
        log.error("registration not detached for a forgotten profile (%s)", type(exc).__name__)
    try:
        from app.db.session import async_session_factory
        from app.services import language_service
        async with async_session_factory() as db:
            await language_service.forget_session(db, session_id)
    except Exception:
        log.warning("language preference history not deleted for a forgotten profile")
    return {"status": "ok", "profile": {}}


# ---- Adaptive Language Intelligence (docs/75) ---------------------------------------------------------------------
class LanguagePreferencesUpdate(BaseModel):
    """The first-visit language form or the in-chat language settings. Omitted fields stay as they are.
    preferred_language: a BCP 47 code from GET /languages, or "auto" (auto-detect)."""
    session_id: str = Field(..., min_length=16, max_length=64, pattern=SESSION_ID_PATTERN)
    conversation_id: Optional[str] = Field(default=None, max_length=64)
    preferred_language: Optional[str] = Field(default=None, max_length=16, pattern=r"^[a-zA-Z]{2,3}$|^auto$")
    preferred_script: Optional[str] = Field(default=None, max_length=8, pattern=r"^[A-Z][a-z]{3}$|^default$")
    auto_language_switch: Optional[bool] = None
    custom_language: Optional[str] = Field(default=None, max_length=60)
    onboarding: Optional[Literal["completed", "skipped"]] = None
    source: Literal["onboarding", "settings"] = "settings"


@router.get("/languages")
async def languages():
    """The supported languages and scripts, with the support status measured by the multilingual evaluation."""
    from .lingo import registry
    return registry.public_registry()


@router.get("/language-preferences")
async def get_language_preferences(
        session_id: str = Depends(get_session_id)):
    from . import language_turn
    return {"status": "ok", "preferences": language_turn.public(await memory.get_profile(session_id))}


@router.put("/language-preferences")
async def update_language_preferences(body: LanguagePreferencesUpdate):
    """Save the language settings. Takes effect on the next message, without a reload or a new chat; the chat
    history, fee / scholarship / admission details and workflows are not touched."""
    from . import language_turn
    fields = body.model_fields_set
    try:
        prefs = await language_turn.update_preferences(
            body.session_id, conversation_id=body.conversation_id,
            preferred_language=body.preferred_language if "preferred_language" in fields else ...,
            preferred_script=body.preferred_script if "preferred_script" in fields else ...,
            auto_language_switch=body.auto_language_switch if "auto_language_switch" in fields else ...,
            custom_language=body.custom_language if "custom_language" in fields else None,
            onboarding=body.onboarding, source=body.source)
    except language_turn.PreferenceError as err:
        raise HTTPException(status_code=422, detail=str(err))
    return {"status": "ok", "preferences": prefs}


@router.get("/welcome-actions")
async def welcome_actions():
    """The Quick Start tiles under the opening welcome message, as set in Admin -> Agent (v4.13.0). Public: the
    widget shows them before the student types anything. Only enabled tiles, in order."""
    from app.services import app_settings
    await app_settings.refresh()
    tiles = [t for t in app_settings.get("welcome_tiles") or [] if t.get("enabled", True)]
    return {"heading": "Quick start", "items": [{k: t.get(k, "") for k in ("id", "title", "badge", "icon", "prompt",
                                                                         "subtitle")} for t in tiles]}


@router.get("/chat-ads")
async def chat_ads():
    """The small ads at the bottom of the chat, as set in Admin -> Campus media -> Ads (v4.14.0). Public: the
    widget shows them. Only ads switched on, in order."""
    from app.services import app_settings
    await app_settings.refresh()
    ads = [a for a in app_settings.get("chat_ads") or [] if a.get("enabled") and a.get("link_url")]
    keys = ("id", "title", "subtitle", "tag", "image_url", "cta_text", "link_url")
    return {"rotate_seconds": app_settings.get("ads_rotate_seconds"), "items": [{k: a.get(k, "") for k in keys}
                                                                                for a in ads]}


@router.get("/media/{media_id}")
async def media(media_id: str = Path(..., pattern=r"^[a-f0-9]{20}$")):
    """An image uploaded in the admin panel for an ad or event card (v4.15.1). Public; never changes (the id is
    its hash), so browsers may keep it for a year."""
    from fastapi import Response
    from app.services import media_store

    found = await media_store.load(media_id)
    if not found:
        raise HTTPException(status_code=404, detail="Image not found.")
    data, ctype = found
    return Response(content=data, media_type=ctype, headers={
        "Cache-Control": "public, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'", "Cross-Origin-Resource-Policy": "cross-origin"})


@router.get("/videos")
async def official_videos():
    """The official SRU YouTube videos the chat may show (the built-in list with the admin panel's changes)."""
    from app.services.video_service import catalog
    return {"items": catalog()}


@router.get("/fee-config")
async def fee_config(profile: dict = Depends(fee_profile)):
    """Everything the Fee & Scholarship Calculator needs to draw itself: programs, the exams each
    one accepts, scholarship slabs, hostel and one-time fees. Read from the same fee file the
    agent uses, so the calculator never carries its own copy of the numbers."""
    if details_forms.contact_required(profile):
        return {**await programs(profile), "status": "needs_mobile_number", "missing": details_forms.contact_missing(profile)}
    return fees.fee_config()


@router.get("/connect/{request_id}")
async def counsellor_connect_status(
    request_id: str = Path(..., min_length=16, max_length=64, pattern=r"^[a-f0-9]+$"),
    session_id: str = Depends(get_session_id),
):
    """'Talk to a counsellor': the student's card polls this while it waits (v4.12.0). Only the student's own
    request; no full number."""
    from app.services import live_connect

    found = await live_connect.status(request_id, session_id)
    if not found:
        raise HTTPException(status_code=404, detail="Request not found.")
    return found


@router.get("/recovery-context", response_model=ConversationRecoveryContext)
async def get_recovery_context(session_id: str = Depends(get_session_id)):
    """Retrieve structured recovery context for returning students."""
    from app.services import recovery_service
    await turns_saved(session_id)
    return await recovery_service.get_recovery_context(session_id)


@router.post("/reset-session", response_model=ResetSessionResponse)
async def reset_session(body: ResetSessionRequest):
    """Reset active conversation state while preserving verified identity & database records."""
    from app.services import recovery_service
    return await recovery_service.reset_session_conversation(body.session_id, body.conversation_id)

