"""Regression of the owner-reported widget journey, including typed decisions."""
import pytest
from app.services import app_settings
from app.sru_agent import fee_journey, fees, suggestion_policy
from tests.test_applicant_context import chat  # noqa: F401

PICKS = 'Apply the "International-level sports achievers" and "Children of regular SR University employees" concessions to my fee'
STEPS = ("Hi", "Placements at SRU", "Placement training", "Technical skills",
         "Explore UG & PG programmes", "Undergraduate (UG)", "B.Tech CSE", "Fees",
         "Telangana Intermediate (TSBIE)", "Completed Intermediate (Passed out)",
         "960 out of 1000", "MPC (Maths, Physics, Chemistry)")


@pytest.mark.parametrize("proof,source,room,bus", [
    ("Yes, I have it", "button", fee_journey.NO_HOSTEL, "Yes, add the bus"),
    ("Not yet", "typed", fee_journey.NO_HOSTEL, "No, I'll manage"),
    ("I have it", "typed", fee_journey.NO_HOSTEL, "Yes, I'll use the bus"),
    ("Yes, I have it", "typed", "Non-AC 4-sharing (₹1,20,000)", None),
])
async def test_reported_fee_journey(chat, proof, source, room, bus):
    app_settings.set_for_tests(ai_answers=True, suggestion_chips="next_steps", fee_questions="evaluate_first")
    for prompt in STEPS:
        await chat(prompt, source="button")
    picked = await chat(PICKS, source="button")
    st = (await chat.state())["fee_eval"]
    assert st["concession_decided"] and st["awaiting"] == "proof"
    assert len(st["concessions"]) == 2 and "both" in picked["answer"]
    reply = await chat(proof, source=source)
    st = (await chat.state())["fee_eval"]
    assert st["awaiting"] == "hostel" and st["proof"] == ("needed" if proof == "Not yet" else "ready")
    assert fee_journey.NO_HOSTEL in [o["label"] for o in reply["cards"][0]["options"]]
    assert not reply["suggestions"]
    # Resuming is idempotent: it returns the actual open step, not concessions.
    resume = await chat(fee_journey.RESUME, source="button")
    assert fee_journey.NO_HOSTEL in [o["label"] for o in resume["cards"][0]["options"]]
    assert not any(c["type"] == "get_special_concessions" for c in resume["cards"])
    if not bus:
        rooms = await chat("Yes", source="typed")
        assert "Which room" in rooms["answer"] and room in [o["label"] for o in rooms["cards"][0]["options"]]
    final = await chat(room, source="button")
    if bus:
        assert "confirmed at the time of admission" in final["answer"]
        assert "₹30,000" not in final["answer"]
        final = await chat(bus, source="button")
        assert "bus" not in final["answer"].lower()
        assert (await chat.state())["fee_eval"]["transport"] == bus.startswith("Yes")
    card = next(c for c in final["cards"] if c["type"] == "fee_summary")
    data = card["data"]
    assert data["semester_tuition"]["confirmed"] == ["₹1,19,000"] * 2
    assert data["special_consideration"]["status"] == "pending"
    assert data["payable_confirmed"] == fees.calculate_fee("btech_cse", percent=96,
        hostel="none" if bus else "non_ac_4")["first_year_total_payable"]
    assert (await chat.state())["fee_eval"]["awaiting"] is None
    assert fee_journey.RESUME not in final["suggestions"]
    schedule = await chat(fee_journey.SCHEDULE_CHIP, source="button")
    full = await chat(fee_journey.BREAKDOWN_CHIP, source="button")
    for result, kind in ((schedule, "fee_schedule"), (full, "fee_summary")):
        other = next(c["data"] for c in result["cards"] if c["type"] == kind)
        assert other["snapshot_id"] == data["snapshot_id"]
        assert bool(other.get("transport_notice")) == bool(bus and bus.startswith("Yes"))
        assert "₹30,000" not in str(other)
        assert all(any(i["key"] == "exam_fee" for i in sem["items"]) for sem in other["semesters"])


async def test_public_suggestions_do_not_reoffer_clicked_destinations_after_switching_topics(chat):
    app_settings.set_for_tests(ai_answers=True, suggestion_chips="next_steps", fee_questions="evaluate_first")
    for prompt in ("Placements at SRU", "Placement training", "Technical skills", "Student clubs"):
        result = await chat(prompt, source="button", phone=False)
    # The prior training destination remains visited even after leaving placements.
    assert "placement training" in (await chat.state()).get("suggestion_visited", [])
    result = await chat("Placements at SRU", source="button", phone=False)
    assert "Placement training" not in result["suggestions"]
    assert result["suggestions"]
    assert "₹51" not in result["answer"] or "package" in result["answer"].lower()


async def test_bus_fee_explicitly_unconfirmed_without_a_programme(chat):
    answer = await chat("What is the university bus fee?", source="typed")
    assert "confirmed" in answer["answer"].lower()
    assert "₹30,000" not in answer["answer"]
    assert not any(c["type"] in ("fee_summary", "fee_schedule", "fee_tuition", "calculate_fee") for c in answer["cards"])


@pytest.mark.parametrize("entry", ["CSSP", "CSPP", "Placement training"])
async def test_cssp_skills_are_not_reoffered_after_they_are_selected(chat, entry):
    app_settings.set_for_tests(ai_answers=True, suggestion_chips="next_steps", fee_questions="evaluate_first")
    turn = await chat(entry, source="typed", phone=False)
    assert "CSSP" in turn["answer"] and "Soft skills" in turn["suggestions"]
    visited = {"placement training"}
    for _ in range(3):
        skill = next(c for c in turn["suggestions"] if c.endswith(" skills"))
        visited.add(suggestion_policy.browse_key(skill))
        turn = await chat(skill, source="button", phone=False)
        assert not visited.intersection(map(suggestion_policy.browse_key, turn["suggestions"]))
        assert any(c in turn["suggestions"] for _, c in suggestion_policy._OTHER_TOPICS)
    assert len(visited) == 4
    # Directly asking again is allowed. Don’t suggest another cycle round those topics.
    recap = await chat("CSSP", source="typed", phone=False)
    assert "CSSP" in recap["answer"] and recap["suggestions"]
    assert not visited.intersection(map(suggestion_policy.browse_key, recap["suggestions"]))
