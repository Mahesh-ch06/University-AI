"""The links are navigation, never a second card, a chip or a generated URL."""
from __future__ import annotations

import uuid

import pytest

from app.schemas.chat_settings import ChatSettingsUpdate
from app.services import app_settings
from app.sru_agent import agent, applicants, memory, social_suggestions as social


@pytest.mark.parametrize("message", [
    "క్యాంపస్ లైఫ్ ఎలా ఉంటుంది?", "कैंपस लाइफ कैसी है?",
    "how is campus life", "what events happen at SRU", "tell me about Sparkrill",
    "are there dance clubs?", "SRU lo fests ela untayi?", "what student activities do you have?",
])
def test_exploration(message):
    assert social.exploring(message)


@pytest.mark.parametrize("message", [
    "Hi", "thanks", "Is campus life boring?", "where is the fest?", "How do I register for the fest?",
    "when is Sparkrill?", "is the campus safe?", "I face harassment at a campus event",
    "I saw an Instagram ad about fees", "SRU Instagram placement figures are fake",
    "how is campus life and what are the fees?", "dance clubs and eligibility",
    "what sports scholarships are available", "club complaint", "campus fest doctor",
    "show me campus life videos on YouTube", "what clubs are there? and placements?",
    "my phone number is 9999999999", "YouTube video about hostel", "campus life sucks",
    "No Instagram because I was bullied at a fest", "No social life on campus", "how is sru",
    "Instagram post about ragging", "why is there no Instagram page?", "instagram.com/scam",
])
def test_no_promotion_or_takeover(message):
    assert social.request(message) is None
    assert not social.exploring(message)


async def turn(sid, message, **kw):
    events = [e async for e in agent.run_agent(message, sid, "one", client=None, **kw)]
    assert events[-1]["type"] == "done"
    assert all(not (e.get("card") or {}).get("campus_links") for e in events[:-1])
    return events[-1]


def links(done):
    return [c["campus_links"] for c in done["cards"] if c.get("campus_links")]


@pytest.mark.asyncio
@pytest.mark.parametrize("message,expected", [
    ("SRU Instagram page link kavali", ["instagram"]),
    ("Where can I follow SRU on YouTube?", ["youtube"]),
    ("What is SR University's Instagram?", ["instagram"]),
    ("What is SR University's official YouTube channel?", ["youtube"]),
    ("Can I see the official Instagram page for campus events?", ["instagram"]),
    ("Where can I follow SRU for campus updates?", ["instagram", "youtube"]),
    ("Send me the official SRU Instagram link.", ["instagram"]),
    ("SRU ka official YouTube channel link bhejo", ["youtube"]),
    ("SRU Instagram లింక్ కావాలి", ["instagram"]),
    ("SRU का यूट्यूब चैनल", ["youtube"]),
    ("how to stay updated about fests?", ["instagram", "youtube"]),
    ("SRU social media links", ["instagram", "youtube"]),
])
async def test_direct_requests_even_when_suggestions_off(message, expected):
    app_settings.set_for_tests(**ChatSettingsUpdate(campus_social_suggestions=False).model_dump(exclude_none=True))
    done = await turn(uuid.uuid4().hex, message, source="typed", require_contact_details=True)
    assert links(done) == [{"requested": True, "platforms": expected}]
    assert len(done["cards"]) == 1 and done["cards"][0]["type"] == "campus_links"
    assert not done["suggestions"] and "http" not in done["answer"]


@pytest.mark.asyncio
async def test_once_and_only_on_final_media_keep_chips_and_survive_restore():
    sid = uuid.uuid4().hex
    await memory.update_profile(sid, name="Ravi Kumar", phone="9876543210", welcome_actions_shown=True)
    snapshot = await memory.capture_turn_state(sid, "one")
    first = await turn(sid, "What is campus life like?")
    assert [c["type"] for c in first["cards"]] == ["event_highlights"]
    assert links(first) == [{"requested": False, "platforms": ["instagram", "youtube"]}]
    assert first["suggestions"] and "http" not in first["answer"]
    assert not links(await turn(sid, "Tell me about Sparkrill"))
    await memory.restore_turn_snapshot(sid, "one", snapshot)
    assert not links(await turn(sid, "Are there dance clubs?"))
    assert "campus_links_status" in applicants.COMMON_STATE
    assert not (await memory.get_conversation_state(sid, "two")).get("campus_links_status")


@pytest.mark.asyncio
@pytest.mark.parametrize("stop", ["Don't show me social links", "Please don't show me social links again.",
                                  "I don’t want any more fest videos", "Instagram vaddu"])
async def test_decline_does_not_prevent_explicit_navigation(stop):
    sid = uuid.uuid4().hex
    assert not links(await turn(sid, stop, source="typed"))
    assert (await memory.get_conversation_state(sid, "one"))["campus_links_status"] == "declined"
    assert not links(await turn(sid, "how is campus life"))
    assert links(await turn(sid, "SRU YouTube channel", source="typed"))[0]["requested"]
    assert (await memory.get_conversation_state(sid, "one"))["campus_links_status"] == "declined"


@pytest.mark.asyncio
async def test_do_not_compete_with_a_workflow_or_offer_on_failed_answers():
    sid = uuid.uuid4().hex
    text = "There are events and student clubs to explore on campus."
    for state in ({"gate_pending": "fees"}, {"fee_intake": {"waiting_for": "board"}},
                  {"pending_action": "callback"}, {"confirm_lead": True}):
        done = {"answer": text}
        await memory.update_conversation_state(sid, "one", **state)
        await social.suggest(done, "how is campus life", sid, "one")
        assert "cards" not in done
        await memory.update_conversation_state(sid, "one", **dict.fromkeys(state))
    for extra in ({"cards": [{"type": "contact_details_form"}]}, {"telemetry": {"fallback_decision": True}},
                  {"telemetry": {"response_mode": "plain"}},
                  {"cards": [{"type": "home_state_form"}]}, {"answer": text + " See YouTube."}):
        done = {"answer": text, **extra}
        await social.suggest(done, "how is campus life", sid, "one")
        assert not links({"cards": done.get("cards", [])})
    done = {"answer": text, "cards": [{"type": "get_university_videos", "data": {"videos": [{"id": "1"}]}}]}
    app_settings.set_for_tests(campus_social_suggestions=False)
    await social.suggest(done, "how is campus life", sid, "one")
    assert not links(done)
    app_settings.set_for_tests(campus_social_suggestions=True)
    await social.suggest(done, "how is campus life", sid, "one")
    assert len(done["cards"]) == 1 and links(done)
    assert done["cards"][0]["data"]["videos"] == [{"id": "1"}]


@pytest.mark.asyncio
async def test_typed_answer_keeps_the_model_text_and_uses_only_one_call():
    from tests.test_v417_model_first import Recorder, _text

    sid = uuid.uuid4().hex
    answer = "Students can explore campus life through student clubs and cultural events."
    client = Recorder([_text(answer)])
    events = [e async for e in agent.run_agent("How is campus life?", sid, "one", source="typed", client=client,
                                           require_contact_details=True)]
    assert len(client.requests) == 1
    assert events[-1]["answer"] == answer
    assert links(events[-1]) == [{"requested": False, "platforms": ["instagram", "youtube"]}]
    assert len(events[-1]["cards"]) == 1
