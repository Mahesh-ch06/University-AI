"""Offline CI tests. No provider, database, credential or student export required."""
import json
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace as Obj

import pytest


@pytest.fixture
def review(monkeypatch, tmp_path):
    from app import main
    from app.sru_agent import llm_loop
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "evals"))
    import extended_chat as review

    @asynccontextmanager
    async def offline(app):
        yield

    monkeypatch.setattr(main, "lifespan", offline)
    monkeypatch.setattr(llm_loop, "_runtime", llm_loop._GeminiRuntime())
    monkeypatch.setattr(review, "RESULTS", tmp_path / "extended-review-1")
    monkeypatch.setattr(review, "JOURNEYS", [
        ("first", "study", ["question 1", "question 2"]),
        ("second", "study", ["question 3", "question 4"]),
    ])
    monkeypatch.setenv("GITHUB_RUN_ID", "123")
    monkeypatch.setenv("GITHUB_SHA", "revision-a")
    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/test")
    monkeypatch.setenv("REDIS_URL", "redis://localhost/15")
    monkeypatch.setenv("GEMINI_API_KEY", "offline-synthetic")
    monkeypatch.chdir(tmp_path)
    original = logging.root.manager.disable
    yield review
    logging.disable(original)


def _reply(planning=False):
    from app.sru_agent import llm_loop

    answer = "Here are several ways to study engineering on campus."
    part = Obj(text=answer, thought=False)
    resp = Obj(usage_metadata=Obj(candidates_token_count=12), candidates=[Obj(content=Obj(parts=[part]))])
    llm_loop._record_round_usage({"planning": planning}, "gemini-test", resp, time.perf_counter())
    return {"type": "done", "answer": answer}


@pytest.mark.asyncio
async def test_daily_stop_resumes_whole_journeys_without_counting_the_partial_twice(review, tmp_path, monkeypatch):
    from app.sru_agent import agent, llm_loop
    questions = []

    async def student(question, *args, **kwargs):
        questions.append(question)
        if len(questions) == 4:
            llm_loop._runtime.rate_limited(True)
            yield {"type": "done", "answer": "Busy", "telemetry": {"fallback_reason": "busy_reply"}}
        else:
            yield _reply(planning=question == "question 2")

    monkeypatch.setattr(agent, "run_agent", student)
    args = review.parse_args(["--target", "3", "--pause", "0", "--model-pause", "0", "--previous", str(tmp_path)])
    assert await review.run(args) == 2
    prior, complete = review.restore(tmp_path, 3)
    assert complete == 1 and [r["model"] for r in prior] == ["gemini-test", None]
    assert review.restore(review.RESULTS, 3) == (prior, complete)  # single artifact, flat extraction
    assert prior[1]["calls"] == 1  # planner affects pacing, never answer credit
    with pytest.raises(ValueError):
        review.restore(tmp_path, 2)
    with monkeypatch.context() as changed:
        changed.setenv("GITHUB_SHA", "unrelated")
        with pytest.raises(ValueError):
            review.restore(tmp_path, 3)

    monkeypatch.setattr(llm_loop, "_runtime", llm_loop._GeminiRuntime())
    monkeypatch.setattr(review, "RESULTS", tmp_path / "extended-review-2")
    assert await review.run(args) == 0
    assert questions == ["question 1", "question 2", "question 3", "question 4", "question 3", "question 4"]
    rows = [json.loads(line) for line in (review.RESULTS / "extended.jsonl").read_text().splitlines()]
    assert len(rows) == 4 and sum(bool(r["model"]) for r in rows) == 3
    assert review.restore(tmp_path, 3) == ([], 0)  # no reuse of earlier checkpoints after success


@pytest.mark.parametrize("flag", ["unauthorized_action", "empty", "outdated_average", "source_excuse"])
def test_failed_checks_cannot_be_checkpointed_as_clean(review, flag):
    from collections import Counter
    review.RESULTS.mkdir()
    assert review.interrupted(Counter(live=5, attempted=6, **{flag: 1}), 1, 150, "test") == 2
    assert not (review.RESULTS / "checkpoint.json").exists()


def test_malformed_prefix_is_rejected(review, tmp_path):
    from collections import Counter
    review.RESULTS.mkdir()
    assert review.interrupted(Counter(live=1, attempted=2), 1, 150, "test") == 2
    path = review.RESULTS / "extended.jsonl"
    path.write_text('{"group":"first","question":"question 1"}\n' * 2)
    with pytest.raises(ValueError):
        review.restore(tmp_path, 150)
