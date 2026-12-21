"""Conversation-level regression cases for shared delivery and voluntary fee follow-ups."""
import pytest

from app.sru_agent import companion, fees, memory, merit
from tests.test_applicant_context import chat  # noqa: F401


QUESTION = "I got 92% in CBSE. What scholarship can I get for B.Tech CSE?"


async def _identify(chat):
    await memory.update_profile(chat.sid, name="Mahesh Kumar", phone="9876543210", welcome_actions_shown=True)


@pytest.mark.parametrize("reply,source", [
    ("Yes, please", "typed"), (merit.FEE_CHIP, "button"), ("How much do I pay after the scholarship?", "typed"),
])
async def test_merit_to_first_year_is_optional_and_grounded(chat, reply, source):
    await _identify(chat)
    initial = await chat(QUESTION)
    award = fees.scholarship_for("btech_cse", percent=92, board="cbse")
    assert "Mahesh, with your **92%** CBSE" in initial["answer"]
    assert f"{award['percent']}% tuition scholarship" in initial["answer"]
    assert initial["suggestions"] == [merit.FEE_CHIP, "Not now"]
    assert not initial.get("cards")
    response = await chat(reply, source=source)
    expected = fees.calculate_fee("btech_cse", percent=92, board="cbse")["first_year_total_payable"]
    assert expected in response["answer"] and "Mahesh" not in response["answer"]
    assert response["cards"][0]["type"] == "fee_schedule"
    assert response["cards"][0]["data"]["payable_confirmed"] == expected
    assert not (await chat.state()).get("merit_step")
    assert chat.model.calls == 0
    history = await memory.get_history(chat.sid, "chat")
    assert history[-1]["text"] == response["answer"]


async def test_decline_has_no_side_effect_and_cannot_be_replayed(chat):
    await _identify(chat)
    await chat(QUESTION)
    reply = await chat("Not now", source="button")
    assert "ready" in reply["answer"] and not reply.get("cards")
    assert not (await chat.state()).get("merit_step")
    assert not (await chat.state()).get("fee_eval")
    later = await chat("Yes")
    assert not any(c["type"] == "fee_schedule" for c in later.get("cards", []))


async def test_merit_recall_after_a_public_detour(chat):
    await _identify(chat)
    await chat(QUESTION)
    await chat("What about placements?")
    hostel = await chat("What about hostel?")
    assert any(c["type"] == "campus_guide" and c["topic"] == "hostel" for c in hostel["cards"])
    again = await chat("How much scholarship will I get?")
    assert "92%" in again["answer"] and "B.Tech CSE" in again["answer"]
    assert "CBSE" in again["answer"]


@pytest.mark.parametrize("changes", [{"academic_stage": "studying"}, {"is_projected": True},
                                      {"degree_percent": 89}, {"jee_rank": 1200}, {"percent": None}])
def test_an_estimate_needs_a_confirmed_school_score(changes):
    profile = {"academic_stage": "completed", "board_key": "cbse", "percent": 92, **changes}
    assert not merit._usable_result(profile, {})


def test_offer_is_scoped_to_the_last_turn_and_applicant():
    step = {"kind": "first_year", "program": "btech_cse", "person": "self"}
    state = {"merit_step": step, "active_program": "btech_cse"}
    profile = {"academic_stage": "completed", "board_key": "cbse", "percent": 92}
    assert not merit.estimate("Yes", [{"role": "model", "text": "Show clubs?"}], profile, state, None)
    assert not merit._fee_followup(step, "Yes", profile, state, "daughter")
    assert not merit._fee_followup(step, "Yes", profile, {**state, "active_program": "btech_ece"}, "self")


def test_tone_keeps_names_private_and_limits_repetition():
    pr = {"name": "Mahesh Kumar"}
    history = [{"role": "model", "text": "Welcome, Mahesh!"}, {"role": "user", "text": "Courses?"},
               {"role": "model", "text": "Which subject interests you?"}]
    assert not companion.first_name(pr, history)
    assert not companion.first_name({**pr, "address_by_name": False}, [])
    assert not companion.first_name({"name": "9876543210"}, [])
    assert companion.first_name(pr, []) == "Mahesh"
    assert companion.shape("Great question! Mahesh, your form is ready. Any more questions?",
                           history, name="Mahesh") == "Your form is ready."


def test_optional_invitation_keeps_specific_questions_and_streamed_claims():
    fact = "Tuition is separate."
    invitation = "Would you like the hostel options?"
    text = fact + " " + invitation
    assert companion.shape(text, []) == fact + "\n\n" + invitation
    recent = [{"role": "model", "text": text}]
    assert companion.shape(text, recent) == fact
    assert companion.shape(text, recent, shown=text[:26]) == text
    assert companion.shape(fact + " Which branch are you interested in?", [], program="btech_cse") == fact
    assert companion.shape(fact + " Which board are you from?", [], board_known=True) == fact
    assert companion.shape("Which board are you from?", [], board_known=True) == "Which board are you from?"
    assert companion.shape("Would you like ₹500 off?", []) == "Would you like ₹500 off?"


@pytest.mark.parametrize("turn", ["ఇది మీ అంచనా.", "Aapke marks ke hisaab se.", "کیا آپ مزید جاننا چاہیں گے؟"])
def test_native_and_roman_text_are_preserved(turn):
    assert companion.shape(turn, [], english=False) == turn


async def test_course_menu_placement_button_answers_for_that_course(chat):
    await _identify(chat)
    for question in ("Explore programs offered at SR University", "B.Tech", "B.Tech CSE"):
        await chat(question, source="button")
    calls = chat.model.calls
    result = await chat("Placements", source="button")
    assert all(word in result["answer"] for word in (
        "CSE", "Kencha Bhavana", "Amazon", "60+ recruiters", "₹51 LPA", "₹49.30 LPA", "Engineering average"))
    assert {"Internships", "Branch recruiters"} <= set(result["suggestions"])
    assert (await chat.state())["placement_program"] == "btech_cse"
    recruiters = await chat("Branch recruiters", source="button")
    assert "BNP Paribas" in recruiters["answer"] and "Placement training" in recruiters["suggestions"]
    assert chat.model.calls == calls


async def test_scholarship_button_explains_the_next_step_once(chat):
    await _identify(chat)
    result = await chat("Calculate my scholarship", source="button")
    assert "Mahesh, let’s check" in result["answer"] and "Before I give you" not in result["answer"]
    assert result["answer"].count("?") == 1 and result["cards"]
    assert not any("Continue my fee" in chip for chip in result["suggestions"])


def test_public_questions_with_incomplete_context():
    from app.sru_agent import admission_answers
    def ask(question, **state):
        return admission_answers.fallback(question, {}, state, None, None)
    assert "Which programme" in ask("What are the admission requirements?")
    assert "Which programme" not in ask("What are the admission requirements?", active_program="btech_cse")
    assert "PM-Vidyalaxmi" in ask("I need an education loan")
    assert "bus" in ask("What about the bus?")
    assert "deadline" in ask("Do I have to pay now?")
    assert "subjects" in ask("What happens next?", fee_intake={"waiting_for": "stream"})
    assert not ask("What happens next?", pending_action="campus_visit")


@pytest.mark.parametrize("message, wanted, omitted", [
    ("First year hostel curfew?", "8:30 PM", "9:30 PM"),
    ("What time should seniors be back in the hostel on weekends?", "9:30 PM", "9:00 PM"),
    ("Weekday dorm return time for senior students", "9:00 PM", "8:30 PM"),
    ("Hostel in-time", "8:30 PM", "10:00 PM"),
])
def test_residence_hours_are_specific_to_the_requested_group(message, wanted, omitted):
    from app.sru_agent import campus_guide
    answer = campus_guide.residence_hours(message)
    assert wanted in answer and omitted not in answer


@pytest.mark.parametrize("message", [
    "Do I need permission to return by midnight?", "Hostel curfew on exam days?", "Hostel curfew and late fines", "Hostel curfew rules?",
    "Hostel in-time and fee?", "What is the hostel visitor curfew?", "What is the in-time?", "Biometric roll call?",
])
def test_residence_hours_do_not_guess_exceptions(message):
    from app.sru_agent import campus_guide
    assert not campus_guide.residence_hours(message)


async def test_a_temporary_provider_failure_can_still_return_verified_hours(monkeypatch):
    import uuid
    from app.sru_agent import agent, campus_guide
    from tests.test_v417_model_first import RateLimited, Recorder, _text

    async def no_sleep(delay):
        pass

    monkeypatch.setattr(agent.asyncio, "sleep", no_sleep)
    for client in (RateLimited(), Recorder([_text("Official university records do not specify this. Please contact the Admissions Office.")])):
        sid = uuid.uuid4().hex
        events = [e async for e in agent.run_agent("What is the hostel curfew for freshers?", sid, "times",
                                                    client=client, source="typed", require_contact_details=True)]
        done = events[-1]
        assert done["type"] == "done" and "8:30 PM" in done["answer"] and "9:00 PM" not in done["answer"]
        assert (await memory.get_history(sid, "times"))[-1]["text"] == done["answer"]
        assert "".join(e["delta"] for e in events if e["type"] == "token") == done["answer"]
        assert any(source["document_id"] == campus_guide._HOSTEL for source in done["sources"])
        assert not done.get("cards") and not done.get("tools_used")


def test_short_cohort_reply_requires_a_timetable_context():
    from app.sru_agent import campus_guide
    def after(question):
        history = [{"role": "user", "text": question}, {"role": "model", "text": "First-year information."}]
        return campus_guide.hostel_detail("And seniors on weekdays?", True, history)
    assert "9:00 PM" in after("What is the hostel in-time for freshers?")
    assert not after("What is the hostel fee?")
