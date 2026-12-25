"""WHY-01 to WHY-10 (docs/116): a standalone "Why choose SRU?" gets one approved answer, exactly, with SRU's campus tour
video under it (SRU, 25 Dec 2026) and nothing else.

The texts are compared with tests/fixtures/why_sru_approved_answers.json, a copy taken when SRU approved the wording.
Never regenerate that copy from a changed source file: change it only when SRU has approved new wording."""
import copy
import hashlib
import json
import random
from pathlib import Path

import pytest

from app.sru_agent import why_sru
from tests.journeys import Chat, only_the_tour, phone, public_chat  # noqa: F401

pytestmark = [pytest.mark.asyncio(loop_scope="session"), pytest.mark.usefixtures("public_chat")]

TILE = "Why should I choose SR University?"
APPROVED = json.loads((Path(__file__).parent / "fixtures" / "why_sru_approved_answers.json").read_text("utf-8"))
TEXTS = set(APPROVED.values())
TOUR = "tEeZIPsLp4E"          # SRU's campus tour video


def alone(shown):
    """Exactly one approved text in the stream and in the final event, the campus tour under it, and nothing else."""
    done = shown.done
    assert done["type"] == "done"
    assert shown.text in TEXTS and shown.streamed == shown.text
    assert done["protected"] == "why_sru"
    assert only_the_tour(shown.cards)
    assert not (shown.chips or done["sources"] or done.get("name_invitation") or done["tools_used"])
    assert not done.get("suggestion_labels") and "_provenance" not in done
    assert {e["type"] for e in shown.events} == {"start", "token", "done"}


def test_the_source_file_is_the_approved_one():
    assert hashlib.sha256(why_sru.DATA.read_bytes()).hexdigest() == \
        "062711b07033f105f1471b5da9b52812090393301224d089eebc13798f33917f"
    assert {str(d["id"]): why_sru.render(d) for d in why_sru.drafts()} == APPROVED and len(APPROVED) == 6


@pytest.mark.parametrize("damage", ["missing", "altered", "duplicated", "added", "short", "empty"])
def test_damaged_wording_is_refused(damage):                                                          # WHY-10
    rows = copy.deepcopy(list(why_sru.drafts()))
    prints = json.loads(why_sru.APPROVED.read_text("utf-8"))["fingerprints"]
    if damage == "missing":
        rows.pop()
    elif damage == "altered":
        rows[2]["points"][4] = rows[2]["points"][4].replace("+", "")
    elif damage == "duplicated":
        rows[1] = {**rows[0], "id": rows[1]["id"]}
    elif damage == "added":
        rows.append({**rows[0], "id": 7, "title": "A seventh"})
    elif damage == "short":
        rows[5]["points"] = rows[5]["points"][:9]
    else:
        rows[3]["intro"] = " "
    with pytest.raises(why_sru.NotApproved):
        why_sru.check(rows, prints)


async def test_damaged_wording_is_never_replaced_by_other_text(monkeypatch, tmp_path):                # WHY-10
    broken = json.loads(why_sru.DATA.read_text("utf-8"))
    broken["drafts"][0]["title"] = "The best university in India"
    (tmp_path / "damaged.json").write_text(json.dumps(broken), "utf-8")
    monkeypatch.setattr(why_sru, "DATA", tmp_path / "damaged.json")
    why_sru.drafts.cache_clear()
    try:
        shown = await Chat().tap(TILE)
        assert shown.text == why_sru.UNAVAILABLE and not shown.cards and not shown.chips
    finally:
        why_sru.drafts.cache_clear()


@pytest.mark.parametrize("seed", range(8))
def test_the_bag_shows_all_six_before_any_comes_back(seed):
    rng, bag, seen = random.Random(seed), None, []
    for _ in range(24):
        number, bag = why_sru.draw(bag, rng=rng)
        seen.append(number)
    for start in range(0, 24, 6):
        assert sorted(seen[start:start + 6]) == [1, 2, 3, 4, 5, 6]
    assert all(a != b for a, b in zip(seen, seen[1:]))


def test_the_order_is_not_fixed():
    orders = set()
    for seed in range(30):
        rng, bag, order = random.Random(seed), None, []
        for _ in range(6):
            number, bag = why_sru.draw(bag, rng=rng)
            order.append(number)
        orders.add(tuple(order))
    assert len(orders) > 20 and len({o[0] for o in orders}) == 6
    assert len({tuple((b - a) % 6 for a, b in zip(o, o[1:])) for o in orders}) > 10


def test_the_same_send_keeps_its_answer():
    first, bag = why_sru.draw(None, "send-1")
    again, same = why_sru.draw(bag, "send-1")
    assert again == first and same == bag
    assert why_sru.draw(bag, "send-2")[0] != first


async def test_the_tile_shows_one_approved_answer_and_nothing_else():      # WHY-01
    alone(await Chat().tap(TILE))


async def test_a_hidden_video_leaves_the_approved_answer_by_itself(monkeypatch):
    from app.services import app_settings
    real = app_settings.get
    monkeypatch.setattr(app_settings, "get", lambda key: {"hidden": [TOUR]} if key == "videos" else real(key))
    shown = await Chat().tap(TILE)
    assert shown.text in TEXTS and shown.done["protected"] == "why_sru" and not shown.cards


async def test_the_next_answer_does_not_bring_the_same_video_again():
    chat = Chat()
    alone(await chat.tap(TILE))
    await chat.give(name="Asha")
    for question in ("Tell me about SRU", "How is the campus?"):
        assert TOUR not in json.dumps((await chat.say(question)).cards), question


@pytest.mark.parametrize("question", [
    "Why should I join SR University?", "Why SRU?", "why only sru", "SRU ni enduku choose cheyali?",
    "SRU ko kyu choose karna?", "SRU ని ఎందుకు ఎంచుకోవాలి?", "SRU को क्यों चुनें?"])
async def test_a_typed_question_takes_the_same_path(question):             # WHY-02, WHY-05
    alone(await Chat().say(question))


async def test_another_chosen_language_does_not_change_the_wording():      # WHY-05
    from app.sru_agent import memory
    chat = Chat()
    await memory.update_profile(chat.session, preferred_language="te", preferred_script="Telu",
                                auto_language_switch=False)
    alone(await chat.say("SRU ni enduku choose cheyali?"))
    alone(await chat.tap(TILE))


async def test_a_question_before_and_after_keeps_the_answer_clean():       # WHY-03
    chat = Chat()
    first = await chat.say("How big is the campus?")
    assert not first.name_asked
    alone(await chat.say("Why only SRU?"))
    assert (await chat.say("Where is SRU located?")).text


async def test_a_returning_student_gets_no_greeting():                     # WHY-04
    import time

    from app.sru_agent import memory
    chat = Chat()
    await memory.update_profile(chat.session, name="Asha Verma", phone=phone(), last_active_at=int(time.time()) - 90000)
    alone(await chat.say("Why SRU?"))


async def test_seven_questions_in_a_row():                                 # WHY-06
    chat, texts = Chat(), []
    for _ in range(7):
        shown = await chat.say("Why SRU?")
        alone(shown)
        texts.append(shown.text)
    assert set(texts[:6]) == TEXTS and texts[6] != texts[5]


async def test_a_retry_a_reload_and_a_reopened_chat_keep_the_answer():     # WHY-07
    chat, key = Chat(), "send-key-000001"
    first = await chat.tap(TILE, turn_key=key, conversation_id=None)
    retry = await chat.tap(TILE, turn_key=key, conversation_id=None)       # the page never saw the first answer
    alone(first)
    assert retry.text == first.text and retry.done["message_id"] == first.done["message_id"]
    assert retry.done["conversation_id"] == first.done["conversation_id"]
    messages = await chat.reopened()
    assert [m.role for m in messages] == ["user", "assistant"]
    answer = messages[-1]
    assert answer.content == first.text and answer.protected == "why_sru"
    assert only_the_tour(answer.cards) and not (answer.suggestions or answer.sources)
    second = await chat.tap(TILE)
    alone(second)
    assert second.text != first.text


async def test_the_bag_survives_a_restart():
    from app.services import agent_profile_store
    assert why_sru.PROFILE_KEY in agent_profile_store.DURABLE_KEYS


@pytest.mark.parametrize("question", [                                     # WHY-08
    "Why SRU for MBA?", "Is SRU good?", "How is SRU different from another college?",
    "Why choose SRU and what is the CSE fee?", "Why choose SRU or KL University?"])
async def test_a_narrower_question_is_not_taken_over(question):
    shown = await Chat().say(question)
    assert shown.text and shown.text not in TEXTS and not shown.done.get("protected")


async def test_an_open_step_stays_open_and_unmentioned():
    chat = Chat()
    await chat.tap("Calculate my scholarship")
    await chat.tap("B.Tech CSE")
    before = (await chat.state()).get("fee_intake")
    alone(await chat.say("Why SRU?"))
    assert (await chat.state()).get("fee_intake") == before


async def test_an_older_offer_cannot_be_accepted_after_it():
    from app.sru_agent import memory
    chat = Chat()
    await chat.say("How big is the campus?")
    await chat.give(name="Asha")
    await memory.update_conversation_state(chat.session, chat.conversation, offer="fee_chart", campus_offer="clubs",
                                           intro_pending="general")
    alone(await chat.say("Why SRU?"))
    state = await chat.state()
    assert not (state.get("offer") or state.get("campus_offer") or state.get("intro_pending"))
