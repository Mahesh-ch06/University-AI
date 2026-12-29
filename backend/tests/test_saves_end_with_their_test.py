"""Background saves: finished before the next test starts (tests/conftest.py), and waiting for them always ends."""
import asyncio

import pytest

from app.sru_agent import memory

saved = []


@pytest.mark.asyncio(loop_scope="session")
async def test_a_save_that_is_slower_than_its_test():
    async def slow_save():
        await asyncio.sleep(0.2)
        saved.append("done")

    memory.in_background(slow_save(), "slow save")
    await asyncio.sleep(0)
    assert saved == []                    # still being written when this test ends


async def test_is_finished_when_the_next_test_starts():
    assert saved == ["done"] and not memory._tasks
    await asyncio.wait_for(memory.flush(), 1)      # raised "belongs to a different loop" before


async def test_waiting_ends_when_every_save_is_already_done(monkeypatch):
    done = asyncio.get_running_loop().create_future()
    done.set_result(None)
    rounds, real = [], asyncio.gather

    def gather(*tasks, **options):
        rounds.append(len(tasks))
        assert len(rounds) < 5, "the wait goes round without an end"
        return real(*tasks, **options)

    monkeypatch.setattr(asyncio, "gather", gather)
    monkeypatch.setattr(memory, "_tasks", {done})
    await memory.flush()
    assert rounds == [1] and not memory._tasks
