"""Remembers each student (profile + recent messages) between messages.

Uses Redis when REDIS_URL is set, otherwise the server's own memory
(fine for one server process; use Redis in production).
"""
import asyncio
import contextlib
import contextvars
import copy
import hashlib
import json
import logging
import os
import re
import time
import uuid
from pathlib import Path

from . import config, names

log = logging.getLogger("sru_agent")
TTL_SECONDS = 24 * 3600
MAX_HISTORY = 12  # messages kept per student

_local: dict = {}
_redis = None
_redis_loop = None
_shared_redis = None

# ---- Speed: a copy in this server's own memory -------------------------------------------
# Every Redis or database trip from Render to a hosted Redis / PostgreSQL costs 50-150 ms, and a
# chat message used to make about 29 of them one after another (3-4 seconds before the first
# word, even for "hi"). The server runs ONE process (see backend/Dockerfile), so it keeps its own
# copy of each student's profile, chat context and conversation state: reads cost nothing, and
# Redis / the database are written in the background, in order, one write per key at a time.
# Set AGENT_LOCAL_CACHE=false if you ever run more than one server process (uvicorn --workers).
_hot: dict = {}            # key -> (expires_at, value)
_HOT_SECONDS = 1800
_HOT_MAX = 20000
_pending_writes: dict = {}  # key -> latest value still to be written to Redis
_flushing: dict = {}        # key -> the task writing it
_tasks: set = set()         # background tasks (kept so they are not garbage-collected)


def set_redis_client(client):
    """Use the application-lifecycle Redis client when one is available."""
    global _shared_redis, _redis, _redis_loop
    if client is None and _redis is _shared_redis:     # shutdown: the closed application client is not reused
        _redis, _redis_loop = None, None
    _shared_redis = client
    if client is not None:
        _redis = client
        try:
            _redis_loop = asyncio.get_running_loop()
        except RuntimeError:
            _redis_loop = None


def _client():
    global _redis, _redis_loop
    if _shared_redis is not None:
        return _shared_redis
    if config.REDIS_URL:
        try:
            curr_loop = asyncio.get_running_loop()
        except RuntimeError:
            curr_loop = None
        if _redis is None or _redis_loop != curr_loop:
            try:
                import redis.asyncio as redis  # imported only when needed
                _redis = redis.from_url(config.REDIS_URL, decode_responses=True)
                _redis_loop = curr_loop
            except (ImportError, Exception):
                _redis = None
    return _redis


def _hot_get(key):
    if not config.AGENT_LOCAL_CACHE:
        return None
    item = _hot.get(key)
    if not item or item[0] < time.time():
        return None
    return copy.deepcopy(item[1])


def _hot_put(key, value):
    if not config.AGENT_LOCAL_CACHE:
        return
    if len(_hot) >= _HOT_MAX:  # forget the oldest quarter
        for k in sorted(_hot, key=lambda k: _hot[k][0])[: _HOT_MAX // 4]:
            _hot.pop(k, None)
    _hot[key] = (time.time() + _HOT_SECONDS, copy.deepcopy(value))


# ---- Several server instances (docs/91) -------------------------------------------------------
# With AGENT_LOCAL_CACHE=false (required for more than one instance) Redis is the shared copy every instance reads.
# Work that must not run twice at once across instances (two turns of one conversation) takes this lock as well as
# the in-process one. Releasing checks the holder, so a lock that ran out and was taken by another turn stays theirs.
_RELEASE_LOCK = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end"


@contextlib.asynccontextmanager
async def shared_lock(name: str, *, ttl: float = 90.0, wait: float = 45.0):
    """Hold `name` across all server instances while the block runs; yields True when held.

    Only with several instances (AGENT_LOCAL_CACHE=false) and Redis; with one process the in-process lock already
    covers it, so this costs nothing there. Fails open: if Redis errs or the wait runs out, the block runs anyway
    (a missing lock must never stop a student's reply), and the lock ends by itself after `ttl` seconds."""
    r = None if config.AGENT_LOCAL_CACHE else _client()
    if r is None:
        yield False
        return
    key, token, held = f"sru:lock:{name}", uuid.uuid4().hex, False
    end, delay = time.monotonic() + wait, 0.05
    while True:
        try:
            held = bool(await r.set(key, token, nx=True, px=int(ttl * 1000)))
        except Exception as exc:
            log.warning("shared lock %s unavailable (%s); continuing without it", name, type(exc).__name__)
            break
        if held or time.monotonic() >= end:
            break
        await asyncio.sleep(delay)
        delay = min(delay * 2, 0.4)
    if not held:
        log.warning("shared lock %s not acquired; continuing without it", name)
    try:
        yield held
    finally:
        if held:
            try:
                await r.eval(_RELEASE_LOCK, 1, key, token)
            except Exception:
                pass   # it ends by itself after ttl


# With several instances there is no copy in this process, and one turn used to read the same few keys from Redis
# 15-20 times and write them 3-12 times, each a round trip before the answer. Within one turn (which the shared lock
# keeps alone in its conversation) each key is read once and the writes go to Redis together, in one round trip, when
# the turn ends and before the lock is released: the router opens `turn_reads()` around the turn.
_turn_cache: contextvars.ContextVar = contextvars.ContextVar("sru_turn_cache", default=None)
_MISS = object()


@contextlib.asynccontextmanager
async def turn_reads():
    """One turn's own copy of the keys it reads (several instances only; one process has its local cache)."""
    if config.AGENT_LOCAL_CACHE:
        yield
        return
    cache = {"open": True, "values": {}, "dirty": set()}
    _turn_cache.set(cache)
    try:
        yield
    finally:
        try:
            await _write_turn(cache)
        finally:
            cache["open"] = False        # background work started in the turn reads and writes Redis directly now
            cache["values"].clear()
            _turn_cache.set(None)


async def _write_turn(cache: dict) -> None:
    """The keys this turn changed, to Redis in one round trip (several instances)."""
    r = _client()
    while cache["dirty"]:                # a write made while this one runs goes in the next round
        batch = {k: cache["values"].get(k) for k in cache["dirty"]}
        cache["dirty"].clear()
        batch = {k: v for k, v in batch.items() if v is not None}   # None: cleared in the turn, already deleted
        if not batch:
            continue
        try:
            if r is None:
                raise ConnectionError("no redis")
            async with r.pipeline(transaction=False) as pipe:
                for k, v in batch.items():
                    pipe.set(k, json.dumps(v, ensure_ascii=False), ex=TTL_SECONDS)
                await pipe.execute()
        except Exception as exc:
            log.warning("turn write to redis failed (%s); kept in this process", type(exc).__name__)
            for k, v in batch.items():
                _local[k] = (time.time() + TTL_SECONDS, v)


def _turn_get(key):
    cache = _turn_cache.get()
    if not cache or not cache["open"] or key not in cache["values"]:
        return _MISS
    return copy.deepcopy(cache["values"][key])


def _turn_put(key, value):
    cache = _turn_cache.get()
    if cache and cache["open"]:
        cache["values"][key] = copy.deepcopy(value)


def _turn_defer(key, value) -> bool:
    """Keep a write for the end of the turn; False when no turn is open (then it is written now)."""
    cache = _turn_cache.get()
    if not cache or not cache["open"]:
        return False
    cache["values"][key] = copy.deepcopy(value)
    cache["dirty"].add(key)
    return True


def in_background(coro, name: str = "write"):
    """Run a write after the student already has the answer. Errors are logged, never raised."""
    async def _guard():
        try:
            await coro
        except Exception as exc:  # the chat must never fail because a background write did
            log.warning("background %s failed: %s", name, exc)
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        # Synchronous callers have no event loop to take ownership of this coroutine.
        if asyncio.iscoroutine(coro):
            coro.close()
        return None
    task = loop.create_task(_guard())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return task


def get_redis():
    """Return the active async Redis client if configured, else None."""
    return _client()


async def shutdown_flush(timeout: float = 10.0) -> None:
    """Gracefully drain all pending background writes and conversation state saves on shutdown."""
    try:
        await asyncio.wait_for(
            asyncio.gather(flush(), flush_state_writes(timeout=timeout), return_exceptions=True),
            timeout=timeout,
        )
    except Exception:
        pass


async def flush():
    """Wait for every background write (tests, shutdown, and anything that reads the database
    straight after a write)."""
    while _tasks:
        await asyncio.gather(*list(_tasks), return_exceptions=True)
        # gather() returns without a pause when all of them are done already, so their own clean-up never gets a turn:
        # without this line the wait could go round forever (a restart that hangs, 29 Dec 2026)
        _tasks.difference_update([task for task in _tasks if task.done()])


async def _flush_key(key):
    r = _client()
    try:
        while key in _pending_writes:
            value = _pending_writes.pop(key)
            try:
                await r.set(key, json.dumps(value, ensure_ascii=False), ex=TTL_SECONDS)
            except Exception as exc:
                log.warning("redis write failed for %s: %s", key.split(":")[1], exc)
                _local[key] = (time.time() + TTL_SECONDS, value)
    finally:
        _flushing.pop(key, None)


def _profile_key(session_id: str) -> str:
    return f"sru:profile:{session_id}"


async def warm_turn_keys(session_id: str, conversation_id: str | None = None) -> None:
    """Batch-fetch profile, history, and conversation state in one Redis MGET round-trip."""
    r = _client()
    if r is None or not hasattr(r, "mget"):
        return
    keys = [_profile_key(session_id), _history_key(session_id, conversation_id), _state_key(session_id, conversation_id)]
    # Only keys this process does not already hold: a value in the local cache, or one still waiting for its
    # background Redis write, is NEWER than Redis and must not be replaced by the older copy read here (that lost
    # history turns and saved details).
    missing = [k for k in keys if k not in _pending_writes and (not config.AGENT_LOCAL_CACHE or _hot_get(k) is None)
               and (config.AGENT_LOCAL_CACHE or _turn_get(k) is _MISS)]
    if not missing:
        return
    try:
        raw_vals = await r.mget(missing)
        for k, raw in zip(missing, raw_vals):
            if not config.AGENT_LOCAL_CACHE and _turn_get(k) is _MISS:
                _turn_put(k, json.loads(raw) if raw else None)   # several instances: this turn's copy (docs/91)
            if raw and k not in _pending_writes and (not config.AGENT_LOCAL_CACHE or _hot_get(k) is None):
                val = json.loads(raw)
                _hot_put(k, val)
                _local[k] = (time.time() + TTL_SECONDS, val)
    except Exception:
        pass


async def _get(key, default):
    hot = _hot_get(key)
    if hot is not None:
        return hot
    in_turn = _turn_get(key)
    if in_turn is not _MISS:
        return default if in_turn is None else in_turn
    r = _client()
    if r:
        try:
            raw = await r.get(key)
            value = json.loads(raw) if raw else None
            _turn_put(key, value)
            if value is not None:
                _hot_put(key, value)
                return value
            return default
        except Exception:
            pass
    item = _local.get(key)
    if not item or item[0] < time.time():
        return default
    return copy.deepcopy(item[1])


async def _set(key, value):
    _hot_put(key, value)
    if _turn_defer(key, value):   # several instances, inside a turn: written with the turn's other keys (docs/91)
        return
    r = _client()
    if r:
        if config.AGENT_LOCAL_CACHE and config.AGENT_BACKGROUND_WRITES:
            _pending_writes[key] = copy.deepcopy(value)
            if key not in _flushing:
                task = in_background(_flush_key(key), "redis write")
                if task is not None:
                    _flushing[key] = task
                    return
                _pending_writes.pop(key, None)
            else:
                return
        try:
            await r.set(key, json.dumps(value, ensure_ascii=False), ex=TTL_SECONDS)
            return
        except Exception:
            pass
    _local[key] = (time.time() + TTL_SECONDS, value)
    _sweep()


_writes = 0


def _sweep(every: int = 500):
    """Without Redis the server keeps chats in its own memory; drop the expired ones now and then
    so a long-running server does not slowly fill up."""
    global _writes
    _writes += 1
    if _writes % every:
        return
    now = time.time()
    for key in [k for k, item in _local.items() if item[0] < now]:
        _local.pop(key, None)


def seed_new_conversation(session_id: str, conversation_id: str):
    """A conversation that was created a moment ago has no earlier messages: remember that, so
    the first message does not wait for a database read that can only come back empty."""
    _hot_put(_history_key(session_id, conversation_id), [])
    _hot_put(_state_key(session_id, conversation_id), {})


# ---- Lasting storage (optional) ------------------------------------------------------------
# Redis / server memory forget a student after 24 hours or a restart. When these hooks are set
# (app/main.py wires them to PostgreSQL) the profile and the chat history survive that, so a
# student who comes back next week is still known and a reopened chat keeps its context.
_profile_loader = None   # async (session_id) -> dict
_profile_saver = None    # async (session_id, profile: dict) -> None
_history_loader = None   # async (session_id, conversation_id) -> [{"role": "user"|"model", "text": str}]
# Lasting conversation state (v4.15.0): the workflow of a conversation (programme, marks, fee steps, choices)
# outlives the 24-hour cache, so "Continue previous chat" a day later restores it, not only the messages.
_state_loader = None     # async (session_id, conversation_id) -> dict | None
_state_saver = None      # async (session_id, conversation_id, state: dict) -> None
_state_saved: dict = {}  # key -> json of the state last saved (no write when nothing changed)


def set_state_store(loader, saver):
    global _state_loader, _state_saver
    _state_loader, _state_saver = loader, saver

# What the student may see and edit about themselves (Settings > My details).
PUBLIC_PROFILE_KEYS = ("name", "phone", "program_interest", "percent", "board", "eapcet_rank",
                       "jee_percentile", "ib_score", "city", "is_parent", "language", "open_request",
                       "home_state")


def set_profile_store(loader, saver):
    global _profile_loader, _profile_saver
    _profile_loader, _profile_saver = loader, saver


def set_history_loader(loader):
    global _history_loader
    _history_loader = loader


def public_profile(profile: dict) -> dict:
    return {k: profile[k] for k in PUBLIC_PROFILE_KEYS if profile.get(k) not in (None, "")}


_profile_saving: dict = {}  # session_id -> latest profile still to be written to the database
_profile_writing: set[str] = set()  # keep ownership while the database write is in flight


async def _save_profile_now(session_id: str):
    try:
        while session_id in _profile_saving:
            profile = _profile_saving.pop(session_id)
            try:
                await _profile_saver(session_id, profile)
            except Exception as exc:
                log.warning("profile save failed: %s", type(exc).__name__)
    finally:
        _profile_writing.discard(session_id)


async def _save_profile(session_id: str, profile: dict):
    from . import applicants
    if view := applicants.current(session_id):
        view.profile = copy.deepcopy(profile)
        return
    await _set(f"sru:profile:{session_id}", profile)
    if not _profile_saver:
        return
    _profile_saving[session_id] = copy.deepcopy(profile)
    if config.AGENT_LOCAL_CACHE and config.AGENT_BACKGROUND_WRITES:
        if session_id not in _profile_writing:
            _profile_writing.add(session_id)
            in_background(_save_profile_now(session_id), "profile save")
        return
    await _save_profile_now(session_id)


_profile_loading: dict = {}  # session_id -> the database read under way


async def _load_profile(session_id: str) -> dict:
    """Opening the page asks for the same student's details three times at once: one database read serves them all."""
    reading = _profile_loading.get(session_id)
    if reading is None or reading.get_loop() is not asyncio.get_running_loop():
        reading = asyncio.ensure_future(_profile_loader(session_id))
        _profile_loading[session_id] = reading

        def _done(task):
            if _profile_loading.get(session_id) is task:
                del _profile_loading[session_id]
            if not task.cancelled():
                task.exception()  # every caller handles it; without a caller left it is not an error either
        reading.add_done_callback(_done)
    # Shielded: a visitor who closes the page must not stop the read another request is waiting for.
    return copy.deepcopy(dict(await asyncio.shield(reading) or {}))


async def get_profile(session_id: str) -> dict:
    from . import applicants
    if view := applicants.current(session_id):
        return copy.deepcopy(view.profile)
    profile = await _get(f"sru:profile:{session_id}", None)
    if profile is None:
        profile = {}
        if _profile_loader:
            try:
                profile = await _load_profile(session_id)
            except Exception:
                profile = {}
        await _set(f"sru:profile:{session_id}", profile)
    if profile.get("name") and names.storable(profile["name"]) is None:
        # Saved before names were checked (docs/80): never greet, call back or show a card with it again.
        profile.pop("name", None)
        await _save_profile(session_id, profile)
    return profile


async def update_profile(session_id: str, **fields) -> dict:
    profile = await get_profile(session_id)
    if fields.get("name") not in (None, ""):
        # The last guard before a name is stored, whoever sent it (chat, form, tool): docs/80.
        checked = names.check(fields["name"])
        if checked.status == "invalid":
            log.info("name not stored for session %s: %s", (session_id or "")[:8], checked.reason)
            fields["name"] = None
        else:
            fields["name"] = checked.name
    profile.update({k: v for k, v in fields.items() if v not in (None, "")})
    await _save_profile(session_id, profile)
    return profile


async def replace_profile(session_id: str, profile: dict) -> dict:
    """Save the whole profile as given (unlike update_profile, keys removed from it stay removed)."""
    await _save_profile(session_id, profile)
    return profile


async def clear_profile(session_id: str) -> dict:
    """Forget everything about this student ("Not {name}?" on the welcome-back card)."""
    await _save_profile(session_id, {})
    return {}


def _history_key(session_id: str, conversation_id: str | None = None) -> str:
    if conversation_id:
        return f"sru:history:{session_id}:{conversation_id}"
    return f"sru:history:{session_id}"


def _state_key(session_id: str, conversation_id: str | None = None) -> str:
    if conversation_id:
        return f"sru:state:{session_id}:{conversation_id}"
    return f"sru:state:{session_id}"


async def get_history(session_id: str, conversation_id: str | None = None) -> list:
    from . import applicants
    history = await _raw_history(session_id, conversation_id)
    view = applicants.current(session_id, conversation_id)
    if view:
        return view.history(history)
    return [h for h in history if not h.get("scenario")]


async def _raw_history(session_id: str, conversation_id: str | None = None) -> list:
    """Retrieve history for the specific active conversation.

    When nothing is cached (first message after a restart, or a chat reopened days later) the
    saved conversation is read back, so the agent still knows what was said."""
    key = _history_key(session_id, conversation_id)
    history = await _get(key, None)
    if history is None:
        history = []
        if _history_loader and conversation_id:
            try:
                history = list(await _history_loader(session_id, conversation_id) or [])[-MAX_HISTORY:]
            except Exception:
                history = []
        await _set(key, history)
    return history


async def append_history(session_id: str, user_text: str, agent_text: str, conversation_id: str | None = None,
                         *, fee_invitation: bool = False, unanswered: bool = False):
    """Append history strictly scoped to the active conversation.
    unanswered: the reply is "I'm busy" or an answer that was cut off; "Try again" takes this exchange out again."""
    from . import applicants
    history = list(await _raw_history(session_id, conversation_id))
    view = applicants.current(session_id, conversation_id)
    tags = {"applicant": view.person} if view else {}
    if view and (view.scenario or view.clarify):
        tags["scenario"] = True
    if unanswered:
        tags["unanswered"] = True
    answer = {"role": "model", "text": agent_text, **tags}
    if fee_invitation:
        # This turn alone can turn an unqualified "yes" into a first-year estimate.
        answer["fee_invitation"] = True
    history += [{"role": "user", "text": user_text, **tags}, answer]
    await _set(_history_key(session_id, conversation_id), history[-MAX_HISTORY:])
    await touch_active(session_id)


ACTIVE_STAMP_SECONDS = 300


def minutes_away(profile: dict | None, now: float | None = None) -> float | None:
    """Minutes since the student's last turn (profile "last_active_at", epoch seconds), or None when unknown."""
    try:
        last = float((profile or {}).get("last_active_at"))
    except (TypeError, ValueError):
        return None
    return max(0.0, ((now if now is not None else time.time()) - last) / 60.0)


async def touch_active(session_id: str) -> None:
    """When the student was last here, so a return after a break is greeted ("Welcome back, Kiran!", 16 Dec 2026).
    Kept only for a student whose name is known (the greeting is by name), and written at most once every
    5 minutes, so it adds no database write to most turns."""
    try:
        profile = await get_profile(session_id)
        if not profile.get("name"):
            return
        away = minutes_away(profile)
        if away is not None and away * 60 < ACTIVE_STAMP_SECONDS:
            return
        profile["last_active_at"] = int(time.time())
        await _save_profile(session_id, profile)
    except Exception as exc:   # the reply is never held up by this
        log.debug("last active time not saved: %s", type(exc).__name__)


async def drop_unanswered(session_id: str, conversation_id: str | None = None, question: str | None = None) -> bool:
    """Forget the last question when it was left unanswered ("I'm busy", or an answer that was cut off): the same
    question is about to be asked again, once. An exchange that was answered always stays (docs/130, SB-04).
    question: the waiting question, for a chat read back from the database, where the mark is not kept."""
    history = list(await _raw_history(session_id, conversation_id))
    marked = bool(history and history[-1].get("unanswered"))
    while history and history[-1].get("role") in ("model", "assistant"):
        history.pop()
    if not history or history[-1].get("role") != "user":
        return False
    asked = history.pop()
    if not marked and (not question or (asked.get("text") or "").strip().casefold() != question.strip().casefold()):
        return False
    await _set(_history_key(session_id, conversation_id), history)
    return True


async def replace_last_reply(session_id: str, old_text: str, new_text: str,
                             conversation_id: str | None = None, *, question: str | None = None) -> bool:
    """The last reply in the history, corrected after it was sent (lingo.localize.repair_script: a word typed in
    the wrong script). Only when the last reply is exactly old_text; True when it was replaced.
    question: the student's whole message, when only a part of it was worked on (fee_access.split)."""
    history = await _raw_history(session_id, conversation_id)
    for i, item in reversed(list(enumerate(history))):
        if item.get("role") in ("model", "assistant"):
            if item.get("text") != old_text:
                return False
            item["text"] = new_text
            if question and i and history[i - 1].get("role") == "user":
                history[i - 1]["text"] = question
            await _set(_history_key(session_id, conversation_id), history[-MAX_HISTORY:])
            return True
    return False


async def get_conversation_state(session_id: str, conversation_id: str | None = None) -> dict:
    """Retrieve structured conversation state (e.g., pending_visit_date, awaiting_date_confirmation).
    Not in the cache (a conversation continued days later, or after a restart): read back from the database."""
    from . import applicants
    if view := applicants.current(session_id, conversation_id):
        return copy.deepcopy(view.state)
    key = _state_key(session_id, conversation_id)
    state = await _get(key, None)
    if state is None:
        state = {}
        if _state_loader and conversation_id:
            try:
                state = dict(await _state_loader(session_id, str(conversation_id)) or {})
            except Exception as exc:
                log.warning("conversation state not loaded: %s", type(exc).__name__)
                state = {}
            if state:
                _state_saved[key] = json.dumps(state, sort_keys=True, ensure_ascii=False, default=str)
                await _set(key, state)
    return state


async def update_conversation_state(session_id: str, conversation_id: str | None = None, **fields) -> dict:
    """Update structured conversation state (cache now, database in the background when it changed)."""
    state = await get_conversation_state(session_id, conversation_id)
    state.update(fields)
    from . import applicants
    if view := applicants.current(session_id, conversation_id):
        view.state = state
        return state
    return await _store_state(session_id, conversation_id, state)


async def finish_applicant_turn(session_id, conversation_id):
    """Commit the permitted fields once, before the router publishes the final public profile."""
    from . import applicants
    if view := applicants.current(session_id, conversation_id):
        contact, state = view.result()
        applicants.close()
        if contact != view.original_profile:
            await _save_profile(session_id, contact)
        if state != view.original_state:
            await _store_state(session_id, conversation_id, state)


async def _store_state(session_id, conversation_id, state):
    key = _state_key(session_id, conversation_id)
    await _set(key, state)
    if _state_saver and conversation_id:
        encoded = json.dumps(state, sort_keys=True, ensure_ascii=False, default=str)
        # "No write when nothing changed" only holds when this process wrote the last state; with several instances
        # another one may have written a newer state since, so the database is always brought up to date (docs/91).
        if not config.AGENT_LOCAL_CACHE or _state_saved.get(key) != encoded:
            _state_saved[key] = encoded
            # v4.15.0: one writer per conversation, always writing the LATEST state. (Several saves started
            # together could finish out of order and leave an older state in the database.)
            _state_pending[key] = (session_id, str(conversation_id), json.loads(encoded))
            if key not in _state_writing:
                _state_writing.add(key)
                in_background(_flush_state(key), "conversation state")
    return state


_state_pending: dict = {}   # key -> (session_id, conversation_id, state) waiting to be written
_state_writing: set = set()  # keys with a writer running


async def _flush_state(key: str) -> None:
    try:
        while key in _state_pending:
            session_id, conversation_id, state = _state_pending.pop(key)
            await _state_saver(session_id, conversation_id, state)
    finally:
        _state_writing.discard(key)


async def flush_state_writes(timeout: float = 5.0) -> None:
    """Wait (briefly) until the conversation states waiting to be written are in the database (tests, shutdown)."""
    end = time.monotonic() + timeout
    while (_state_pending or _state_writing) and time.monotonic() < end:
        await asyncio.sleep(0.02)


async def clear_conversation_state(session_id: str, conversation_id: str | None = None):
    """Clear structured conversation state."""
    key = _state_key(session_id, conversation_id)
    _hot.pop(key, None)
    _turn_put(key, None)
    _pending_writes.pop(key, None)
    r = _client()
    if r:
        try:
            await r.delete(key)
        except Exception:
            pass
    _local.pop(key, None)


async def allow_request(session_id: str, limit: int | None = None) -> bool:
    """Simple rate limit: N messages per minute per student (or per `limit` when given)."""
    limit = limit or config.AGENT_RATE_LIMIT_PER_MIN
    key = f"sru:rate:{session_id}:{int(time.time() // 60)}"
    r = None if config.AGENT_LOCAL_CACHE else _client()  # one server process: count here, no trip
    if r:
        try:
            count = await r.incr(key)
            if count == 1:
                await r.expire(key, 90)
            return count <= limit
        except Exception:
            pass
    item = _local.get(key)
    count = (item[1] if item else 0) + 1
    _local[key] = (time.time() + 90, count)
    _sweep()
    return count <= limit


async def allow_in_window(name: str, limit: int, window_seconds: int) -> bool:
    """Fixed-window counter: at most `limit` events per `window_seconds` for `name`.
    Used for the per-IP and whole-server AI limits (see app/security.py). Shared through Redis when
    available, otherwise counted in this process."""
    window = int(time.time() // window_seconds)
    key = f"sru:win:{window_seconds}:{name}:{window}"
    r = None if config.AGENT_LOCAL_CACHE else _client()
    if r:
        try:
            count = await r.incr(key)
            if count == 1:
                await r.expire(key, window_seconds + 60)
            return count <= limit
        except Exception:
            pass
    item = _local.get(key)
    count = (item[1] if item else 0) + 1
    _local[key] = (time.time() + window_seconds + 60, count)
    _sweep()
    return count <= limit


async def remove_profile_keys(session_id: str, *keys) -> dict:
    """Forget specific facts about a student (update_profile only ever adds)."""
    profile = await get_profile(session_id)
    for key in keys:
        profile.pop(key, None)
    await _save_profile(session_id, profile)
    return profile


async def get_cached_answer(key: str, max_age_seconds: int):
    """A saved answer to a common first question, if it is still fresh."""
    item = await _get(key, None)
    if not item or time.time() - item.get("at", 0) > max_age_seconds:
        return None
    return item.get("value")


async def set_cached_answer(key: str, value: dict):
    await _set(key, {"at": time.time(), "value": value})


# ---- v4.17.1: the state before the latest turn, so the student can edit their latest typed message -------------
def _snap_key(session_id: str, conversation_id: str | None) -> str:
    return f"sru:snap:{session_id}:{conversation_id or ''}"


async def save_turn_snapshot(session_id: str, conversation_id: str | None, snapshot: dict) -> None:
    """Kept for the LATEST turn only: the profile, conversation state and history just before it."""
    await _set(_snap_key(session_id, conversation_id), snapshot)


async def get_turn_snapshot(session_id: str, conversation_id: str | None) -> dict | None:
    return await _get(_snap_key(session_id, conversation_id), None)


async def mark_turn_snapshot(session_id: str, conversation_id: str | None, **fields) -> None:
    snap = await get_turn_snapshot(session_id, conversation_id)
    if snap:
        snap.update(fields)
        await save_turn_snapshot(session_id, conversation_id, snap)


# ---- docs/116: one send, one answer. The page gives each send its own key and repeats it when it tries again ------
SENT_TURN_SECONDS = 900


def _sent_key(session_id: str, turn_key: str) -> str:
    return f"sru:sent:{session_id}:{turn_key}"


async def sent_turn(session_id: str, turn_key: str | None, message: str) -> dict:
    """What is known of this send: {} for a new one, its conversation once it started, its final event when done.
    The same key with other words is a new send."""
    if not turn_key:
        return {}
    item = await _get(_sent_key(session_id, turn_key), None) or {}
    fresh = time.time() - float(item.get("at") or 0) < SENT_TURN_SECONDS
    return item if fresh and item.get("message") == message else {}


async def keep_sent_turn(session_id: str, turn_key: str | None, message: str, *, conversation_id=None,
                         event: dict | None = None) -> None:
    if turn_key:
        await _set(_sent_key(session_id, turn_key), {"at": time.time(), "message": message,
                                                     "conversation_id": conversation_id, "event": event})


async def capture_turn_state(session_id: str, conversation_id: str | None) -> dict:
    """The live profile, conversation state and history (restore_turn_snapshot puts them back): kept while an edit
    is answered, so a failed edit leaves the conversation exactly as it was."""
    import copy
    profile, state, history = await asyncio.gather(
        get_profile(session_id), get_conversation_state(session_id, conversation_id),
        get_history(session_id, conversation_id))
    return {"profile": copy.deepcopy(profile), "state": copy.deepcopy(state), "history": copy.deepcopy(history)}


async def restore_turn_snapshot(session_id: str, conversation_id: str | None, snapshot: dict) -> None:
    """Put back the profile, the conversation state (cache and database) and the history from before the turn."""
    await replace_profile(session_id, dict(snapshot.get("profile") or {}))
    state = dict(snapshot.get("state") or {})
    # Editing the last question cannot undo an opt-out or offer the same links again.
    current = await get_conversation_state(session_id, conversation_id)
    if current.get("campus_links_status"):
        state["campus_links_status"] = current["campus_links_status"]
    key = _state_key(session_id, conversation_id)
    await _set(key, state)
    if _state_saver and conversation_id:
        encoded = json.dumps(state, sort_keys=True, ensure_ascii=False, default=str)
        _state_saved[key] = encoded
        _state_pending[key] = (session_id, str(conversation_id), json.loads(encoded))
        if key not in _state_writing:
            _state_writing.add(key)
            in_background(_flush_state(key), "conversation state")
    await _set(_history_key(session_id, conversation_id), list(snapshot.get("history") or []))


_RELEVANT_PROFILE_FIELDS = (
    "program_interest", "board", "percent", "eapcet_rank",
    "jee_percentile", "ib_score", "stream", "language", "preferred_language", "preferred_script", "language_lock",
)
_PII_OR_PERSONAL_RE = re.compile(
    r"(?:\b\d{10}\b|@|\bmy\s+name\b|\bcall\s+me\b|\bvisit\b|\bcancel\b|"
    r"\bmy\s+marks\b|\bi\s+got\b|\bi\s+scored\b|\bmy\s+rank\b|\bmy\s+number\b)",
    re.I,
)


def kb_fingerprint() -> str:
    """Short stable hash of fee policy, prompt version, RAG_CACHE_VERSION, and handbook mtimes."""
    h = hashlib.sha256()
    h.update(os.getenv("RAG_CACHE_VERSION", "1").encode())
    try:
        from . import prompt
        h.update(prompt.PROMPT_VERSION.encode())
    except Exception:
        pass
    fee_file = Path(__file__).with_name("fee_policy_2027_28.json")
    if fee_file.exists():
        st = fee_file.stat()
        h.update(f"{st.st_mtime_ns}:{st.st_size}".encode())
    handbook_dir = Path(__file__).resolve().parent.parent.parent / "data" / "handbook"
    if handbook_dir.exists():
        for p in sorted(handbook_dir.glob("*.md")):
            st = p.stat()
            h.update(f"{p.name}:{st.st_mtime_ns}".encode())
    return h.hexdigest()[:12]


def relevant_profile_hash(profile: dict | None) -> str:
    """Hash only non-PII academic/program fields (never name, phone, email, or lead IDs)."""
    pr = profile or {}
    subset = {k: pr.get(k) for k in _RELEVANT_PROFILE_FIELDS if pr.get(k) not in (None, "")}
    raw = json.dumps(subset, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()[:10]


# Bump when cached answers would be wrong for the current code (e.g. an answer now comes with a new card).
ANSWER_CACHE_VERSION = "4.22.0"  # 4.22.0: no bus times, admissions open, no passage headings (docs/116)


def faq_cache_key(
    message: str,
    profile: dict | None = None,
    conv_state: dict | None = None,
    *,
    has_history: bool = False,
) -> str | None:
    """Return a policy-safe Redis FAQ cache key, or None if the turn must not be cached."""
    if config.AGENT_ANSWER_CACHE_SECONDS <= 0:
        return None
    st = conv_state or {}
    if (
        st.get("active_applicant")
        or st.get("discussion_program")
        or (st.get("fee_eval") or {}).get("active")
        or (st.get("fee_intake") or {}).get("waiting_for")
        or (st.get("dialogue") or {}).get("step")
        or st.get("pending_action")
        or st.get("awaiting_name")
        or st.get("offer")
    ):
        return None
    text = (message or "").strip()
    if not text or _PII_OR_PERSONAL_RE.search(text):
        return None
    norm = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text.lower())).strip()
    if not norm:
        return None
    if has_history:  # A follow-up may refine a past reply even without a pronoun.
        return None
    q_hash = hashlib.sha256(norm.encode()).hexdigest()[:16]
    # v4.19.3: the prompt version and the answer version are part of the key, so a change to the prompt (the
    # admissions-only scope rule) or to what an answer carries (the library card) is never hidden by an older
    # cached answer.
    from .prompt import PROMPT_VERSION
    return (f"sru:faq:{kb_fingerprint()}:{PROMPT_VERSION}:{ANSWER_CACHE_VERSION}:"
            f"{relevant_profile_hash(profile)}:{st.get('active_conversation_language', '')}:"
            f"{st.get('active_response_script', '')}:{q_hash}")


async def get_faq_cache(key: str | None) -> dict | None:
    if not key or config.AGENT_ANSWER_CACHE_SECONDS <= 0:
        return None
    return await get_cached_answer(key, config.AGENT_ANSWER_CACHE_SECONDS)


async def set_faq_cache(key: str | None, value: dict) -> None:
    if not key or config.AGENT_ANSWER_CACHE_SECONDS <= 0:
        return
    await set_cached_answer(key, value)


async def evict_conversation(session_id: str, conversation_id: str):
    """Discard cached state for one retired thread. Session profile and other chats survive."""
    keys = [f(session_id, conversation_id) for f in (_state_key, _history_key, _snap_key)]
    for key in keys:
        _hot.pop(key, None)
        _pending_writes.pop(key, None)
        _local.pop(key, None)
    client = _client()
    if client:
        try:
            await client.delete(*keys)
        except Exception:
            pass  # resolution checks the durable retirement record before using a cached id
