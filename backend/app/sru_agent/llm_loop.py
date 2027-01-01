"""Unified LLMProvider-backed model execution, retry, and streaming loop for sru_agent."""
from __future__ import annotations

import asyncio
import contextvars
import hashlib
import logging
import random
import re
import time
import weakref
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

try:
    from google.genai import types
except ImportError:
    types = None

from app.providers.base import LLMProvider
from app.providers.gemini_retry import daily_limit, retry_after
from . import config, observability, responses

log = logging.getLogger("sru_agent")
_MINIMAL_OK = (
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.6-flash",
    "gemini-3-flash",
)


class ModelUnavailable(Exception):
    """Answer without the model while the service is cooling down."""


_EVERY_MODEL = ""


class _Resting(ModelUnavailable):
    """This model met a limit while the call was waiting for its turn: another one may be free."""


class _GeminiRuntime:
    """Share one SDK client, and the rest each model takes after a rate limit, across student sessions.

    Gemini counts its limits for each model. A rate limit used to rest all of them for 45 seconds, so one student's
    limit gave every other student the "I'm busy" reply (docs/131)."""

    def __init__(self):
        self._client = None
        # model -> the time it may be asked again. A success lifts a rest we chose ourselves (_resting), never a
        # waiting time Gemini gave (_told) or a daily limit.
        self._resting: dict[str, float] = {}
        self._told: dict[str, float] = {}
        self._daily: dict[str, float] = {}

    def client(self):
        if self._client is None:
            from app.providers.direct import create_gemini_client
            self._client = create_gemini_client(
                config.GEMINI_API_KEY, timeout_ms=round(config.AGENT_CALL_TIMEOUT * 1000),
            )
        return self._client

    def rate_limited(self, daily: bool, minimum: float = 0.0, model: str = _EVERY_MODEL):
        """minimum: the waiting time Gemini gave, 0 when it gave none."""
        if not config.AGENT_PAUSE_PER_MODEL:
            model = _EVERY_MODEL
        now = time.monotonic()
        rests = [(self._told, minimum)] if minimum else []
        if daily:
            rests.append((self._daily, config.AGENT_DAILY_LIMIT_COOLDOWN))
        elif not minimum or model == _EVERY_MODEL:
            rests.append((self._resting, config.AGENT_KEY_COOLDOWN_SECONDS))
        for book, seconds in rests:
            book[model] = max(book.get(model, 0.0), now + seconds)

    def _until(self, model: str, *books: dict) -> float:
        return max(book.get(name, 0.0) for book in books for name in (model, _EVERY_MODEL))

    def _left(self, model: str) -> tuple[float, bool]:
        now = time.monotonic()
        return (max(0.0, self._until(model, self._resting, self._told, self._daily) - now),
                self._until(model, self._daily) > now)

    def cooldown_remaining(self, models=None, *, longest: bool = False) -> tuple[float, bool]:
        """Seconds before one of these models may be asked (the chat's two when none are named), and whether a daily limit
        is the reason. longest: before all of them may."""
        left = [self._left(m) for m in models or (config.AGENT_MODEL, config.AGENT_LITE_MODEL)]
        return max(left) if longest else min(left)

    def cooling_down(self, models=None) -> bool:
        """No model can be asked now."""
        return self.cooldown_remaining(models)[0] > 0

    def under_pressure(self) -> bool:
        """One of the chat's models met a limit: calls that aren't the answer itself are left out."""
        return self.cooldown_remaining(longest=True)[0] > 0

    def provider_blocked(self, model: str = _EVERY_MODEL) -> bool:
        return self._until(model, self._daily, self._told) > time.monotonic()

    def next_free(self, models: list[str], start: int = 0) -> int | None:
        """The place of the first model from `start` on that isn't resting, else of an earlier one."""
        return next((i for i in (*range(start, len(models)), *range(min(start, len(models)))) if not self._left(models[i])[0]), None)

    def worked(self, model: str | None = None):
        # A late success from an in-flight request cannot lift a daily limit.
        for name in [model, _EVERY_MODEL] if model else list(self._resting):
            self._resting.pop(name, None)


_runtime = _GeminiRuntime()
_gates: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def _gate() -> asyncio.Semaphore:
    """At most AGENT_MAX_CONCURRENCY model calls at a time; the rest queue instead of failing."""
    loop = asyncio.get_running_loop()
    gate = _gates.get(loop)
    if gate is None:
        gate = _gates[loop] = asyncio.Semaphore(max(1, config.AGENT_MAX_CONCURRENCY))
    return gate


@asynccontextmanager
async def _model_slot(link, runtime):
    """Include the queue in the turn deadline. Release on cancellation or stream close."""
    link.setdefault("deadline", time.monotonic() + config.AGENT_TOTAL_TIMEOUT)
    gate = _gate()
    try:
        async with asyncio.timeout(_remaining_budget(link)):
            await gate.acquire()
    except TimeoutError as exc:
        link["error_kind"] = "busy"
        link.setdefault("errors", []).append("queue_timeout")
        raise ModelUnavailable("agent queue time budget exhausted") from exc
    try:
        if not link["fixed"] and runtime.provider_blocked(link["models"][link["model_idx"]]):
            link["error_kind"] = "rate"
            raise _Resting("Gemini provider cooldown")
        _remaining_budget(link)
        yield
    finally:
        gate.release()


async def _free_model(link, runtime) -> None:
    """Move this call to a model that isn't resting. When all of them rest for a moment only, wait for the first one."""
    if link["fixed"]:
        return
    left, _ = runtime.cooldown_remaining(link["models"])
    if left > 0:
        # not all at the same instant: every waiting student would meet the limit again
        left += random.uniform(0, 1)
        deadline = link.get("deadline")
        if (not config.AGENT_PAUSE_PER_MODEL or left > config.AGENT_RATE_WAIT_SECONDS
                or deadline is not None and time.monotonic() + left >= deadline - 2):
            link["error_kind"] = "rate"
            raise ModelUnavailable("Gemini is cooling down after a rate limit")
        log.info("Every model rests after a rate limit: waiting %.1fs", left)
        await asyncio.sleep(left)
    free = runtime.next_free(link["models"], link["model_idx"])
    if free is not None:
        link["model_idx"] = free


def reached_limit(resp) -> bool:
    """Gemini stopped at the longest reply it may write, so the text can end in the middle of a sentence."""
    first = (getattr(resp, "candidates", None) or [None])[0]
    return "MAX_TOKENS" in str(getattr(first, "finish_reason", None) or "")


def _extract_usage_metadata(resp) -> dict[str, int]:
    """Extract Gemini usage_metadata token counts safely from a GenerateContentResponse."""
    meta = getattr(resp, "usage_metadata", None)
    if meta is None:
        return {
            "prompt_token_count": 0,
            "candidates_token_count": 0,
            "thoughts_token_count": 0,
            "cached_content_token_count": 0,
        }
    return {
        "prompt_token_count": int(getattr(meta, "prompt_token_count", None) or 0),
        "candidates_token_count": int(getattr(meta, "candidates_token_count", None) or 0),
        "thoughts_token_count": int(getattr(meta, "thoughts_token_count", None) or 0),
        "cached_content_token_count": int(getattr(meta, "cached_content_token_count", None) or 0),
    }


# Inherited by the per-turn planner, translator and answer tasks. Keep the existing
# answer-only telemetry contract while measuring total successful provider calls.
turn_usage: contextvars.ContextVar[dict | None] = contextvars.ContextVar("sru_turn_usage", default=None)


def _record_round_usage(link: dict, model: str, resp, started_perf: float) -> None:
    round_ms = round((time.perf_counter() - started_perf) * 1000, 2)
    usage = _extract_usage_metadata(resp)
    totals = turn_usage.get()
    if totals is not None:
        totals["completed_calls"] = totals.get("completed_calls", 0) + 1
        if not getattr(resp, "usage_metadata", None):
            totals["unmetered_calls"] = totals.get("unmetered_calls", 0) + 1
        for key, count in usage.items():
            totals[key] = totals.get(key, 0) + count
    round_data = {"model": model, "latency_ms": round_ms, **usage}
    link.setdefault("rounds", []).append(round_data)
    link.setdefault("attempts", []).append({**round_data, "error": None})


def _apply_rounds_telemetry(telemetry: observability.PolicyTurnTelemetry, link: dict | None) -> None:
    link = link or {}
    rounds = link.get("rounds") or []
    attempts = link.get("attempts") or rounds
    telemetry.llm_rounds = len(attempts)
    if attempts:
        telemetry.model = attempts[-1].get("model") or telemetry.model
    telemetry.prompt_tokens = sum(r.get("prompt_token_count", 0) for r in rounds)
    telemetry.candidates_tokens = sum(r.get("candidates_token_count", 0) for r in rounds)
    telemetry.thoughts_tokens = sum(r.get("thoughts_token_count", 0) for r in rounds)
    telemetry.cached_tokens = sum(r.get("cached_content_token_count", 0) for r in rounds)
    telemetry.round_latencies_ms = [r.get("latency_ms", 0.0) for r in attempts]
    errors = list(link.get("errors") or [])
    telemetry.model_errors = errors[:12]
    telemetry.recovered = bool(errors and rounds)
    telemetry.generation_latency_ms = round(sum(telemetry.round_latencies_ms), 2)


def _error_label(exc: Exception) -> str:
    """Log status codes without response bodies, credential headers or request URLs."""
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if isinstance(code, int) and 400 <= code <= 599:
        return f"{type(exc).__name__} HTTP {int(code)}"
    return type(exc).__name__


def _error_kind(exc: Exception) -> str:
    """'model' (try another model), 'rate' (wait), 'busy' (wait), 'config', or 'fatal'."""
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    text = str(exc).lower()
    if code in (401, 403):
        return "fatal"
    if code == 429:
        return "rate"
    if code in (500, 502, 503, 504):
        return "busy"
    if (code == 400 or "400" in text or "invalid_argument" in text) and "think" in text:
        return "config"
    if code == 404 or "not found" in text or "404" in text or "no longer available" in text:
        return "model"
    if "429" in text or "resource_exhausted" in text or "resource exhausted" in text \
            or "quota" in text or "rate limit" in text:
        return "rate"
    if isinstance(exc, (ConnectionError, OSError)) or "connecterror" in type(exc).__name__.lower() \
            or "connection" in text or "timed out" in text or "name resolution" in text:
        return "busy"
    if isinstance(exc, TimeoutError) or "timeout" in type(exc).__name__.lower() \
            or any(w in text for w in ("503", "unavailable", "overloaded", "deadline exceeded", "internal error")):
        return "busy"
    return "fatal"


def _remaining_budget(link: dict) -> float:
    deadline = link.get("deadline")
    if deadline is None:
        return config.AGENT_CALL_TIMEOUT
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        # v4.19 (P0-6): an exhausted time budget is a busy model, so the student gets the "busy" reply with buttons
        # that work without the model, not a bare connection error.
        link["error_kind"] = link.get("error_kind") or "busy"
        link.setdefault("errors", []).append("timeout")
        raise ModelUnavailable("agent request time budget exhausted")
    return min(config.AGENT_CALL_TIMEOUT, remaining)


def _stream_error_code(exc: Exception) -> str:
    """Return a short, non-sensitive reason suitable for telemetry."""
    if "time budget exhausted" in str(exc).lower():
        return "agent_budget_exhausted"
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)) or "timeout" in type(exc).__name__.lower():
        return "stream_timeout"
    return f"stream_{_error_kind(exc)}_{type(exc).__name__}"[:64]


async def _handle_call_error(exc, link: dict, attempt: int, model: str, runtime=None) -> float | None:
    runtime = runtime or _runtime
    if isinstance(exc, ModelUnavailable):
        raise exc
    kind = link["error_kind"] = _error_kind(exc)
    link.setdefault("errors", []).append(kind)  # telemetry: failed model calls in this turn
    err_str = str(exc).lower()
    if "name resolution" in err_str or "clientconnectordnserror" in type(exc).__name__.lower():
        raise exc
    minimum = retry_after(getattr(exc, "response", None), getattr(exc, "details", None))
    later = list(range(link["model_idx"] + 1, len(link["models"])))
    if kind == "rate":
        daily = daily_limit(exc)
        if not link["fixed"]:
            runtime.rate_limited(daily, minimum, model)
            other = runtime.next_free(link["models"], link["model_idx"]) if config.AGENT_PAUSE_PER_MODEL else None
            if other is not None:
                log.warning("Agent model %s reached its limit, %s answers", model, link["models"][other])
                link["model_idx"] = other
                return None
        if daily:
            raise ModelUnavailable("Daily Gemini quota reached") from exc
    elif not link.get("fixed") and config.AGENT_PAUSE_PER_MODEL:
        later = [i for i in later if not runtime.cooling_down([link["models"][i]])]
    if kind in ("model", "busy") and later:
        log.warning("Agent model %s %s (%s), trying the next model", model, kind, _error_label(exc))
        link["model_idx"] = later[0]
        return minimum or None
    if kind == "config" and link.get("thinking"):
        log.warning("Model %s refused the thinking setting (%s); retrying without it", model, type(exc).__name__)
        link["thinking"] = False
        return None
    if kind in ("fatal", "model", "config") or attempt >= len(config.AGENT_RETRY_DELAYS):
        log.warning("Gemini call stopped (%s, %s)", kind, _error_label(exc))
        raise exc
    # v4.19 (P0-6): +-25% jitter, so students who hit a limit together do not all retry at the same instant.
    wait = config.AGENT_RETRY_DELAYS[attempt] * random.uniform(0.75, 1.25)
    wait = max(wait, minimum)
    log.warning("Model call %s (%s); retry %d in %.1fs", kind, _error_label(exc), attempt + 1, wait)
    return wait


def _with_thinking(cfg, link: dict, model: str):
    level = (link.get("thinking_level") or config.AGENT_THINKING_LEVEL or "").upper()
    if not link.get("thinking") or not level or level == "DEFAULT":
        return cfg
    if model.startswith("gemini-2"):
        thinking = types.ThinkingConfig(thinking_budget=0)
    else:
        if level == "MINIMAL" and not any(model.startswith(m) for m in _MINIMAL_OK):
            level = "LOW"
        thinking = types.ThinkingConfig(thinking_level=level)
    return cfg.model_copy(update={"thinking_config": thinking})


# A short objection or a counterfactual can require more reasoning than a long factual lookup.
_DECISION = re.compile(
    r"\b(?:worth|roi|afford\w*|budget|cheaper|expensive|costly|value for money|why (?:should|pay|choose|sru)|"
    r"better|instead of|versus|vs|compar\w*|recommend\w*|guarantee\w*|really|everyone|tension|worried|"
    r"anxious|scared|afraid|safe\w*|emergency|no placement|what if|suppose|hypothetic\w*|"
    r"nijam\w*|nijang\w*|nammoch\w*|vast[h]?e|aithe|bagunt\w*|avvacha|enduku|karchu)\b"
    r"|నిజం|వస్తే|అయితే|ఎందుకు|ఖర్చు|సురక్షి|ఉద్యోగం|పోల్చ|భయం", re.I)
_PERSONAL = re.compile(r"%|\b(?:marks?|rank|percent\w*|mpc|bipc|diploma|my|son|daughter|chance)\b", re.I)
_ADVICE = re.compile(r"elig\w*|qualif\w*|scholar\w*|can .+ (?:join|study|apply)|options?|join|waiver", re.I)


def select_model_tier(
    message: str,
    *,
    fallback_models: tuple[str, ...] = (),
    has_tools: bool = True,
    is_compound: bool = False,
    is_compare: bool = False,
    speculative_single_round: bool = False,
    has_pending_action: bool = False,
    plan=None,
    scenario: bool = False,
) -> tuple[list[str], str, str]:
    """Use the existing understanding pass when available. Tool count and length are not difficulty."""
    base_models: list[str] = []
    for m in (config.AGENT_MODEL, *fallback_models):
        if m and m not in base_models:
            base_models.append(m)

    if not config.AGENT_MODEL_TIERING:
        return base_models, (config.AGENT_THINKING_LEVEL or "MINIMAL"), "standard"

    text = message or ""
    complex_turn = (
        is_compound or is_compare or has_pending_action or scenario
        or (plan and (plan.strategy in {"comparison", "advice", "action"} or plan.hypothetical
                      or len(plan.asks) > 1 or plan.additional or plan.tone == "reassuring"))
        or _DECISION.search(text) or responses._CHALLENGE.search(text)
        or (_ADVICE.search(text) and _PERSONAL.search(text))
        or text.count("?") > 1 or len(re.findall(r"\b(?:son|daughter|abbayi|ammayi)\b", text, re.I)) > 1
    )
    if not complex_turn and config.AGENT_LITE_MODEL:
        lite_models: list[str] = []
        for m in (config.AGENT_LITE_MODEL, *base_models):
            if m and m not in lite_models:
                lite_models.append(m)
        return lite_models, "MINIMAL", "lite"

    return base_models, (config.AGENT_THINKING_LEVEL or "MINIMAL"), "standard"


_CacheKey = tuple[str, int, str, str]
_EXPLICIT_CACHES: dict[_CacheKey, tuple[float, str | None, object]] = {}
_CACHE_LOCKS = weakref.WeakValueDictionary()
_CACHE_TTL_SECONDS = 3300
_CACHE_FAILURE_SECONDS = 300


async def get_or_create_prompt_cache(
    client,
    model: str,
    static_prefix: str,
    tools_list: list | None = None,
    cache_key_tag: str = "default",
) -> str | None:
    """Only static instructions and tool declarations can enter this process-local cache."""
    if not config.AGENT_EXPLICIT_CACHE or client is None:
        return None
    caches_api = getattr(getattr(client, "aio", None), "caches", None)
    if caches_api is None:
        return None
    cfg = types.CreateCachedContentConfig(
        http_options=types.HttpOptions(api_version="v1beta"),
        system_instruction=static_prefix,
        tools=tools_list or None,
        ttl="3600s",
    )
    digest = hashlib.sha256(cfg.model_dump_json(exclude_none=True).encode()).hexdigest()
    key = (model, id(client), cache_key_tag, digest)
    lock = _CACHE_LOCKS.setdefault((asyncio.get_running_loop(), key), asyncio.Lock())
    async with lock:
        entry = _EXPLICIT_CACHES.get(key)
        if entry and entry[0] > time.monotonic():
            return entry[1]
        try:
            created = await asyncio.wait_for(caches_api.create(model=model, config=cfg), timeout=5.0)
            name = getattr(created, "name", None)
        except Exception as exc:
            log.debug("explicit prompt cache skipped for %s: %s", model, _error_label(exc))
            name = None
        if len(_EXPLICIT_CACHES) >= 64 and key not in _EXPLICIT_CACHES:
            _EXPLICIT_CACHES.pop(next(iter(_EXPLICIT_CACHES)))
        ttl = _CACHE_TTL_SECONDS if name else _CACHE_FAILURE_SECONDS
        _EXPLICIT_CACHES[key] = (time.monotonic() + ttl, name, client)
        return name


def invalidate_prompt_cache(model: str | None = None) -> None:
    for key in list(_EXPLICIT_CACHES):
        if model is None or key[0] == model:
            del _EXPLICIT_CACHES[key]


class GeminiAgentProvider(LLMProvider):
    """LLMProvider implementation for sru_agent supporting tool calling, streaming, and usage_metadata."""

    def __init__(self, link: dict, runtime=None):
        self.link = link
        self.runtime = runtime or _runtime

    async def generate(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> str:
        contents = [
            types.Content(
                role="model" if m.get("role") == "assistant" else "user",
                parts=[types.Part.from_text(text=m.get("content", ""))],
            )
            for m in messages
            if m.get("role") != "system" and m.get("content")
        ]
        sys_parts = [m.get("content", "") for m in messages if m.get("role") == "system" and m.get("content")]
        cfg = types.GenerateContentConfig(
            system_instruction="\n\n".join(sys_parts) if sys_parts else None,
            temperature=temperature,
            max_output_tokens=max_tokens or config.AGENT_MAX_OUTPUT_TOKENS,
        )
        resp = await self.generate_with_tools(contents, cfg)
        return (getattr(resp, "text", None) or "").strip()

    async def stream(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        contents = [
            types.Content(
                role="model" if m.get("role") == "assistant" else "user",
                parts=[types.Part.from_text(text=m.get("content", ""))],
            )
            for m in messages
            if m.get("role") != "system" and m.get("content")
        ]
        sys_parts = [m.get("content", "") for m in messages if m.get("role") == "system" and m.get("content")]
        cfg = types.GenerateContentConfig(
            system_instruction="\n\n".join(sys_parts) if sys_parts else None,
            temperature=temperature,
            max_output_tokens=max_tokens or config.AGENT_MAX_OUTPUT_TOKENS,
        )
        async for kind, val in self.stream_with_tools(contents, cfg):
            if kind == "text":
                yield val

    async def generate_with_tools(
        self,
        contents: Any,
        config_obj: Any,
        model: str | None = None,
    ) -> Any:
        return await _generate(contents, config_obj, self.link, runtime=self.runtime)

    async def stream_with_tools(
        self,
        contents: Any,
        config_obj: Any,
        model: str | None = None,
    ) -> AsyncIterator[tuple[str, Any]]:
        async for item in _generate_stream(contents, config_obj, self.link, runtime=self.runtime):
            yield item


def _can_cache(cfg, link: dict) -> bool:
    # The API forbids per-request system instructions, tools and toolConfig alongside
    # cachedContent. Never cache student context or demote it to a user message.
    return bool(config.AGENT_EXPLICIT_CACHE and link.get("static_prefix")
                and not link.get("skip_explicit_cache") and not link.get("dynamic_suffix")
                and cfg.system_instruction == link["static_prefix"] and cfg.tool_config is None)


def _apply_explicit_cache(cfg, link: dict, cached_name: str | None):
    if not cached_name or not _can_cache(cfg, link):
        return cfg
    return cfg.model_copy(update={
        "cached_content": cached_name, "system_instruction": None, "tools": None,
        "http_options": types.HttpOptions(api_version="v1beta"),
    })


async def _request_config(client, model, cfg, link):
    name = None
    if _can_cache(cfg, link):
        name = await get_or_create_prompt_cache(
            client, model, link["static_prefix"], tools_list=cfg.tools,
            cache_key_tag=link.get("cache_tag", "default"),
        )
    return _with_thinking(_apply_explicit_cache(cfg, link, name), link, model), name


def _rejected_cache(exc, link, name):
    if not name or link.get("skip_explicit_cache"):
        return False
    message = str(exc).lower().replace("_", "").replace(" ", "")
    if "cachedcontent" not in message and getattr(exc, "code", None) != 404:
        return False
    for key, (_, cached, client) in list(_EXPLICIT_CACHES.items()):
        if cached == name:
            _EXPLICIT_CACHES[key] = (time.monotonic() + _CACHE_FAILURE_SECONDS, None, client)
    link["skip_explicit_cache"] = True
    return True


async def _generate(contents, cfg, link: dict, runtime=None):
    """One model call that survives a retired model, a rate-limited key and a busy server."""
    runtime = runtime or _runtime
    attempt = 0
    await _free_model(link, runtime)
    while True:
        client = link["fixed"] or runtime.client()
        model = link["models"][link["model_idx"]]
        cached_name = None
        try:
            t0 = time.perf_counter()
            async with _model_slot(link, runtime):
                async with asyncio.timeout(_remaining_budget(link)):
                    effective_cfg, cached_name = await _request_config(client, model, cfg, link)
                timeout = _remaining_budget(link)
                resp = await asyncio.wait_for(
                    client.aio.models.generate_content(
                        model=model,
                        contents=contents,
                        config=effective_cfg,
                    ),
                    timeout=timeout,
                )
            if not link["fixed"]:
                runtime.worked(model)
            _record_round_usage(link, model, resp, t0)
            return resp
        except Exception as exc:
            link.setdefault("attempts", []).append({
                "model": model,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                "error": _error_kind(exc),
            })
            if isinstance(exc, _Resting) and config.AGENT_PAUSE_PER_MODEL:
                await _free_model(link, runtime)
                continue
            if _rejected_cache(exc, link, cached_name):
                continue
            wait = await _handle_call_error(exc, link, attempt, model, runtime=runtime)
            if wait is None:
                continue
            attempt += 1
            if link.get("deadline") is not None and time.monotonic() + wait >= link["deadline"]:
                link["error_kind"] = link.get("error_kind") or "busy"
                raise ModelUnavailable("agent request time budget exhausted") from exc
            await asyncio.sleep(wait)


def _can_stream(link: dict, runtime=None) -> bool:
    runtime = runtime or _runtime
    client = link["fixed"] or (runtime.client() if config.GEMINI_API_KEY else None)
    return bool(config.AGENT_STREAM) and client is not None and \
        hasattr(getattr(getattr(client, "aio", None), "models", None), "generate_content_stream")


async def _generate_stream(contents, cfg, link: dict, runtime=None):
    """Like _generate, yielding ('text', delta) and ('done', merged_response) with usage_metadata."""
    runtime = runtime or _runtime
    attempt = 0
    await _free_model(link, runtime)
    while True:
        client = link["fixed"] or runtime.client()
        model = link["models"][link["model_idx"]]
        started = False
        attempt_started = time.perf_counter()
        cached_name = None
        try:
            t0 = time.perf_counter()
            async with _model_slot(link, runtime):
                async with asyncio.timeout(_remaining_budget(link)):
                    effective_cfg, cached_name = await _request_config(client, model, cfg, link)
                timeout = _remaining_budget(link)
                stream = await asyncio.wait_for(
                    client.aio.models.generate_content_stream(
                        model=model,
                        contents=contents,
                        config=effective_cfg,
                    ),
                    timeout=timeout,
                )
                parts, last, why = [], None, None
                iterator = stream.__aiter__()
                try:
                    while True:
                        try:
                            chunk = await asyncio.wait_for(iterator.__anext__(), timeout=_remaining_budget(link))
                        except StopAsyncIteration:
                            break
                        last = chunk
                        cand = (chunk.candidates or [None])[0]
                        why = getattr(cand, "finish_reason", None) or why   # the last piece can hold only the usage
                        for part in ((cand.content.parts if cand and cand.content else None) or []):
                            parts.append(part)
                            if part.text and not getattr(part, "thought", False):
                                started = True
                                yield ("text", part.text)
                finally:
                    if hasattr(iterator, "aclose"):
                        await iterator.aclose()
            if not link["fixed"]:
                runtime.worked(model)
            merged = types.GenerateContentResponse(
                candidates=[types.Candidate(
                    content=types.Content(role="model", parts=parts),
                    finish_reason=why)],
                usage_metadata=getattr(last, "usage_metadata", None) if last else None,
            )
            _record_round_usage(link, model, merged, t0)
            yield ("done", merged)
            return
        except Exception as exc:
            error_code = _stream_error_code(exc)
            link.setdefault("attempts", []).append({
                "model": model,
                "latency_ms": round((time.perf_counter() - attempt_started) * 1000, 2),
                "error": error_code,
            })
            if error_code == "agent_budget_exhausted":
                link["error_kind"] = "busy"
                errors = link.setdefault("errors", [])
                if error_code not in errors:
                    errors.append(error_code)
                raise
            if started:
                log.warning("Gemini stream interrupted (%s)", _error_label(exc))
                link["error_kind"] = _error_kind(exc)
                if link["error_kind"] == "rate" and not link["fixed"]:
                    runtime.rate_limited(daily_limit(exc), retry_after(
                        getattr(exc, "response", None), getattr(exc, "details", None)), model)
                errors = link.setdefault("errors", [])
                if error_code not in errors:
                    errors.append(error_code)
                raise
            if isinstance(exc, _Resting) and config.AGENT_PAUSE_PER_MODEL:
                await _free_model(link, runtime)
                continue
            if _rejected_cache(exc, link, cached_name):
                continue
            wait = await _handle_call_error(exc, link, attempt, model, runtime=runtime)
            if wait is None:
                continue
            attempt += 1
            if link.get("deadline") is not None and time.monotonic() + wait >= link["deadline"]:
                link["error_kind"] = link.get("error_kind") or "busy"
                raise ModelUnavailable("agent request time budget exhausted") from exc
            await asyncio.sleep(wait)
