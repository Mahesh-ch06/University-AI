"""v4.19 (P0-6): rate limits and slow turns end in the helpful busy reply, and retries are spread out."""
import asyncio
import time

import pytest

from app.sru_agent import agent, config, llm_loop


def test_an_exhausted_time_budget_is_reported_as_busy():
    for budget, unavailable in ((llm_loop._remaining_budget, llm_loop.ModelUnavailable),
                                (agent._remaining_budget, agent.ModelUnavailable)):
        link = {"deadline": time.monotonic() - 1}
        with pytest.raises(unavailable):
            budget(link)
        assert link["error_kind"] == "busy"


def test_a_rate_limit_already_classified_keeps_its_kind():
    link = {"deadline": time.monotonic() - 1, "error_kind": "rate"}
    with pytest.raises(llm_loop.ModelUnavailable):
        llm_loop._remaining_budget(link)
    assert link["error_kind"] == "rate"


def test_model_unavailable_deadline_is_classified_as_busy():
    exc = llm_loop.ModelUnavailable("agent request time budget exhausted")
    assert llm_loop._stream_error_code(exc) == "agent_budget_exhausted"


def test_stream_deadline_failure_is_logged_as_busy_without_retry():
    link = {
        "fixed": object(),
        "models": ["gemini-test"],
        "model_idx": 0,
        "deadline": time.monotonic() - 1,
    }

    async def consume():
        async for _ in llm_loop._generate_stream([], None, link, runtime=object()):
            pass

    with pytest.raises(llm_loop.ModelUnavailable):
        asyncio.run(consume())

    assert link["error_kind"] == "busy"
    assert link["errors"] == ["timeout", "agent_budget_exhausted"]
    assert link["attempts"][0]["error"] == "agent_budget_exhausted"


def test_gemini_client_has_a_bounded_http_timeout(monkeypatch):
    captured = {}

    class FakeGenai:
        @staticmethod
        def Client(**kwargs):
            captured.update(kwargs)
            return object()

    monkeypatch.setattr("google.genai.Client", FakeGenai.Client)
    monkeypatch.setattr(config, "AGENT_CALL_TIMEOUT", 7.5)

    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    llm_loop._GeminiRuntime().client()

    assert captured["http_options"].timeout == 7500


def test_failed_stream_attempts_reach_turn_telemetry():
    from app.sru_agent import observability

    telemetry = observability.PolicyTurnTelemetry(
        session_id="s", conversation_id=None, message="m", detected_intent="GENERAL"
    )
    link = {
        "attempts": [{"model": "gemini-test", "latency_ms": 830.0, "error": "agent_budget_exhausted"}],
        "errors": ["agent_budget_exhausted"],
    }

    llm_loop._apply_rounds_telemetry(telemetry, link)

    assert telemetry.llm_rounds == 1
    assert telemetry.generation_latency_ms == 830.0
    assert telemetry.model == "gemini-test"
    assert telemetry.model_errors == ["agent_budget_exhausted"]
    assert telemetry.recovered is False


def test_retry_waits_are_jittered_within_25_percent(monkeypatch):
    class Busy(Exception):
        code = 503

    waits = set()
    for _ in range(40):
        link = {"model_idx": 0, "models": ["only-model"], "fixed": True, "thinking": False}
        wait = asyncio.run(llm_loop._handle_call_error(Busy("503 unavailable"), link, 0, "only-model"))
        base = config.AGENT_RETRY_DELAYS[0]
        assert 0.75 * base - 1e-9 <= wait <= 1.25 * base + 1e-9
        waits.add(round(wait, 4))
    assert len(waits) > 1          # not the same instant for every student


def test_busy_turns_are_counted_in_telemetry():
    link = {"deadline": time.monotonic() - 1}
    with pytest.raises(llm_loop.ModelUnavailable):
        llm_loop._remaining_budget(link)
    assert "timeout" in link["errors"]
