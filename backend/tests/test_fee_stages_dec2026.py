"""Fee stages (docs/99, 14 Dec 2026): the student's fee, step by step, from ONE calculator snapshot.

Stage 1 `fee_tuition`: the tuition per semester (the scholarship included), no totals or percentages on the card.
Stage 2 `fee_schedule`: Semester 1 + Semester 2 and the first-year total.
Stage 3 `fee_summary`: the complete breakdown (the existing card).
"My scholarship details" explains the scholarship in plain words. Every figure comes from the calculator.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.sru_agent import details_forms, fee_intake, fee_journey, fee_plan, fees
from tests.fee_stage_cards import fee_card
from tests.test_v411_fee_evaluation_agent import STEPS, _chat, model  # noqa: F401


NON_AC_4 = "Non-AC 4-sharing (₹1,20,000)"
FINAL = STEPS + [fee_journey.NONE_APPLY, NON_AC_4]          # 870/1000 (87%): 25% slab, Non-AC 4-sharing hostel


def _engine(**kw):
    return fees.calculate_fee("btech_cse", percent=87, hostel="non_ac_4", **kw)


def _tuition(sem: dict) -> str:
    return next(i["amount"] for i in sem["items"] if i["kind"] == "tuition")


async def test_the_final_fee_opens_at_stage_1_the_tuition_per_semester():
    final = (await _chat(FINAL))[-1]
    card = fee_card(final)
    assert card["type"] == "fee_tuition" and card["data"]["stage"] == 1
    engine, standard = _engine(), fees.calculate_fee("btech_cse", hostel="non_ac_4")
    tuition = card["data"]["semester_tuition"]
    assert tuition["standard"] == _tuition(standard["semester_1"])                     # ₹1,70,000 struck through
    assert tuition["with_scholarship"] == _tuition(engine["semester_1"])               # ₹1,27,500, the hero
    assert tuition["confirmed"] == [_tuition(engine["semester_1"]), _tuition(engine["semester_2"])]
    assert f"**{tuition['with_scholarship']}**" in final["answer"] and "Semester 1 tuition" in final["answer"]
    assert "after your 25% scholarship" in final["answer"]
    assert final["suggestions"][:2] == [fee_journey.SCHEDULE_CHIP, fee_journey.SCHOLARSHIP_CHIP]
    assert fee_journey.ELIGIBILITY_CHIP not in final["suggestions"]          # concessions already decided


async def test_the_payment_schedule_is_stage_2_of_the_same_snapshot():
    out = await _chat(FINAL + [fee_journey.SCHEDULE_CHIP])
    first, schedule = fee_card(out[-2]), fee_card(out[-1])
    assert schedule["type"] == "fee_schedule" and schedule["data"]["stage"] == 2
    assert schedule["data"]["snapshot_id"] == first["data"]["snapshot_id"]           # one snapshot, two views
    d = schedule["data"]
    sems = [fee_plan._num(s["total"]) for s in d["semesters"]]
    assert sum(sems) == fee_plan._num(d["payable_confirmed"]) == fee_plan._num(_engine()["first_year_total_payable"])
    assert d["hostel_label"] == "Non-AC, 4-sharing"
    assert f"**{d['payable_confirmed']}** in total" in out[-1]["answer"]
    assert out[-1]["suggestions"] == [fee_journey.BREAKDOWN_CHIP, fee_journey.LOAN_CHIP]


async def test_the_complete_breakdown_is_stage_3_the_existing_card():
    out = await _chat(FINAL + [fee_journey.SCHEDULE_CHIP, fee_journey.BREAKDOWN_CHIP])
    card = fee_card(out[-1])
    assert card["type"] == "fee_summary" and card["data"]["stage"] == 3
    assert card["data"]["snapshot_id"] == fee_card(out[-3])["data"]["snapshot_id"]
    assert "complete fee breakdown" in out[-1]["answer"] and card["data"]["payable_confirmed"] in out[-1]["answer"]
    assert "Talk to a counsellor" in out[-1]["suggestions"]


async def test_the_complete_breakdown_gives_each_semester_not_one_amount_payable_now():
    """15 Dec 2026 (owner): the breakdown named both semesters added up as "payable now". The fee is paid semester
    by semester: the answer and the share text give Semester 1 and Semester 2, then the first-year total."""
    out = await _chat(FINAL + [fee_journey.SCHEDULE_CHIP, fee_journey.BREAKDOWN_CHIP])
    d = fee_card(out[-1])["data"]
    engine = _engine()
    sem1, sem2 = engine["semester_1"]["total"], engine["semester_2"]["total"]
    assert [s["total"] for s in d["semesters"]] == [sem1, sem2]
    answer = out[-1]["answer"]
    assert f"**{sem1}** in Semester 1 and **{sem2}** in Semester 2" in answer
    assert f"first-year total of **{d['payable_confirmed']}**" in answer
    assert answer.index(sem1) < answer.index(d["payable_confirmed"])                  # semesters first
    assert "payable now" not in answer.lower() and "payable now" not in d["share_text"].lower()
    assert f"Semester 1: {sem1}" in d["share_text"] and f"Semester 2: {sem2}" in d["share_text"]


async def test_a_total_question_after_the_fee_opens_the_schedule(model):
    out = await _chat(FINAL + ["what is my total fee for the first year?"])
    assert fee_card(out[-1])["type"] == "fee_schedule"
    assert model.calls == 0


async def test_scholarship_details_explain_it_for_a_parent_with_the_calculator_figures(model):
    out = await _chat(FINAL + [fee_journey.SCHOLARSHIP_CHIP])
    text = out[-1]["answer"]
    tuition = fee_card(out[-2])["data"]["semester_tuition"]
    assert "Why you get it" in text and "25%" in text
    assert tuition["standard"] in text and tuition["with_scholarship"] in text
    assert "What stays the same" in text and "annual increase" in text
    assert not out[-1].get("cards") and model.calls == 0
    assert fee_journey.SCHEDULE_CHIP in out[-1]["suggestions"]


async def test_check_additional_eligibility_opens_the_special_concessions(model):
    out = await _chat(["Show my final fee", "B.Tech CSE"])
    assert fee_journey.ELIGIBILITY_CHIP in out[-1]["suggestions"]             # not explored yet
    more = (await _chat(["Show my final fee", "B.Tech CSE", fee_journey.ELIGIBILITY_CHIP]))[-1]
    assert any(c.get("type") == "get_special_concessions" for c in more.get("cards") or [])
    assert model.calls == 0


async def test_a_refreshed_fee_stays_at_the_stage_last_shown():
    out = await _chat(FINAL + [fee_journey.SCHEDULE_CHIP, "Change hostel", "No hostel, I'm a day scholar",
                               "No, I'll manage"])
    before, after = fee_card(out[-4]), fee_card(out[-1])
    assert after["type"] == "fee_schedule" and "updated payment schedule" in out[-1]["answer"]
    assert after["data"]["snapshot_id"] != before["data"]["snapshot_id"]             # the numbers changed
    assert after["data"]["hostel_label"] is None


async def test_a_fee_chart_asked_for_before_its_details_opens_at_the_breakdown():
    out = await _chat(["cse fee with ac hostel 4 sharing", "Yes, prepare my fee chart", "Telangana Intermediate (TSBIE)",
                       "Completed Intermediate (Passed out)", "900 out of 1000", "MPC (Maths, Physics, Chemistry)",
                       "None of these apply"])
    assert fee_card(out[-1])["type"] == "fee_summary"


def test_an_estimated_scholarship_is_not_deducted_at_stage_1():
    state = fee_journey.new_state("btech_cse", scholarship="yes", hostel="none")
    state["concession_decided"] = True
    res = fee_journey.final(state, {"percent": 87, "board": "state_board", "is_projected": True})
    d = res["cards"][0]["data"]
    assert res["cards"][0]["type"] == "fee_tuition" and d["scholarship"]["status"] == "estimated"
    assert d["semester_tuition"]["confirmed"][0] == d["semester_tuition"]["standard"]   # not deducted yet
    assert "estimate until your final marksheet" in res["text"]


def test_the_stage_cards_are_fee_cards_for_the_mobile_lock():
    for kind in fee_journey.STAGE_CARD.values():
        assert details_forms.is_fee_card({"type": kind})


def test_the_snapshot_id_ignores_the_stage_and_follows_the_numbers():
    a = fee_journey.evaluate(fee_journey.new_state("btech_cse", scholarship="yes", hostel="none"), {"percent": 87})
    b = fee_journey.evaluate(fee_journey.new_state("btech_cse", scholarship="yes", hostel="none"), {"percent": 96})
    assert fee_journey.stage_card(a, 1)["data"]["snapshot_id"] == fee_journey.stage_card(a, 3)["data"]["snapshot_id"]
    assert a["snapshot_id"] != b["snapshot_id"]


@pytest.mark.asyncio(loop_scope="session")      # shares the database pool with the other session-loop tests
async def test_reply_to_a_stage_card_is_not_outdated_by_a_later_stage_of_the_same_snapshot():
    from sqlalchemy import delete

    from app.db.session import async_session_factory, engine
    from app.models.conversation import Conversation
    from app.models.message import Message
    from app.services import message_actions

    data = fee_journey.evaluate(fee_journey.new_state("btech_cse", scholarship="yes", hostel="none"), {"percent": 87})
    other = fee_journey.evaluate(fee_journey.new_state("btech_cse", scholarship="yes", hostel="none"), {"percent": 96})
    sid = f"stage-{uuid.uuid4().hex[:10]}"
    t0 = datetime.now(timezone.utc)
    await engine.dispose(close=False)      # connections opened by other tests belong to other event loops
    async with async_session_factory() as db:
        conv = Conversation(session_id=sid, title="Fee stages")
        db.add(conv)
        await db.flush()
        rows = [("assistant", fee_journey.stage_card(data, 1)), ("assistant", fee_journey.stage_card(data, 2)),
                ("assistant", fee_journey.stage_card(other, 1))]
        ids = []
        for i, (role, card) in enumerate(rows):
            m = Message(conversation_id=conv.id, role=role, content=f"stage {i}", metadata_={"cards": [card]})
            m.created_at = t0 + timedelta(seconds=i)
            db.add(m)
            await db.flush()
            ids.append(m.id)
        await db.commit()
        conv_id = conv.id
    try:
        second = await message_actions.reply_context(sid, conv_id, ids[1])
        assert second["is_latest_estimate"] is False                     # a different snapshot came later
        async with async_session_factory() as db:
            await db.execute(delete(Message).where(Message.id == ids[2]))
            await db.commit()
        first = await message_actions.reply_context(sid, conv_id, ids[0])
        assert first["is_latest_estimate"] is True                       # stage 2 of the same snapshot is not newer
        assert first["fee_cards"][0]["semester_tuition"]["standard"] == data["semester_tuition"]["standard"]
    finally:
        async with async_session_factory() as db:
            await db.execute(delete(Message).where(Message.conversation_id == conv_id))
            await db.execute(delete(Conversation).where(Conversation.id == conv_id))
            await db.commit()


# ------------------------------------------------------------------ "12th 92%" after "Completed Intermediate"
@pytest.mark.parametrize("message, stage", [
    ("12th 92%", None), ("my 12th marks are 92%", None), ("920 out of 1000 in 12th", None), ("class 12 95%", None),
    ("I'm in 12th, expecting 90%", "2nd_year"), ("studying 12th 88%", "2nd_year"), ("2nd year 85%", "2nd_year"),
    ("12th", "2nd_year"), ("12th passed 92%", "completed"),
])
def test_12th_with_marks_names_the_marks_not_the_current_year(message, stage):
    assert fee_intake.parse_details(message).get("academic_stage") == stage


async def test_a_student_who_completed_intermediate_and_types_12th_marks_gets_the_scholarship_applied():
    # The release journey's path: "Completed" chosen, then the marks typed as "12th 92%". Before, "12th" moved the
    # student back to 2nd year, so stage 1 showed the standard tuition and called the scholarship an estimate.
    steps = STEPS[:4] + ["12th 92%"] + STEPS[5:] + [fee_journey.NONE_APPLY, NON_AC_4]
    final = (await _chat(steps))[-1]
    card = fee_card(final)
    assert card and card["data"]["scholarship"]["status"] == "applied"
    engine = fees.calculate_fee("btech_cse", percent=92, hostel="non_ac_4")
    tuition = card["data"]["semester_tuition"]
    assert tuition["confirmed"][0] == tuition["with_scholarship"] == _tuition(engine["semester_1"])   # ₹1,19,000
    assert "after your 30% scholarship" in final["answer"] and "estimate" not in final["answer"]

