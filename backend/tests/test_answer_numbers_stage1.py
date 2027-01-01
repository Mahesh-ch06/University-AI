"""docs/127: the numbers in an answer (audit findings SB-01, SB-06 and SB-11).

T01/T02: a scholarship percentage is checked against the official slab of the marks the sentence names.
T13-T15: a rank, package, count or date without a source id is compared with the sources; only an unsupported sentence goes.
T22: a price belongs to the course it is written beside.
"""
import re
import json
from datetime import date

import pytest

from app.services import app_settings
from app.sru_agent import agent, answer_check, config, fee_access, fee_statements, fees, guidance, memory, rankings, typed_figures, understanding
from app.sru_agent.agent import run_agent
from tests.test_agent_loop import FakeClient, _text


class ScriptedModel(FakeClient):
    """Written answers of a model, on the same path as the live one (a FakeClient is treated as a test double)."""

    async def generate_content(self, model, contents, config):
        self.system = str(config.system_instruction)
        return await super().generate_content(model, contents, config)


@pytest.fixture
def live_like(monkeypatch):
    async def nothing(*a, **k):
        return None

    async def no_examples(*a, **k):
        return ""

    monkeypatch.setattr(understanding, "understand", nothing)
    monkeypatch.setattr(agent, "_lookup_exemplar_block", no_examples)
    app_settings.set_for_tests(ai_answers=True)


async def _ask(question, answer, session, phone="9000000001"):
    await memory.update_profile(session, name="Asha", **({"phone": phone} if phone else {}))
    client = ScriptedModel([_text(answer)] * 4)
    events = [e async for e in run_agent(question, session, client=client, require_contact_details=True)]
    return events, events[-1], client


# ---- SB-01: scholarship percentages -----------------------------------------------------------------------------
@pytest.fixture
def own_20():
    fee = fees.calculate_fee("btech_cse", percent=72, board="state_board")
    assert fee["scholarship_percent"] == 20
    return fee


def test_a_wrong_percentage_for_the_student_is_corrected(own_20):                                                  # T02
    text, problems = answer_check.check("You get a 25% scholarship on tuition.", fee_result=own_20, said="my scholarship?")
    assert "20%" in text and "25%" not in text and problems


@pytest.mark.parametrize("sentence", [
    "If you reach 90%, you will get a 25% scholarship.",                                                           # T01
    "At 92% the scholarship is 30%.",
    "With 98% and above, the scholarship is 40%.",
    "Students in JEE Main rank 1 to 1,000 get the Chancellor's 100% scholarship.",
])
def test_a_right_percentage_for_other_marks_stays(own_20, sentence):
    text, problems = answer_check.check(sentence, fee_result=own_20, said="What if I get 90%?")
    assert text == sentence and not problems


def test_a_wrong_percentage_for_other_marks_gets_the_official_slab(own_20):
    text, problems = answer_check.check("If you reach 90%, you will get a 35% scholarship.", fee_result=own_20, said="What if I get 90%?")
    assert "90%" in text and "25%" in text and "35%" not in text and problems


def test_the_board_decides_the_slab():
    fee = fees.calculate_fee("btech_cse", percent=72, board="cbse")
    text, _ = answer_check.check("If you reach 90%, you will get a 25% scholarship.", fee_result=fee, said="What if I get 90%?")
    assert "30%" in text and "25%" not in text


# ---- SB-11: the price belongs to the named course ------------------------------------------------------------------
@pytest.mark.parametrize("question,text,wrong", [
    ("Is ECE cheaper than CSE?", "B.Tech ECE costs ₹2,10,000 a year.", "₹2,10,000"),
    ("which is cheaper, mechanical or ece", "Mechanical is cheaper at ₹3,40,000.", "₹3,40,000"),
    ("Is ECE cheaper than CSE?", "| Course | Tuition |\n|---|---|\n| B.Tech ECE | ₹3,40,000 |\n| B.Tech CSE | ₹3,40,000 |", "| B.Tech ECE | ₹3,40,000"),
])
def test_another_courses_price_is_replaced_by_the_fee_card(question, text, wrong):
    out, problems = answer_check.check(text, said=question)
    assert wrong not in out and problems and "₹2,70,000" in out


@pytest.mark.parametrize("text", [
    "B.Tech ECE is ₹2,70,000 a year and B.Tech CSE is ₹3,40,000, so ECE is ₹70,000 less.",
    "The highest package was ₹51 LPA in 2024.",
    "B.Sc. (Hons.) Agriculture and MBA in Agri Business Management are in the School of Agriculture.",
])
def test_right_prices_and_other_money_stay(text):
    assert answer_check.check(text, said="Is ECE cheaper than CSE?", sources=["₹51 LPA in 2024"])[0] == text


@pytest.mark.parametrize("question,courses", [
    ("Is ECE cheaper than CSE?", ["btech_ece", "btech_cse"]),
    ("fee difference between CSE and ECE", ["btech_cse", "btech_ece"]),
    ("bba and bca fees", ["bba", "bca"]),
    ("ECE kanna CSE fee ekkuva na", ["btech_ece", "btech_cse"]),
    ("CSE aur ECE me kaun sasta hai", ["btech_cse", "btech_ece"]),
    ("ECE కంటే CSE ఫీజు ఎక్కువా", ["btech_ece", "btech_cse"]),
    ("After BBA what is the MBA fee?", []),
    ("CSE (AI & ML) fee", []),
    ("B.Tech CSE fee and hostel", []),
    ("CSE vs ECE", []),                                # nothing about money
])
def test_which_questions_compare_prices(question, courses):
    assert fee_statements.courses_compared(question) == courses


def test_a_comparison_in_telugu_is_no_money_worry():
    assert not fee_access.worries_about_cost("ECE kanna CSE fee ekkuva na")
    assert fee_access.worries_about_cost("CSE fee chala ekkuva")
    assert fee_access.worries_about_cost("CSE and ECE fees are too high for us, we can't afford it")


def test_the_comparison_comes_from_the_calculator():
    data = fee_statements.comparison(["btech_ece", "btech_cse"])
    assert [c["tuition_per_year"] for c in data["courses"]] == [fees.calculate_fee(k)["tuition_first_year"] for k in ("btech_ece", "btech_cse")]
    assert data["tuition_difference_per_year"] == "₹70,000" and len(data["lowest_tuition"]) == 1


@pytest.mark.asyncio
async def test_a_comparison_gets_both_prices_before_the_answer(live_like):                                         # T22
    events, done, client = await _ask("Is ECE cheaper than CSE?", "Yes, B.Tech ECE costs ₹2,10,000 a year.", "s1-t22")
    assert "PRICES OF THE COURSES THEY COMPARE" in client.system and "₹70,000" in client.system
    assert "₹2,10,000" not in json.dumps(events, ensure_ascii=False)
    assert "₹2,70,000" in done["answer"] and "₹3,40,000" in done["answer"]


@pytest.mark.asyncio
async def test_a_right_comparison_is_sent_as_written(live_like):
    answer = "Yes. **B.Tech ECE** is ₹2,70,000 a year and **B.Tech CSE** is ₹3,40,000, so you pay ₹70,000 less."
    for i, question in enumerate(("Is ECE cheaper than CSE?", "fee difference between CSE and ECE")):
        _, done, _ = await _ask(question, answer, f"s1-right-{i}")
        assert done["answer"].startswith(answer)


@pytest.mark.asyncio
async def test_the_mobile_number_still_comes_before_any_price(live_like):
    events, done, client = await _ask("Is ECE cheaper than CSE?", "B.Tech ECE is ₹2,70,000 a year.", "s1-nophone", phone=None)
    assert "₹" not in "".join(e.get("delta", "") for e in events if e["type"] == "token") + done["answer"]
    assert "PRICES OF THE COURSES THEY COMPARE" not in getattr(client, "system", "")


# ---- SB-06: ranks, packages, counts and dates ------------------------------------------------------------------------
@pytest.mark.parametrize("sentence,kind", [
    ("The highest package is 65 LPA.", "pay"),                                                                     # T13
    ("SRU is ranked 45th in the NIRF Engineering category.", "rank"),                                              # T14
    ("SRU has 950+ startups at SRiX.", "count"),
    ("SR University was founded in 1987.", "date"),
])
def test_a_figure_no_source_has_is_found(sentence, kind):
    found = typed_figures.check([sentence], [], today=date(2027, 1, 1))
    assert [w.kind for w in found] == [kind]


@pytest.mark.parametrize("sentence", [
    "The highest package was ₹51 LPA.",
    "The average package is around 6 LPA.",                                                                        # T15
    "SRU is ranked 91st in the NIRF Engineering category.",
    "SRU is in the NIRF 101-150 band for universities.",
    "There are 170+ startups at SRiX.",                                                                            # T15
    "Keep 2 photos and your 10th marks memo ready.",
])
def test_right_and_rounded_figures_stay(sentence):
    assert typed_figures.check([sentence], [], today=date(2027, 1, 1)) == []


def test_this_turns_source_is_enough():
    sentence = "The workshop is on 14 March."
    assert typed_figures.check([sentence], [], today=date(2027, 1, 1))
    assert not typed_figures.check([sentence], ["Robotics workshop: 14 March 2027, Block 1"], today=date(2027, 1, 1))


def test_every_official_rank_passes():
    lines = [f"{row.label}: {row.value}" for table in rankings.tables().values() for row in table.rows]
    assert lines and typed_figures.check(lines, []) == []


@pytest.mark.asyncio
async def test_only_the_unsupported_sentence_goes(live_like):
    answer = ("SRU is ranked 45th in the NIRF Engineering category. It has NBA Tier-I accreditation for its main B.Tech branches.\n\n"
              "The highest package is 65 LPA. Hostels have 24/7 security.")
    events, done, _ = await _ask("Why should my parents trust SRU?", answer, "s1-only")
    sent = json.dumps(events, ensure_ascii=False)
    assert "45th" not in sent and "65 LPA" not in sent                     # not even for a moment while it streams
    assert "SR University has NBA Tier-I accreditation" in done["answer"] and "24/7 security" in done["answer"]


@pytest.mark.asyncio
async def test_a_wrong_rank_that_was_asked_for_is_replaced_by_the_official_result(live_like):
    _, done, _ = await _ask("Does SRU do well in NIRF compared to other years?", "Yes. SRU is ranked 45th in NIRF Engineering 2025.", "s1-rank")
    assert "45th" not in done["answer"] and "91st" in done["answer"]


@pytest.mark.parametrize("question,about_sru", [
    ("What is SRU's NIRF rank?", True), ("Is the university ranked well?", True), ("rank of SRU", True),
    ("Is my rank 5000 enough for CSE?", False), ("I got 12000 rank, which scholarship?", False),
])
def test_a_students_own_rank_is_not_a_question_about_srus_rankings(question, about_sru):
    import re
    assert bool(re.search(guidance._ASKED["ranking"], question, re.I)) is about_sru


@pytest.mark.asyncio
async def test_the_switch_turns_the_figures_check_off(live_like, monkeypatch):
    monkeypatch.setattr(config, "AGENT_CHECK_FIGURES", False)
    _, done, _ = await _ask("Why should my parents trust SRU?", "The highest package is 65 LPA. Hostels have 24/7 security.", "s1-off")
    assert "65 LPA" in done["answer"]


def test_a_live_answer_waits_for_the_whole_sentence_with_a_figure():
    figures = typed_figures.Checker([])
    part = "Campus life is lively. SRU is ranked 4"
    assert part[:figures.live_cut(part, 0, len(part))] == "Campus life is lively. SRU is ranked "
    wrong = "Campus life is lively. SRU is ranked 45th in NIRF Engineering. Hostels are safe. "
    assert wrong[:figures.live_cut(wrong, 0, len(wrong))] == "Campus life is lively. "
    right = wrong.replace("45th", "91st")
    assert figures.live_cut(right, 0, len(right)) == len(right)


def test_a_source_mark_is_no_figure_and_no_piece_of_it_is_shown():
    # 1 Jan 2027: the digits of "[Pa3f1]" counted as a figure, so "[Pa" stayed on the screen while the next sentence was written
    from app.sru_agent import citations
    figures = typed_figures.Checker(["The library is open from 8 AM to 8 PM."])
    for text in ("There is a gym on campus. [Pa3f1] You can go there after class", "The gym [Pa3f1] is beside the block and",
                 "There is a gym. [10. Sports | id: P1ab7] You can go there after class"):
        shown = 0
        for n in range(1, len(text) + 1):
            limit = citations.safe_stream_cut(text[:n], n - 12)
            if limit > shown:
                shown = figures.live_cut(text[:n], shown, limit)
                assert not re.search(r"\[[^\]]*$", text[:shown]), text[:shown]
