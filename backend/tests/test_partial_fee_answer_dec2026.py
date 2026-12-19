"""Dec 2026 (11 Dec chat export, chat 61): "what will be the academic tuition fee" got the first-year total with the
semester-by-semester breakdown and the full fee card. A question about one part of the fee gets that part only:
no full fee card under it (the card itself is unchanged for whole-fee questions)."""
import pytest

from app.sru_agent import fee_parts
from tests.test_v410_fresh_answers_and_fee_plan import _cards, _chat


@pytest.mark.parametrize("message, part", [
    ("what will be the acadamic tution fee", "tuition"),
    ("What is the tuition fee for B.Tech CSE?", "tuition"),
    ("tuition fee per semester for cse", "tuition"),
    ("1st semester fee for BBA", "semester"),
    ("hostel fee for girls ac room", "hostel"),
    ("bus fee per year?", "bus"),
    ("Application fee", "application"),
    ("what is the admission fee and enrollment fee", "enrollment"),
])
def test_one_part_of_the_fee(message, part):
    assert fee_parts.part_asked(message) == part


@pytest.mark.parametrize("message", [
    "B.Tech CSE fees",
    "What is the complete fee structure and hostel fee for B.Tech for 2027-28?",
    "total fee for cse with hostel",
    "and also include hostel fee",
    "tuition fee after my scholarship",
    "💰 Tuition Fees & Merit Scholarships",
    "fee breakdown for MBA",
    "how are the placements?",
    "hostel and bus fee",
    "my inter percentage is 85, state board. cse fee with ac hostel 4 sharing",
    "cse fee with bus",
    "my marks are 900/1000, what is the tuition fee",
])
def test_whole_fee_or_not_a_fee_question(message):
    assert fee_parts.part_asked(message) is None


def test_the_scope_note_names_the_part_and_forbids_the_rest():
    note = fee_parts.scope_note("tuition")
    assert "tuition" in note and "first-year total" in note and "semester-by-semester" in note


class FeeModel:
    """Asked for a fee, the model calls the fee tool, then answers. Records what the model was sent."""

    def __init__(self, text):
        self.calls, self.tool_results, self.seen, self.text = 0, [], [], text
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        from google.genai import types
        self.calls += 1
        for c in contents:
            for p in c.parts or []:
                if getattr(p, "function_response", None):
                    self.tool_results.append(dict(p.function_response.response or {}))
                if getattr(p, "text", None):
                    self.seen.append(p.text)
        sys_text = getattr(config, "system_instruction", None)
        if sys_text:
            self.seen.append(str(sys_text))
        if self.calls == 1:
            part = types.Part.from_function_call(name="calculate_fee", args={"program": "B.Tech CSE"})
        else:
            part = types.Part.from_text(text=self.text)
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[part]))])


async def _ask(monkeypatch, message, text):
    from app.sru_agent import agent
    m = FeeModel(text)
    monkeypatch.setattr(agent, "get_client", lambda *a, **k: m)
    monkeypatch.setattr(agent.config, "GEMINI_API_KEY", "")
    out = await _chat([message])
    return m, out[-1]


async def test_tuition_only_question_gets_no_full_fee_card(monkeypatch):
    m, done = await _ask(monkeypatch, "What will be the academic tuition fee for B.Tech CSE?",
                         "B.Tech CSE tuition for 2027-28 is ₹3,40,000 a year (₹1,70,000 a semester).")
    assert not _cards(done, "calculate_fee")
    # the model was told to answer only the tuition (with the tool result, or the fee worked out before it)
    told = [r.get("answer_scope", "") for r in m.tool_results] + m.seen
    assert any("asked only for the tuition fee" in t for t in told)


async def test_a_whole_fee_question_still_shows_the_fee_card(monkeypatch):
    m, done = await _ask(monkeypatch, "B.Tech CSE fee structure",
                         "B.Tech CSE tuition for 2027-28 is ₹3,40,000 a year.")
    assert _cards(done, "calculate_fee")
    assert not any("asked only for" in (r.get("answer_scope") or "") for r in m.tool_results)
