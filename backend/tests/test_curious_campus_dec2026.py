"""Phase 3 of docs/101 (15 Dec 2026, owner): clubs and events answers that build curiosity.

A clubs question gets 3-4 clubs that fit the student, the total and an invitation to discover the rest when they
join, not all 39 at once; the full list comes when asked for. Events: four highlights, a few more named, the
invitation. With AI answers on, the model writes from the full official list (facts) and highlights the same clubs (note), fitting the
student said; the fixed text is the fallback. Every club and event comes from the official data (no invented ones).
"""
import uuid

import pytest
from google.genai import types

from app.services import app_settings
from app.sru_agent import campus_life
from app.sru_agent.agent import run_agent

CLUB_NAMES = {c[1] for c in campus_life.CLUBS}


def _bold_names(text):
    import re
    return re.findall(r"\*\*([^*]+?)(?::)?\*\*", text)


# ------------------------------------------------------------------ clubs
def test_a_general_clubs_question_gets_a_few_clubs_and_the_invitation():
    ans = campus_life.answer("clubs", "what clubs are there")
    assert "39 student clubs" in ans.text
    picked = [n for n in _bold_names(ans.text) if n in CLUB_NAMES]
    assert 3 <= len(picked) <= 4
    assert "35 more" in ans.text and "38" not in ans.text and "when you join" in ans.text and "See you on campus" in ans.text
    assert ans.text.rstrip().endswith("?")
    assert "All 39 clubs" in ans.chips and len(ans.chips) <= 4
    # the model gets every official club to choose from, and how to write it
    assert all(name in ans.facts for name in CLUB_NAMES)
    assert "Highlight these clubs, in this order" in ans.note and "Never list all of them" in ans.note


@pytest.mark.parametrize("programme, first_chip, must_include", [
    ("btech_cse", "Tech clubs", "Google Developers Club"),
    ("bba", "Business & leadership clubs", "Startup & Innovation Club"),
    ("B.Des", "Culture & creativity clubs", "Designing and Branding Club"),
])
def test_the_clubs_fit_the_students_programme(programme, first_chip, must_include):
    ans = campus_life.answer("clubs", "what clubs are there", interest=programme)
    assert f"**{must_include}:**" in ans.text
    assert ans.chips[0] == first_chip


def test_admin_featured_clubs_lead_when_the_programme_is_unknown(monkeypatch):
    real = app_settings.get
    monkeypatch.setattr(app_settings, "get", lambda k: ["Yoga Club", "Drama Club", "Not A Club"]
                        if k == "featured_clubs" else real(k))
    ans = campus_life.answer("clubs", "what clubs are there")
    assert "**Yoga Club:**" in ans.text and "**Drama Club:**" in ans.text and "Not A Club" not in ans.text


@pytest.mark.parametrize("message", ["show all clubs", "All 39 clubs", "full list of clubs", "list all the clubs"])
def test_the_full_list_when_asked_for(message):
    ans = campus_life.answer("clubs", message)
    assert "Google Developers" in ans.text and "Gardening" in ans.text and "Startup & Innovation" in ans.text
    assert not ans.facts                      # the model rewrites the full list itself, nothing is held back


def test_the_full_list_asked_again_is_not_a_recap():
    full = campus_life.answer("clubs", "show all clubs")
    assert campus_life.recap("clubs", full, "show all clubs") is full


def test_a_specific_club_or_group_is_unchanged():
    assert campus_life.answer("clubs", "is there a dance club").text.startswith("Yes, SR University has the **Dance Club**")
    tech = campus_life.answer("clubs", "tech clubs").text
    assert "Google Developers Club" in tech and "Dance Club" not in tech
    chess = campus_life.answer("clubs", "is there a chess club")
    assert "can’t confirm whether SR University has a **Chess** club" in chess.text
    assert "can’t confirm whether SR University has a **Chess** club" in chess.facts         # the model keeps the honest answer first


def test_the_settings_accept_featured_clubs():
    from app.schemas.chat_settings import ChatSettingsUpdate
    assert app_settings.ChatSettings().featured_clubs == []
    assert ChatSettingsUpdate(featured_clubs=["Yoga Club"]).featured_clubs == ["Yoga Club"]
    with pytest.raises(Exception):
        ChatSettingsUpdate(featured_clubs=["a"] * 7)


# ------------------------------------------------------------------ events
def test_events_show_four_highlights_and_the_invitation():
    ans = campus_life.answer("events", "what events happen at SRU")
    assert "50+ events" in ans.text and "Sparkrill" in ans.text and "Lumina – Hostel Night" in ans.text
    assert ans.text.count("\n• ") <= 4
    assert "when you join" in ans.text and ans.text.rstrip().endswith("?")
    assert ans.event_ids[0] == "sparkrill"
    assert "Highlight only 3-4 of these events" in ans.note
    assert all(e["title"] in ans.facts for e in campus_life.events())


def test_campus_life_overview_invites_to_explore():
    ans = campus_life.answer("campus_life", "how is campus life")
    assert "discover when you join" in ans.text and ans.text.rstrip().endswith("?")


# ------------------------------------------------------------------ in the chat
def _text(text):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part.from_text(text=text)]))])


class ProdModel:
    def __init__(self):
        self.calls, self.briefs = 0, []
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        self.calls += 1
        self.briefs.append(str(getattr(config, "system_instruction", "") or "")
                           + "".join(p.text or "" for c in contents for p in c.parts))
        return _text("SR University has 39 student clubs. A few you might enjoy: the AI & ML Club. Which kind "
                     "would you like to explore?")


async def _chat(messages, model=None):
    session, conv = f"curious-{uuid.uuid4().hex[:8]}", f"conv-{uuid.uuid4().hex[:8]}"
    out = []
    for m in messages:
        events = [e async for e in run_agent(m, session, conv, client=model or ProdModel())]
        out.append(next(e for e in events if e["type"] == "done"))
    return out


@pytest.mark.asyncio
async def test_chat_clubs_then_yes_to_all_after_a_specific_club():
    club, yes = await _chat(["is there a dance club", "yes"])
    assert club["answer"].rstrip().endswith("all 39 clubs?")
    assert "Gardening" in yes["answer"] and "Startup & Innovation" in yes["answer"]


@pytest.mark.asyncio
async def test_chat_model_gets_the_clubs_list_and_the_note(monkeypatch):
    real = app_settings.get
    monkeypatch.setattr(app_settings, "get", lambda k: True if k == "ai_answers" else real(k))
    model = ProdModel()
    (done,) = await _chat(["what clubs are there?"], model=model)
    assert model.calls >= 1
    brief = "\n".join(model.briefs)
    assert "Highlight these clubs, in this order" in brief and "Gardening Club" in brief
    assert "Google Developers Club, AI & ML Club, Startup & Innovation Club, Sangeetam Club" in brief


def test_the_model_note_follows_the_programme_and_the_admin_choice(monkeypatch):
    bba = campus_life.answer("clubs", "what clubs are there?", interest="bba")
    assert "Startup & Innovation Club, Finance Club, Marketing Club, Dance Club" in bba.note
    real = app_settings.get
    monkeypatch.setattr(app_settings, "get", lambda k: ["Yoga Club", "Drama Club"] if k == "featured_clubs" else real(k))
    featured = campus_life.answer("clubs", "what clubs are there?")
    assert "these clubs, in this order, one short line each in the facts' words: Yoga Club, Drama Club." in featured.note
    named = campus_life.answer("clubs", "I like coding and startups, what clubs are there?")
    assert "see you on campus" in named.note and "all 39 clubs" in named.note


# ---- understanding what the student says before the question (15 Dec 2026) ----

def test_a_stated_interest_is_context_not_a_second_question():
    from app.sru_agent import compound
    for msg in ("I like coding and startups, what clubs are there?",
                "I love music, is there a club for it?",
                "I'm into photography. Which clubs can I join?",
                "my hobby is dancing, what clubs do you have?"):
        assert compound.model_note(msg) is None, msg
    # real second questions still split
    assert compound.model_note("I like coding, what are the fees and is hostel available?")
    assert compound.model_note("what are the fees and hostel charges?")


def test_every_club_the_student_names_is_highlighted():
    ans = campus_life.answer("clubs", "I like coding and startups, what clubs are there?")
    assert "**Coding Club:**" in ans.text and "**Startup & Innovation Club:**" in ans.text
    assert ans.text.index("Coding Club") < ans.text.index("Startup & Innovation Club")
    assert "See you on campus soon!" in ans.text
    assert ans.text.rstrip().endswith("all 39 clubs?")         # a "yes" then opens the full list
    two = campus_life.answer("clubs", "music and dance clubs?")
    assert "Sangeetam Club" in two.text and "Dance Club" in two.text


def test_a_named_club_is_a_new_question_not_a_recap():
    full = campus_life.answer("clubs", "I like coding and startups, what clubs are there?")
    assert campus_life.recap("clubs", full, "I like coding and startups, what clubs are there?") is full
