"""Regression test for mid-stream LLM timeout recovery in agent.run_agent."""
import uuid
import pytest

from app.sru_agent import agent, llm_loop, memory


@pytest.mark.asyncio
async def test_midstream_timeout_after_tokens_emits_done_instead_of_hanging(monkeypatch):
    sid = f"midstream-{uuid.uuid4().hex[:8]}"
    conv_id = f"conv-{uuid.uuid4().hex[:8]}"
    await memory.update_profile(sid, welcome_actions_shown=True)

    monkeypatch.setattr(agent, "_can_stream", lambda link, runtime=None: True)
    monkeypatch.setattr(agent, "_use_model", lambda client: True)

    async def fake_stream(self, contents, cfg):
        yield ("text", "At SR University, you are choosing a strong research ecosystem. ")
        yield ("text", "Global Recognition: Debuted in QS Asia 2027 rankings, placing 19th a")
        self.link["error_kind"] = "busy"
        raise llm_loop.ModelUnavailable("agent request time budget exhausted")

    monkeypatch.setattr(llm_loop.GeminiAgentProvider, "stream_with_tools", fake_stream)

    events = [ev async for ev in agent.run_agent(
        "What makes SRU different from other colleges?", sid, conv_id, client=object()
    )]
    types_seen = [ev.get("type") for ev in events]
    assert "error" not in types_seen
    assert types_seen[-1] == "done"
    done_ev = events[-1]
    assert "At SR University" in done_ev["answer"]
    assert "Response was interrupted" in done_ev["answer"]
    assert done_ev["telemetry"]["fallback_decision"] is True
    assert done_ev["telemetry"]["fallback_reason"] == "stream_interrupted"
    assert "agent_budget_exhausted" in done_ev["telemetry"]["model_errors"]
