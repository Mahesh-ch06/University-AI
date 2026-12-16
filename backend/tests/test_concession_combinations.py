"""Independent checks of the 2027-28 concession rule, for every programme and merit band."""
from itertools import combinations
import pytest

from app.sru_agent import fee_journey, fees


@pytest.mark.parametrize("program", list(fees.load_data()["programs"]))
def test_each_single_and_pair_across_all_merit_bands(program):
    data = fees.load_data()
    programme = data["programs"][program]
    categories = data["special_concessions"]
    assert len(categories) == 15
    tuition = programme["tuition_per_year"]
    two_allowed = programme["level"] == "ug" or program in ("mba", "mba_agri")
    bands = {0} | {row["percent"] for route in data["slab_sets"][programme["level"]].values() for row in route}
    for merit in bands:
        for count in (0, 1, 2):
            for selected in combinations(categories, count):
                amounts = [row["amount"] for row in selected]
                scholarship = tuition * merit // 100
                within_band = 100 * (scholarship + sum(amounts)) <= tuition * 40
                expected = sum(amounts) if two_allowed and within_band else max(amounts, default=0)
                schedule = fees.fee_schedule(program, merit, concessions=[row["key"] for row in selected])
                first = schedule["years"][0]
                assert first["scholarship"] == scholarship and first["concession"] == expected
                assert sum(sem["total"] for sem in first["semesters"]) == first["total"]
                assert first["total"] == tuition - scholarship - expected + 25000
                for sem in first["semesters"]:
                    assert sem["total"] == sum(item["amount"] for item in sem["items"])


def test_blocked_second_concession_is_not_displayed_as_a_saving():
    options = fees.load_data()["special_concessions"]
    selected = [next(c for c in options if c["amount"] == a) for a in [15000, 50000]]
    state = fee_journey.new_state("btech_cse", scholarship="yes")
    state["concessions"] = selected
    d = fee_journey.evaluate(state, {"percent": 94, "board": "state_board", "stream": "MPC"})
    assert d["payable_confirmed"] == "₹2,63,000" and d["payable_after_approval"] == "₹2,13,000"
    assert d["special_consideration"]["category"] == selected[1]["label"]
    assert d["special_consideration"]["amount"] == "₹50,000"
    assert any("second concession" in f for f in d["flags"])
