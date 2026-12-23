"""One send, one answer (docs/116): a retry, a double tap or a slow first try never answers or saves a turn twice."""
import asyncio

import pytest

from app.sru_agent import memory
from tests.journeys import Chat, public_chat  # noqa: F401

pytestmark = [pytest.mark.asyncio(loop_scope="session"), pytest.mark.usefixtures("public_chat")]
KEY = "one-logical-send"


async def test_a_double_tap_answers_once():
    chat = Chat()
    one, two = await asyncio.gather(*(chat.tap("Explore programs offered at SR University", turn_key=KEY,
                                               conversation_id=None) for _ in range(2)))
    assert one.text == two.text and one.done["message_id"] == two.done["message_id"]
    assert sorted(bool(s.done.get("replayed")) for s in (one, two)) == [False, True]
    assert len(await chat.reopened()) == 2


async def test_a_replay_carries_the_same_cards_and_changes_nothing():
    chat = Chat()
    first = await chat.tap("Calculate my scholarship", turn_key=KEY)
    state = await chat.state()
    again = await chat.tap("Calculate my scholarship", turn_key=KEY)
    assert again.cards == list(first.done["cards"]) and again.chips == first.chips
    assert await chat.state() == state


async def test_the_same_words_sent_again_are_a_new_turn():
    chat = Chat()
    first = await chat.say("How big is the campus?")
    second = await chat.say("How big is the campus?")
    assert first.done["message_id"] != second.done["message_id"]


async def test_a_key_belongs_to_its_words_and_its_student():
    chat = Chat()
    await chat.say("How big is the campus?", turn_key=KEY)
    other = await chat.say("Where is SRU located?", turn_key=KEY)
    assert not other.done.get("replayed")
    assert not (await Chat().say("Where is SRU located?", turn_key=KEY)).done.get("replayed")


async def test_a_first_try_that_was_cut_off_does_not_open_a_second_chat():
    class Leaves:
        def __init__(self): self.left = 3

        async def is_disconnected(self):
            self.left -= 1
            return self.left < 0
    chat = Chat()
    from app import security
    real = security.ai_turn_refusal

    async def allowed(*_a, **_k):
        return None
    security.ai_turn_refusal = allowed
    try:
        cut = await chat.send("How big is the campus?", turn_key=KEY, request=Leaves(), conversation_id=None)
    finally:
        security.ai_turn_refusal = real
    assert cut.done.get("type") != "done"
    begun = (await memory.sent_turn(chat.session, KEY, "How big is the campus?")).get("conversation_id")
    again = await chat.send("How big is the campus?", turn_key=KEY, conversation_id=None)
    assert begun and again.done["conversation_id"] == begun and not again.done.get("replayed")


async def test_an_old_key_is_forgotten(monkeypatch):
    chat = Chat()
    await chat.say("How big is the campus?", turn_key=KEY)
    monkeypatch.setattr(memory, "SENT_TURN_SECONDS", -1)
    assert not (await chat.say("How big is the campus?", turn_key=KEY)).done.get("replayed")
