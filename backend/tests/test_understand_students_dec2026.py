"""Phase 6 of docs/101 (16 Dec 2026, owner): "understand whatever the student asks and answer it, not blindly".

General rules, not replies to the owner's examples:
* the student's own words in any language reach the campus-life answers through the English gloss
  (lingo/normalize.py), so "क्या यहाँ म्यूजिक क्लब है?" is understood as "is there a music club?";
* other ways of asking the same thing ("what do students do for fun there?", "free time", "outside class") are
  campus-life questions, but "what can I do after B.Tech?" is not;
* a hobby the student shares and asks about ("I love dancing, is there anything for me?") is about that club, unless
  they mean a course or a career;
* where the student found SRU ("came across SRU on YouTube") is context, not a request for videos;
* a single-club answer invites the student to the related clubs, not just a list;
* AI answers are on by default, so verified texts are worded for the student's own message and language.
"""
import uuid

import pytest

from app.services import app_settings
from app.sru_agent import campus_life, intents
from app.sru_agent.agent import run_agent
from app.sru_agent.lingo import normalize
from app.sru_agent.prompt import build_system_prompt


# ---- the student's own words, in any language -------------------------------------------------------------------
@pytest.mark.parametrize("message, club", [
    ("क्या यहाँ म्यूजिक क्लब है?", "Sangeetam Club"),
    ("డాన్స్ క్లబ్ ఉందా?", "Dance Club"),
    ("இசை கிளப் இருக்கா?", "Sangeetam Club"),
    ("ನೃತ್ಯ ಕ್ಲಬ್ ಇದೆಯಾ?", "Dance Club"),
])
def test_a_club_named_in_another_language_finds_the_official_club(message, club):
    seen = normalize.understood(message)
    assert campus_life.topic(seen) == "clubs"
    ans = campus_life.answer("clubs", seen)
    assert f"**{club}**" in ans.text


@pytest.mark.parametrize("message", ["క్లబ్స్ ఏమి ఉన్నాయి?", "यहाँ कौन से क्लब हैं?", "என்ன கிளப்புகள் உள்ளன?"])
def test_a_clubs_question_in_another_language_is_a_clubs_question(message):
    assert campus_life.topic(message) is None                   # the raw words alone are not understood...
    assert campus_life.topic(normalize.understood(message)) == "clubs"   # ...the gloss is


def test_the_gloss_does_not_turn_a_fee_question_into_campus_life():
    # "mess fee" in Telugu: the gloss names the fee, and a fee question is never a campus-life answer
    assert campus_life.topic(normalize.understood("మెస్ ఫీజు ఎంత?")) is None


# ---- the same question in other words ---------------------------------------------------------------------------
@pytest.mark.parametrize("message", [
    "what do students even do for fun there",
    "how do students spend their free time?",
    "anything to do outside class?",
    "what do students do on weekends at SRU",
    "Apart from classes, what can I get involved in?",
    "is there any fun here?",
])
def test_other_ways_of_asking_about_campus_life(message):
    assert campus_life.topic(message) == "campus_life"


@pytest.mark.parametrize("message", ["what can I do after B.Tech?", "what do I do after 12th", "what is the fee for fun",
                                     "what do I do for my fee payment"])
def test_career_and_fee_questions_are_not_campus_life(message):
    assert campus_life.topic(message) is None


@pytest.mark.parametrize("message, club", [
    ("I love dancing, is there anything for me?", "Dance Club"),
    ("i am into photography, anything here?", "Photopedia Club"),
    ("my hobby is drama, what can i do here?", "Drama Club"),
])
def test_a_shared_hobby_question_is_about_its_club(message, club):
    assert campus_life.topic(message) == "clubs"
    assert f"**{club}**" in campus_life.answer("clubs", message).text


@pytest.mark.parametrize("message", ["I like coding, which course is best?", "I love AI, is B.Tech AI good?",
                                     "I am interested in data science, which branch should I take?"])
def test_a_hobby_about_a_course_is_not_a_clubs_question(message):
    assert campus_life.topic(message) is None


# ---- where the student found SRU is context ---------------------------------------------------------------------
@pytest.mark.parametrize("message", [
    "I came across SRU on youtube, what's special about it?",
    "heard about sru from a youtube video, is it good?",
    "i saw your ad on instagram. tell me about sru",
])
def test_where_the_student_found_sru_is_not_a_video_request(message):
    assert intents.classify_agent_intent(message) != "CAMPUS_TOUR_VIRTUAL"


@pytest.mark.parametrize("message", ["show me sru campus videos on youtube", "virtual tour of campus",
                                     "I watched SRU videos on youtube, can I see more campus videos?"])
def test_a_real_video_request_still_gets_the_videos(message):
    assert intents.classify_agent_intent(message) == "CAMPUS_TOUR_VIRTUAL"


def test_the_model_is_not_offered_the_video_tool_for_a_source():
    from app.sru_agent import tools
    assert "get_university_videos" not in tools.select_tools_for_message(
        "I came across SRU on youtube, what's special about it?", {}, {})
    assert "get_university_videos" in tools.select_tools_for_message("show me campus videos", {}, {})


def test_the_source_is_removed_only_where_it_is_a_source():
    assert "youtube" not in intents.without_source_mention("I came across SRU on youtube, what's special?").lower()
    assert intents.without_source_mention("show me sru videos on youtube") == "show me sru videos on youtube"


# ---- a single club: an invitation, not a bare list --------------------------------------------------------------
def test_a_single_club_answer_invites_the_student():
    ans = campus_life.answer("clubs", "is there a dance club?")
    assert "**Dance Club**" in ans.text
    assert "You can also enjoy the other culture & creativity clubs, like" in ans.text
    assert "when you join" in ans.text and "See you on campus soon!" in ans.text
    assert ans.text.rstrip().endswith("all 39 clubs?")          # a "yes" still opens the full list
    named = [c[1] for c in campus_life.CLUBS]
    assert "Drama Club" in ans.text and all(n in named for n in ("Drama Club", "Sangeetam Club"))


# ---- in a chat (no model needed: AI answers off in tests) ----------------------------------------------------------
async def _chat(messages):
    session, conv = f"understand-{uuid.uuid4().hex[:8]}", f"conv-{uuid.uuid4().hex[:8]}"
    out = []
    for m in messages:
        events = [e async for e in run_agent(m, session, conv, client=None)]
        out.append(next(e for e in events if e["type"] == "done"))
    return out


@pytest.mark.asyncio
async def test_chat_hindi_music_club_question_gets_the_sangeetam_club():
    (done,) = await _chat(["क्या यहाँ म्यूजिक क्लब है?"])
    assert "Sangeetam Club" in done["answer"]


@pytest.mark.asyncio
async def test_chat_for_fun_gets_campus_life_not_a_guess():
    (done,) = await _chat(["what do students even do for fun there"])
    assert "39" in done["answer"] and "Events" in done["answer"]


# ---- defaults and the prompt -------------------------------------------------------------------------------------
def test_ai_answers_are_on_by_default():
    assert app_settings.ChatSettings().ai_answers is True


def test_the_prompt_acknowledges_what_the_student_shares_then_asks_about_their_plans():
    prompt = build_system_prompt()
    assert "how they found SRU" in prompt
    assert "if they asked nothing, ask ONE question about their plans" in prompt
    assert len(prompt) < 10_000
