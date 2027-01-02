"""Synthetic regressions for course changes, follow-ups and guided fee choices."""
from urllib.parse import quote

import pytest

from app.services import app_settings
from app.sru_agent import campus_guide, config, fee_intake, fees, focused_answers, programme_catalogue, prompt
from tests.test_applicant_context import chat  # noqa: F401


@pytest.fixture(autouse=True)
def ai_mode(chat):
    app_settings.set_for_tests(ai_answers=True, suggestion_chips="next_steps", fee_questions="evaluate_first")


async def test_long_fee_option_exits_the_running_check(chat):
    for q in ("B.Tech Biotechnology eligibility", "Scholarships", "Other State Board"):
        await chat(q, source="button")
    assert (await chat.state())["fee_intake"]["waiting_for"]
    result = await chat("Just show the B.Tech Biotechnology fee", source="button")
    assert not ((await chat.state()).get("fee_intake") or {}).get("waiting_for")
    assert "Step 2" not in result["answer"]
    card = next(c for c in result["cards"] if c["type"] == "fee_tuition")
    assert card["data"]["program_key"] == "btech_biotech"
    standard = fees.calculate_fee("btech_biotech")["per_semester_after_scholarship"]
    assert card["data"]["semester_tuition"]["confirmed"][0] == standard
    assert standard in result["answer"] and result["answer"].count("₹") == 1


@pytest.mark.parametrize("start", [
    ("B.Tech Biotechnology eligibility",),
    ("Calculate my scholarship", "B.Tech Biotechnology"),
])
async def test_interim_marks_do_not_reject_a_student(chat, start):
    for q in (*start, "Other State Board", "Intermediate 1st Year (11th)"):
        await chat(q, source="button")
    result = await chat("200 out of 500")
    assert "40%" in result["answer"] and "50%" in result["answer"]
    assert "final Class 12" in result["answer"] and "₹" not in result["answer"]
    assert not ((await chat.state()).get("fee_intake") or {}).get("ineligible")
    assert result.get("eligible") is not False
    final = fee_intake.format_ineligible_response({"percent": 40, "is_projected": False}, {}, "btech_biotech")
    assert final["action"] == "ineligible" and final["state"]["ineligible"]


async def test_course_change_and_code_keep_the_right_eligibility_context(chat):
    await chat("M.Tech Mechanical Engineering")
    await chat("School of Design")
    await chat("eligible criteria")
    assert (await chat.state())["active_program"] == "bdes"
    await chat("Fashion designing")
    assert (await chat.state())["active_program"] == "bdes"
    await chat("Btech Electric Vechicles")
    code = await chat("23EE301SC101  what is this code?")
    assert "Basics of EV Systems" in code["answer"]
    await chat("Eligibility criteria")
    assert (await chat.state())["active_program"] == "btech_eee"


async def test_map_link_is_clickable_and_local_to_directions(chat):
    for q in ("Share the Google Maps location of SRU", "How can I reach the college?", "Share me the link"):
        answer = (await chat(q))["answer"]
        assert "[Open in Google Maps](https://www.google.com/maps/search/?api=1&query=" in answer
        assert quote(config.CAMPUS_ADDRESS, safe="") in answer
    await chat("BBA eligibility")
    assert "google.com/maps" not in (await chat("Share me the link"))["answer"]


CHARGES = "Are exam fees, library charges and bus fees included in tuition or paid separately?"


async def test_tuition_components_use_policy_and_ask_for_phone_first(chat, monkeypatch):
    monkeypatch.setattr(config, "FEE_CONTACT_POLICY", "strict")
    locked = await chat(CHARGES, phone=False)
    assert "₹" not in locked["answer"]
    assert any(c.get("missing") == ["name", "phone"] for c in locked["cards"])
    reply = await chat(CHARGES)
    text = reply["answer"]
    assert fees.inr(fees.charge_amount("exam_fee")) in text
    assert fees.transport_fee_notice() in text and "₹30,000" not in text and "₹0" not in text
    assert "No separate library charge is itemised" in text
    assert not any(c["type"] == "fee_breakdown" for c in reply["cards"])


async def test_placement_grouping_question_survives_a_short_followup(chat):
    await chat("Are students categorised based on performance into batches?")
    result = await chat("during placements")
    assert "training batches" in result["answer"] and "CGPA" in result["answer"]
    assert not any(c["type"] == "campus_guide" for c in result["cards"])
    assert campus_guide.read("Will my child definitely get a placement?", {}) is None


async def test_hostel_followups_avoid_unverified_permissions_and_gallery(chat):
    await chat("Hostel facilities")
    photos = await chat("Show me photos")
    assert "gallery" in photos["answer"] and "http" not in photos["answer"]
    assert "Show hostel videos" in photos["suggestions"]
    tasting = await chat("Can I taste the hostel food?")
    assert "SR University hasn’t confirmed whether visitors can sample" in tasting["answer"]
    assert not any(c["type"] == "campus_guide" for c in tasting["cards"])


async def test_admissions_year_and_pdf_are_not_claimed_as_verified(chat):
    await chat("Are admissions open for 2026 for MTech?")
    correction = await chat("for the year 2026")
    assert "2026 intake" in correction["answer"]
    pdf = await chat("send me the pdf of the fee details of mtech eee")
    assert config.FEE_PORTAL_URL in pdf["answer"] and "direct PDF" in pdf["answer"]
    # A follow-up about the unavailable PDF must not restart the fee flow.
    assert [c["type"] for c in pdf["cards"]] == ["counsellor_update"]


def test_scoped_queries_do_not_answer_a_different_question():
    def read(q):
        return focused_answers.read(q, [], source="typed")
    assert read("share me the link") is None
    assert read("Can I taste the hostel food and what are the fees?") is None
    assert read("Google Maps location of the library") is None
    assert read(CHARGES + " What about hostel fees?") is None
    assert read("SBTET") is None
    assert "ECET" in focused_answers.read("SBTET", [{"role": "user", "text": "B.Tech eligibility"}],
                                           source="typed").text
    assert len(read("baa branches list").chips) == 2
    assert not programme_catalogue.not_on_card("School of sciences and humanities")
    assert not programme_catalogue.not_on_card("MA English").alternatives
    assert fees.find_program("Ph.D. in CSE") is None


def test_skills_and_funding_get_source_passages_for_the_model():
    skills = campus_guide.study_evidence("technical skills", "mca", "Corporate skills")
    assert "MCA R23" in skills and "coding assessments" in skills and "id: " in skills
    assert "MCA R23" not in campus_guide.study_evidence("technical skills", "mba", "")
    funding = campus_guide.study_evidence("is there eligibility for this?", None, "PhD assistantships")
    assert "full-time" in funding and "₹40,000" in funding and "Chancellor's Fellowship" in funding      # docs/125
    assert "Master's Degree" in campus_guide.study_evidence("PhD with a master's degree?", None, "")
    assert campus_guide.study_evidence("is there eligibility for this?", None, "Hostel food") == ""
    instructions = prompt.build_system_prompt()
    assert "- **Label:** detail" in instructions and len(instructions) < 10000


@pytest.mark.parametrize("question", [
    "How many startups has SRiX supported?",
    "How many start-ups did SR Innovation Exchange incubate?",
    "Startups incubated at SRiX",
])
async def test_incubation_count_and_founders_are_distinct(chat, question):
    answer = (await chat(question))["answer"]
    assert "171+" in answer and "incubated" in answer
    founders = (await chat("Which startups were founded by SR University?"))["answer"]
    assert "SR University hasn’t confirmed which startups" in founders and "171+" in founders
    assert focused_answers.read("How many startups received funding last year?", [], source="typed") is None


@pytest.mark.parametrize("question", ["SRU ka NIRF rank kya hai?", "NIRF ranking batao"])
async def test_hindi_ranking_preserves_categories_and_year(chat, question):
    response = (await chat(question))["answer"]
    assert "2025" in response and "Engineering rank 91" in response
    assert "University category" in response and "101–150" in response and "mein" in response
