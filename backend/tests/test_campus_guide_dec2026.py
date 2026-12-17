"""Source selection, applicant isolation, strict fee access and the public guide payload."""
import uuid

import pytest

from app.sru_agent import agent, campus_guide, fees, fee_journey, memory
from .test_v417_model_first import Recorder, _text


@pytest.mark.parametrize("question", [
    "Which companies recruit at SRU?", "Top packages", "top recruiters and packages",
    "campus hiring companies", "प्लेसमेंट में कौन सी कंपनियां आती हैं?", "ప్లేస్‌మెంట్స్ లో ఏ కంపెనీలు వస్తాయి?",
])
def test_directory_has_two_distinct_rankings(question):
    guide = campus_guide.read(question, {})
    assert guide.topic == "placements"
    packages, selections = guide.card["groups"]
    assert packages["items"] == ["Microsoft", "Amazon", "ServiceNow", "Salesforce", "PayPal",
                                 "JP MorganChase", "Flipkart Neev", "Infosys", "TCS", "BNP Paribas"]
    assert selections["items"] == ["Accenture", "Cognizant", "CapGemini", "TCS", "Virtusa", "Infosys",
                                   "BNP Paribas", "RealPage"]
    assert "Brakes India" not in guide.passage and "254" not in guide.passage


@pytest.mark.parametrize("question", [
    "Hostel infrastructure", "hostel lo facilities enti?", "hostel rooms and study area",
    "హాస్టల్ సౌకర్యాలు ఎలా ఉంటాయి?", "हॉस्टल में क्या सुविधाएं हैं?", "hostel laundry and water",
])
def test_room_evidence_is_from_the_hostel_handbook(question):
    guide = campus_guide.read(question, {"active_topic": "placements"})
    assert guide.topic == "hostel" and "04_hostels" in guide.passage
    assert all(word in guide.passage for word in ("wardrobe", "biometric", "laundry", "RO-purified", "mattress"))
    assert "Microsoft" not in str(guide.card) and "₹" not in str(guide.card)
    assert [len(group["items"]) for group in guide.card["groups"]] == [4, 4, 2]


@pytest.mark.parametrize("question", [
    "sports facilities", "classroom facilities", "is the gym inside the girls hostel?",
    "hostel fees", "show me hostel videos", "my hostel selection", "what GPA is required for campus recruitment?",
    "when can parents visit the hostel?", "highest package in 2026", "compare CSE and ECE",
])
def test_a_different_subject_or_precise_question_does_not_get_a_generic_directory(question):
    assert campus_guide.read(question, {"active_topic": "hostel"}) is None


@pytest.mark.asyncio
async def test_generated_followups_keep_categories_separate_and_take_the_students_new_topic():
    sid = uuid.uuid4().hex
    model = Recorder([_text("Microsoft and Amazon lead the top packages list."),
                      _text("Accenture and Cognizant lead by selections."),
                      _text("Each student has a bed, mattress, desk and wardrobe.")])
    done = []
    for q in ("Top packages", "And by selections?", "What is the hostel infrastructure like?"):
        events = [e async for e in agent.run_agent(q, sid, "focus", client=model, source="typed",
                                                   require_contact_details=True)]
        assert events[-1]["type"] == "done"
        done.append(events[-1])
    assert len(model.requests) == 3
    assert "Flipkart Neev" in model.prompts[0] and "RealPage" in model.prompts[1]
    assert "wardrobe" in model.prompts[2] and "RealPage" not in model.prompts[2]
    assert "Microsoft" in done[0]["answer"] and "Accenture" in done[1]["answer"]
    cards = [next(c for c in item["cards"] if c["type"] == "campus_guide") for item in done]
    assert [c["initial"] for c in cards] == [0, 1, 0]
    assert not cards[1].get("poster") and not cards[2].get("poster")
    assert cards[2]["topic"] == "hostel"


@pytest.mark.asyncio
async def test_mixed_questions_always_keep_amounts_private(monkeypatch):
    from app.sru_agent import config
    monkeypatch.setattr(config, "FEE_CONTACT_POLICY", "strict")
    for message in ("hostel facilities and fees", "top recruiters and tuition fees"):
        events = [e async for e in agent.run_agent(message, uuid.uuid4().hex, "gate", client=Recorder(),
                                                   source="typed", require_contact_details=True)]
        assert "₹" not in str(events)
        assert {"campus_guide", "contact_details_form"} <= {c["type"] for c in events[-1]["cards"]}


@pytest.mark.parametrize("branch", ["CSE", "ECE"])
@pytest.mark.parametrize("name", ["AI & ML", "AI/ML", "AML", "AIML", "Artificial Intelligence and Machine Learning"])
def test_specialisation_is_preserved_across_the_fee_journey(branch, name):
    text = f"B.Tech {branch} with {name}"
    key = "btech_" + branch.lower()
    assert fees.find_program(text) == key
    assert fees.named_specialisation(key, text) == "AIML"
    st = {}
    fee_journey._set_program(st, key, text)
    fee_journey._set_program(st, key, "what about hostel?")
    assert branch in st["program_label"] and "Machine Learning" in st["program_label"]
    base, chosen = fees.calculate_fee(key), fees.calculate_fee(text)
    assert chosen["program_key"] == key and branch in chosen["program"]
    assert base["first_year_total_payable"] == chosen["first_year_total_payable"]
    assert bool(chosen["specialization_fee_per_year"]) == (key in fees.load_data()["schedule"]["specialization_fee_programs"])


@pytest.mark.asyncio
async def test_contextual_aml_resolves_only_for_the_current_applicant():
    sid = uuid.uuid4().hex
    await memory.update_conversation_state(sid, "switch", active_program="btech_ece")
    model = Recorder([_text("Your chosen programme is B.Tech ECE with AI and ML.")])
    events = [e async for e in agent.run_agent("I chose AML", sid, "switch", client=model, source="typed")]
    state = await memory.get_conversation_state(sid, "switch")
    assert events[-1]["type"] == "done"
    assert state["active_program"] == "btech_ece" and state["active_spec"]["name"] == "AIML"
    child = [e async for e in agent.run_agent("My daughter wants AIML", sid, "switch", client=model, source="typed")]
    assert any("CSE" in x for x in child[-1]["suggestions"])
    assert any("ECE" in x for x in child[-1]["suggestions"])


def test_all_programmes_and_room_totals_match_their_semesters():
    programs = fees.load_data()["programs"]
    assert len(programs) >= 26
    for key in programs:
        for room in ("none", *fees.hostel_per_year()):
            quote = fees.calculate_fee(key, hostel=room)
            assert quote["status"] == "ok" and quote["program_key"] == key
            semesters = [quote[f"semester_{i}"]["total"] for i in (1, 2)]
            assert sum(int(x.replace("₹", "").replace(",", "")) for x in semesters) == int(
                quote["first_year_total_payable"].replace("₹", "").replace(",", ""))
