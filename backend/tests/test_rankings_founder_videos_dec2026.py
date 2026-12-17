"""15 Dec 2026, from the owner: the 2025-26 rankings list, the founder, and ranking questions that showed no video.

* Knowledge: handbook 20 (registered for indexing) and verified facts for THE Asia / subject rankings 2026, the THE
  Impact SDG ranks and the founder; QS Asia 2027 is "19th among State Private Universities in India".
* Videos: "rank" and numbers ("NIRF 2025") used to block every video, and no topic held ranking videos. Ranking and
  founder questions now get official @SRUniversity videos of their own topic; scholarship-rank questions still get none.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from pathlib import Path

import pytest

from app.services import app_settings, video_service
from app.sru_agent import fact_service, flow_helpers, memory, quick_facts

BACKEND = Path(__file__).resolve().parents[1]
FACTS = {f["fact_id"]: f for f in
         json.loads((BACKEND / "app/sru_agent/knowledge_base/verified_facts.json").read_text())["facts"]}
HANDBOOK = BACKEND / "app/sru_agent/knowledge_base/20_rankings_achievements_and_founder_2025_26.md"
NEW_VIDEOS = {"Fhr6ykXfoU4", "yQWuzpsL_PQ", "0AywNhm9FYo", "FvN2BVtPmPk", "xp1RTWE-ZkI", "bcdRywJ2gNA"}


# ---- knowledge ---------------------------------------------------------------------------------------------------
def test_handbook_20_is_registered_and_states_the_owner_list():
    from app.sru_agent import knowledge
    knowledge.reload()
    hits = knowledge.search("founder Sri A. Varada Reddy", k=8)
    assert any(hit["source"] == HANDBOOK.name for hit in hits)
    text = HANDBOOK.read_text()
    for phrase in ("91st rank in the Engineering category", "101-150 rank band in the University category",
                   "701-710 rank band", "19th position among State Private Universities in India",
                   "801-1000 band globally", "7th among private universities in India", "351-400 band",
                   "21st among Indian universities", "18th among Indian universities", "24th among Indian institutions",
                   "540th globally", "16th among Indian institutions", "Sri A. Varada Reddy",
                   "Sri Rajeshwara Educational Society (SR Educational Academy)"):
        assert phrase in text, phrase


def test_sdg_goals_carry_their_un_numbers():
    text = HANDBOOK.read_text()
    for row in ("| SDG 12: Responsible Consumption and Production | 2nd | 76th |", "| SDG 4: Quality Education | 39th |",
                "| SDG 5: Gender Equality | 42nd |", "| SDG 3: Good Health and Well-Being | 63rd | 801-1000 |"):
        assert row in text, row
    sdg = FACTS["fact.rankings.the_impact_sdg_2026"]["statement"]
    assert "Quality Education (SDG 4)" in sdg and "Gender Equality (SDG 5)" in sdg and "(SDG 3) 63rd" in sdg
    assert "SDG 6) 39th" not in sdg and "63th" not in sdg


def test_new_facts_and_their_status():
    assert "19th position among State Private Universities in India" in FACTS["fact.rankings.qs_asia_2027"]["statement"]
    subjects = FACTS["fact.rankings.the_asia_and_subjects_2026"]
    assert "351–400" in subjects["statement"] and "21st among Indian universities" in subjects["statement"]
    # ranks only the university's own list states are attributed, never presented as independently verified
    assert subjects["verification_status"] == "university_reported"
    assert FACTS["fact.rankings.the_impact_sdg_2026"]["verification_status"] == "university_reported"
    founder = FACTS["fact.about.founder"]
    assert founder["verification_status"] == "verified" and founder["metadata"]["aspect"] == "about"
    assert "Founder and Chairman of the Sri Rajeshwara Educational Society" in founder["statement"]


@pytest.mark.parametrize("question,fact_id", [
    ("SRU subject rankings in computer science", "fact.rankings.the_asia_and_subjects_2026"),
    ("SDG ranking of SRU", "fact.rankings.the_impact_sdg_2026"),
    ("THE Asia ranking of SRU", "fact.rankings.the_asia_and_subjects_2026"),
    ("who is the founder of SRU", "fact.about.founder"),
])
def test_questions_find_the_new_facts(question, fact_id):
    picked = fact_service.retrieve(question, k=4, aspects=fact_service.detect_aspects(question))
    assert fact_id in [f.fact_id for f in picked]


@pytest.mark.parametrize("question", ["who is the founder of SRU", "who founded sr university",
                                      "who is the chairman of SRU", "sru founder name"])
def test_founder_answer_in_the_owner_wording(question):
    ans = quick_facts.answer(question)
    assert ans is not None
    assert ans.text.startswith("The founder of SR University is **Sri A. Varada Reddy**")
    for phrase in ("Founder and Chairman", "Sri Rajeshwara Educational Society (SR Educational Academy)",
                   "oversees its operations", "1976", "**Chancellor**"):
        assert phrase in ans.text, phrase


# ---- videos ------------------------------------------------------------------------------------------------------
def test_new_videos_are_official_and_in_admin_topics():
    vids = {v["id"]: v for v in video_service.load_videos(force_reload=True)}
    for vid in NEW_VIDEOS:
        v = vids[vid]
        assert v["channel_url"] == "https://www.youtube.com/@SRUniversity/videos"
        assert v["url"] == f"https://www.youtube.com/watch?v={vid}"
        assert v["category"] in app_settings.VIDEO_TOPICS
    assert {"Rankings & Achievements", "Founder & Leadership"} <= set(app_settings.VIDEO_TOPICS)


@pytest.mark.parametrize("question", [
    "what are SRU rankings", "NIRF rank of SRU", "SRU NIRF 2025 rank?", "is SRU ranked in THE world rankings",
    "rankings", "what is the rank of sru", "QS Asia 2027 rank of sr university", "sru achievements",
])
def test_ranking_questions_get_ranking_videos(question):
    topic, vids = video_service.topic_videos(question)
    assert topic == video_service.RANKINGS_TOPIC
    assert vids and all(v["category"] == video_service.RANKINGS_TOPIC for v in vids)


@pytest.mark.parametrize("question", ["who is the founder of SRU", "who founded sr university"])
def test_founder_questions_get_founder_videos(question):
    topic, vids = video_service.topic_videos(question)
    assert topic == video_service.FOUNDER_TOPIC
    assert vids and all(v["category"] == video_service.FOUNDER_TOPIC for v in vids)


@pytest.mark.parametrize("question", [
    "what EAPCET rank do I need for scholarship", "my rank is 5000 what fee", "chancellor merit scholarship",
    "who is the vice chancellor", "NIRF rank and fees", "qs ranking merit scholarship laptop",
])
def test_scholarship_rank_and_other_questions_get_no_ranking_video(question):
    topic, vids = video_service.topic_videos(question)
    assert topic is None and vids == []


def test_a_yes_no_ranking_question_after_fee_talk_still_gets_its_videos():
    async def go():
        sid, conv = f"vid-{uuid.uuid4().hex}", f"conv-{uuid.uuid4().hex[:8]}"
        await memory.update_conversation_state(sid, conv, active_topic="fee")
        first = await flow_helpers._with_topic_videos("Is SRU NIRF ranked?", "Yes: 91st in Engineering.", [], sid, conv)
        again = await flow_helpers._with_topic_videos("what about QS rankings?", "701-710 band.", [], sid, conv)
        gym = await flow_helpers._with_topic_videos("Is there a gym?", "Yes, SRU has a gym.", [], sid, conv)
        return first, again, gym
    first, again, gym = asyncio.run(go())
    assert first and first[0]["type"] == "video_recommendations"
    assert again == []            # one video card per topic per chat
    assert gym == []              # other yes / no questions are still answered in words only
