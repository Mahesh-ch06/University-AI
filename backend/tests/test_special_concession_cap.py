"""Special-concession limits on the 12 Dec 2026 fee card.

UG and MBA: at most two special concessions; the second applies only if merit scholarship + both concessions stay
within the 40% scholarship band of the standard tuition. Other PG programmes: one.
B.Tech CSE tuition is ₹3,40,000, so its 40% band is ₹1,36,000 a year.
"""

from app.sru_agent import fee_journey, fees


def test_two_concessions_apply_within_the_40_percent_band():
    # 25% of 3,40,000 = 85,000; + 20,000 + 15,000 = 1,20,000 <= 1,36,000
    res = fees.calculate_fee("btech_cse", percent=90.0, concessions=["disability", "alumni"])
    assert res["status"] == "ok"
    assert res["scholarship_percent"] == 25
    assert len(res["concessions_applied"]) == 2
    assert res["concession_first_year"] == "₹35,000"
    assert not any("40% scholarship band" in f for f in res["flags"])


def test_at_most_two_and_the_second_only_within_the_band():
    # 30% = 1,02,000; + 50,000 + 50,000 = 2,02,000 > 1,36,000 -> only the larger first one; the 3rd is never counted
    res = fees.calculate_fee("btech_cse", percent=95.0, concessions=["orphan", "sports_international", "disability"])
    assert res["status"] == "ok"
    assert res["scholarship_percent"] == 30
    assert len(res["concessions_applied"]) == 1
    assert res["concession_first_year"] == "₹50,000"
    assert any("At most 2 special category concessions" in f for f in res["flags"])
    assert any("40% scholarship band (₹1,36,000" in f for f in res["flags"])


def test_at_40_percent_merit_a_second_concession_falls_outside_the_band():
    res = fees.calculate_fee("btech_cse", percent=98.0, concessions=["orphan", "disability"])
    assert res["status"] == "ok"
    assert res["scholarship_percent"] == 40
    assert len(res["concessions_applied"]) == 1
    assert res["concession_first_year"] == "₹50,000"
    assert any("only the first one" in f for f in res["flags"])


def test_other_pg_allows_one_and_mba_allows_two():
    assert fees.max_concessions_for("mtech") == 1
    assert fees.max_concessions_for("mba") == 2
    assert fees.max_concessions_for("mba_agri") == 2
    assert fees.max_concessions_for("btech_cse") == 2
    res = fees.calculate_fee("mtech", percent=70.0, concessions=["disability", "alumni"])
    assert res["status"] == "ok" and len(res["concessions_applied"]) == 1
    assert any("Only one special category concession" in f for f in res["flags"])


def test_fee_journey_keeps_two_for_ug_and_one_for_other_pg():
    by_key = {c["key"]: c for c in fees.load_data()["special_concessions"]}
    c1, c2 = by_key["disability"], by_key["alumni"]

    st_ug = fee_journey.new_state("btech_cse", "scholarship", scholarship="yes")
    r1 = fee_journey.decide("Apply concession", st_ug, {"percent": 95.0}, {"fuzzy_concession": c1})
    r2 = fee_journey.decide("Apply concession", r1["state"], {"percent": 95.0}, {"fuzzy_concession": c2})
    assert len(r2["state"]["concessions"]) == 2

    st_pg = fee_journey.new_state("mtech", "scholarship", scholarship="yes")
    r3 = fee_journey.decide("Apply concession", st_pg, {"percent": 70.0}, {"fuzzy_concession": c1})
    r4 = fee_journey.decide("Apply concession", r3["state"], {"percent": 70.0}, {"fuzzy_concession": c2})
    assert len(r4["state"]["concessions"]) == 1
    assert "only one special concession is permitted" in r4["text"].lower()


def test_concession_card_carries_the_limit_and_the_band():
    card_30 = fee_journey._concession_card("btech_cse", {"percent": 95.0}, {"scholarship": "yes"})
    assert card_30["data"]["max_concessions"] == 2
    assert card_30["data"]["band_limit"] == 136000
    assert "combined_cap" not in card_30["data"]

    st = fee_journey.new_state("btech_cse", "scholarship", scholarship="yes")
    r_multi = fee_journey.decide(
        'Apply the "International-level sports achievers" and "Students with 50% or above disability" '
        'concessions to my fee', st, {"percent": 95.0}, {})
    assert r_multi is not None
    assert len(r_multi["state"]["concessions"]) == 2


def test_parse_details_ignores_50_percent_inside_disability_concession():
    from app.sru_agent import fee_intake
    parsed = fee_intake.parse_details(
        'Apply the "International-level sports achievers" and "Students with 50% or above disability" '
        'concessions to my fee'
    )
    assert parsed.get("percent") is None
