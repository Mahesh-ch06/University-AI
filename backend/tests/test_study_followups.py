"""Student-facing multi-turn checks. All test identities and scenarios are synthetic."""
import pytest

from app.services import app_settings
from app.sru_agent import dialogue, eligibility, fees, memory, study_guidance
from tests.test_applicant_context import chat  # noqa: F401


@pytest.fixture(autouse=True)
def widget(chat):
    app_settings.set_for_tests(ai_answers=True, suggestion_chips="next_steps", fee_questions="evaluate_first")


async def test_preview_then_earlier_stage_button_does_not_turn_into_final_marks(chat):
    for question in ("B.Tech Biotechnology eligibility", "Scholarships", "Other State Board"):
        await chat(question, source="button")
    result = await chat("Just show the B.Tech Biotechnology fee", source="button")
    fee = fees.calculate_fee("btech_biotech")
    assert fee["per_semester_after_scholarship"] in result["answer"]
    assert fee["first_year_total_payable"] not in result["answer"]
    assert [c["type"] for c in result["cards"]] == ["fee_tuition"]
    assert not (await chat.state()).get("fee_intake")
    stage = await chat("Intermediate 1st Year (11th)", source="button")
    assert stage["cards"][0]["type"] == "counsellor_marks_input"
    score = await chat("180 out of 500")
    assert "36%" in score["answer"] and "final Class 12" in score["answer"]
    assert score.get("eligible") is not False
    await chat("BTech Electric Vehicles")
    await chat("What is 23EE301SC101?")
    rule = await chat("Eligibility criteria")
    assert "EEE" in rule["answer"] and "36%" not in rule["answer"]
    assert "final Class 12" in eligibility.guidance("Am I eligible?", {"percent": 36, "is_projected": True}, "btech_cse")


async def test_robotics_is_exploration_separate_from_confirmed_applicant(chat):
    await chat("My daughter is applying for MCA.")
    before = await chat.state()
    assert before["active_program"] == "mca"
    for q in ("ME (Robotics and Automation)", "B.Tech Mechanical Robotics and Automation course details", "Checking"):
        ans = await chat(q)
        assert "Mechanical" in ans["answer"]
    assert "Scholarship slabs" in ans["suggestions"]
    result = await chat("Scholarship slabs available for this programme?")
    assert "Mechanical" in result["answer"] and "MCA" not in result["answer"]
    assert "| 40% | 98% | 95% |" in result["answer"]
    assert (await chat.state())["active_program"] == "mca"
    assert result["sources"] and not result["cards"]
    await chat("Sports and fitness")
    assert (await chat.state())["study_focus"] == "campus"


async def test_slab_gate_keeps_course_after_phone(chat):
    await chat("ME (Robotics and Automation)", phone=False)
    gate = await chat("Scholarship slabs", source="button", phone=False)
    assert gate["cards"][0]["type"] == "contact_details_form"
    assert "40%" not in gate["answer"]
    assert "40%" not in (await chat("9876543210", phone=False))["answer"]       # the name is still missing
    result = await chat("Asha Verma", phone=False)
    assert "Mechanical" in result["answer"] and "40%" in result["answer"]


async def test_five_part_question_or_no_shortcut(chat):
    text = ("What is VLSI and what career opportunities are available?\n"
            "Does SRU offer ECE with Robotics and Automation?\nECE subjects?\n"
            "Available specializations in EEE?\nEEE vs renewable energy?")
    answer = await chat(text)
    for label in ("chip design", "Robotics", "signals", "Electric Vehicles", "solar"):
        assert label in answer["answer"]
    assert len(answer["sources"]) == 2
    assert chat.model.calls == 0 and not answer["cards"]
    for suffix in ["What about next year's fees?", "When do hostels open?", "Please call me"]:
        assert study_guidance.read(text + "\n" + suffix, {}, [], source="typed") is None


@pytest.mark.parametrize("q,words", [
    ("Sports and firness", ["gym", "400 m"]),
    ("BCA cloud computing", ["subject", "BCA"]),
    ("B.Tech ECE courses", ["VLSI", "Robotics"]),
    ("CSE AIML subjects", ["generative AI", "machine learning"]),
    ("M.Sc Agriculture branches", ["Agronomy", "Soil Science"]),
    ("BBA IBAP", ["3+2", "UMass Lowell"]),
    ("Part time PhD", ["NOC", "employed in a recognised"]),
    ("School of Design", ["Interior Design", "Fashion Design"]),
    ("CSE Cyber Security", ["secure coding", "digital forensics"]),
    ("What is quantum computing and AI? Is it available as a B.Tech programme?", ["Quantum AI", "B.Tech CSE"]),
])
async def test_catalogue_answers_have_evidence_and_next_steps(chat, q, words):
    result = await chat(q, phone=False)
    assert all(word in result["answer"] for word in words)
    assert result["sources"] and result["suggestions"]
    assert not result["cards"] and chat.model.calls == 0


def test_pg_overview_includes_every_group():
    for key in ("mtech", "msc"):
        answer = dialogue.program_overview(key, include_prices=False)
        assert all(s in answer for s in fees.specialisations(key))
        assert "₹" not in answer


async def test_existing_student_followups_do_not_ask_for_admission_details(chat):
    for question, required in [
        ("I am in B.Tech second year and have backlogs", "no active backlogs"),
        ("I haven't cleared my backlogs", "clear"),
        ("I will clear my backlogs next semester", "no active backlogs"),
        ("I cleared two but still have one active backlog", "no active backlogs"),
        ("I passed all subjects except one", "no active backlogs"),
        ("I have no active backlogs", "you meet"),
        ("Can I attend placements before clearing my backlogs?", "clear"),
        ("Can I attend internships?", "CSSP"),
        ("What about Microsoft?", "Microsoft"),
        ("Minimum CGPA?", "90% CRT"),
    ]:
        done = await chat(question, phone=False)
        assert required.casefold() in done["answer"].casefold(), (question, done["answer"])
        assert "Intermediate" not in done["answer"] and not done["cards"]
        assert done["suggestions"] and chat.model.calls == 0


async def test_explicit_callback_with_previous_question_bypasses_cooldown(chat):
    await chat("School of design", phone=False)
    gap = await chat("How many seats are available?", phone=False)
    assert gap["cards"][0]["type"] == "counsellor_update"
    reply = await chat("Call me back", phone=False)
    card = reply["cards"][0]
    assert card["requested"] and not card.get("callback_only")
    assert card["missing"] == ["name", "phone"]
    assert not (await memory.get_profile(chat.sid)).get("last_lead_id")


@pytest.mark.parametrize("question", [
    "Get a counsellor update", "Request a counselor update", "Can I get an update from a counsellor?",
])
async def test_typed_update_label_is_an_offer_not_a_saved_call(chat, question):
    done = await chat(question, phone=False)
    assert chat.model.calls == 0
    assert done["cards"][0]["type"] == "counsellor_update"
    assert done["cards"][0]["requested"] and done["cards"][0]["missing"] == ["name", "phone"]
    assert not any(t.get("is_action") for t in done.get("tools_used", []))


async def test_recruiter_followup_after_mechanical_preserves_scope(chat):
    await chat("Tell me about placements at SRU", phone=False)
    await chat("Mechanical branch", phone=False)
    details = await chat("Who are the recruiters?", phone=False)
    assert "Hyundai Mobis" in details["answer"] and "29+" in details["answer"]
    assert not details["cards"] and chat.model.calls == 0
    assert "150+" in (await chat("How many recruiters?", phone=False))["answer"]


@pytest.mark.parametrize("button", ["B.Tech CSE eligibility", "Check B.Des eligibility",
                                     "Calculate my scholarship for B.Tech Mechanical", "B.Sc Agriculture fees"])
async def test_saved_interim_marks_never_become_a_final_rejection_on_a_later_button(chat, button):
    await memory.update_profile(chat.sid, percent=40, raw_marks=200, max_marks=500,
                                academic_stage="1st_year", is_projected=True)
    await chat("Tell me about placements at SRU")
    answer = await chat(button, source="button")
    assert "interim" in answer["answer"] and "final Class 12" in answer["answer"]
    assert "do not currently meet" not in answer["answer"] and "₹" not in answer["answer"]
    assert answer.get("eligible") is not False
    assert "Change my academic details" in answer["suggestions"]


def test_final_score_and_postgraduate_marks_still_have_distinct_thresholds():
    from app.sru_agent import fee_journey
    final = fee_journey.not_eligible({"program": "btech_cse"}, {"percent": 40, "is_projected": False})
    assert final["state"]["blocked"] == "btech_cse" and "interim" not in final["text"]
    assert fee_journey.not_eligible({"program": "mca"},
                                    {"percent": 40, "is_projected": True, "degree_percent": 80}) is None


@pytest.mark.parametrize("button,expected", [
    ("Explore other programmes", "level"), ("Hostel rules", "roll call"), ("Campus directions", "Google Maps"),
    ("University bus routes", "Warangal"), ("M.Tech tuition", "₹1,00,000"), ("BBA branches", "Finance"),
    ("BA courses", "hasn’t confirmed"), ("Non-AC hostel fees", "Non-AC"), ("AC hostel fees", "AC"),
])
async def test_direct_menu_options_resolve_without_model(chat, button, expected):
    result = await chat(button, source="button")
    assert expected in result["answer"] and chat.model.calls == 0
    if button == "AC hostel fees":
        assert "Non-AC" not in result["answer"]
    if button == "BA courses":
        assert result["cards"][0]["type"] == "counsellor_update"


@pytest.mark.parametrize("button", ["AC hostel fees", "Non-AC hostel fees", "M.Tech tuition"])
async def test_price_button_checks_consent_before_returning_amount(chat, button):
    result = await chat(button, source="button", phone=False)
    assert "₹" not in result["answer"] and result["cards"][0]["type"] == "contact_details_form"


async def test_successful_video_and_route_choices_dont_request_a_callback(chat):
    routes = await chat("University bus routes", source="button", phone=False)
    assert "Warangal" in routes["answer"] and not routes["cards"]
    videos = await chat("Show hostel videos", source="button", phone=False)
    assert [c["type"] for c in videos["cards"]] == ["video_recommendations"]
    assert videos["cards"][0]["videos"] and "hostel" in videos["answer"]
    assert chat.model.calls == 0


async def test_training_attendance_uses_crt_policy_not_course_attendance(chat):
    for text in ("How much attendance is required in placement training?", "CRT attendance"):
        done = await chat(text, phone=False)
        assert "90%" in done["answer"] and "75%" not in done["answer"] and not done["cards"]
    missed = await chat("What happens if I miss a mock interview due to illness?", phone=False)
    assert "CSSP" in missed["answer"] and "approval" in missed["answer"]
    assert chat.model.calls == 0


async def test_pending_update_has_specific_consent_form_and_no_model_action(chat):
    info = await chat("How can I get a counselor update if the semester dates are pending?", phone=False)
    assert "optional" in info["answer"] and not info["cards"][0].get("requested")
    assert not info.get("tools_used")
    done = await chat("Please request a counselor update if the semester dates are pending.", phone=False)
    assert [c["type"] for c in done["cards"]] == ["counsellor_update"]
    assert not done["cards"][0].get("callback_only") and done["cards"][0]["requested"]
    assert "semester dates" in (await chat.state())["update_offer"]["question"]
    assert chat.model.calls == 0 and not done.get("tools_used")
    process = await chat("I only want to understand the callback process. What does it involve?", phone=False)
    assert "optional" in process["answer"] and not process["cards"] and chat.model.calls == 0
