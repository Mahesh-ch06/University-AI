"""Callback offers and the staff queue as one journey, with the real database (docs/116: CALL-01 to 10, STAFF-01 to 08).

The names and numbers are made up and every lead goes to the disposable test database."""
import asyncio
import re
from uuid import UUID

import pytest
from sqlalchemy import delete, select, text

from app.db.session import async_session_factory
from app.models.followup import FollowUp
from app.models.lead import ProspectiveLead as Lead
from app.models.message import Message
from app.services import followup_service
from app.sru_agent import counsellor_updates, interaction, memory
from tests.journeys import Chat, phone, public_chat  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")

GAP = "What is the median salary for ECE?"              # an admissions detail nobody has confirmed: a call may help
NEXT_GAP = "What is the median salary for CSE?"
SUNDAY = "What is on Sunday’s canteen menu?"            # an everyday detail: the answer says so, and that is all


@pytest.fixture
async def number(public_chat):  # noqa: F811
    value = phone()
    yield value
    async with async_session_factory() as db:
        await db.execute(delete(Lead).where(Lead.phone.like(f"%{value[-10:]}")))
        await db.commit()


async def stored(value: str) -> tuple[list, list]:
    async with async_session_factory() as db:
        leads = list(await db.scalars(select(Lead).where(Lead.phone.like(f"%{value[-10:]}"))))
        tasks = list(await db.scalars(select(FollowUp).where(FollowUp.lead_id.in_([row.id for row in leads]))
                                      .order_by(FollowUp.created_at))) if leads else []
    return leads, tasks


# ---- the offer -----------------------------------------------------------------------------------------------------

async def test_the_offer_names_the_missing_detail_and_claims_nothing(number):                         # CALL-01
    chat = Chat()
    shown = await chat.say(GAP)
    offer = shown.offer
    assert "doesn’t specify" in shown.text and "median" in shown.text
    assert "median" in offer["question"] and "ECE" in offer["question"]
    assert not offer.get("review")                     # one choice first: the contact fields are not open
    assert shown.phone_form is None and not shown.name_asked
    assert "will call" not in shown.text and "sent" not in shown.text
    assert await stored(number) == ([], [])


@pytest.mark.parametrize("how", ["tap", "typed"])
async def test_a_declined_offer_stays_away(number, how):                                              # CALL-02
    chat = Chat()
    offer = (await chat.say(GAP)).offer
    if how == "tap":
        await chat.dismiss(offer)
    else:
        said = await chat.say("not now")
        assert not said.cards and not said.name_asked
    other = await chat.say("library timings")
    assert "8:00 AM" in other.text or "8 AM" in other.text
    await chat.give(name="Asha")
    again = await chat.say(NEXT_GAP)
    assert "doesn’t specify" in again.text and again.offer is None    # the answer is the same, without the offer
    await memory.flush_state_writes()
    reopened = Chat(chat.session, chat.conversation)                    # the page is loaded again
    assert (await reopened.say("What is the median salary for EEE?")).offer is None
    late = await reopened.confirm(offer, name="Asha Verma", number=number)
    assert "nothing was sent" in late.text and await stored(number) == ([], [])


@pytest.mark.parametrize("asked,question", [
    (["How are CSE placements?", "I mean the median for CSE. Just the median."], "What is the median salary for B.Tech CSE?"),
    (["What is the average package?", "What about the median?"], "What is the median salary?"),
    (["What is the median salary for ECE?"], "What is the median salary for ECE?"),         # complete already: their words
    (["ECE median package entha?"], "ECE median package entha?"),                           # their words, their language
])
async def test_the_question_for_staff_makes_sense_on_its_own(public_chat, asked, question):        # TALK-15, TALK-18
    chat = Chat()
    public_chat.answers.append("SR University hasn’t confirmed the median package for ECE.")
    for text_ in asked:
        shown = await chat.say(text_)
    assert shown.offer["question"] == question


def test_a_completed_question_never_borrows_from_the_next_sentence():
    said = "SR University hasn’t confirmed the menu. The average salary is on the placements page."
    assert counsellor_updates.complete_question("What about Sunday?", said) is None


@pytest.mark.parametrize("how", ["tap", "typed"])
async def test_a_change_of_mind_brings_back_the_declined_question(number, how):
    """"Not now", then the student asks for the call after all: their question is still there, until the next one."""
    chat = Chat(gives_name=True)
    offer = (await chat.say(GAP)).offer
    await (chat.dismiss(offer) if how == "tap" else chat.say("not now"))
    again = await chat.say("Get a counsellor update")
    assert again.offer["review"] and again.offer["question"] == offer["question"] and not again.offer.get("callback_only")
    assert again.offer["offer_id"] != offer["offer_id"] and await stored(number) == ([], [])
    await chat.dismiss(again.offer)
    await chat.say("library timings")
    plain = await chat.say("Call me back")
    assert plain.offer["callback_only"] and "question" not in plain.offer     # that question is over


async def test_do_not_call_me_also_forgets_the_declined_question(number):
    chat = Chat()
    await chat.dismiss((await chat.say(GAP)).offer)
    await chat.say("Please do not call me")
    later = await chat.say("Call me back")
    assert later.offer["callback_only"] and "question" not in later.offer


async def test_an_offer_can_come_back_later_and_a_direct_request_always_works(number):
    chat = Chat()
    await chat.give(name="Asha Verma")
    await chat.dismiss((await chat.say(GAP)).offer)
    asked = await chat.say("Request a call about today’s canteen menu")
    assert asked.offer and asked.offer["review"]
    await chat.dismiss(asked.offer)
    for question in (NEXT_GAP, "library timings", "Where is the canteen?", "What is the median salary for EEE?", "Where is the gym?"):
        assert (await chat.say(question)).offer is None
    assert (await chat.say("What is the median salary for Mechanical?")).offer


@pytest.mark.parametrize("word", ["yes", "Yes please", "sure", "avunu", "haan"])
async def test_a_bare_yes_only_opens_the_review(number, word):                                        # CALL-03
    chat = Chat()
    await chat.give(name="Asha Verma", number=number)
    offer = (await chat.say(GAP)).offer
    for _ in range(2):                                 # and a second yes does not send it either
        shown = await chat.say(word)
        assert shown.offer["offer_id"] == offer["offer_id"] and shown.offer["review"] is True
        assert shown.offer["question"] == offer["question"]
        assert "Nothing has been sent yet" in shown.text or word not in ("yes", "Yes please", "sure")
        assert "**Confirm request**" in shown.text and not shown.done["tools_used"]
        assert await stored(number) == ([], [])


async def test_saved_details_are_confirmed_not_asked(number):                                         # CALL-04
    chat = Chat()
    await chat.give(name="Asha Verma", number=number)
    offer = (await chat.say(GAP)).offer
    assert offer["missing"] == [] and offer["phone_last4"] == number[-4:]
    done = await chat.confirm(offer)
    assert number not in done.text + str(done.cards) and number[-4:] in done.text
    assert not done.cards and not done.name_asked
    assert not re.search(r"\b(?:minutes?|hours?|today|tomorrow|shortly|within)\b", done.text)
    (lead,), (task,) = await stored(number)
    assert lead.name == "Asha Verma" and lead.metadata_["consent"] is True
    assert task.question == GAP and task.topic == "Placement median" and "ECE" in (task.detail or task.question)


async def test_only_the_missing_name_is_asked(number):                                                # CALL-05
    chat = Chat()
    await chat.give(number=number)
    offer = (await chat.say(GAP)).offer
    assert offer["missing"] == ["name"] and offer["phone_last4"] == number[-4:]
    done = await chat.confirm(offer, name="Asha Verma")
    (lead,), (task,) = await stored(number)
    assert lead.name == "Asha Verma" and lead.metadata_["request_type"] == "callback"
    assert "campus_visit" not in str(lead.metadata_) and "visit" not in done.text
    assert task.question == GAP


# ---- saving --------------------------------------------------------------------------------------------------------

async def test_a_database_error_leaves_nothing_behind_and_can_be_retried(number, monkeypatch):        # CALL-06
    chat = Chat()
    offer = (await chat.say(GAP)).offer
    real = followup_service.enqueue
    from app.services import lead_service

    async def broken(db, lead, data):
        await db.flush()                               # the lead row is written, then the task fails
        await db.execute(text("select 1 / 0"))

    monkeypatch.setattr(lead_service, "enqueue", broken)
    failed = await chat.confirm(offer, name="Asha Verma", number=number)
    assert "nothing was sent" in failed.text and "will call" not in failed.text
    assert failed.offer["offer_id"] == offer["offer_id"] and failed.offer["review"]
    assert await stored(number) == ([], [])
    monkeypatch.setattr(lead_service, "enqueue", real)
    done = await chat.confirm(failed.offer, name="Asha Verma", number=number)
    assert "will call" in done.text
    leads, tasks = await stored(number)
    assert len(leads) == len(tasks) == 1


async def test_the_same_offer_twice_is_one_request(number):                                           # CALL-07
    chat = Chat()
    offer = (await chat.say(GAP)).offer
    results = await asyncio.gather(*(chat.confirm(offer, name="Asha Verma", number=number) for _ in range(3)))
    assert sum("will call" in r.text for r in results) == 1
    assert sum("already with the admissions team" in r.text for r in results) == 2
    await chat.say("library timings")                  # the acknowledgement was lost and the student went on
    retry = await Chat(chat.session, chat.conversation).confirm(offer, name="Asha Verma", number=number)
    assert "already with the admissions team" in retry.text
    leads, tasks = await stored(number)
    assert len(leads) == len(tasks) == 1


async def test_two_servers_cannot_save_one_offer_twice(number):                                       # CALL-07
    """Without the chat lock and without the memory of the first save: the database decides."""
    from app.services.agent_bridge import agent_lead_saver
    lead = {"name": "Asha Verma", "phone": number, "source": "chat_inquiry", "metadata": {
        "request_type": "callback", "consent": True, "update_questions": [SUNDAY], "followup_topic": "Campus food",
        "followup": {"offer_id": "a" * 24 + number[-8:], "detail": "What is on the menu at the canteen on Sundays?"}}}
    saved = await asyncio.gather(*(agent_lead_saver(lead) for _ in range(5)))
    assert len({row["id"] for row in saved}) == 1
    leads, tasks = await stored(number)
    assert len(leads) == len(tasks) == 1 and "followup" not in leads[0].metadata_


async def test_an_old_offer_never_uses_its_consent_for_a_new_question(number):                        # CALL-08
    chat = Chat()
    await chat.give(name="Asha Verma", number=number)
    old = (await chat.say(GAP)).offer
    new = (await chat.say(NEXT_GAP)).offer
    late = await chat.confirm(old)
    assert "no longer active" in late.text and await stored(number) == ([], [])
    assert late.offer["offer_id"] == new["offer_id"] and "CSE" in late.offer["question"]


async def test_an_unanswered_offer_expires(number, monkeypatch):
    chat = Chat()
    await chat.give(name="Asha Verma", number=number)
    offer = (await chat.say(GAP)).offer
    now = counsellor_updates.time.time()
    monkeypatch.setattr(counsellor_updates.time, "time", lambda: now + counsellor_updates.OFFER_SECONDS + 1)
    late = await chat.confirm(offer)
    assert "no longer active" in late.text and not late.offer and await stored(number) == ([], [])


async def test_a_changed_number_needs_a_new_review_even_with_the_same_last_digits(number):            # CALL-09
    other = ("8" if number[0] != "8" else "7") + number[1:]
    chat = Chat()
    await chat.give(name="Asha Verma", number=number)
    offer = (await chat.say(GAP)).offer
    await chat.give(number=other)
    refused = await chat.confirm(offer)
    assert "nothing was sent" in refused.text and refused.offer["review"]
    assert refused.offer["offer_id"] != offer["offer_id"] and refused.offer["question"] == offer["question"]
    assert await stored(number) == ([], []) and await stored(other) == ([], [])
    assert "no longer active" in (await chat.confirm(offer)).text
    assert "will call" in (await chat.confirm(refused.offer)).text
    (lead,), _ = await stored(other)
    assert lead.phone.endswith(other)
    async with async_session_factory() as db:
        await db.execute(delete(Lead).where(Lead.id == lead.id))
        await db.commit()


async def test_an_unclear_number_is_never_replaced_by_the_saved_one(number):
    chat = Chat()
    await chat.give(name="Asha Verma", number=number)
    offer = (await chat.say(GAP)).offer
    refused = await chat.confirm(offer, number="98765")
    assert "10-digit" in refused.text and refused.offer and await stored(number) == ([], [])


# ---- "please do not call me" ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("said", ["Please do not call me", "naaku call vaddu", "मुझे कॉल मत कीजिए"])
async def test_withdrawing_stops_the_call_and_keeps_the_fee(number, said):                            # CALL-10
    chat = Chat()
    await chat.give(name="Asha Verma", number=number)
    await chat.confirm((await chat.say(GAP)).offer)
    done = await chat.say(said)
    assert done.done["tools_used"][0]["status"] == "cancelled" and done.offer is None
    (lead,), (task,) = await stored(number)
    assert lead.status == "do_not_contact" and lead.metadata_["consent"] is False
    async with async_session_factory() as db:
        queue = await followup_service.dashboard(db, "all", None, 1, 50)
    assert task.id not in [item.id for item in queue.items]
    fee = await chat.say("What is the B.Tech CSE fee?")
    assert fee.phone_form is None and "₹" in fee.everything            # the quote is still theirs
    assert (await chat.say(NEXT_GAP)).offer is None
    for _ in range(6):
        await chat.say("library timings")
        await chat.say("hostel mess timings")
    assert (await chat.say("What is the median salary for EEE?")).offer is None     # not after the cooldown either
    wanted = await chat.say("Please call me back")                      # only when they ask for it themselves
    assert wanted.offer and wanted.offer["review"]


async def test_a_refusal_with_a_question_does_both(number):
    chat = Chat()
    await chat.give(name="Asha Verma", number=number)
    await chat.confirm((await chat.say(GAP)).offer)
    done = await chat.say("Please don't call me, just tell me the library timings")
    assert "8:00 AM" in done.text and "cancelled your callback request" in done.text
    (lead,), _ = await stored(number)
    assert lead.status == "do_not_contact"


async def test_a_failed_withdrawal_is_said_plainly(number, monkeypatch):
    from app.sru_agent import tools
    chat = Chat()
    await chat.give(name="Asha Verma", number=number)
    await chat.confirm((await chat.say(GAP)).offer)

    async def offline(*_):
        raise RuntimeError("offline")

    monkeypatch.setattr(tools, "_lead_canceller", offline)
    done = await chat.say("Please do not call me")
    assert "couldn’t cancel" in done.text and "still open" in done.text
    assert done.done["tools_used"][0]["status"] == "failed"


async def test_nothing_is_claimed_when_no_call_was_requested(number):
    done = await Chat().say("Please do not call me")
    assert "nothing to cancel" in done.text and done.offer is None


def test_a_time_limit_is_not_a_refusal():
    assert not interaction.stops_calls("don't call me before 5 pm")
    assert not interaction.stops_calls("don't call me in the morning")
    assert interaction.stops_calls("please don't call me")


# ---- "just tell me what you know" -------------------------------------------------------------------------------------

@pytest.mark.parametrize("said", ["No, just tell me what you know.", "no call, only tell me whatever you know"])
async def test_only_the_confirmed_part_without_a_new_offer(number, said):
    chat = Chat()
    await chat.say("Does the canteen serve biryani every Sunday?")
    done = await chat.say(said)
    assert "Hyderabadi chicken dum biryani" in done.text and "hasn’t confirmed" not in done.text
    assert not done.cards and not done.chips and not done.name_asked
    assert not any(word in done.text.lower() for word in ("contacted", "sent", "asked sru"))


# ---- what staff see ---------------------------------------------------------------------------------------------------

async def _confirmed(chat: Chat, question: str, value: str):
    """The student asks, and then asks for the call themselves when nothing was offered (an everyday detail)."""
    shown = await chat.say(question)
    if shown.offer is None:
        shown = await chat.say("Call me back")
    done = await chat.confirm(shown.offer, **({} if not shown.offer["missing"] else {"name": "Asha Verma", "number": value}))
    assert "will call" in done.text, done
    return done


async def test_a_requested_call_about_the_canteen_reaches_staff_complete(number):                     # STAFF-01
    chat = Chat()
    await _confirmed(chat, "Request a call about today’s canteen menu", number)
    _, (task,) = await stored(number)
    assert task.topic == "Campus food" and task.question == "today’s canteen menu"
    assert task.detail == "What is on the menu at the canteen today?"
    assert (task.owner, task.waiting_at, task.reached_at, task.resolved_at) == (None,) * 4


async def test_contact_details_in_a_question_are_masked(number):
    chat = Chat()
    await _confirmed(chat, f"Request a call about today’s canteen menu, mail asha.test at example, {number}", number)
    _, (task,) = await stored(number)
    assert number not in task.question + (task.detail or "") + (task.context or "")


async def test_a_hostel_dinner_on_a_festival_is_a_hostel_question(number):                            # STAFF-02
    chat = Chat()
    shown = await chat.say("What is the hostel mess dinner menu on Diwali?")
    assert "canteen" not in shown.text and "Diwali" in shown.text and shown.offer is None
    await chat.confirm((await chat.say("Call me back")).offer, name="Asha Verma", number=number)
    _, (task,) = await stored(number)
    assert task.topic == "Hostel meals" and "Diwali" in task.detail and "dinner" in task.detail


async def test_a_short_follow_up_is_readable_without_the_chat(number):
    chat = Chat()
    await chat.say("Does the canteen have biryani?")
    await _confirmed(chat, "What about Sunday?", number)
    _, (task,) = await stored(number)
    assert task.question == "What about Sunday?" and "biryani" in task.detail and "Sunday" in task.detail
    assert task.context == "Does the canteen have biryani?"


async def test_two_questions_are_two_tasks_with_their_own_topics(number):                             # STAFF-04
    chat = Chat()
    await _confirmed(chat, SUNDAY, number)
    await _confirmed(chat, "What is the hostel mess dinner menu on Diwali?", number)
    leads, tasks = await stored(number)
    assert len(leads) == 1
    assert [(t.question, t.topic) for t in tasks] == [
        (SUNDAY, "Campus food"), ("What is the hostel mess dinner menu on Diwali?", "Hostel meals")]


async def test_the_same_words_about_two_things_stay_two_tasks(number):
    chat = Chat()
    await chat.say("Does the canteen have biryani?")
    await _confirmed(chat, "What about Sunday?", number)
    await chat.say("What is the menu in the canteen?")
    await chat.say("coffee")
    async with async_session_factory() as db:
        (lead,), _ = await stored(number)
        from app.schemas.lead import LeadCreate
        for detail in ("Does the canteen serve biryani on Sundays?", "What time does the canteen close on Sundays?"):
            await followup_service.enqueue(db, await db.get(Lead, lead.id), LeadCreate(
                name="Asha Verma", phone=number, source="chat_inquiry", metadata={
                    "request_type": "callback", "consent": True, "update_questions": ["What about Sunday?"],
                    "followup_topic": "Campus food", "followup": {"detail": detail}}))
        await db.commit()
    _, tasks = await stored(number)
    assert len(tasks) == 2 and {t.detail for t in tasks} == {
        "Does the canteen serve biryani on Sundays?", "What time does the canteen close on Sundays?"}


async def test_gaps_offers_requests_and_calls_are_counted_apart(number):
    async def counts():
        async with async_session_factory() as db:
            rows = (await followup_service.dashboard(db, "all", None, 1, 1)).topics
        row = next((r for r in rows if r.topic == "Placement median"), None)
        return (row.gaps, row.offers, row.requests, row.reached) if row else (0, 0, 0, 0)

    chat = Chat()
    before = await counts()
    await chat.dismiss((await chat.say(GAP)).offer)                       # a gap and an offer
    assert (await chat.say(NEXT_GAP)).offer is None                          # a gap only
    third = await chat.say("Request a call about the median salary for ECE")  # a request of their own: nothing had to be offered
    key = "k" * 32
    for _ in range(2):
        await chat.confirm(third.offer, name="Asha Verma", number=number, turn_key=key)
    await chat.saved()
    after = await counts()
    assert tuple(b - a for a, b in zip(before, after)) == (2, 1, 1, 0)
    _, (task,) = await stored(number)
    from app.schemas.followup import Change
    async with async_session_factory() as db:
        await followup_service.update(db, task.id, Change(action="assign", owner="Neha", version=1))
        await followup_service.update(db, task.id, Change(action="reach", version=2))
        await followup_service.update(db, task.id, Change(action="resolve", version=3))
    assert tuple(b - a for a, b in zip(before, await counts())) == (2, 1, 1, 1)


async def test_the_page_never_gets_staff_fields(number):                                              # STAFF-07
    chat = Chat()
    shown = await chat.say(GAP)
    done = await chat.confirm(shown.offer, name="Asha Verma", number=number)
    for turn in (shown, done):
        for private in ('"seal"', "gap_topic", "offer_held", "offer_shown", "Placement median", '"owner"'):
            assert private not in turn.everything, private
        assert number not in turn.text + str(turn.cards)
    async with async_session_factory() as db:
        rows = list(await db.scalars(select(Message).where(Message.conversation_id == UUID(chat.conversation))))
    assert all(number not in (row.content or "") for row in rows)


# ---- the chat is opened again (CALL-02, CALL-05, UX-07) ----------------------------------------------------------------

def offers_in(messages) -> list[dict]:
    return [c for m in messages for c in m.cards or [] if c.get("type") == "counsellor_update"]


async def test_an_open_offer_is_still_there_after_a_reload(number):
    chat = Chat()
    offer = (await chat.say(GAP)).offer
    assert [c["offer_id"] for c in offers_in(await chat.reopened())] == [offer["offer_id"]]


async def test_a_declined_offer_does_not_come_back_with_the_page(number):
    chat = Chat()
    await chat.dismiss((await chat.say(GAP)).offer)
    assert offers_in(await chat.reopened()) == []


async def test_only_the_newest_offer_comes_back_with_the_page(number):
    chat = Chat()
    await chat.say(GAP)
    second = (await chat.say("Request a call about the hostel mess menu on Diwali")).offer
    assert [c["offer_id"] for c in offers_in(await chat.reopened())] == [second["offer_id"]]


async def test_a_sent_request_is_not_offered_again_with_the_page(number):
    chat = Chat()
    offer = (await chat.say(GAP)).offer
    sent = await chat.confirm(offer, name="Ananya Rao", number=number)
    assert "is with" in sent.text
    assert offers_in(await chat.reopened()) == []


# ---- asking for a call in one's own words -----------------------------------------------------------------------------------
@pytest.mark.parametrize("words", ["Request a call", "I want a call", "call me back", "I need a callback"])
async def test_a_typed_request_for_a_call_keeps_the_open_question(public_chat, words):
    chat = Chat()
    await chat.say(GAP)
    shown = await chat.say(words)
    assert shown.offer and "median" in shown.offer["question"].lower() and not shown.done.get("retry")
    tapped = Chat()
    await tapped.say(GAP)
    assert (await tapped.tap(words)).offer["question"] == shown.offer["question"]
    alone = await Chat().say(words)
    assert alone.offer and alone.offer["callback_only"] and "Nothing" not in alone.text


@pytest.mark.parametrize("words, about", [("call me about hostel admission", "hostel admission"),
                                          ("Please call me regarding the canteen menu", "canteen")])
async def test_a_call_about_something_names_it(public_chat, words, about):
    shown = await Chat().say(words)
    assert shown.offer and about in shown.offer["question"]


@pytest.mark.parametrize("words", ["Do not call me", "Did you call me yesterday?", "call me Ravi", "Will you call me about fees?"])
async def test_other_sentences_with_call_me_open_no_request(public_chat, words):
    shown = await Chat().say(words)
    assert not (shown.offer or {}).get("requested")


@pytest.mark.parametrize("question,reply,offered", [
    ("Is there a laundry in the hostel?", "The hostels have an in-house laundry service for residents. "
                                          "SR University hasn’t confirmed its opening hours or schedule.", False),
    ("When does the next semester start?", "SR University hasn’t confirmed when the next semester starts.", True)])
async def test_a_detail_nobody_asked_about_is_not_a_reason_to_offer_a_call(public_chat, question, reply, offered):
    """23 Dec 2026, live check: the laundry question was answered, and a call was offered for its "vendor pricing"."""
    public_chat.answers.append(reply)
    shown = await Chat().say(question)
    assert ("laundry service" if "laundry" in question else reply) in shown.text and bool(shown.offer) is offered, shown


# ---- everyday questions (SRU, 23 Dec 2026: "asking a call back for the biryani is too much") ------------------------------
@pytest.mark.parametrize("question", [
    SUNDAY, "What is the biryani price in the canteen?", "What time does the canteen close?", "Is idli good in the canteen?",
    "Canteen biryani entha?", "कैंटीन में बिरयानी कितने की है?", "What is the hostel mess dinner menu on Diwali?",
    "Is there a swimming pool?"])
async def test_an_everyday_question_never_brings_a_call_offer(public_chat, question):
    chat = Chat()
    shown = await chat.say(question)
    assert not shown.cards and not shown.done.get("retry") and "call" not in shown.text.lower(), shown
    for private in ("gap_topic", "offer_held", "offer_shown", "declined_offer"):
        assert private not in shown.everything
    assert offers_in(await chat.reopened()) == []


async def test_the_quality_of_a_dish_is_answered_without_a_promise(public_chat):
    for question in ("How is the biryani in the canteen?", "Is the biryani quality good?"):
        shown = await Chat().say(question)
        assert "Hyderabadi chicken dum biryani" in shown.text and "Taste is personal" in shown.text, shown
        assert not shown.text.startswith("Yes") and not shown.cards


@pytest.mark.parametrize("words", ["Request a call", "call me back"])
async def test_a_student_who_wants_a_call_about_food_still_gets_one(number, words):
    chat = Chat()
    assert (await chat.say(SUNDAY)).offer is None
    asked = await chat.say(words)
    assert asked.offer["review"] and "canteen" in asked.offer["question"]
    assert "will call" in (await chat.confirm(asked.offer, name="Asha Verma", number=number)).text
    _, (task,) = await stored(number)
    assert task.topic == "Campus food" and "Sunday" in task.question


async def test_a_bare_yes_after_an_everyday_question_asks_for_nothing(number):
    chat = Chat()
    await chat.say(SUNDAY)
    assert (await chat.say("yes")).offer is None and await stored(number) == ([], [])


def test_admissions_questions_are_not_taken_for_everyday_ones():
    from app.sru_agent.followup_topics import EVERYDAY, classify
    for question in ("What is the cut-off for B.Tech Food Technology?", "Is there a sports quota?", "Is there a scholarship for sports?",
                     "What are the hostel rules for parents?", "How many seats are left in CSE?", "Which bus goes to Karimnagar?"):
        assert classify(question) not in EVERYDAY, question
    for question in ("Is there a gym inside the girls' hostel?", "Is non veg served every day in the hostel?", "hostel wifi speed?"):
        assert classify(question) in EVERYDAY, question


async def test_the_laundry_price_is_answered_without_a_number_or_a_call(public_chat):
    shown = await Chat().say("What are the hostel laundry charges?")
    assert "in-house laundry service" in shown.text and "hasn’t confirmed what it costs" in shown.text
    assert not shown.cards
