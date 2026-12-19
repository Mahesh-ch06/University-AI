"""Test only the workflow input adapter. Runtime validation remains strict."""
import runpy
from pathlib import Path

import pytest


def test_eval_binds_only_the_primary_credential():
    adapter = Path(__file__).resolve().parents[2] / "evals" / "prepare_live_key.py"
    read = runpy.run_path(str(adapter))["evaluation_key"]
    assert read(" test-key\n") == "test-key"
    assert read("test-key,unused-key") == "test-key"
    for value in ("", ",unused-key", "invalid value", "test-key\nINJECT=bad"):
        with pytest.raises(ValueError) as error:
            read(value)
        assert "test-key" not in str(error.value)


@pytest.mark.asyncio
async def test_extended_eval_respects_throttle_and_stops_on_daily_quota(monkeypatch):
    from unittest.mock import AsyncMock
    from app.sru_agent import llm_loop

    directory = Path(__file__).resolve().parents[2] / "evals"
    monkeypatch.syspath_prepend(str(directory))
    wait = runpy.run_path(str(directory / "extended_chat.py"))["wait_for_capacity"]
    runtime = llm_loop._GeminiRuntime()
    sleep = AsyncMock()
    assert await wait(runtime, sleep=sleep)
    sleep.assert_not_awaited()
    runtime.rate_limited(daily=False)
    assert await wait(runtime, sleep=sleep)
    sleep.assert_awaited_once()
    assert 0 < sleep.await_args.args[0] <= llm_loop.config.AGENT_KEY_COOLDOWN_SECONDS
    runtime.rate_limited(daily=True)
    assert not await wait(runtime, sleep=sleep)
    sleep.assert_awaited_once()


def test_extended_eval_paces_by_metered_calls_and_has_safe_defaults(monkeypatch):
    directory = Path(__file__).resolve().parents[2] / "evals"
    monkeypatch.syspath_prepend(str(directory))
    ns = runpy.run_path(str(directory / "extended_chat.py"))
    pause = ns["turn_pause"]
    assert pause(0, 4, 8) == 4
    assert pause(1, 4, 8) == 8
    assert pause(3, 4, 8) == 24
    assert pause(2, 5, 0) == 5
    args = ns["parse_args"]([])
    assert args.pause == 4
    assert args.model_pause == 8
    assert args.max_minutes == 50
    assert args.target == 150
