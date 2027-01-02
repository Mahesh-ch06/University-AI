"""Public chat regression using the exported scholarship conversation, with synthetic contact details."""
import json
import uuid
from types import SimpleNamespace

import pytest

from app.sru_agent import agent, counsellor_updates, details_forms, fee_journey, fees, memory
from tests.test_applicant_context import chat  # noqa: F401

CSE = "B.Tech Computer Science & Engineering (CSE)"
START = ("Calculate my scholarship", "Undergraduate (UG)", CSE)
ACADEMICS = ("Telangana Intermediate (TSBIE)", "Completed Intermediate (Passed out)",
             "960 out of 1000", "MPC (Maths, Physics, Chemistry)")
BOTH = ('Apply the "International-level sports achievers" and "Children of regular SR University employees" '
        'concessions to my fee')
COMPLETE = "Calculate my B.Tech CSE scholarship. I completed Telangana Intermediate (TSBIE) with 960/1000 in MPC."
PHONE = "9000012345"


def expect_form(done, reason):
    forms = [c for c in done["cards"] if c["type"] in {details_forms.CONTACT_CARD, counsellor_updates.CARD}]
    assert len(forms) == 1 and forms[0]["reason"] == reason
    assert forms[0]["missing"] in (["name"],) if reason == "introduction" else "phone" in forms[0]["missing"]
    assert not done.get("name_invitation")
    assert "₹" not in json.dumps(done, ensure_ascii=False)


async def submit(chat, prop, value):
    await memory.update_profile(chat.sid, **({"name": "Asha"} if prop == "phone" else {}), **{prop: value})
    return await chat("Name saved" if prop == "name" else "View my scholarship", source="button",
                      phone=False, contact_action=prop + "_saved")


@pytest.mark.parametrize("style", ["typed", "button", "mixed"])
async def test_exported_scholarship_journey(chat, style):
    async def send(text):
        source = ("button" if text in (START[0], CSE, ACADEMICS[0], BOTH) else "typed") if style == "mixed" else style
        return await chat(text, source=source, phone=False)

    level = await send(START[0])
    assert level["cards"][0]["type"] == "counsellor_choice" and not level["suggestions"]
    programs = await send(START[1])
    assert programs["cards"][0]["type"] == "counsellor_program_selection"
    assert not programs.get("name_invitation") and "₹" not in json.dumps(programs, ensure_ascii=False)
    board = await send(CSE)
    # The board is the next step. The optional name question never takes its place (docs/116).
    assert [c["type"] for c in board["cards"]] == ["counsellor_board_selection"]
    assert (await chat.state())["meaningful_count"] == 3 and not board.get("name_invitation")
    for msg, kind in zip(ACADEMICS, ["counsellor_stage_selection", "counsellor_marks_input",
                                     "counsellor_choice", "contact_details_form"]):
        done = await send(msg)
        assert [c["type"] for c in done["cards"]] == [kind] and not done.get("name_invitation")
        assert "₹" not in json.dumps(done, ensure_ascii=False)
    expect_form(done, "scholarship")
    # Typing marks into a field is not another exchange, and the held result counts when it is shown.
    count = (await chat.state())["meaningful_count"]
    assert count == 5
    if style == "typed":
        name = await send(PHONE)          # the number alone is not enough: the name is asked next
        assert name["cards"][0]["missing"] == ["name"] and "₹" not in name["answer"]
    result = await send("Asha") if style == "typed" else await submit(chat, "phone", PHONE)
    assert (await chat.state())["meaningful_count"] == count + 1 and not result.get("name_invitation")
    quote = fees.calculate_fee("btech_cse", percent=96, board="state_board")
    assert "Semester 1 tuition" in result["answer"] and "~~₹1,70,000~~" in result["answer"]
    assert quote["per_semester_after_scholarship"] in result["answer"]
    assert all(quote[k] not in result["answer"] for k in
               ("tuition_first_year", "saving_first_year", "tuition_first_year_after_scholarship"))
    assert "30%" in result["answer"] and "96%" in result["answer"]
    assert result["cards"][0]["type"] == "get_special_concessions"
    assert result["cards"][0]["data"]["allow_none"] and not result["suggestions"]
    for text, awaiting in ((BOTH, "proof"), ("Yes, I have it", "hostel"),
                           ("No hostel, I'm a day scholar", "transport")):
        done = await send(text)
        assert (await chat.state())["fee_eval"]["awaiting"] == awaiting and not done.get("name_invitation")
        assert [c["type"] for c in done["cards"]] == ["counsellor_choice"]
        assert not done["suggestions"]
        if awaiting == "proof":
            assert "Only one" in done["answer"] and "₹50,000" in done["answer"]
    summary = await send("No, I'll manage")
    card, = summary["cards"]
    data = card["data"]
    assert card["type"] == "fee_tuition" and data["special_consideration"]["status"] == "pending"
    assert data["tuition_after_merit"] == "₹2,38,000"
    assert data["payable_confirmed"] == quote["first_year_total_payable"] == "₹2,63,000"
    assert data["payable_after_approval"] == "₹2,13,000"
    assert "Semester 1" in summary["answer"] and "₹1,19,000" in summary["answer"]
    assert summary["answer"].count("₹") == 1
    assert len(data["semesters"]) == 2
    schedule = await send(fee_journey.SCHEDULE_CHIP)
    assert schedule["cards"][0]["type"] == "fee_schedule" and "₹2,63,000" in schedule["answer"]
    full = await send(fee_journey.BREAKDOWN_CHIP)
    assert full["cards"][0]["type"] == "fee_summary"
    assert all(x in full["answer"] for x in ("₹2,63,000", "₹2,13,000", "pending"))
    for turn in (schedule, full):
        assert turn["cards"][0]["data"]["snapshot_id"] == data["snapshot_id"]
    explore = await send("Explore programs offered at SR University")
    assert explore["cards"][0]["type"] == "counsellor_choice"
    assert (await send(START[1]))["cards"][0]["type"] == "programme_catalogue"
    overview = await send("B.Tech CSE")
    assert "Duration" in overview["answer"] and "Eligibility" in overview["answer"]
    assert not any("fee" in c["type"] for c in overview["cards"])
    assert "Career opportunities" in overview["suggestions"] and "Admission process" in overview["suggestions"]


@pytest.mark.parametrize("question,key", [("What is the B.Tech CSE fee?", "btech_cse"),
                                           ("How much does MBA cost?", "mba"),
                                           ("Tell me the fee structure.", None),
                                           ("What is the annual tuition fee?", None)])
async def test_direct_price_then_saved_phone(chat, question, key):
    expect_form(await chat(question, phone=False), "fee")
    result = await submit(chat, "phone", PHONE)
    assert (await chat.state())["meaningful_count"] == 1
    details = not key
    if not key:
        assert result["cards"][0]["type"] == "counsellor_program_selection"
        result = await chat(CSE, phone=False, source="button")
        key = "btech_cse"
    quote = fees.calculate_fee(key)
    if details:
        assert quote["tuition_first_year"] in result["answer"]
        assert result["cards"][0]["type"] == "calculate_fee"
    else:
        assert quote["per_semester_after_scholarship"] in result["answer"] and result["answer"].count("₹") == 1
        assert result["cards"][0]["type"] == "fee_tuition"
    again = await chat("What is the B.Tech CSE fee?", phone=False)
    assert "₹1,70,000" in again["answer"] and again["answer"].count("₹") == 1
    assert all(c["type"] != details_forms.CONTACT_CARD for c in again["cards"])
    explicit = await chat("B.Tech CSE fee structure", source="button", phone=False)
    assert "₹3,40,000" in explicit["answer"] and explicit["cards"][0]["type"] == "calculate_fee"


async def complete_check(chat):
    """Everything in one sentence: only the admission route is still missing, and it is asked once."""
    route = await chat(COMPLETE, phone=False)
    assert [c["step_label"] for c in route["cards"]] == ["Admission route"]
    assert "**960 out of 1,000**" in route["answer"] and "**B.Tech CSE**" in route["answer"]
    assert "₹" not in json.dumps(route, ensure_ascii=False)
    return await chat("Not decided yet", phone=False, source="button")


async def test_decline_and_resume_all_details_together(chat):
    await memory.update_profile(chat.sid, name="Asha")
    expect_form(await complete_check(chat), "scholarship")
    held = (await chat.state())["pending_estimate"]
    refused = await chat("Not now", phone=False, contact_action="phone_skipped", source="button")
    expect_form(refused, "scholarship")                       # the form can't be skipped (SRU, 2 Jan 2027)
    assert "can’t be skipped" in refused["answer"] and "₹" not in refused["answer"]
    await chat("Tell me about placements at SRU", phone=False)
    assert (await chat.state())["pending_estimate"] == held
    expect_form(await chat(fee_journey.RESUME, phone=False, source="button"), "scholarship")
    result = await submit(chat, "phone", PHONE)
    assert "₹1,19,000" in result["answer"] and not (await chat.state()).get("pending_estimate")
    duplicate = await chat("View my scholarship", phone=False, source="button", contact_action="phone_saved")
    assert not duplicate["cards"] and (await chat.state())["fee_eval"]["awaiting"] == "concession"


async def test_detour_during_academics_and_saved_name(chat):
    await memory.update_profile(chat.sid, name="Asha")
    await chat("Calculate my scholarship for B.Tech CSE", phone=False)
    await chat(ACADEMICS[0], phone=False, source="button")
    side = await chat("Tell me about placements at SRU", phone=False)
    assert fee_journey.RESUME in side["suggestions"] and not side.get("name_invitation")
    returned = await chat(fee_journey.RESUME, source="button", phone=False)
    assert returned["cards"][0]["type"] == "counsellor_stage_selection"


async def test_nonblocking_name_invitation_and_deduplication(chat):
    await chat("Placements", phone=False, source="button")
    again = await chat("Placements", phone=False, source="button")
    assert not again.get("name_invitation") and (await chat.state())["meaningful_count"] == 1
    turns = [await chat(q, phone=False) for q in ("Placement training", "How big is the campus?")]
    invited = [t["name_invitation"] for t in turns if t.get("name_invitation")]
    assert len(invited) == 1 and invited[0]["missing"] == ["name"] and all(t["answer"] for t in turns)
    count = (await chat.state())["meaningful_count"]
    await chat("My name is Asha", phone=False)
    assert (await memory.get_profile(chat.sid))["name"] == "Asha"
    assert (await chat.state())["meaningful_count"] == count
    assert not (await chat("Internships", phone=False)).get("name_invitation")


@pytest.mark.parametrize("bus", ["I'll manage", "I don’t need a bus.", "I'll arrange my own transportation.",
                                 "बस नहीं चाहिए", "బస్సు వద్దు", "பேருந்து வேண்டாம்"])
def test_decline_transport(bus):
    assert fee_journey.transport_choice(bus) is False


@pytest.mark.parametrize("phrase", ["३०% छात्रवृत्ति", "స్కాలర్‌షిప్ 30%", "30% உதவித்தொகை"])
def test_localized_merit_amount_is_restricted(phrase):
    assert details_forms.priced_payload(phrase)


def test_placement_stipend_does_not_hide_a_separate_tuition_amount():
    public = "Internship stipend of ₹1.10 lakh/month or ₹1.25 lakh per month."
    assert not details_forms.priced_payload(public)
    assert details_forms.priced_payload(public + " Annual tuition is ₹3,40,000.")


async def test_untrusted_price_surfaces(monkeypatch):
    async def leaking_provider(*args, **kwargs):
        yield {"type": "tool", "result": {"tuition": 340000}}
        yield {"type": "card", "card": {"type": "public", "data": [{"annual_tuition": "₹3,40,000", "first_year_total_payable": 365000}]}}
        yield {"type": "card", "card": {"type": "public", "data": {"description": "₹3,40,000"}}}
        yield {"type": "token", "delta": "You could get "}
        yield {"type": "token", "delta": "30"}
        yield {"type": "token", "delta": "% scholarship"}
        yield {"type": "done", "answer": "You could get 30% scholarship", "cards": [],
               "tools_used": [{"name": "get_program", "result": {"annual_tuition": 340000}}],
               "suggestions": ["₹3,40,000"], "sources": [{"title": "340000 INR"}]}
    monkeypatch.setattr(agent, "_run_turn", leaking_provider)
    events = [ev async for ev in agent.run_agent("Course information", uuid.uuid4().hex, "chat",
                                                   require_contact_details=True)]
    wire = json.dumps(events, ensure_ascii=False)
    assert all(text not in wire for text in ("30%", "340000", "3,40,000", "annual_tuition", "365000"))
    expect_form(events[-1], "fee")


async def test_translated_option_submits_canonical_value(monkeypatch):
    async def translate(items, language, script, fn):
        return ["हाँ" if item == "Yes" else item for item in items]
    monkeypatch.setattr(agent.lingo_localize, "localize", translate)
    card = {"type": "counsellor_choice", "options": [{"key": "yes", "label": "Yes"}]}
    result, = await agent._localized_cards([card], SimpleNamespace(language="hi", script="Deva", is_english=False), True)
    assert result["options"][0] == {"key": "yes", "label": "हाँ", "value": "Yes"}
    assert card["options"][0]["label"] == "Yes"
    original = {"type": "get_special_concessions", "data": {"groups": [{"items": [{"category": "Yes"}]}]}}
    rendered, = await agent._localized_cards([original], SimpleNamespace(language="hi", script="Deva", is_english=False), True)
    assert rendered["data"]["labels"]["Yes"] == "हाँ"
    assert rendered["data"]["groups"][0]["items"][0]["category"] == "Yes"
    assert "labels" not in original["data"]


async def test_short_intake_name_resumes_proof_after_result(chat):
    expect_form(await complete_check(chat), "scholarship")
    result = await submit(chat, "phone", PHONE)
    assert result["cards"][0]["type"] == "get_special_concessions"
    asked = await chat('Apply the "International-level sports achievers" concession to my fee', phone=False)
    assert "supporting documents" in asked["answer"] and not asked.get("name_invitation")
    proof = await submit(chat, "name", "Asha")      # a name given in the middle comes back to the same question
    assert "supporting documents" in proof["answer"]
    assert proof["cards"][0]["options"][0]["label"] == "Yes, I have it"
    await chat("Yes, I have it", phone=False)
    state = (await chat.state())["fee_eval"]
    assert state["proof"] == "ready" and state["awaiting"] == "hostel"


@pytest.mark.parametrize("marks,expected,merit", [(850, "₹1,27,500", True), (580, "₹1,70,000", False)])
async def test_ordinary_and_discounted_semester_one_tuition(chat, marks, expected, merit):
    for msg in (*START, *ACADEMICS[:2], f"{marks} out of 1000", ACADEMICS[-1]):
        result = await chat(msg, source="button")
    answer = result["answer"]
    assert expected in answer and "Semester 1 tuition" in answer
    assert ("~~₹1,70,000~~" in answer) == merit
    assert answer.count("₹") == (2 if merit else 1)
    for msg in (BOTH, "Yes, I have them", "No hostel, I'm a day scholar", "No, I'll manage"):
        done = await chat(msg, source="button")
    card, = done["cards"]
    assert card["type"] == "fee_tuition"
    assert card["data"]["semester_tuition"]["confirmed"][0] == expected
    assert (card["data"]["scholarship"]["status"] == "applied") == merit
    assert "Semester 1" in done["answer"] and expected in done["answer"] and done["answer"].count("₹") == 1
    if merit:
        assert card["data"]["payable_confirmed"] == "₹2,80,000"
        assert card["data"]["payable_after_approval"] == "₹2,30,000"


async def test_interim_scholarship_never_reduces_confirmed_total(chat):
    for msg in (*START, ACADEMICS[0], "Intermediate 2nd Year (12th)", "450 out of 470", "MPC",
                "None of these apply", "I already have accommodation", "I'll arrange my own transportation"):
        done = await chat(msg, source="button")
    data = done["cards"][0]["data"]
    assert data["scholarship"]["status"] == "estimated"
    assert data["payable_confirmed"] == fees.calculate_fee("btech_cse")["first_year_total_payable"]
    assert "₹1,70,000" in done["answer"] and done["answer"].count("₹") == 1
    assert data["payable_after_approval"] not in done["answer"] and "~~" not in done["answer"]


@pytest.mark.parametrize("input_text,step", [
    ("मेरी छात्रवृत्ति की गणना करें", "counsellor_choice"),
    ("నా స్కాలర్‌షిప్ లెక్కించండి", "counsellor_choice"),
    ("எனது உதவித்தொகையைக் கணக்கிடுங்கள்", "counsellor_choice"),
    ("B.Tech CSE की फीस कितनी है?", "contact_details_form"),
    ("B.Tech CSE ఫీజు ఎంత?", "contact_details_form"),
    ("MBA கட்டணம் எவ்வளவு?", "contact_details_form"),
])
async def test_regional_fee_and_scholarship_routing(chat, input_text, step):
    first = await chat(input_text, phone=False)
    assert first["cards"][0]["type"] == step and "₹" not in first["answer"]


async def test_provided_jee_rank_is_not_requested_twice(chat):
    first = await chat(COMPLETE + " I have a JEE Main rank of 2000.", phone=False)
    expect_form(first, "scholarship")
    assert (await chat.state())["pending_estimate"]["args"]["jee_rank"] == 2000
    result = await submit(chat, "phone", PHONE)
    quote = fees.calculate_fee("btech_cse", percent=96, board="state_board", jee_rank=2000)
    assert quote["per_semester_after_scholarship"] in result["answer"]


@pytest.mark.parametrize("claim", ["Official source not available.", "Official data does not contain this information.",
                                   "Your callback has been scheduled.", "We have escalated your query."])
def test_missing_information_has_no_unearned_receipt(claim):
    assert counsellor_updates.polish(claim) == counsellor_updates.MISSING
