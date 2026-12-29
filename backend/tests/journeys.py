"""A whole chat the way the page has it, for tests: the public settings, the same request model, the same stream, and
what a student would see on the screen after each turn (docs/116).

    chat = Chat()
    shown = await chat.say("Where is SRU?")
    shown = await chat.tap("Not now", contact_action="phone_skipped")

Runs offline. The model is unavailable unless a test gives scripted answers, so what is checked is the behaviour of
the code: what is asked, kept, held back, offered or counted. The names and numbers are made up."""
from __future__ import annotations

import asyncio
import json
import random
import uuid

import pytest

import app.main  # noqa: F401  (wires the turn logger, conversation resolver and history loader)
from google.genai import types

from app.sru_agent import agent, memory
from app.sru_agent import router as agent_router

PUBLIC = dict(ai_answers=True, suggestion_chips="next_steps", fee_questions="evaluate_first")


class Model:
    """Stands in for Gemini. With no answers left it is overloaded, as the free service sometimes is."""

    def __init__(self, *answers: str):
        self.answers, self.prompts, self.asked = list(answers), [], []
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        self.prompts.append(str(config.system_instruction))
        self.asked.append("\n".join(p.text or "" for c in contents if not isinstance(c, str)
                                    for p in (getattr(c, "parts", None) or [])))
        if not self.answers:
            raise Overloaded("503 UNAVAILABLE. The model is overloaded.")
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[types.Part.from_text(text=self.answers.pop(0))]))])


class Overloaded(Exception):
    code = 503


def only_the_tour(cards) -> bool:
    """An approved "Why choose SRU?" answer brings one card: SRU's campus tour video (SRU, 25 Dec 2026)."""
    return [(c["type"], c["title"], [v["id"] for v in c["videos"]]) for c in cards or []] == [
        ("video_recommendations", "Campus tour", ["tEeZIPsLp4E"])]


def phone() -> str:
    """A made-up mobile number that no other test uses."""
    return "9" + "".join(random.choice("0123456789") for _ in range(9))


@pytest.fixture
async def public_chat(monkeypatch):
    """Production chat settings, the production wiring to the test database, and a model that is overloaded until a
    test gives it answers: public_chat.answers.append("...")."""
    from app.db.session import engine
    from app.services import app_settings
    from app.services.agent_bridge import wire_agent_callbacks
    await engine.dispose(close=False)
    before = (agent_router._conversation_resolver, agent_router._on_turn_complete)
    wire_agent_callbacks()
    app_settings.set_for_tests(**PUBLIC)
    monkeypatch.setattr(agent.config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(agent.config, "AGENT_RETRY_DELAYS", ())
    model = Model()
    monkeypatch.setattr(agent, "get_client", lambda *a, **k: model)
    monkeypatch.setattr(memory, "allow_request", _always)
    yield model
    await _everything_saved()            # nothing of this chat may still be running when the next test starts
    agent_router._conversation_resolver, agent_router._on_turn_complete = before
    await engine.dispose(close=False)


async def _everything_saved() -> None:
    for _ in range(500):
        if not agent_router._turn_queues:
            break
        await asyncio.sleep(0.02)
    await memory.flush_state_writes()
    await memory.flush()                 # telemetry, shown cards and the other saves too


async def _always(*_a, **_k):
    return True


class Shown:
    """What one turn put on the screen."""

    def __init__(self, events: list[dict]):
        self.events = events
        self.done = events[-1] if events else {}

    @property
    def text(self) -> str:
        return self.done.get("answer") or self.done.get("detail") or ""

    @property
    def streamed(self) -> str:
        return "".join(e.get("delta") or "" for e in self.events if e.get("type") == "token")

    @property
    def chips(self) -> list[str]:
        return list(self.done.get("suggestions") or [])

    @property
    def cards(self) -> list[dict]:
        """Every card of the turn, streamed ones too: the page draws a card as soon as it arrives."""
        kept, seen = [], set()
        for card in [e["card"] for e in self.events if e.get("type") == "card"] + list(self.done.get("cards") or []):
            mark = json.dumps(card, sort_keys=True, default=str)
            if mark not in seen:
                seen.add(mark)
                kept.append(card)
        return kept

    @property
    def types(self) -> list[str]:
        return [c.get("type") for c in self.cards]

    @property
    def options(self) -> list[str]:
        """The choices drawn inside the cards."""
        out = []
        for card in self.cards:
            for option in card.get("options") or []:
                out.append(option.get("label") if isinstance(option, dict) else option)
        return out

    @property
    def name_asked(self) -> bool:
        """The optional name question, wherever it is drawn."""
        return bool(self.done.get("name_invitation")) or any(
            c.get("type") == "contact_details_form" and c.get("reason") == "introduction" for c in self.cards)

    @property
    def phone_form(self) -> dict | None:
        return next((c for c in self.cards if c.get("type") == "contact_details_form"
                     and c.get("reason") != "introduction"), None)

    @property
    def offer(self) -> dict | None:
        """The optional "a counsellor can check and call you" card."""
        return next((c for c in self.cards if c.get("type") == "counsellor_update"), None)

    @property
    def everything(self) -> str:
        """All words of the turn, for "never shown" checks (partial text included)."""
        return json.dumps(self.events, ensure_ascii=False, default=str)

    def __repr__(self):
        return f"<{self.text!r} cards={self.types} chips={self.chips} name={self.name_asked}>"


async def answers_the_name_question(done: dict, session: str, name: str = "Asha") -> None:
    """The chat waits for a name once Buddy has asked for it, so a journey about something else gives one, as a student
    does in the form under the answer."""
    if done.get("name_invitation"):
        await memory.update_profile(session, name=name)


class Chat:
    def __init__(self, session: str | None = None, conversation: str | None = None, *, gives_name: bool = False):
        self.session = session or f"journey-{uuid.uuid4().hex}"
        self.conversation = conversation
        self.gives_name = gives_name                  # answer the name question as soon as it is asked

    async def send(self, message: str, *, source="typed", request=None, saved=False, **fields) -> Shown:
        fields.setdefault("turn_key", uuid.uuid4().hex)
        body = agent_router.AgentRequest(session_id=self.session, message=message, source=source,
                                         conversation_id=fields.pop("conversation_id", self.conversation), **fields)
        response = await agent_router.agent_stream(body, request)
        events = []
        async for chunk in response.body_iterator:
            for line in str(chunk).splitlines():
                if line.startswith("data: "):
                    events.append(json.loads(line[6:]))
        done = events[-1] if events else {}
        self.conversation = done.get("conversation_id") or self.conversation
        if saved:
            await self.saved()
        if self.gives_name:
            await answers_the_name_question(done, self.session)
        return Shown(events)

    async def say(self, message: str, **fields) -> Shown:
        return await self.send(message, **fields)

    async def tap(self, label: str, **fields) -> Shown:
        return await self.send(label, source="button", **fields)

    async def confirm(self, card: dict, *, name: str | None = None, number: str | None = None, **fields) -> Shown:
        """The student taps "Confirm request" on this offer, with only the details they typed into it."""
        form = {"offer_id": card["offer_id"], "consent": True, "phone_last4": card.get("phone_last4"),
                **({"name": name} if name else {}), **({"phone": number} if number else {})}
        return await self.send("Request a counsellor update", source="button", counsellor_update=form, **fields)

    async def dismiss(self, card: dict) -> None:
        """The student taps "Not now" on this offer."""
        await agent_router.decline_callback_offer(agent_router.OfferDeclined(
            session_id=self.session, conversation_id=self.conversation, offer_id=card["offer_id"]))

    async def saved(self) -> None:
        """Wait until the turns are in the database."""
        await _everything_saved()

    async def profile(self) -> dict:
        return await memory.get_profile(self.session)

    async def state(self) -> dict:
        return await memory.get_conversation_state(self.session, self.conversation)

    async def give(self, *, name: str | None = None, number: str | None = None) -> None:
        """What the contact form saves (the form itself has its own endpoint and tests)."""
        await memory.update_profile(self.session, **{k: v for k, v in (("name", name), ("phone", number)) if v})

    async def reopened(self) -> list:
        """The messages the page gets when this chat is opened again."""
        from app.db.session import async_session_factory
        from app.services import conversation_service
        await self.saved()
        async with async_session_factory() as db:
            detail = await conversation_service.get_conversation(db, uuid.UUID(self.conversation), self.session)
        return detail.messages if detail else []
