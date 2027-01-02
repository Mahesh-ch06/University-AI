"""Public widget journeys with the real contact guard on and a declining test model."""
import uuid

import pytest

from app.services import app_settings
from app.sru_agent import agent, campus_guide, config, fees, placements
from tests.journeys import answers_the_name_question
from tests.test_v417_model_first import Recorder, _text


@pytest.fixture
def chat(monkeypatch):
    app_settings.set_for_tests(ai_answers=False, suggestion_chips="next_steps", fee_questions="evaluate_first")
    monkeypatch.setattr(config, "AGENT_UNDERSTANDING", False)
    sid = uuid.uuid4().hex

    async def turn(message, source="typed"):
        model = Recorder([_text("Official university records do not specify this. Please contact the Admissions Office.")] * 3)
        events = [e async for e in agent.run_agent(message, sid, "widget", client=model, source=source,
                                                    require_contact_details=True)]
        done = events[-1]
        assert done["type"] == "done"
        assert "".join(e["delta"] for e in events if e["type"] == "token") == done["answer"]
        assert not any(t.get("is_action") for t in done.get("tools_used", []))
        await answers_the_name_question(done, sid)
        return done

    return turn


def card_types(done):
    return {c["type"] for c in done.get("cards", [])}


@pytest.mark.parametrize("key", list(fees.load_data()["programs"]))
@pytest.mark.parametrize("source", ["typed", "button"])
async def test_all_anonymous_catalogue_selections(chat, key, source):
    level = fees.program_level(key)
    await chat("Explore programs offered at SR University", "button")
    index = await chat("Undergraduate (UG)" if level == "ug" else "Postgraduate (PG)", "button")
    menu = next(c for c in index["cards"] if c["type"] == "programme_catalogue")
    label = next(p["message"] for g in menu["groups"] for p in g["programs"] if p["key"] == key)
    pick = await chat(label, source)
    assert fees.clean_program_name(key) in pick["answer"]
    assert "Eligibility" in pick["answer"] and "₹" not in pick["answer"]
    years = fees.load_data()["programs"][key].get("duration_years")
    if years:
        assert f"{years} years" in pick["answer"]
    else:
        assert "Duration" not in pick["answer"]
    assert "contact_details_form" not in card_types(pick)
    assert "Fees" in pick["suggestions"]
    price = await chat("Fees", "button")
    assert "contact_details_form" in card_types(price) and "₹" not in price["answer"]


@pytest.mark.parametrize("choice", ["ECE", "button", "yes"])
async def test_select_branch_and_keep_it_for_the_next_tap(chat, choice):
    menu = await chat("Tell me about placements at SRU", "button")
    assert "Explore by branch" in menu["suggestions"]
    assert not any("ECE" in label for label in menu["suggestions"])
    menu = await chat("Explore by branch", "button")
    if choice == "yes":
        menu = await chat("Yes")
        assert "₹" not in menu["answer"]
    pick = next(label for label in menu["suggestions"] if "ECE" in label)
    answer = await chat("ECE") if choice == "ECE" else await chat(pick, "button")
    assert "₹5 LPA" in answer["answer"] and "₹6" not in answer["answer"]
    assert "Internships" in answer["suggestions"]
    assert "115 internships" in (await chat("Internships", "button"))["answer"]
    gap = await chat("I only want the median and the number of ECE students placed. Please keep it short.")
    assert "median" in gap["answer"] and "distinct" in gap["answer"] and "ECE" in gap["answer"]
    assert "₹" not in gap["answer"] and "1,300" not in gap["answer"]
    assert "counsellor_update" in card_types(gap)


async def test_refusing_phone_keeps_public_questions_open(chat):
    await chat("How much is the fee for ECE?")
    skip = await chat("I won’t give my number")
    assert "can’t be skipped" in skip["answer"] and "₹" not in skip["answer"]
    nxt = await chat("Tell me about placements at SRU", "button")
    assert "contact_details_form" not in card_types(nxt)


async def test_meal_times_and_hostel_limits(chat):
    await chat("Hostel infrastructure")
    assert "7:00 PM" in (await chat("Hot water timings?"))["answer"]
    laundry = await chat("What about laundry? Is it free and how many clothes per week?")
    assert "in-house laundry" in laundry["answer"] and "each week" in laundry["answer"]
    assert "handbook" not in laundry["answer"].lower() and not card_types(laundry)
    assert "8:30 PM" in (await chat("Hostel in-time rules", "button"))["answer"]
    dinner = await chat("What time is dinner?")
    assert "7:30 PM" in dinner["answer"] and "Lunch" not in dinner["answer"]
    meals = await chat("What about breakfast and lunch?")
    assert "7:30 AM" in meals["answer"] and "2:00 PM" in meals["answer"] and "Dinner" not in meals["answer"]


def test_no_false_shortcuts_or_shared_mutation():
    assert not campus_guide.hostel_detail("When is dinner on holidays?", True)
    assert not campus_guide.hostel_detail("What time is dinner?", False)
    assert not campus_guide.hostel_detail("Hostel fees and meal timings", True)
    for q in ("Median salary and hostel costs?", "How many placed at TCS?", "How many students enrolled?"):
        assert not placements.selection(q, {"active_topic": "placements"}, [])
    a = campus_guide.read("Hostel WiFi", {}, mixed_fees=False)
    b = campus_guide.read("Hostel study rooms", {}, mixed_fees=False)
    assert "Wi-Fi" in a.card["groups"][a.card["initial"]]["items"][0]["title"]
    assert "Study Areas" in b.card["groups"][b.card["initial"]]["items"][0]["title"]
    assert campus_guide.hostel_groups()[0]["items"][0]["title"] == "Room options"


@pytest.mark.parametrize("refusal", ["Skip", "No thanks", "I won’t give my number"])
async def test_concession_button_is_a_request_not_a_name(chat, refusal):
    assert "contact_details_form" in card_types(await chat("Special consideration", "button"))
    refused = await chat(refusal)
    assert "can’t be skipped" in refused["answer"] and "contact_details_form" in card_types(refused)


@pytest.mark.parametrize("question,fragments", [
    ("What courses are there?", ["21 undergraduate", "5 postgraduate"]),
    ("I studied BiPC. Can I do CSE?", ["Maths", "MPC"]),
    ("What is IEP?", ["International Engineering Programme", "partner", "USA"]),
    ("Tell me about agriculture", ["Agriculture", "Eligibility"]),
    ("No thanks, I don’t want a callback.", ["without requesting a call"]),
    ("I don’t know which course to take", ["subjects", "work"]),
    ("I want to join", ["Class 12", "degree"]),
])
async def test_public_guidance_if_the_model_just_refers_the_student_elsewhere(chat, question, fragments):
    done = await chat(question)
    assert all(part in done["answer"] for part in fragments)
    assert "contact_details_form" not in card_types(done)
    assert "₹" not in done["answer"]


def test_fallback_respects_the_current_goal_and_keeps_public_rules_separate():
    from app.sru_agent import admission_answers

    def recover(question, topic, programme):
        state = {"active_topic": topic, "active_program": programme}
        return admission_answers.fallback(question, {}, state, None, None)

    assert "hostel charges" in recover("No hostel, day scholar", "fee", "btech_ece")
    assert "ECE" in recover("Actually he wants ECE", "fee", "btech_ece")
    assert "graduation percentage" in recover("What if his EAPCET rank is 1500?", "about", "mba")
    assert "graduation percentage" not in recover("What if his EAPCET rank is 1500?", "about", "btech_cse")
    assert "Do you mean" in recover("What about the average?", "campus_visit", None)
    assert not recover("What is IEP and how much is the visa?", "programs", None)
