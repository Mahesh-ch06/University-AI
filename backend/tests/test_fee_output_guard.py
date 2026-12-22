"""Student-visible output before the mobile step, including split tokens and nested prices."""
import uuid

import pytest

from app.sru_agent import agent, details_forms


@pytest.mark.parametrize("text", [
    "Tuition is 340000 per year", "Fee per semester: 1,19,000", "The tuition is 3.4 lakh.",
    "Hostel fee is 120000", "मेरी फीस ३४०००० रुपये है", "ఫీజు 3,40,000", "Tuition: 90k",
    "Scholarship amount: 50000", "Exam fees: 1500", "Charges per year: 25,000",
])
def test_unmarked_prices_need_mobile(text):
    assert details_forms.priced_payload(text)


@pytest.mark.parametrize("text", [
    "Tuition for 2027-28 depends on the programme.", "Scholarship eligibility: 92% marks",
    "Scholarships for rank 10000", "Placement average: ₹8–₹8.5 LPA", "Highest package ₹51 LPA in 2024",
    "1,300+ job offers", "Scholarship 2027", "B.Tech CSE requires 55%.",
])
def test_public_numbers_stay_visible(text):
    assert not details_forms.priced_payload(text)


@pytest.mark.asyncio
async def test_split_plain_amount_hidden_in_stream_card_and_answer(monkeypatch):
    parts = ["Tuition per year: ", "**3,", "40,000**"]
    card = {"type": "program", "details": {"exam_fee_per_semester": 1500,
            "items": [{"label": "Tuition", "amount": 340000}], "duration": 4}}

    async def reply(message, session_id, conversation_id, **kwargs):
        yield {"type": "card", "card": card}
        for part in parts:
            yield {"type": "token", "delta": part}
        yield {"type": "done", "answer": "".join(parts), "conversation_id": conversation_id,
               "cards": [card], "profile": {}}

    monkeypatch.setattr(agent, "_run_turn", reply)
    events = [ev async for ev in agent.run_agent("Show my plan", uuid.uuid4().hex, "chat",
                                                 source="typed", require_contact_details=True)]
    assert all(price not in str(events) for price in ["40,000", "340000", "1500"])
    assert any(c.get("reason") == "fee" for c in events[-1]["cards"])
    assert events[0]["card"]["details"]["duration"] == 4
    assert card["details"]["items"][0]["amount"] == 340000
