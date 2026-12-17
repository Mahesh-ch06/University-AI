"""14 Dec 2026 chat export and owner feedback.

1. "How many courses are available?" / "clg lo enni branches unay": the answer starts with the exact number of
   programmes on the fee card (never "over 25" or "many"), then offers the UG / PG list or details about one.
   The counts are computed from the same list the programme buttons show.
2. A concession's "₹A → ₹B" says when B also counts a scholarship that is still an estimate.
"""
from __future__ import annotations

import pytest

from app.services import card_service
from app.sru_agent import dialogue, fee_journey, fees, tools


def _fee_card_programmes() -> dict:
    data = fees.load_data()
    out = {"ug": 0, "pg": 0}
    for p in data["programs"].values():
        out[p.get("level", "ug")] += 1
    return out


# ---- 1. programme counts --------------------------------------------------------------------------------------
def test_counts_match_the_fee_card_and_the_programme_buttons():
    counts = card_service.programme_counts()
    card_levels = _fee_card_programmes()
    assert counts["total"] == sum(card_levels.values()) == len(fees.load_data()["programs"])
    for level in ("ug", "pg"):
        listed = card_service.build_programme_catalogue_card(level)
        assert counts["levels"][level]["count"] == card_levels[level] == listed["count"]
        assert sum(a["count"] for a in counts["levels"][level]["areas"]) == listed["count"]
        assert {a["label"] for a in counts["levels"][level]["areas"]} == {g["label"] for g in listed["groups"]}


def test_level_card_shows_how_many_programmes_each_level_has():
    counts = card_service.programme_counts()
    card = card_service.build_explore_level_card()
    assert card["type"] == "counsellor_choice"
    assert [o["label"] for o in card["options"]] == [card_service.LEVEL_UG_LABEL, card_service.LEVEL_PG_LABEL]
    assert f"lists {counts['total']} programmes" in card["subtitle"]
    ug, pg = card["options"]
    assert ug["desc"].startswith(f"{counts['levels']['ug']['count']} programmes")
    assert pg["desc"].startswith(f"{counts['levels']['pg']['count']} programmes")
    assert "Engineering (B.Tech) " in ug["desc"]


@pytest.mark.parametrize("message", [
    "How many courses are available?", "How many courses sru have", "how many branches in sru and what are they",
    "clg lo enni branches unay", "Clg lo eni branch unayi",
])
def test_count_questions_get_the_programme_tools(message):
    picked = tools.select_tools_for_message(message)
    assert "show_programmes" in picked and "list_programs" in picked


async def test_show_programmes_without_a_level_gives_exact_counts_and_a_count_first_rule():
    counts = card_service.programme_counts()
    ctx = {"session_id": "t-count", "message": "How many courses are available?", "conv_state": {}}
    res = await tools.tool_show_programmes({}, ctx)
    assert res["status"] == "ask_level"
    assert res["programme_count"] == counts["total"]
    assert res["ug_count"] == counts["levels"]["ug"]["count"] and res["pg_count"] == counts["levels"]["pg"]["count"]
    assert sum(res["ug_areas"].values()) == res["ug_count"] and sum(res["pg_areas"].values()) == res["pg_count"]
    assert "exact numbers" in res["note"] and "never rounded" in res["note"]
    assert ctx["programme_card"]["type"] == "counsellor_choice"
    assert "₹" not in str(res)


async def test_show_programmes_for_one_level_gives_area_counts():
    ctx = {"session_id": "t-count", "message": "how many UG courses are there", "conv_state": {}}
    res = await tools.tool_show_programmes({}, ctx)
    assert res["status"] == "ok" and res["level"] == "ug"
    assert sum(res["area_counts"].values()) == res["programme_count"]


async def test_list_programs_carries_the_exact_count():
    counts = card_service.programme_counts()
    res = await tools.tool_list_programs({}, {"message": "how many courses do you offer", "conv_state": {}})
    assert res["programme_count"] == len(res["programs"]) == counts["total"]
    assert res["ug_count"] + res["pg_count"] == counts["total"]
    res = await tools.tool_list_programs({"level": "pg"}, {"message": "how many PG courses", "conv_state": {}})
    assert res["programme_count"] == len(res["programs"]) == counts["levels"]["pg"]["count"]
    assert "ug_count" not in res


def test_explore_button_reply_leads_with_the_count():
    counts = card_service.programme_counts()
    out = dialogue._ask_explore_level({}, "Kiran")
    assert out["text"].startswith("Sure, Kiran!")
    assert f"**{counts['total']} programmes**" in out["text"]
    assert f"**{counts['levels']['ug']['count']} undergraduate (UG)**" in out["text"]
    assert "details about one programme" in out["text"] and len(out["text"]) <= 220
    assert out["cards"][0]["type"] == "counsellor_choice"


@pytest.mark.parametrize("level", ["ug", "pg"])
def test_level_list_reply_says_how_many(level):
    counts = card_service.programme_counts()["levels"][level]
    out = dialogue._explore_level_reply(level, {})
    assert f"**{counts['count']} " in out["text"]
    assert len(out["text"]) <= 220          # a longer text tapped again would be cut to "As I shared just above"
    assert out["cards"][0]["type"] == "programme_catalogue"


# ---- 2. concession effect with an estimated scholarship ----------------------------------------------------
_PASSED = {"percent": 89.9, "board": "TSBIE", "marks": 899, "max_marks": 1000, "stream": "MPC", "status": "passed"}


def test_concession_effect_says_when_it_also_counts_an_estimated_scholarship():
    projected = {"percent": 82.98, "board": "TSBIE", "marks": 390, "max_marks": 470, "stream": "MPC",
                 "status": "studying", "is_projected": True}
    st = {"program": "btech_cse", "scholarship": "yes", "hostel": "none"}
    effect = fee_journey._concession_effect(st, projected)
    assert effect and "also counts your 25% scholarship" in effect and "final marksheet" in effect

    st_passed = {"program": "btech_cse", "scholarship": "yes", "hostel": "none"}
    assert fee_journey._concession_effect(st_passed, _PASSED) is None    # nothing pending: no change to show


# ---- 3. "how many courses / branches?" in any language (15 Dec 2026) -----------------------------------------
# "clg lo enni branches unay" was left to the model, which answered "total 21" (the UG count). The count question
# is now answered in code with the fee card's numbers, whatever the language.
_COUNT_QUESTIONS = [
    "clg lo enni branches unay", "Clg lo eni branch unayi", "SRU lo enni courses unnayi?", "kitne courses hai",
    "evlo courses iruku", "ఎన్ని కోర్సులు ఉన్నాయి", "कितने कोर्स हैं", "how many courses are there?",
    "How many courses are available?", "how many programs do you offer", "total number of programmes",
    "how many branches in sru",
]
_NOT_COUNT_QUESTIONS = [
    "how many seats in CSE", "how many years is btech", "how many B.Tech branches", "course fee entha",
    "hostel fee entha", "how many clubs", "how many students", "how many courses have placements",
    "how many semesters", "tell me about courses", "enni courses ki scholarship undi", "courses ela apply cheyali",
]


@pytest.mark.parametrize("message", _COUNT_QUESTIONS)
def test_count_question_in_any_language_is_recognised(message):
    assert dialogue.asks_programme_count(message)


@pytest.mark.parametrize("message", _NOT_COUNT_QUESTIONS)
def test_other_counts_and_topics_are_not_taken_as_the_programme_count(message):
    assert not dialogue.asks_programme_count(message)


@pytest.mark.parametrize("message", ["clg lo enni branches unay", "kitne courses hai", "ఎన్ని కోర్సులు ఉన్నాయి"])
def test_count_question_gets_the_total_first(message):
    counts = card_service.programme_counts()
    out = dialogue.decide(message, {}, {})
    assert out and out["kind"] == "reply"
    assert f"**{counts['total']} programmes**" in out["text"]
    assert f"{counts['levels']['ug']['count']}" in out["text"] and f"{counts['levels']['pg']['count']}" in out["text"]
    assert out["cards"][0]["type"] == "counsellor_choice"
    assert out["state"]["step"] == "explore_level"


def test_branches_question_also_gives_the_btech_count_without_replacing_the_total():
    counts = card_service.programme_counts()
    btech = next(a["count"] for a in counts["levels"]["ug"]["areas"] if a["label"] == "Engineering (B.Tech)")
    out = dialogue.decide("clg lo enni branches unay", {}, {}, name="Kiran")
    assert out["text"].startswith(f"Sure, Kiran! SR University's {counts['academic_year']} fee card lists "
                                  f"**{counts['total']} programmes**")
    assert f"({btech} of them B.Tech branches)" in out["text"]
    assert len(out["text"]) <= 220


def test_count_question_for_one_level_lists_that_level():
    counts = card_service.programme_counts()["levels"]["pg"]
    out = dialogue.decide("PG lo enni courses unnayi", {}, {})
    assert out["cards"][0]["type"] == "programme_catalogue" and out["cards"][0]["level"] == "pg"
    assert f"**{counts['count']} postgraduate programmes**" in out["text"]


async def test_count_question_through_the_agent_needs_no_model_turn():
    from tests.test_v411_fee_evaluation_agent import CountingModel
    from app.sru_agent import agent, memory
    import uuid
    model = CountingModel()
    sid = f"t-count-{uuid.uuid4().hex[:10]}"
    await memory.update_profile(sid, name="Kiran Rao", phone="9876511111", welcome_actions_shown=True)
    import unittest.mock as um
    with um.patch.object(agent, "get_client", lambda *a, **k: model):
        done = [ev async for ev in agent.run_agent("clg lo enni branches unay", sid, None, client=None)][-1]
    counts = card_service.programme_counts()
    assert f"**{counts['total']} programmes**" in done["answer"]
    assert "21 total" not in done["answer"].lower()
