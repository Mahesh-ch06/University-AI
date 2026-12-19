"""Dec 2026 "agentic SRU Buddy": what the student sees besides the answer fits the conversation.

* Quick-reply chips pass one check (suggestion_policy): about this turn, not shown before, not what the answer just
  said, at most 4, and no apply / counsellor / scholarship / visit chip unless the student is on an admissions topic.
* Videos only when they are the topic's own videos, never again in the same chat, and not for a yes / no question.
* "Tell me about the MBA programme" is a question, not the student choosing a programme to apply for.
* Romanized Telugu with English nouns ("hostel lo AC rooms unnaya?") is Telugu; small-talk replies get the language.
* The offline scenario harness (evals/agentic) finds no violation in either chip mode.

Fake model; synthetic students; no network.
"""
from __future__ import annotations

import asyncio
import importlib.util
import uuid
from pathlib import Path

import pytest
from google.genai import types

from app.services import app_settings, video_service
from app.sru_agent import agent, fees, flow_helpers, intents, language, memory, suggestion_policy as sp

HOSTEL_ANSWER = ("SRU hostels have AC and non-AC rooms on 2, 3 or 4 sharing, a mess with veg and non-veg food, "
                 "Wi-Fi and 24/7 security with wardens.")


# ---- chips ------------------------------------------------------------------------------------------------------
def test_an_informational_question_gets_no_admissions_push():
    chips = ["Apply for B.Tech CSE", "Talk to a counsellor", "Check my scholarship", "Hostel fees", "Mess menu",
             "Library timings"]
    out = sp.select(chips, message="What are the hostel facilities?", answer=HOSTEL_ANSWER)
    assert out and len(out) <= 3
    assert not any(w in " ".join(out).lower() for w in ("apply", "counsellor", "scholarship"))
    assert "Library timings" not in out          # another subject
    assert "Hostel fees" in out                  # a hostel fee is not an admissions question


def test_an_admissions_question_may_get_admissions_chips():
    out = sp.select(["Talk to a counsellor", "Check my eligibility"], message="How do I apply for B.Tech CSE?",
                    answer="Apply online at the admissions portal; you need your 12th marks and an ID.")
    assert "Talk to a counsellor" in out


def test_a_greeting_gets_starting_points_but_no_push():
    out = sp.select(["Apply now", "Explore programmes", "Campus life", "Talk to a counsellor"], message="Hi",
                    answer="Hi! I'm SRU Buddy. What would you like to know?")
    assert "Apply now" not in out and "Talk to a counsellor" not in out
    assert "Explore programmes" in out and "Campus life" in out


def test_a_chip_already_shown_in_the_chat_is_not_shown_again():
    first = sp.select(["Hostel fees", "Mess menu"], message="What are the hostel facilities?", answer=HOSTEL_ANSWER)
    again = sp.select(["Hostel fees", "Mess menu", "Hostel rules"], message="Are the rooms AC?",
                      answer="Yes, AC and non-AC hostel rooms are available.", shown_before=first)
    assert not set(first) & set(again)


def test_a_chip_for_what_the_answer_already_said_is_dropped():
    out = sp.select(["Hostel room sharing", "Hostel fees"], message="Tell me about the hostel",
                    answer="Hostel rooms are 2, 3 or 4 sharing, with AC and non-AC options.")
    assert "Hostel room sharing" not in out and "Hostel fees" in out


def test_a_chip_repeating_the_question_is_dropped():
    assert sp.select(["Hostel facilities"], message="What are the hostel facilities?", answer=HOSTEL_ANSWER) == []


def test_at_most_four_chips():
    chips = ["Hostel fees", "Mess menu", "Hostel rules", "Hostel in-time", "Laundry in the hostel"]
    assert len(sp.select(chips, message="Tell me about hostel life", answer=HOSTEL_ANSWER)) <= sp.MAX_CHIPS


def test_the_choices_the_answer_offers_become_the_chips():
    answer = "SRU has 40+ programmes. What would you like to explore first: programmes, campus life or placements?"
    assert sp.options_from_question(answer) == ["Programmes", "Campus life", "Placements"]
    assert sp.select(["Apply now"], message="tell me about sru", answer=answer) == \
        ["Programmes", "Campus life", "Placements"]
    assert sp.options_from_question("Would you like me to check your eligibility?") == []


def test_answer_options_are_kept_but_an_unasked_apply_is_not():
    kept = sp.select(["Telangana State Board", "CBSE", "Apply now"], options=True, message="my marks are 92%",
                     answer="Which board did you study in?")
    assert kept == ["Telangana State Board", "CBSE", "Apply now"]          # marks: an admissions topic
    assert sp.select(["Yes", "No", "Apply now"], options=True, message="what are the library timings",
                     answer="Shall I list the reading rooms too?") == ["Yes", "No"]


def test_a_menu_the_answer_lists_is_not_already_answered():
    answer = ("SRU offers B.Tech AI & Robotics, B.Tech CSE & Allied, B.Tech ECE and B.Tech Core Engineering.\n\n"
              "Which engineering branch would you like to explore?")
    chips = ["B.Tech AI & Robotics", "B.Tech CSE & Allied", "B.Tech ECE"]
    assert sp.select(chips, message="B.Tech programmes offered", answer=answer) == chips
    assert sp.select(chips, message="B.Tech Engineering",
                     answer="B.Tech CSE & Allied, B.Tech AI & Robotics, B.Tech ECE.\n\nSelect a branch below:") == chips


def test_a_side_topic_mentioned_in_passing_is_a_next_step():
    answer = ("SRU has a strong placement record (top offer ₹51 LPA). If you'd rather build a startup, SRiX "
              "incubates student ventures.")
    assert "Startup Incubator (SRiX)" in sp.select(["Startup Incubator (SRiX)", "Top recruiters"],
                                                   message="does sru guarantee placements", answer=answer)


def test_a_chip_the_closing_question_offers_is_kept():
    answer = "B.Tech CSE costs ₹2,60,000 a year; hostel by room type. Want your scholarship, or add a hostel room?"
    assert "Hostel room options" in sp.select(["Hostel room options"], message="What is the B.Tech CSE fee?",
                                              answer=answer)


def test_a_broad_campus_question_gets_its_facilities():
    out = sp.select(["Sports facilities", "Hostel details", "In-Person Campus Visit"],
                    message="How big is the campus and what infrastructure does it have?",
                    answer="SRU has a 150-acre green campus.")
    assert out == ["Sports facilities", "Hostel details"]


def test_mess_is_part_of_a_hostel_conversation():
    assert "Mess & dining facilities" in sp.select(["Mess & dining facilities"], message="Hostel rooms?",
                                                   answer="SRU has 3-sharing and 4-sharing AC and non-AC rooms.")


def test_a_programme_question_may_get_its_fee_and_scholarships_but_not_apply():
    out = sp.select(["Fee & scholarships", "Eligibility criteria", "Calculate my scholarship", "Apply now"],
                    message="B.Tech in Artificial Intelligence & Robotics", names_programme=True,
                    answer="B.Tech AI & Robotics builds robots with ROS. What would you like to explore?")
    assert out == ["Fee & scholarships", "Eligibility criteria"]
    assert sp.names_programme("B.Tech in Artificial Intelligence & Robotics") and not sp.names_programme("hostel")


def test_none_of_these_apply_is_not_an_application():
    assert sp.select(["None of these apply", "Show my final fee"], options=True, message="MPC",
                     answer="Select one that applies to see your final fee.") == ["None of these apply",
                                                                                  "Show my final fee"]


def test_choices_in_brackets_are_not_the_answer_options():
    assert sp.options_from_question(
        "Which school or program would you like details on (eligibility, fees, or syllabus)?") == []


def test_btech_is_one_word_not_tech():
    assert "btech" in sp.subject_words("B.Tech CSE tracks") and "tech" not in sp.subject_words("B.Tech CSE tracks")
    assert sp.select(["B.Tech CSE tracks"], message="Is there a tech club?",
                     answer="Yes, SRU has coding and robotics clubs that run hackathons.") == []


@pytest.mark.parametrize("message,expected", [
    ("What is the B.Tech fee?", True), ("How do I apply?", True), ("my rank is 5000", True),
    ("I want to join SRU for B.Tech", True), ("What are the hostel fees?", False), ("bus fee per year?", False),
    ("Is SRU ranked in NIRF?", False), ("How can I join the coding club?", False), ("Where is the library?", False),
])
def test_admissions_topic_of_a_message(message, expected):
    assert sp.admissions_now(message) is expected


def test_an_open_admissions_step_allows_admissions_chips():
    assert sp.admissions_step_open({"fee_intake": {"waiting_for": "marks"}})
    assert not sp.admissions_step_open({"fee_intake": {"waiting_for": "done"}})
    assert not sp.admissions_step_open({})


# ---- videos -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("message,explicit", [
    ("show me campus videos", True), ("campus tour", True), ("can I see the hostel rooms?", True),
    ("what does the campus look like", True), ("any youtube links?", True),
    ("anything else?", False), ("show me the fee structure", False), ("Is there a gym?", False),
    ("what are the hostel facilities?", False),
])
def test_an_explicit_video_request(message, explicit):
    assert video_service.is_explicit_video_query(message) is explicit


@pytest.mark.parametrize("question", ["what research labs are there?", "tell me about hostel life",
                                      "what sports facilities are there?", "what events happen at sru?"])
def test_topic_videos_are_the_topics_own(question):
    topic, vids = video_service.topic_videos(question)
    for v in vids:
        assert video_service._same_category(v.get("category") or "", topic), (question, topic, v.get("category"))


def test_a_yes_no_question_gets_no_new_video():
    async def go():
        sid, conv = f"vid-{uuid.uuid4().hex}", f"conv-{uuid.uuid4().hex[:8]}"
        return await flow_helpers._with_topic_videos("Is there a gym?", "Yes, SRU has a gym.", [], sid, conv)
    assert asyncio.run(go()) == []


def test_a_video_shown_before_is_not_shown_again():
    async def go():
        sid, conv = f"vid-{uuid.uuid4().hex}", f"conv-{uuid.uuid4().hex[:8]}"
        topic = video_service.video_topic("tell me more about the hostel")
        assert topic
        vid = {"id": "v-hostel-1", "title": "Hostel life", "category": topic}
        await memory.update_conversation_state(sid, conv, videos_shown=["v-hostel-1"], video_topics=[topic])
        card = {"type": "video_recommendations", "data": {"videos": [vid]}}
        again = await flow_helpers._with_topic_videos("tell me more about the hostel", "...", [card], sid, conv)
        asked = await flow_helpers._with_topic_videos("show me hostel videos", "...", [card], sid, conv)
        return again, asked
    again, asked = asyncio.run(go())
    assert again == []
    assert asked and asked[0]["type"] == "video_recommendations"     # asked for videos: shown


# ---- understanding the student ----------------------------------------------------------------------------------
@pytest.mark.parametrize("message,captures", [
    ("Tell me about the MBA programme", False), ("what is MBA?", False),
    ("MBA", False),                  # a bare name from a student exploring: tell them about it, no admissions push
])
def test_a_question_about_a_programme_is_not_choosing_it(message, captures):
    prog = fees.find_program("MBA")
    assert prog
    assert agent._is_target_capture_turn(message, prog, {}) is captures


def test_romanized_telugu_with_english_nouns_is_telugu():
    assert language.detect("hostel lo AC rooms unnaya?") == language.TELUGU
    assert language.detect("hostel fees entha untayi?") == language.TELUGU


@pytest.mark.parametrize("message", ["I'm a 2nd year student, when are my mid exams?",
                                     "studying here in CSE, who is my class coordinator?"])
def test_a_current_student_is_recognised(message):
    assert intents.detect_user_persona(message) == "current_student"


class _Model:
    def __init__(self):
        self.prompts = []
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        self.prompts.append(str(config.system_instruction))
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[types.Part.from_text(text="Nenu baagunnanu, thanks! Meeku emi telusukovali?")]))])


def test_a_small_talk_reply_is_told_the_reply_language(monkeypatch):
    app_settings.set_for_tests(ai_answers=True)
    fake = _Model()
    monkeypatch.setattr(agent, "get_client", lambda *a, **k: fake)
    monkeypatch.setattr(agent.config, "GEMINI_API_KEY", "")

    async def go():
        sid, conv = f"tel-{uuid.uuid4().hex}", f"conv-{uuid.uuid4().hex[:8]}"
        await memory.update_profile(sid, name="Asha Verma", phone="9000012345", welcome_actions_shown=True)
        return [ev async for ev in agent.run_agent("namaskaram, meeru ela unnaru?", sid, conv, source="typed")]
    events = asyncio.run(go())
    assert events[-1]["type"] == "done"
    assert fake.prompts and all("Telugu written in English letters" in p for p in fake.prompts)


# ---- the scenario harness ---------------------------------------------------------------------------------------
_HARNESS = Path(__file__).resolve().parents[2] / "evals" / "agentic" / "run_agentic_eval.py"


@pytest.mark.parametrize("mode", ["questions_only", "always"])
def test_the_agentic_scenarios_have_no_violations(monkeypatch, mode):
    spec = importlib.util.spec_from_file_location("agentic_eval_under_test", _HARNESS)
    harness = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(harness)
    # the harness swaps in its scripted model; monkeypatch puts the real ones back after the test
    monkeypatch.setattr(agent, "get_client", agent.get_client)
    app_settings.reset_for_tests()                 # the app's own defaults, as in a standalone run
    report = asyncio.run(harness.run_all(mode))
    s = report["summary"]
    bad = [(c["id"], t["user"], t["violations"]) for c in report["chats"] for t in c["turns"] if t["violations"]]
    assert s["turns"] >= 48 and not bad, bad
    assert s["info_turns_with_admissions_push"] == 0 and s["chip_precision"] == 1.0
