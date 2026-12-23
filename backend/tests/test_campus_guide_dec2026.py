"""Source selection, applicant isolation, strict fee access and the public guide payload."""
import re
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
    """Fee amounts are private. The internship stipends on the recruiters card are public (docs/116, GATE-06)."""
    from app.sru_agent import config, details_forms
    monkeypatch.setattr(config, "FEE_CONTACT_POLICY", "strict")
    for message in ("hostel facilities and fees", "top recruiters and tuition fees"):
        events = [e async for e in agent.run_agent(message, uuid.uuid4().hex, "gate", client=Recorder(),
                                                   source="typed", require_contact_details=True)]
        assert not details_forms.priced_payload(events)
        assert set(re.findall(r"₹[^'\"]*", str(events))) <= {"₹1.25L / month", "₹1.10L / month", "₹0.80L / month"}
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


@pytest.mark.parametrize("source", ["typed", "button"])
@pytest.mark.parametrize("question,initial", [
    ("Which companies visit campus for recruitment?", 0), ("Which firms come to campus?", 0),
    ("Who pays the most?", 0), ("Who hires the most?", 1), ("As per Selections", 1),
])
async def test_recruiters_do_not_trigger_a_personal_visit(question, initial, source):
    model = Recorder([_text("The two lists rank employers on different measures.")])
    events = [e async for e in agent.run_agent(question, uuid.uuid4().hex, "recruiters", client=model,
                                                source=source, require_contact_details=True)]
    guide, = events[-1]["cards"]
    assert guide["type"] == "campus_guide" and guide["topic"] == "placements"
    assert "campus_visit" not in guide and guide["initial"] == initial
    assert [g["label"] for g in guide["groups"]] == ["Top Packages", "As per Selections"]


@pytest.mark.parametrize("source", ["typed", "button"])
async def test_visitors_can_switch_directly_to_recruiters_then_hostel(source):
    from app.sru_agent import config
    sid = uuid.uuid4().hex
    model = Recorder([_text("Admissions can help you choose a day to visit.") for _ in range(3)])
    for message, expected in (("Plan a campus visit", "visit"), ("Top recruiters", "placements"),
                              ("Hostel infrastructure", "hostel")):
        events = [e async for e in agent.run_agent(message, sid, "trip", client=model, source=source,
                                                   require_contact_details=True)]
        response = events[-1]
        assert not any(t.get("is_action") for t in response.get("tools_used", []))
        card, = response["cards"]
        if expected == "visit":
            details = card["data"]["campus_visit"] if "data" in card else card
            assert details["phone"] == config.CAMPUS_VISIT_PHONE and details["visit_page"] == config.CAMPUS_VISIT_URL
            assert "mobile number" not in response["answer"].lower()
        else:
            assert card["type"] == "campus_guide" and card["topic"] == expected
            assert not (await memory.get_conversation_state(sid, "trip")).get("pending_action")


def test_mixed_visit_has_its_own_contacts_and_hostel_visiting_rules_stay_separate():
    guide = campus_guide.for_chat("Show top recruiters and plan a campus visit", {}, typed=True, mixed_fees=False)
    assert guide.topic == "placements" and guide.card["campus_visit"]["whatsapp"].startswith("https://wa.me/")
    assert "recruiters.json" in guide.passage and "12_strengths" in guide.passage
    for text in ["Can parents visit the hostel?", "Can I visit your website?", "Virtual tour",
                 "How many companies visited in 2026?", "How many firms visit campus?"]:
        assert campus_guide.for_chat(text, {}, typed=True, mixed_fees=False) is None


@pytest.mark.parametrize("message", [
    "Which companies recruit from ECE?", "Did Google hire?", "Top recruiters in 2025",
    "Recruiters for analytics", "How many companies visited?", "Which companies did not hire?",
    "Which companies guarantee jobs?", "Which companies offer internships?",
])
def test_scoped_questions_need_more_than_a_university_directory(message):
    assert campus_guide.read(message, {"active_topic": "placements"}) is None


def test_room_guide_uses_current_inventory_without_prices():
    guide = campus_guide.read("Hostel infrastructure", {})
    for key, price in fees.hostel_per_year().items():
        assert fees.HOSTEL_LABELS[key] in guide.passage and fees.HOSTEL_LABELS[key] in str(guide.card)
        assert fees.inr(price) not in guide.passage + str(guide.card)
    assert "separate hostel blocks" in guide.passage


def test_employers_visiting_are_not_an_invitation_to_travel():
    for msg in ("Can you tell me which companies visit campus?", "I want to know which companies visit SRU"):
        guide = campus_guide.for_chat(msg, {}, typed=True, mixed_fees=False)
        assert guide.topic == "placements" and "campus_visit" not in guide.card


async def test_overall_average_uses_current_facts_without_asking_the_model():
    model = Recorder([_text("SRU's website lists 6.5 LPA. The engineering presentation reports 6 LPA.")])
    events = [e async for e in agent.run_agent("What is the average package?", uuid.uuid4().hex, "averages",
                                                client=model, source="typed", require_contact_details=True)]
    assert not model.prompts
    assert "**₹8–8.5 LPA**" in events[-1]["answer"]
    assert "₹8–8.5 LPA" in campus_guide.average_evidence("Average salary entha?", None)
    assert not any(c["type"] == "campus_guide" for c in events[-1]["cards"])
    assert campus_guide.average_evidence("And the average?", "placements")
    for msg in ("What is the average hostel fee?", "Average package at Microsoft?", "Average ECE salary?"):
        assert not campus_guide.average_evidence(msg, "placements")


@pytest.mark.parametrize("prompt, public", [
    ("Book a campus visit for me", False), ("Please arrange a campus visit for us", True),
    ("How can I schedule a campus visit?", True), ("I would like to plan my campus visit", False),
])
async def test_typed_visit_arrangements_do_not_attempt_callbacks(prompt, public):
    sid = uuid.uuid4().hex
    model = Recorder([])
    if public:
        await memory.update_profile(sid, name="Test Visitor", phone="9000000001")
    events = [e async for e in agent.run_agent(prompt, sid, "booking", client=model, source="typed",
                                               require_contact_details=public)]
    done = events[-1]
    assert "can’t reserve" in done["answer"] and "admissions" in done["answer"]
    assert done["cards"][0]["type"] == "campus_visit_contact"
    assert not done["tools_used"] and not model.requests
    assert not (await memory.get_conversation_state(sid, "booking")).get("pending_action")


@pytest.mark.parametrize("prompt", [
    "Book a campus visit on Monday", "Book a campus visit and call me", "Can I bring my parents?",
    "Don't book a campus visit", "Plan a campus visit and show hostel rooms", "Plan a campus visit 9000000001",
])
def test_detailed_or_negated_visit_enquiries_keep_their_own_routes(prompt):
    assert not campus_guide.visit_arrangement(prompt)
