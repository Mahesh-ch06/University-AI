"""Shared test setup.

Redis (audit finding 2, Dec 2026): the suite used to run FLUSHDB on whatever REDIS_URL pointed at, which is the
app's own database (redis://localhost:6379/0 by default). Now:
  * The app's REDIS_URL is never used by the tests. Before anything imports the app, REDIS_URL is replaced by
    TEST_REDIS_URL, or by "" when that is not set: unit tests then keep the agent's memory in-process (no Redis).
  * TEST_REDIS_URL opts in to a disposable Redis (CI: a database of the throwaway service container). It is
    cleared between tests only after it is verified to be disposable: empty, or carrying the marker key this
    setup writes. A database with other data and no marker is refused and never touched.
tests/test_redis_isolation.py proves a sentinel key in the developer's database survives a test run.
"""
import os

import pytest

TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL", "").strip()
os.environ["REDIS_URL"] = TEST_REDIS_URL          # never the app's database
DISPOSABLE_MARKER = "sru-test:disposable-redis"
_redis_checked = {"ok": None, "why": ""}


def _test_redis_call(fn_name: str):
    """Run one command on the disposable test Redis with a client of its own (never the app's client)."""
    import asyncio

    import redis.asyncio as aioredis

    async def run():
        r = aioredis.from_url(TEST_REDIS_URL, decode_responses=True)
        try:
            if fn_name == "verify":
                size = await r.dbsize()
                if size and not await r.exists(DISPOSABLE_MARKER):
                    return False, (f"TEST_REDIS_URL holds {size} keys and no '{DISPOSABLE_MARKER}' marker: it is not a "
                                   "disposable test database, so the tests refuse to clear it")
                await r.set(DISPOSABLE_MARKER, "1")
                return True, ""
            if fn_name == "clear":
                await r.flushdb()                    # verified disposable above
                await r.set(DISPOSABLE_MARKER, "1")
            return True, ""
        finally:
            await r.aclose()
    return asyncio.run(run())


def _clear_test_redis():
    if not TEST_REDIS_URL:
        return
    if _redis_checked["ok"] is None:
        try:
            _redis_checked["ok"], _redis_checked["why"] = _test_redis_call("verify")
        except Exception as exc:                     # unreachable: nothing to clear, nothing touched
            _redis_checked["ok"], _redis_checked["why"] = False, f"TEST_REDIS_URL unreachable: {exc}"
    if not _redis_checked["ok"]:
        pytest.exit(_redis_checked["why"], returncode=4)
    _test_redis_call("clear")


@pytest.fixture(autouse=True)
def _chat_settings_are_the_defaults():
    """The admin panel's chat settings live in the database; tests use the defaults unless they set others."""
    from app.services import app_settings

    # Defaults, and no database reload during the test. "Answers written by the AI" is off here so the older
    # tests keep checking the verified texts themselves (they are the facts and the fallback since v4.13.0);
    # tests of the model-written replies turn it on (tests/test_v413_dynamic_replies.py).
    # Likewise "suggestion_chips" is 'always' here (the older tests check the chips themselves); the default
    # 'questions_only' is covered by tests/test_v413_chips_and_tiles.py.
    # and "fee_questions" is 'fee_card' (the standard fee at once, as those tests expect); the default
    # 'evaluate_first' is covered by tests/test_v413_fee_questions.py.
    app_settings.set_for_tests(ai_answers=False, suggestion_chips="always", fee_questions="fee_card")
    yield
    app_settings.reset_for_tests()
    app_settings.set_for_tests(ai_answers=False, suggestion_chips="always", fee_questions="fee_card")


@pytest.fixture(autouse=True)
def _no_real_understanding_call(monkeypatch):
    """Tests have no model: the understanding pass (docs/90) would only try a dead network and use up a key in the
    rotation that a test may be counting. tests/test_understanding.py covers it with a scripted call."""
    from app.sru_agent import config as agent_config

    monkeypatch.setattr(agent_config, "AGENT_UNDERSTANDING", False)


@pytest.fixture(autouse=True)
def _agent_callbacks_are_put_back():
    """A test that sets its own lead saver or knowledge search, or clears it, must not change it for the next test. On
    24 Dec 2026 a contact-form test failed only when it ran after one of ten files that left the saver empty."""
    from app.sru_agent import tools

    names = ("_knowledge_search", "_lead_saver", "_lead_updater", "_lead_canceller")
    before = {name: getattr(tools, name) for name in names}
    yield
    for name, value in before.items():
        setattr(tools, name, value)


def _finish_background_saves():
    """Run what this test still had to save. Many chat tests share one event loop, and it stands still as soon as a test
    ends: a save that was a little slower than its test stayed half done, and the next test that waits for saves on a
    loop of its own failed (GitHub, 29 Dec 2026: 5 failures and 19 minutes instead of 4, only because saves were slow)."""
    import asyncio
    from app.sru_agent import memory

    for loop in {task.get_loop() for task in memory._tasks}:
        if loop.is_closed() or loop.is_running():
            continue
        while mine := [task for task in memory._tasks if task.get_loop() is loop]:
            _done, stuck = loop.run_until_complete(asyncio.wait(mine, timeout=30))
            assert not stuck, f"a background save of this test never finished: {stuck}"


@pytest.fixture(autouse=True)
def _agent_memory_stays_in_the_test():
    """The live app keeps student profiles and chat context in PostgreSQL (app/main.py wires the
    hooks). Unit tests use fixed session names, so with a real database one run would find the
    profiles left by the previous run. Tests therefore run with the agent's memory in-process
    only; tests that check the lasting storage set the hooks themselves."""
    from app.sru_agent import memory

    before = (memory._profile_loader, memory._profile_saver, memory._history_loader)
    state_before = (memory._state_loader, memory._state_saver)
    memory.set_profile_store(None, None)
    memory.set_history_loader(None)
    memory.set_state_store(None, None)          # the conversation-state store too (v4.15.0)
    memory._state_saved.clear()
    memory._profile_loading.clear()
    memory._local.clear()
    memory._hot.clear()
    memory._pending_writes.clear()
    _clear_test_redis()
    yield
    _finish_background_saves()
    memory._profile_loading.clear()
    memory._local.clear()
    memory._hot.clear()
    memory._pending_writes.clear()
    _clear_test_redis()
    memory._profile_loader, memory._profile_saver, memory._history_loader = before
    memory.set_state_store(*state_before)
