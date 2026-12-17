"""Tests for ChromaDB thread serialization and non-hanging health check."""
import asyncio
import logging
import time

import pytest

from app import db
from app.db.chroma import run_chroma


@pytest.mark.asyncio
async def test_run_chroma_serializes_concurrent_calls():
    active = 0
    max_active = 0

    def _work(idx: int) -> int:
        nonlocal active, max_active
        active += 1
        max_active = max(max_active, active)
        time.sleep(0.02)
        active -= 1
        return idx

    results = await asyncio.gather(*(run_chroma(_work, i) for i in range(6)))
    assert results == [0, 1, 2, 3, 4, 5]
    assert max_active == 1


@pytest.mark.asyncio
async def test_run_chroma_warns_about_slow_calls_without_logging_arguments(monkeypatch, caplog):
    monkeypatch.setattr(db.chroma, "_SLOW_CALL_WARN_MS", 1.0)

    def _work(secret: str) -> str:
        time.sleep(0.01)
        return "done"

    with caplog.at_level(logging.WARNING, logger="app.db.chroma"):
        assert await run_chroma(_work, "private content") == "done"

    assert "CHROMA_CALL_SLOW" in caplog.text
    assert "_work" in caplog.text
    assert "thread_queue_ms=" in caplog.text
    assert "lock_wait_ms=" in caplog.text
    assert "duration_ms=" in caplog.text
    assert "private content" not in caplog.text
