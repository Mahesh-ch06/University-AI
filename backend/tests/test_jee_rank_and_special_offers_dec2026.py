"""The fee card of 12 Dec 2026 (2027-28): JEE Main RANK offers, the special offers in the card's own words, and the
"how many concessions" rule. Limits and wording come from fee_policy_2027_28.json, never from code.

- Chancellor's Merit Scholarship: 100% merit scholarship on tuition fee only, JEE Main rank among the top 1,000.
- QS Ranking Merit Scholarship: a free laptop worth ₹85,000, JEE Main rank among the top 20,000.
- Early Admission Special Gift: the first 300 students who complete their admissions on campus.
- UG and MBA: at most two special category concessions (the second within the 40% band); other PG: one.
"""
import pytest

from app.sru_agent import fee_intake, fees, quick_facts


# ------------------------------------------------------------------ fee policy
def test_rank_limits_come_from_the_fee_card():
    assert fees.jee_rank_limits() == {"chancellors_merit": 1000, "qs_ranking_merit": 20000}
    names = {o["key"]: o for o in fees.special_scholarships()}
    assert names["chancellors_merit"]["benefit"] == "100% merit scholarship on tuition fee only"
    assert names["qs_ranking_merit"]["benefit"] == "a free laptop worth ₹85,000"
    assert "first 300 students" in names["early_admission_gift"]["who"]


@pytest.mark.parametrize("rank, keys", [
    (1, {"chancellors_merit", "qs_ranking_merit"}),
    (850, {"chancellors_merit", "qs_ranking_merit"}),
    (1000, {"chancellors_merit", "qs_ranking_merit"}),
    (1001, {"qs_ranking_merit"}),
    (15000, {"qs_ranking_merit"}),
    (20000, {"qs_ranking_merit"}),
    (20001, set()),
    (None, set()),
])
def test_offers_for_a_jee_main_rank(rank, keys):
    assert {o["key"] for o in fees.jee_rank_offers(rank)} == keys


def test_chancellors_scholarship_is_tuition_only_and_undergraduate_only():
    assert fees.jee_rank_tuition_percent(850) == 100
    assert fees.jee_rank_tuition_percent(1500) == 0
    assert fees.jee_rank_tuition_percent(850, level="pg") == 0


def test_calculator_applies_chancellors_scholarship_to_tuition_only():
    r = fees.calculate_fee("btech_cse", jee_rank=850)
    assert r["scholarship_percent"] == 100
    assert r["tuition_first_year_after_scholarship"] == "₹0"
    # enrolment, examination and university charges still apply
    assert r["first_year_total_payable"] not in ("₹0", "", None)
    assert {o["name"] for o in r["jee_rank_offers"]} == {"Chancellor's Merit Scholarship",
                                                          "QS Ranking Merit Scholarship"}
    assert any("official JEE Main rank card" in f for f in r["flags"])


def test_calculator_rank_for_laptop_only_keeps_the_merit_slab():
    r = fees.calculate_fee("btech_cse", jee_rank=15000, percent=85)
    assert r["scholarship_percent"] == fees.calculate_fee("btech_cse", percent=85)["scholarship_percent"]
    assert [o["name"] for o in r["jee_rank_offers"]] == ["QS Ranking Merit Scholarship"]


def test_calculator_rank_outside_both_limits_changes_nothing():
    r = fees.calculate_fee("btech_cse", jee_rank=25000, percent=85)
    assert r["jee_rank_offers"] == []
    assert r["scholarship_percent"] == fees.calculate_fee("btech_cse", percent=85)["scholarship_percent"]


# ------------------------------------------------------------------ reading a rank
@pytest.mark.parametrize("text, rank", [
    ("my jee main rank is 850", 850),
    ("jee main rank 15,000", 15000),
    ("JEE rank 1200", 1200),
])
def test_a_jee_main_rank_is_read_as_a_jee_rank(text, rank):
    got = fee_intake.read_jee_rank(text)
    assert got and got[0] == rank
    d = fee_intake.parse_details(text)
    assert d.get("jee_rank") == rank and "eapcet_rank" not in d


def test_an_eapcet_rank_is_not_a_jee_rank():
    assert fee_intake.read_jee_rank("my eapcet rank is 850") is None


# ------------------------------------------------------------------ answers
def test_rank_in_top_1000_gets_chancellors_scholarship_not_an_eapcet_slab():
    got = quick_facts.answer("my jee main rank is 850 what scholarship")
    assert got and "Chancellor's Merit Scholarship" in got.text and "EAPCET" not in got.text


def test_rank_in_top_20000_gets_the_laptop():
    got = quick_facts.answer("jee rank 15000 any offer")
    assert got and "free laptop worth ₹85,000" in got.text and "Chancellor" not in got.text


@pytest.mark.parametrize("question, must", [
    ("do you give free laptop", "free laptop worth ₹85,000"),
    ("what is QS ranking merit scholarship", "top 20,000"),
    ("what is chancellor scholarship", "top 1,000 in JEE Main"),
    ("100% scholarship for jee", "100% merit scholarship on tuition fee only"),
    ("is there any gift for early admission", "first 300 students"),
    ("first 300 students gift", "presented by the Area Director"),
])
def test_special_offers_are_answered_in_the_cards_words(question, must):
    got = quick_facts.answer(question)
    assert got and must in got.text, question


def test_chancellors_answer_says_other_charges_still_apply():
    got = quick_facts.answer("what is chancellor scholarship")
    assert "tuition only" in got.text and "examination" in got.text
    assert not got.text.startswith("Yes")          # a "what" question is not answered "Yes."


def test_gift_answer_does_not_invent_what_the_gift_is():
    got = quick_facts.answer("is there any gift for early admission")
    assert "doesn't say what the gift is" in got.text and "833 100 3030" in got.text


def test_all_offers_listed_when_asked_in_general():
    got = quick_facts.answer("any special offers for admission")
    assert got
    for name in ("Chancellor's Merit Scholarship", "QS Ranking Merit Scholarship", "Early Admission Special Gift"):
        assert name in got.text


@pytest.mark.parametrize("question", ["can i bring my laptop to hostel", "who is the chancellor",
                                      "is laptop compulsory for btech"])
def test_laptop_and_chancellor_mentions_are_not_offer_questions(question):
    got = quick_facts.answer(question)
    assert not got or "fee card lists" not in got.text, question


@pytest.mark.parametrize("question", ["can i get two concessions", "can i combine concessions",
                                      "i am orphan and from andhra can i get both concessions"])
def test_how_many_concessions_follows_the_card_note(question):
    got = quick_facts.answer(question)
    assert got and "at most two special category concessions" in got.text, question
    assert "40% scholarship band" in got.text and "only one special category concession" in got.text
