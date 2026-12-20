"""Regression of the owner-reported widget journey, including typed decisions."""
import pytest
from app.services import app_settings
from app.sru_agent import fee_journey, fees, suggestion_policy, memory
from tests.test_applicant_context import chat  # noqa: F401

PICKS = 'Apply the "International-level sports achievers" and "Children of regular SR University employees" concessions to my fee'
STEPS = ("Hi", "Placements at SRU", "Placement training", "Technical skills",
         "Explore UG & PG programmes", "Undergraduate (UG)", "B.Tech CSE", "Fees",
         "Telangana Intermediate (TSBIE)", "Completed Intermediate (Passed out)",
         "960 out of 1000", "MPC (Maths, Physics, Chemistry)")


@pytest.mark.parametrize("proof,source,room,bus", [
    ("Yes, I have it", "button", fee_journey.NO_HOSTEL, "Yes, add the bus"),
    ("Not yet", "typed", fee_journey.NO_HOSTEL, "No, I'll manage"),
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
    assert st["awaiting"] == "hostel" and st["proof"] == ("ready" if proof.startswith("Yes") else "needed")
    assert fee_journey.NO_HOSTEL in reply["suggestions"] and fee_journey.RESUME not in reply["suggestions"]
    # Resuming is idempotent: it returns the actual open step, not concessions.
    resume = await chat(fee_journey.RESUME, source="button")
    assert fee_journey.NO_HOSTEL in resume["suggestions"]
    assert not any(c["type"] == "get_special_concessions" for c in resume["cards"])
    final = await chat(room, source="button")
    if bus:
        assert "confirmed at the time of admission" in final["answer"]
        assert "₹30,000" not in final["answer"]
        final = await chat(bus, source="button")
    card = next(c for c in final["cards"] if c["type"] == "fee_tuition")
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
        assert "bus" not in str(other).lower()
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
