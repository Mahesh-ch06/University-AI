"""Placement poster, video suggestions and the welcome back (16 Dec 2026, owner: "the poster must be there for the
placements ... visual is more important than the text"; "work on the video suggestions, where it has to give them and
where it should not"; "whenever the student comes again, greet them").

General rules, not replies to the owner's examples:
* a placement answer shows the placement poster and, beside it, ONE card of official placement videos (the only
  reply allowed two information cards); the poster comes first and shows once per conversation;
* a general topic question leads with the topic's featured video (placements: the three-year highlights, the same
  story as the poster);
* in a placement question, years, packages and percentages are the topic, not the student's marks; a student giving
  their own marks ("I got 85%") gets no videos;
* "is SRU good?" / "should I join SRU?" ask what students and parents say: testimonial videos, even as a yes/no
  question;
* videos the student asked to see are the answer: they come before a topic card added on keywords;
* the first reply after a break of 30 minutes or more opens with "Welcome back, {first name}!", once, in every route
  (code or model), never twice and never when the page's welcome-back panel has already greeted the student.
"""
import time
import uuid

import pytest

from app.services import card_service, recovery_service, video_service
from app.sru_agent import agent, card_budget, config, memory
from app.sru_agent.agent import run_agent
from app.sru_agent.prompt import build_system_prompt

from tests.test_agentic_admission_journey import RecordingModel
from tests.test_conversation_memory import _ago, _cleanup, _make_conversation, _run_db, needs_db

FEATURED_PLACEMENTS = "il1kYdhiEIg"   # "SR University Placements: Highlights of the Past Three Years"


def _poster():
    return {"type": "placement_highlights"}


def _videos(asked=False):
    card = {"type": "video_recommendations", "videos": [{"id": "x"}]}
    if asked:
        card["asked"] = True
    return card


# ---- one card per reply, with the placement poster's one exception ----------------------------------------------
def test_the_placement_poster_keeps_one_video_card_beside_it_poster_first():
    assert [c["type"] for c in card_budget.trim([_poster(), _videos()])] == ["placement_highlights",
                                                                           "video_recommendations"]
    # the videos came first: the poster still leads
    assert [c["type"] for c in card_budget.trim([_videos(), _poster()])] == ["placement_highlights",
                                                                           "video_recommendations"]


def test_the_poster_keeps_only_one_video_card_and_no_other_information_card():
    kept = card_budget.trim([_poster(), _videos(), _videos(), {"type": "hostel_facilities"}])
    assert [c["type"] for c in kept] == ["placement_highlights", "video_recommendations"]
    # videos the student asked for are the ones kept beside the poster
    kept = card_budget.trim([_poster(), _videos(), {"type": "get_university_videos"}])
    assert [c["type"] for c in kept] == ["placement_highlights", "get_university_videos"]


def test_any_other_reply_still_keeps_one_information_card():
    assert [c["type"] for c in card_budget.trim([{"type": "hostel_facilities"}, _videos()])] == ["hostel_facilities"]
    assert [c["type"] for c in card_budget.trim([_videos(), {"type": "rankings"}])] == ["video_recommendations"]


def test_videos_the_student_asked_for_come_before_a_keyword_card():
    kept = card_budget.trim([{"type": "hostel_facilities"}, _videos(asked=True)])
    assert [c["type"] for c in kept] == ["video_recommendations"]
    kept = card_budget.trim([{"type": "hostel_facilities"}, {"type": "get_university_videos"}])
    assert [c["type"] for c in kept] == ["get_university_videos"]


def test_an_asked_video_card_is_marked_and_a_suggested_one_is_not():
    vids = video_service.catalog()[:1]
    assert video_service.create_video_card(vids, is_explicit=True).get("asked") is True
    assert "asked" not in video_service.create_video_card(vids, is_explicit=False)


# ---- the placement poster, once per conversation ------------------------------------------------------------------
def test_the_placement_poster_is_given_once_per_conversation():
    scope = f"poster-{uuid.uuid4().hex[:8]}:conv-a"
    first = card_service.placement_poster_once(scope)
    assert first and first["type"] == "placement_highlights"
    assert card_service.placement_poster_once(scope) is None
    assert card_service.placement_poster_once(scope.replace("conv-a", "conv-b"))   # another conversation


# ---- when videos are shown, and which -----------------------------------------------------------------------------
@pytest.mark.parametrize("question", [
    "what was the highest package in 2025?",
    "what is the placement percentage?",
    "which company gave 51 LPA?",
    "how many students got placed in 2024",
])
def test_numbers_in_a_placement_question_are_the_topic(question):
    assert video_service.video_topic(question) == video_service.PLACEMENTS_TOPIC
    assert video_service.no_video_question(question) is False


@pytest.mark.parametrize("question", [
    "I got 85% in inter, will I get placed?",
    "my rank is 5000, placement chances?",
    "I scored 900 marks, how are placements for me",
])
def test_a_student_giving_their_own_marks_gets_no_videos(question):
    assert video_service.no_video_question(question) is True


@pytest.mark.parametrize("question", [
    "is SRU good?", "Is SR University really worth it?", "should I join SRU?", "how good is the college?",
    "would you recommend SRU?", "is this college okay",
])
def test_is_sru_good_asks_what_students_and_parents_say(question):
    assert video_service.video_topic(question) == video_service.TESTIMONIALS_TOPIC


def test_a_general_placement_question_leads_with_the_featured_highlights_video():
    featured = [v for v in video_service.catalog() if v.get("featured")]
    assert [v["id"] for v in featured if v.get("category") == video_service.PLACEMENTS_TOPIC] == [FEATURED_PLACEMENTS]
    for _ in range(5):   # the second pick is random; the lead is not
        topic, vids = video_service.topic_videos("how are placements at SRU?")
        assert topic == video_service.PLACEMENTS_TOPIC and vids[0]["id"] == FEATURED_PLACEMENTS
    # already shown in this chat: not shown again
    _, vids = video_service.topic_videos("how are placements at SRU?", exclude={FEATURED_PLACEMENTS})
    assert vids and all(v["id"] != FEATURED_PLACEMENTS for v in vids)


# ---- in a chat (AI answers off in tests; a stand-in model for the questions the model answers) ---------------------
async def _chat(messages, profile=None, away_minutes=None):
    session, conv = f"vpw-{uuid.uuid4().hex[:8]}", f"conv-{uuid.uuid4().hex[:8]}"
    if profile:
        await memory.update_profile(session, welcome_actions_shown=True, **profile)
    if away_minutes is not None:
        pr = await memory.get_profile(session)
        pr["last_active_at"] = int(time.time() - away_minutes * 60)
        await memory._save_profile(session, pr)
    out = []
    for m in messages:
        events = [e async for e in run_agent(m, session, conv, client=RecordingModel())]
        done = next(e for e in events if e["type"] == "done")
        streamed = "".join(e.get("delta") or "" for e in events if e["type"] == "token")
        out.append((done, streamed))
    return session, out


def _types(done):
    return [c.get("type") for c in done.get("cards") or []]


@pytest.mark.asyncio
async def test_chat_placements_keep_the_poster_inside_one_guide_and_videos_on_request():
    _, [(done, _), (requested, _)] = await _chat(["how are placements?", "show me placement videos"])
    assert _types(done) == ["campus_guide"]
    assert done["cards"][0]["poster"]["image_url"] == "/placements-three-years.png"
    assert "video_recommendations" in _types(requested)
    assert requested["cards"][0]["videos"][0]["id"] == FEATURED_PLACEMENTS


@pytest.mark.asyncio
async def test_chat_placement_quality_question_gives_context_without_extra_media():
    _, [(done, _)] = await _chat(["is placement good at SRU?"])
    assert _types(done) == ["campus_guide"]
    assert "mock interviews" in done["answer"] and "paid internships" in done["answer"]


@pytest.mark.asyncio
async def test_chat_the_poster_is_not_repeated_on_a_follow_up():
    _, [(first, _), (second, _)] = await _chat(["how are placements?", "what about internships?"])
    assert first["cards"][0].get("poster")
    assert not any(c.get("poster") or c.get("type") == "placement_highlights" for c in second["cards"])


@pytest.mark.asyncio
async def test_chat_asked_for_hostel_videos_gets_the_videos():
    _, [(done, _)] = await _chat(["show me hostel videos"])
    assert _types(done)[:1] == ["video_recommendations"]


@pytest.mark.asyncio
@pytest.mark.parametrize("message", ["I got 85% will I get placed?", "what is the fee for CSE"])
async def test_chat_no_videos_for_marks_or_fees(message):
    _, [(done, _)] = await _chat([message])
    assert "video_recommendations" not in _types(done)


# ---- a returning student ------------------------------------------------------------------------------------------
def test_minutes_away_and_the_words_for_the_gap():
    now = time.time()
    assert memory.minutes_away({}) is None and memory.minutes_away({"last_active_at": "x"}) is None
    assert memory.minutes_away({"last_active_at": now - 7200}, now=now) == pytest.approx(120)
    assert agent._gap_words(45) == "a little while"
    assert agent._gap_words(5 * 60) == "a few hours"
    assert agent._gap_words(26 * 60) == "a day"
    assert agent._gap_words(3 * 24 * 60) == "3 days"


def test_who_counts_as_returning():
    old = int(time.time() - 2 * 3600)
    assert config.RECOVERY_RESUME_AFTER_MINUTES == 30
    assert agent._returning({"name": "Kiran Rao", "last_active_at": old})[0] == "Kiran"
    assert agent._returning({"name": "Kiran Rao", "last_active_at": int(time.time() - 600)}) is None   # 10 minutes
    assert agent._returning({"last_active_at": old}) is None                                       # no name
    assert agent._returning({"name": "Kiran Rao", "last_active_at": old, "address_by_name": False}) is None
    assert agent._returning({"name": "Kiran Rao"}) is None                                         # never stamped


def _feed(greeter, events):
    out = []
    for ev in events:
        out += greeter.feed(ev)
    return out


def _tokens(text, size=7):
    return [{"type": "token", "delta": text[i:i + size]} for i in range(0, len(text), size)]


def test_the_welcome_opens_the_reply_and_the_saved_text_matches_what_was_shown():
    reply = "Sure! The hostel fee depends on the room type you choose; here are the options for this year."
    card = {"type": "card", "card": {"type": "hostel_facilities"}}
    events = [card] + _tokens(reply) + [{"type": "done", "answer": reply}]
    out = _feed(agent._WelcomeBack(("Kiran", 120.0)), events)
    assert out[0] is card                                  # cards are never held back
    shown = "".join(e.get("delta") or "" for e in out if e["type"] == "token")
    done = out[-1]
    assert shown == done["answer"]
    assert done["answer"].startswith("Welcome back, Kiran!\n\nThe hostel fee depends")   # "Sure!" dropped


@pytest.mark.parametrize("reply", [
    "Welcome back, Kiran! Shall we pick up where we left off?",
    "Hi Kiran! Good to see you again. What would you like to know?",
    "Kiran, the hostel fee for this year is in the card below.",
])
def test_a_reply_that_already_greets_is_not_greeted_twice(reply):
    out = _feed(agent._WelcomeBack(("Kiran", 120.0)), _tokens(reply) + [{"type": "done", "answer": reply}])
    assert out[-1]["answer"] == reply
    assert "".join(e.get("delta") or "" for e in out if e["type"] == "token") == reply


def test_no_welcome_for_a_student_who_is_not_returning():
    reply = "The hostel fee depends on the room type you choose."
    events = _tokens(reply) + [{"type": "done", "answer": reply}]
    assert _feed(agent._WelcomeBack(None), events) == events


@pytest.mark.asyncio
async def test_chat_a_student_back_after_two_hours_is_welcomed_once():
    _, [(hi, shown), (again, _)] = await _chat(["hi", "hi"], profile={"name": "Kiran Rao"}, away_minutes=120)
    assert hi["answer"].startswith("Welcome back, Kiran!") and shown.strip() == hi["answer"].strip()
    assert "welcome back" not in again["answer"].lower()


@pytest.mark.asyncio
async def test_chat_a_question_after_days_away_opens_with_the_welcome():
    _, [(done, shown)] = await _chat(["what is the hostel fee?"], profile={"name": "Kiran Rao"},
                                     away_minutes=3 * 24 * 60)
    assert done["answer"].startswith("Welcome back, Kiran!")
    assert shown.strip() == done["answer"].strip()


@pytest.mark.asyncio
@pytest.mark.parametrize("profile, away", [({"name": "Kiran Rao"}, 10), ({}, 120), ({"name": "Kiran Rao"}, None)])
async def test_chat_no_welcome_back_within_the_break_without_a_name_or_a_first_visit(profile, away):
    _, [(done, _)] = await _chat(["hi"], profile=profile or None, away_minutes=away)
    assert "welcome back" not in done["answer"].lower()


@pytest.mark.asyncio
async def test_the_last_visit_is_stamped_only_for_a_named_student_and_not_on_every_turn():
    nameless = f"vpw-{uuid.uuid4().hex[:8]}"
    await memory.touch_active(nameless)
    assert "last_active_at" not in await memory.get_profile(nameless)
    named = f"vpw-{uuid.uuid4().hex[:8]}"
    await memory.update_profile(named, name="Kiran Rao")
    await memory.touch_active(named)
    stamp = (await memory.get_profile(named))["last_active_at"]
    assert abs(stamp - time.time()) < 5
    pr = await memory.get_profile(named)
    pr["last_active_at"] = stamp - 60          # one minute ago: within 5 minutes, not written again
    await memory._save_profile(named, pr)
    await memory.touch_active(named)
    assert (await memory.get_profile(named))["last_active_at"] == stamp - 60


def test_the_model_never_sees_the_raw_timestamp_but_knows_the_student_is_back():
    profile = {"name": "Kiran Rao", "last_active_at": int(time.time() - 7200)}
    assert "last_active_at" not in build_system_prompt(profile)
    note = agent._conversation_note({}, profile, [{"role": "model", "text": "Hi Kiran!"}])
    assert 'The app opens this reply with "Welcome back, Kiran!"' in note
    assert "do not greet or welcome them again" in note


@needs_db
def test_the_welcome_back_panel_counts_as_the_greeting():
    """The page asks "continue or start fresh?" with its own welcome ("Hey Kiran! Welcome back."): once it has the
    recovery context, the reply that follows does not welcome the student a second time."""
    sid = f"mem-panel-{uuid.uuid4().hex[:12]}"

    async def body():
        try:
            await _make_conversation(sid, "Placements", [("user", "placements", _ago(hours=3)),
                                                         ("assistant", "...", _ago(hours=3))])
            await memory.update_profile(sid, name="Kiran Rao")
            pr = await memory.get_profile(sid)
            pr["last_active_at"] = int(time.time() - 3 * 3600)
            await memory._save_profile(sid, pr)
            assert agent._returning(await memory.get_profile(sid))
            ctx = await recovery_service.get_recovery_context(sid)
            return ctx, await memory.get_profile(sid)
        finally:
            await _cleanup(sid)

    ctx, profile = _run_db(body())
    assert ctx.has_resumable_conversation and ctx.offer_choice
    assert agent._returning(profile) is None


def test_weighing_up_two_courses_gets_no_video():
    from app.services import video_service
    for question in ("I am comparing B.Tech CSE and AI & ML", "Which is better, CSE or ECE?",
                     "difference between CSE and data science", "I am confused between CSE and AI"):
        assert video_service.topic_videos(question) == (None, []), question
    assert video_service.topic_videos("Tell me about B.Tech CSE")[1]        # the owner's course videos stay
    assert video_service.topic_videos("Why is SRU better? Show me placements")[0] == "Placements & Careers"
