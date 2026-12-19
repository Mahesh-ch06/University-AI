"""Programme availability from the 2027-28 fee card (13 Dec 2026, owner): "if we have it, it should mention we have
it. Like someone asked, we have agriculture. It said that no ... without, it should not give like that." and
"look into the new programs and delete all the previous"."""
import pytest

from app.sru_agent import fees, programme_catalogue as pc, quick_facts


# ----------------------------------------------------------------- on the card: "yes"
@pytest.mark.parametrize("question, named", [
    ("do you have agriculture", "B.Sc. (Hons.) Agriculture (ICAR-accredited)"),
    ("Is agriculture available at SRU?", "B.Sc. (Hons.) Agriculture"),
    ("Bsc agreeculter unda?", "B.Sc. (Hons.) Agriculture"),
    ("do you have mba", "MBA"),
    ("does sru offer bba", "BBA"),
    ("do you have bca", "BCA"),
    ("do you have b.com", "B.Com"),
    ("do you have b.des", "B.Des"),
    ("do you have mca", "MCA"),
    ("do you have biotech", "B.Tech Biotechnology with AI"),
    ("is food technology available", "B.Tech Food Technology"),
    ("do you have ai and robotics", "B.Tech in AI and Robotics"),
    ("do you have applied chemistry", "B.Tech Applied Chemistry with AI, Nanorobotics & Drug Discovery"),
    ("do you have engineering physics", "B.Tech Engineering Physics with AI, Robotics & Space"),
    ("is there iep", "International Engineering"),
    ("do you have bsc physics", "B.Sc. Physics"),
    ("do you have bsc chemistry", "B.Sc. Chemistry"),
    ("do you have b.sc maths", "Mathematics and AI"),
    ("do you have mba agri business", "MBA in Agri Business Management"),
    ("do you have msc computer science", "M.Sc. (Computer Science)"),
])
def test_a_programme_on_the_card_is_answered_yes(question, named):
    got = quick_facts.answer(question)
    assert got and got.text.startswith("Yes"), question
    assert named in got.text, (question, got.text)
    assert "isn't" not in got.text and "not offered" not in got.text.lower()


@pytest.mark.parametrize("question, spec, where", [
    ("do you have electric vehicles course", "Electric Vehicles", "B.Tech Electrical and Electronics Engineering"),
    ("is there m.tech vlsi", "VLSI", "M.Tech ECE"),
    ("do you have horticulture", "Horticulture", "M.Sc. Agriculture"),
    ("do you have quantum ai", "Quantum AI", "B.Tech CSE"),
    ("do you have cyber security", "Cyber Security", "B.Tech CSE"),
])
def test_a_card_specialisation_is_answered_yes_with_its_programme(question, spec, where):
    got = quick_facts.answer(question)
    assert got and got.text.startswith("Yes") and spec in got.text and where in got.text, got and got.text


def test_a_specialisation_listed_under_several_programmes_names_all_of_them():
    got = quick_facts.answer("do you have data science")
    assert got and "B.Tech CSE" in got.text and "M.Tech CSE" in got.text
    got = quick_facts.answer("do you have aiml")
    assert got and all(n in got.text for n in ("B.Tech CSE", "B.Tech ECE", "M.Tech CSE"))
    got = quick_facts.answer("do you have robotics")
    assert got and "B.Tech in AI and Robotics" in got.text and "Robotics and Automation" in got.text


def test_a_degree_alone_lists_every_card_programme_of_that_degree():
    got = quick_facts.answer("do you have btech")
    progs = fees.load_data()["programs"]
    assert got and got.text.startswith("Yes")
    for key in (k for k in progs if k.startswith("btech_") and k not in ("btech_engg_physics", "btech_iep")):
        assert fees.short_name(key).split(" (")[0] in got.text or progs[key]["name"] in got.text, key
    assert "Engineering Physics" in got.text and "Applied Chemistry" in got.text
    got = quick_facts.answer("do you have bsc")
    assert got and "B.Sc. Physics" in got.text and "Agriculture" in got.text


def test_the_electric_vehicles_course_is_not_the_campus_vehicle_rule():
    assert "Bikes" not in (quick_facts.answer("do you have electric vehicles course") or quick_facts.QuickAnswer("")).text
    assert quick_facts.answer("electric vehicles fees") is None or "Bikes" not in quick_facts.answer("electric vehicles fees").text
    got = quick_facts.answer("can i bring my bike")
    assert got and "Bikes" in got.text                                # the rule still answers vehicle questions


# ----------------------------------------------------------------- not on the card: said plainly, with alternatives
@pytest.mark.parametrize("question, label", [
    ("do you have M.Sc Physics?", "M.Sc Physics"),
    ("do you have msc chemistry", "M.Sc Chemistry"),
    ("do you have btech it", "Information Technology"),
    ("do you have mtech structural", "M.Tech Structural"),
    ("do you have mba healthcare", "MBA Healthcare"),
    ("do you have bsc biotechnology", "B.Sc Biotechnology"),
    ("do you have aeronautical engineering", "Aeronautical"),
    ("do you have ma english", "MA English"),
    ("do you offer m.com", "M.Com"),
    ("do you have cloud computing", "Cloud Computing"),
    ("do you have b.tech cse with ai and precision agriculture", "Precision Agriculture"),
    ("do you have mechatronics", "Mechatronics"),
    ("do you have pharmacy", "Pharmacy"),
    ("do you offer mbbs", "MBBS"),
])
def test_a_programme_not_on_the_card_is_said_plainly_with_card_alternatives(question, label):
    got = quick_facts.answer(question)
    assert got and label in got.text, (question, got and got.text)
    assert "2027-28" in got.text and not got.text.startswith("Yes")
    assert "can’t confirm whether SR University offers" in got.text and "fee card" not in got.text


def test_m_sc_physics_points_to_the_card_m_sc_programmes_only():
    got = quick_facts.answer("do you have M.Sc Physics?")
    assert "M.Sc. (Computer Science)" in got.text and "M.Sc. Agriculture" in got.text
    assert "SRU offers M.Sc Physics" not in got.text


def test_a_branch_with_a_specialisation_it_does_not_list_is_corrected():
    got = quick_facts.answer("do you have EEE robotics")
    assert got and "doesn't list" in got.text and "Robotics and Automation" in got.text
    assert "B.Tech Mechanical" in got.text and "Electric Vehicles" in got.text


def test_bdes_specialisations_printed_on_the_card_are_confirmed():
    # the card prints "B.Des. (Design) Interior Design, Fashion Design" (12 Dec 2026)
    for question in ("do you have fashion design", "is interior design available"):
        got = quick_facts.answer(question)
        assert got and got.text.startswith("Yes") and "B.Des" in got.text, question


def test_a_name_the_card_does_not_print_is_not_confirmed():
    got = quick_facts.answer("do you have bba fintech")
    assert got and "BBA" in got.text and "can’t confirm whether" in got.text and "833 100 3030" in got.text
    assert not got.text.startswith("Yes")


@pytest.mark.parametrize("question", [
    "is there a pharmacy on campus", "is there a robotics club", "do you have music club", "any law against ragging?",
    "do you have iot lab", "is medicine available in hostel",
])
def test_facilities_clubs_and_rules_are_not_programme_answers(question):
    got = quick_facts.answer(question)
    assert got is None or "fee card" not in got.text, (question, got and got.text)


@pytest.mark.parametrize("question", [
    "agriculture fees?", "which agriculture courses do you have", "is agriculture available for bipc students",
    "what is the cutoff for cse",
])
def test_a_question_asking_more_than_availability_is_not_a_bare_yes(question):
    got = quick_facts.answer(question)
    assert got is None or not got.text.startswith("Yes, SR University offers"), (question, got and got.text)


# ----------------------------------------------------------------- the model's notes
def test_the_model_is_told_when_a_programme_is_not_on_the_card():
    note = pc.model_note("M.Sc Physics fees and eligibility?")
    assert note and "M.Sc Physics is NOT on SR University's fee card" in note and "never say SRU offers it" in note
    assert pc.model_note("B.Sc Agriculture fees?") is None


def test_every_alternative_is_a_card_programme():
    progs = fees.load_data()["programs"]
    for _pattern, hit in pc._NOT_ON_CARD:
        for alt in hit.alternatives:
            assert pc.real_key(alt) in progs, (hit.label, alt)
            assert pc.display_name(alt)


def test_old_programmes_are_gone_from_the_canned_texts_and_cards():
    from app.services import card_service
    from app.sru_agent import response_builder, responses
    old = ("Precision Agriculture", "M.A. English", "Gaming, AR & VR", "M.Sc Physics", "M.Sc Chemistry",
           "M.Sc Statistics", "Cloud Computing")
    blob = " ".join([str(card_service.PROGRAMS_OFFERED_CARD), responses._ALL_PROGRAMS_TEXT,
                     responses._NEXT_GEN_TECH_TEXT, response_builder.situation_note("how many agriculture courses") or "",
                     response_builder.situation_note("ICAR accreditation for which course") or ""])
    for name in old:
        assert name not in blob, name


# ------------------------------------------------------------------ facilities, unlisted subjects, the agent route
@pytest.mark.parametrize("question", ["is there library for mba", "do you have hostel for btech",
                                      "is there wifi in btech block", "do you have placements for bba"])
def test_a_facility_named_with_a_degree_is_not_a_programme_answer(question):
    assert pc.offered(question) is None, question
    got = quick_facts.answer(question)
    assert not got or "fee card" not in got.text, question


def test_a_subject_the_card_does_not_list_under_a_degree_is_not_a_yes():
    got = quick_facts.answer("do you have mtech network security")
    assert got and not got.text.startswith("Yes") and "can’t confirm whether **Network Security** is available" in got.text
    assert "VLSI" in got.text and "833 100 3030" in got.text
    # filler words after a degree are not a subject
    assert pc.unlisted_subject("mba", "is mba available") is None
    assert pc.unlisted_subject("mba", "do you have mba course at sru") is None
    assert quick_facts.answer("is mba available").text.startswith("Yes")


def test_a_name_ending_in_a_full_stop_gets_one():
    got = quick_facts.answer("is there b.com")
    assert got and "**B.Com.**" in got.text and ".**." not in got.text


class _Model:
    def __init__(self):
        self.calls = 0
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        from google.genai import types
        self.calls += 1
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[types.Part.from_text(text="MODEL-ANSWERED")]))])


def _agent_answer(monkeypatch, message):
    import asyncio
    import uuid

    from app.services import app_settings
    from app.sru_agent import agent, memory
    app_settings.set_for_tests(ai_answers=True)
    fake = _Model()
    monkeypatch.setattr(agent, "get_client", lambda *a, **k: fake)
    monkeypatch.setattr(agent.config, "GEMINI_API_KEYS", [], raising=False)
    monkeypatch.setattr(agent._ring, "next_key", lambda: None)

    async def go():
        sid, conv = f"avail-{uuid.uuid4().hex}", f"conv-{uuid.uuid4().hex[:8]}"
        await memory.update_profile(sid, name="Asha Verma", phone="9000012345", welcome_actions_shown=True)
        events = [ev async for ev in agent.run_agent(message, sid, conv, source="typed",
                                                       require_contact_details=True)]
        return "".join(e.get("delta", "") for e in events if e.get("type") == "token")
    return asyncio.run(go()), fake


@pytest.mark.parametrize("question, must", [
    ("Is agriculture available at SRU?", "B.Sc. (Hons.) Agriculture"),
    ("do you have fashion design", "Fashion Design"),
    ("do you have data science", "Data Science"),
])
def test_the_agent_answers_a_card_programme_with_the_cards_yes(monkeypatch, question, must):
    # 13 Dec 2026: "do you have agriculture?" went to the model, which said it was not offered
    text, fake = _agent_answer(monkeypatch, question)
    assert text.startswith("Yes") and must in text and fake.calls == 0, text


def test_the_agent_answers_a_programme_not_on_the_card_plainly(monkeypatch):
    text, fake = _agent_answer(monkeypatch, "is msc physics available")
    assert "can’t confirm whether SR University offers **M.Sc Physics**" in text and fake.calls == 0, text
