"""SRU's campus tour video ("SRU Campus Life | 1st Year Student Experience"), asked for on 25 Dec 2026: under the approved
"Why choose SRU?" answers (test_why_sru_protected.py), first for general questions about SRU and its campus, and never
under a question about something else."""
import random

import pytest

from app.services import video_service
from app.sru_agent import agent, tools, university_overview
from tests.journeys import Chat, public_chat  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")

TOUR = "tEeZIPsLp4E"


def chosen(question, exclude=frozenset()):
    topic, videos = video_service.topic_videos(question, exclude, about_sru=university_overview.matches(question))
    return topic, [v["id"] for v in videos]


def ids(shown):
    return [v["id"] for c in shown.cards for v in ((c.get("data") or c).get("videos") or [])]


async def test_the_video_is_in_the_official_list_once_and_leads_its_topic():
    rows = [v for v in video_service.load_videos() if v["id"] == TOUR]
    assert len(rows) == 1 and rows[0]["title"].startswith("SRU Campus Life | 1st Year Student Experience")
    assert video_service.lead_video(video_service.CAMPUS_TOPIC)["id"] == TOUR
    assert not video_service.is_event_or_fest_video(rows[0])


@pytest.mark.parametrize("question", [
    "why should I choose this university?", "why this university?", "What makes SRU different?", "Tell me about SRU",
    "Is SRU good?", "Should I join SRU?", "Would you recommend SRU?", "Why SRU for research?",
    "How is campus life at SRU?", "How is the campus?", "What facilities are there on campus?",
    "What is a typical day like at SRU?", "What is the complete SRU experience?", "campus tour",
    "What is student life like for first year students?", "How is the 1st year experience?"])
async def test_a_general_question_about_sru_or_its_campus_opens_with_the_tour(question):
    assert chosen(question)[1][:1] == [TOUR]
    assert TOUR not in chosen(question, {TOUR})[1]


@pytest.mark.parametrize("question", [
    "What is the B.Tech fee?", "What is the first year fee?", "How do I apply?",
    "How far is the campus from the railway station?", "I got 85% in 1st year, can I join?", "Why SRU for MBA?",
    "Why SRU for placements?", "How are placements?", "How is the hostel?", "Tell me about the fests", "What is LUMINA?",
    "What sports are there?", "What are SRU rankings?", "Who is the founder of SRU?", "How is the School of Agriculture?",
    "How are the reviews of SRU?", "What clubs are there?", "Is the campus safe?"])
async def test_a_question_about_something_else_does_not_get_it(question):
    assert TOUR not in chosen(question)[1]


async def test_an_opinion_question_also_brings_a_student_or_parent():
    topic, videos = chosen("Is SRU good?")
    assert topic == video_service.TESTIMONIALS_TOPIC and len(videos) == 2
    assert video_service.video_by_id(videos[1])["category"] == topic


@pytest.mark.parametrize("seed", range(5))
async def test_asking_to_see_the_campus_opens_with_the_tour_and_varies_the_other_video(seed, monkeypatch):
    monkeypatch.setattr(video_service, "_rng", random.Random(seed))
    shown = await tools.tool_get_university_videos({"topic": "campus tour"}, {})
    assert [v["id"] for v in shown["videos"]][0] == TOUR and len(shown["videos"]) == 2
    assert video_service.get_keyword_videos("show me the campus")[0]["id"] == TOUR
    night = video_service.get_keyword_videos("show me the campus night view")
    assert all("night" in v["title"].lower() for v in night)


async def test_hiding_the_video_in_the_admin_page_removes_it_everywhere(monkeypatch):
    from app.services import app_settings
    monkeypatch.setattr(app_settings, "get", lambda key: {"hidden": [TOUR]} if key == "videos" else None)
    assert video_service.lead_video(video_service.CAMPUS_TOPIC) is None
    assert chosen("Tell me about SRU") == (None, [])
    assert chosen("How is the campus?")[1] and TOUR not in chosen("How is the campus?")[1]


@pytest.mark.usefixtures("public_chat")
@pytest.mark.parametrize("question", ["Tell me about SRU", "Is SRU good?", "How is campus life at SRU?"])
async def test_the_chat_shows_it_once(question):
    chat = Chat()
    first = await chat.say(question)
    assert first.text and ids(first)[:1] == [TOUR] and len(first.cards) == 1
    await chat.give(name="Asha")
    assert TOUR not in ids(await chat.say("What makes SRU different?"))


@pytest.mark.usefixtures("public_chat")
@pytest.mark.parametrize("question", ["What is the B.Tech CSE fee?", "How big is the campus?", "Is there a library?",
                                      "Where is the campus?", "What clubs are there?", "How is the hostel?"])
async def test_the_chat_leaves_it_out_of_specific_answers(question):
    assert TOUR not in ids(await Chat().say(question))


async def test_agent_has_no_second_copy_of_the_video_id():
    assert TOUR not in open(agent.__file__, encoding="utf-8").read()
