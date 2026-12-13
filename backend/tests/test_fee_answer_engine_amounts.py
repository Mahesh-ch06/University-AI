"""A fee answer quotes only amounts the fee engine produced this turn (Dec 2026).

The live eval caught the model adding fee items itself ("Other fees & exam fee: ₹20,000" for ₹15,000 + ₹5,000).
₹20,000 is a figure somewhere in the fee data, so the old check let it through.
"""
from app.sru_agent import answer_check, fees

ANSWER = (
    "For B.Tech CSE with 85% you get a **25% merit scholarship**.\n\n"
    "- **Tuition (after scholarship):** ₹2,55,000 per year\n"
    "- **Other Fees & Exam Fee:** ₹20,000 (first year)\n"
    "- **One-time enrollment:** ₹5,000\n"
    "- **First-year total payable:** ₹2,80,000\n"
)


def _calc():
    r = fees.calculate_fee("btech_cse", 85)
    assert r["status"] == "ok" and r["first_year_total_payable"] == "₹2,80,000"
    return r


def test_line_with_a_sum_the_engine_did_not_make_is_removed():
    out, problems = answer_check.check(ANSWER, fee_result=_calc(), sources=[])
    assert "₹20,000" not in out
    assert "Other Fees & Exam Fee" not in out
    for kept in ("₹2,55,000", "₹5,000", "₹2,80,000", "25% merit scholarship"):
        assert kept in out
    assert answer_check.NOTE.split("{")[0] not in out  # removed, not flagged
    assert any("₹20,000" in p for p in problems)


def test_engine_amounts_pass_unchanged():
    text = "- **Tuition:** ₹1,27,500 per semester\n- **Other fee:** ₹15,000\n- **Exam fee:** ₹5,000\n"
    out, problems = answer_check.check(text, fee_result=_calc(), sources=[])
    assert out == text and problems == []


def test_amount_the_student_typed_may_be_repeated():
    text = "- **Your budget:** ₹3,00,000\n- **First-year total:** ₹2,80,000\n"
    out, problems = answer_check.check(text, fee_result=_calc(), sources=[], said="my budget is 3,00,000 rs, CSE fee?")
    assert out == text and problems == []


def test_sum_in_running_text_is_removed_too():
    # Live eval, PR #107: running text was not checked, so a made-up sum there still reached the student.
    text = ("Your first-year total is ₹2,80,000. Other fees and the exam fee come to ₹20,000 in the first year.\n\n"
            "> [!NOTE]\n> With the one-time fees that is ₹25,000 more.\n")
    out, problems = answer_check.check(text, fee_result=_calc(), sources=[])
    assert out == "Your first-year total is ₹2,80,000.\n"
    assert any("₹20,000" in p and "₹25,000" in p for p in problems)


def test_amount_in_a_handbook_passage_is_not_the_engines():
    # A fee was calculated: a figure from a passage is not this calculation's, even in a list line.
    text = "- **First-year total:** ₹2,80,000\n- **Other fees & exam fee:** ₹20,000\n"
    out, problems = answer_check.check(text, fee_result=_calc(), sources=["Handbook: other charges ₹20,000"])
    assert out == "- **First-year total:** ₹2,80,000\n" and problems


def test_only_sentence_with_a_made_up_sum_is_kept_but_flagged():
    text = "Your other fees come to ₹20,000 in the first year."
    out, problems = answer_check.check(text, fee_result=_calc(), sources=[])
    assert out.startswith(text) and answer_check.NOTE.split("{")[0] in out
    assert any("₹20,000" in p for p in problems)


def test_lakh_figures_are_written_as_the_engines_amount():
    r = fees.calculate_fee("btech_cse")
    out, _ = answer_check.check("The full course is ₹14.99 lakh, and the first year is ₹3.65 lakh.",
                                fee_result=r, sources=[])
    assert out == f"The full course is {r['full_course_total']}, and the first year is {r['first_year_total_payable']}."


def test_lakh_figure_the_engine_did_not_make_is_removed():
    for rough in ("Tuition is roughly ₹3.6 lakh.", "Tuition is ₹3.33 lakh.", "The course costs about ₹10 lakh."):
        out, problems = answer_check.check(rough + " Your first-year total is ₹2,80,000.", fee_result=_calc(), sources=[])
        assert out == "Your first-year total is ₹2,80,000." and problems, rough


def test_two_fee_heads_added_up_are_removed():
    # Seen live after the fix: "Enrollment & Exam Fees: ₹10,000" (₹5,000 + ₹5,000)
    text = "- **First-year total:** ₹3,65,000\n- **Enrollment & Exam Fees:** ₹10,000 one-time\n"
    out, problems = answer_check.check(text, fee_result=fees.calculate_fee("btech_cse"), sources=[])
    assert out == "- **First-year total:** ₹3,65,000\n" and problems


def test_single_fee_heads_and_salaries_may_be_quoted():
    text = ("Your first-year total is ₹2,80,000. Hostel (non-AC, 4 sharing) is ₹1,20,000 a year and the bus is "
            "₹30,000 a year. Placements reach ₹51 LPA. Rs. 2,500 is the examination fee each semester.")
    out, problems = answer_check.check(text, fee_result=_calc(), sources=[])
    assert out == text and problems == []


def test_without_a_calculation_this_turn_nothing_changes():
    out, problems = answer_check.check(ANSWER, sources=[])
    assert out == ANSWER and problems == []


def test_salary_figures_are_not_fee_amounts():
    text = "- **Highest package:** ₹44 LPA\n- **First-year total:** ₹2,80,000\n"
    out, problems = answer_check.check(text, fee_result=_calc(), sources=[])
    assert out == text and problems == []


def test_unknown_programme_gives_no_application_fee():
    # The 12 Dec 2026 fee card lists no application fee, so no programme (known or not) carries one.
    r = fees.calculate_fee("")
    assert r["status"] == "unknown_program"
    assert r.get("application_fee") is None and fees.calculate_fee("btech_cse", 85).get("application_fee") is None
