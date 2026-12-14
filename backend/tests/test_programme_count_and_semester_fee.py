"""14 Dec 2026 chat export and owner feedback.

1. "How many courses are available?" / "clg lo enni branches unay": the answer starts with the exact number of
   programmes on the fee card (never "over 25" or "many"), then offers the UG / PG list or details about one.
   The counts are computed from the same list the programme buttons show.
2. The fee summary card's headline is the Semester 1 fee (what is paid now) and the fee per semester; the
   first-year total stays on the card.
3. A concession's "₹A → ₹B" says when B also counts a scholarship that is still an estimate.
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


# ---- 2. Semester 1 fee as the headline -------------------------------------------------------------------------
_PASSED = {"percent": 89.9, "board": "TSBIE", "marks": 899, "max_marks": 1000, "stream": "MPC", "status": "passed"}


def test_fee_summary_has_semester_one_and_per_semester_figures():
    d = fee_journey.evaluate({"program": "btech_cse", "scholarship": "yes", "hostel": "non_ac_4"}, _PASSED)
    sem1, sem2 = d["semesters"][0]["total"], d["semesters"][1]["total"]
    assert d["payable_now"] == sem1 and d["per_semester"] == sem2
    assert fees.inr(fee_plan_num(sem1) + fee_plan_num(sem2)) == d["payable_confirmed"]   # the year is both semesters
    assert d["payable_now_after_approval"] is None and d["per_semester_after_approval"] is None
    assert "tuition" in d["per_semester_items"]
    assert f"Payable now (Semester 1, confirmed): {sem1}" in d["share_text"]
    assert f"First-year total (confirmed): {d['payable_confirmed']}" in d["share_text"]


def fee_plan_num(text: str) -> int:
    from app.sru_agent import fee_plan
    return fee_plan._num(text)


def test_fee_summary_reply_leads_with_the_semester_fee():
    st = {"program": "btech_cse", "scholarship": "yes", "hostel": "none", "concession": "none", "transport": False,
          "active": True}
    d = fee_journey.evaluate(dict(st), _PASSED)
    text = fee_journey.final(dict(st), _PASSED)["text"]
    assert f"**{d['payable_now']}** now for Semester 1" in text
    assert f"**{d['per_semester']}** a semester" in text
    assert f"first-year total **{d['payable_confirmed']}**" in text


# ---- 3. concession effect with an estimated scholarship --------------------------------------------------------
def test_concession_effect_says_when_it_also_counts_an_estimated_scholarship():
    projected = {"percent": 82.98, "board": "TSBIE", "marks": 390, "max_marks": 470, "stream": "MPC",
                 "status": "studying", "is_projected": True}
    st = {"program": "btech_cse", "scholarship": "yes", "hostel": "none"}
    effect = fee_journey._concession_effect(st, projected)
    assert effect and "also counts your 25% scholarship" in effect and "final marksheet" in effect

    st_passed = {"program": "btech_cse", "scholarship": "yes", "hostel": "none"}
    assert fee_journey._concession_effect(st_passed, _PASSED) is None    # nothing pending: no change to show
