"""Registering with SR University from the chat (docs/126). The CRM's stand-in of test_university_crm answers: nothing
here reaches the real CRM. Made-up students and numbers only."""

import asyncio
import json
import logging
import uuid

import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.config import settings
from app.db.session import async_session_factory, engine
from app.main import app
from app.schemas.lead import canonical_home_state
from app.services import app_settings, crm_cleanup, crm_work, lead_service, registration, university_crm
from app.services import university_crm_lists as crm_lists
from app.sru_agent import fees, memory, names
from tests.test_university_crm import LOGIN, REFERENCE, crm, saved  # noqa: F401

ALREADY = {"message": "Saved 0 out of 1", "totalSavedData": 0, "data": None,
           "errors": ["mobile number 9876501234 is already registered!"]}


def new_session() -> str:
    return str(uuid.uuid4())


@pytest.fixture
def form() -> dict:
    return {"name": "asha rao", "mobile": "9" + str(uuid.uuid4().int)[:9], "email": "asha.rao@example.com",
            "course": "B.Tech. (CSE)", "state_code": "TG", "city": " warangal", "consent": True}


@pytest_asyncio.fixture(loop_scope="function")
async def web(form):
    await engine.dispose(close=False)       # each test runs in its own event loop
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
    async with async_session_factory() as db, db.begin():
        await db.execute(text("DELETE FROM prospective_leads WHERE phone=:phone"), {"phone": form["mobile"]})


async def register(web, session, form, **changes):
    return await web.post("/api/v1/registrations", json={**form, **changes}, headers={"X-Session-Id": session})


async def resume(web, session):
    return await web.post("/api/v1/registrations/continue", headers={"X-Session-Id": session})


async def rows(query: str, **values) -> list[dict]:
    async with async_session_factory() as db:
        return [dict(r) for r in (await db.execute(text(query), values)).mappings()]


async def stored(form) -> dict:
    [row] = await rows("SELECT * FROM university_registrations WHERE phone=:phone", phone=form["mobile"])
    return row


async def change(form, **values):
    async with async_session_factory() as db, db.begin():
        await db.execute(text(f"UPDATE university_registrations SET {', '.join(f'{k}={v}' for k, v in values.items())} "
                              "WHERE phone=:phone"), {"phone": form["mobile"]})


# ---- the form's menus -------------------------------------------------------------------------------------------
async def test_the_form_is_offered_only_with_the_key_and_the_switch(web, crm, monkeypatch):
    options = (await web.get("/api/v1/registrations/options")).json()
    assert options["open"] and len(options["courses"]) == 27 and len(options["states"]) == 37
    assert options["sign_in_url"] == "https://applicant.sru.edu.in/" and "SR University" in options["consent"]
    app_settings.set_for_tests(registration_enabled=False)
    assert not (await web.get("/api/v1/registrations/options")).json()["open"]
    app_settings.set_for_tests(registration_enabled=True)
    monkeypatch.setattr(settings, "UNIVERSITY_CRM_TOKEN", "")
    assert not (await web.get("/api/v1/registrations/options")).json()["open"]


def test_every_programme_of_the_fee_card_has_its_course_in_the_crm():
    offered = {key for course in crm_lists.COURSES.values() for key in course["programs"]}
    assert offered == set(fees.load_data()["programs"])
    assert all(canonical_home_state(name) for name in crm_lists.STATES.values())
    assert set(crm_lists.CITIES) == set(crm_lists.STATES) and all(crm_lists.CITIES.values())


async def test_the_cities_of_a_state(web):
    answer = await web.get("/api/v1/registrations/cities/TG")
    assert "Warangal" in answer.json() and "max-age" in answer.headers["cache-control"]
    assert (await web.get("/api/v1/registrations/cities/XX")).status_code == 404
    assert crm_lists.city("TG", "  WARANGAL ") == "Warangal"
    assert crm_lists.city("TG", "Somewhere else") is None and crm_lists.city("TG", None) is None


# ---- a registration ---------------------------------------------------------------------------------------------
async def test_a_student_registers_and_gets_their_own_link(web, crm, form):
    session = new_session()
    answer = await register(web, session, form, attribution={"page_url": "https://sru.edu.in/btech", "channel": "widget"})
    assert answer.status_code == 200 and answer.headers["cache-control"] == "no-store"
    assert answer.json() == {"status": "registered", "course": "B.Tech. (CSE)", "system_id": "SRU27000001", "url": LOGIN}
    assert json.loads(crm.requests[0].content) == {
        "name": "Asha Rao", "email": "asha.rao@example.com", "mobile": form["mobile"], "phone_code": "91",
        "course": "B.Tech. (CSE)", "city": "Warangal", "state_code": "TG", "utm_source": "SRU_Buddy",
        "utm_medium": "chatbot"}

    row = await stored(form)
    assert (row["status"], row["reference"], row["system_id"]) == ("registered", REFERENCE, "SRU27000001")
    [lead] = await rows("SELECT * FROM prospective_leads WHERE id=:id", id=row["lead_id"])
    assert (lead["name"], lead["email"], lead["home_state"], lead["program_interest"]) == (
        "Asha Rao", "asha.rao@example.com", "Telangana", "B.Tech CSE")
    assert lead["metadata"]["request_type"] == "registration" and lead["metadata"]["consent"] is True
    assert lead["metadata"]["attribution"]["page_url"] == "https://sru.edu.in/btech"
    # the link works like a password: it is in no table
    assert "auto-login" not in str(row) + str(lead) + str(await rows("SELECT * FROM crm_activity WHERE lead_id=:id",
                                                                     id=row["lead_id"]))

    async with async_session_factory() as db:
        timeline = await crm_work.history(db, row["lead_id"])
    assert (timeline.work["registration"], timeline.work["system_id"]) == ("registered", "SRU27000001")
    assert ("Registration", "Registered with the university · SRU27000001 · B.Tech. (CSE)") in [
        (item["kind"], item["detail"]) for item in timeline.items]
    # Buddy does not ask for the name and number again, and the e-mail never reaches the profile the model sees
    profile = await memory.get_profile(session)
    assert (profile["name"], profile["phone"]) == ("Asha Rao", form["mobile"]) and "asha.rao" not in str(profile)


async def test_details_known_to_the_chat_are_not_replaced(web, crm, form):
    session = new_session()
    await memory.update_profile(session, name="Ravi", phone="9123456780")
    await register(web, session, form)
    profile = await memory.get_profile(session)
    assert (profile["name"], profile["phone"]) == ("Ravi", "9123456780") and not profile.get("contact_consent_at")


async def test_a_city_the_crm_does_not_know_is_kept_for_our_staff_only(web, crm, form):
    await register(web, new_session(), form, city="Hasanparthy X Roads")
    assert "city" not in json.loads(crm.requests[0].content)
    [lead] = await rows("SELECT metadata FROM prospective_leads WHERE phone=:phone", phone=form["mobile"])
    assert lead["metadata"]["city"] == "Hasanparthy X Roads"


async def test_a_long_name_is_sent_whole(web, crm, form):
    name = "Lakshmi Narasimha Venkata Satya Sai Prasad Reddy Yalamanchili"
    assert names.storable(name) is None and names.full_name("Venkata Satya Naga Sai Ram Kumar K.")
    assert (await register(web, new_session(), form, name=name)).json()["status"] == "registered"
    assert json.loads(crm.requests[0].content)["name"] == name
    [lead] = await rows("SELECT name FROM prospective_leads WHERE phone=:phone", phone=form["mobile"])
    assert lead["name"] == "Lakshmi Narasimha Venkata Satya Sai Prasad"


@pytest.mark.parametrize("wrong", [
    {"consent": False}, {"consent": None}, {"name": "12"}, {"name": "Test User"}, {"name": "రవి కుమార్"},
    {"name": "I want to know about the B.Tech fee please"}, {"name": "a" * 80}, {"mobile": "701234567"},
    {"mobile": "+971 50 123 4567"}, {"email": "asha.rao@"}, {"course": "Bachelor of Science (B.Sc.)"}, {"state_code": "XX"},
    {"utm_source": "other"}])
async def test_wrong_details_go_nowhere(web, crm, form, wrong):
    answer = await register(web, new_session(), form, **wrong)
    assert answer.status_code == 422 and crm.requests == []
    assert not any(value in answer.text for value in ("asha", "9876", form["mobile"], "701234567"))
    assert not await rows("SELECT id FROM prospective_leads WHERE phone=:phone", phone=form["mobile"])


async def test_nothing_is_sent_while_registration_is_closed(web, crm, form):
    app_settings.set_for_tests(registration_enabled=False)
    assert (await register(web, new_session(), form)).json()["status"] == "unavailable" and crm.requests == []


# ---- one student, one registration ------------------------------------------------------------------------------
async def test_the_same_browser_gets_its_link_again_and_never_a_second_lead(web, crm, form):
    session = new_session()
    await register(web, session, form)
    crm.answer = httpx.Response(200, json=saved(action="updated"))
    for answer in (await register(web, session, form, course="MBA"), await resume(web, session)):
        assert answer.json() == {"status": "registered", "course": "B.Tech. (CSE)", "system_id": "SRU27000001", "url": LOGIN}
    assert [json.loads(r.content).get("publisher_lead_id") for r in crm.requests] == [None, REFERENCE, REFERENCE]


async def test_another_browser_never_gets_the_link(web, crm, form):
    await register(web, new_session(), form)
    other = new_session()
    answer = (await register(web, other, form)).json()
    assert answer == {"status": "already_registered", "course": None, "system_id": None, "url": None}
    assert (await resume(web, other)).status_code == 404 and len(crm.requests) == 1
    assert (await stored(form))["reference"] == REFERENCE      # the first student's registration is untouched


async def test_the_link_ends_with_the_student_and_after_a_week(web, crm, form):
    session = new_session()
    await register(web, session, form)
    await change(form, updated_at="now() - interval '8 days'")
    assert (await resume(web, session)).status_code == 404
    await change(form, updated_at="now()")
    assert (await resume(web, session)).status_code == 200
    await web.delete("/api/v1/agent/profile", headers={"X-Session-Id": session})      # "Not Asha?"
    assert (await resume(web, session)).status_code == 404
    assert (await register(web, session, form)).json()["status"] == "already_registered"


async def test_a_student_can_go_on_without_the_link(web, crm, form):
    session = new_session()
    await register(web, session, form)
    crm.answer = httpx.ConnectError("no")
    assert (await resume(web, session)).json() == {
        "status": "registered", "course": "B.Tech. (CSE)", "system_id": "SRU27000001", "url": None}


async def test_a_number_the_university_already_has(web, crm, form):
    crm.answer = httpx.Response(200, json=ALREADY)
    session = new_session()
    assert (await register(web, session, form)).json()["status"] == "already_registered"
    row = await stored(form)
    assert row["status"] == "already_registered" and "already registered" in row["reason"] and "98765" not in row["reason"]
    assert (await resume(web, session)).status_code == 404


async def test_a_lost_answer_can_be_tried_again(web, crm, form):
    session = new_session()
    crm.answer = httpx.ReadTimeout("late")
    assert (await register(web, session, form)).json()["status"] == "unclear"
    assert (await stored(form))["status"] == "unclear"
    crm.answer = httpx.Response(200, json=saved())
    assert (await register(web, session, form)).json()["status"] == "registered" and len(crm.requests) == 2


async def test_two_attempts_never_run_at_the_same_time(web, crm, form):
    crm.answer = httpx.ReadTimeout("late")
    session = new_session()
    await register(web, session, form)
    await change(form, status="'sending'", updated_at="now() - interval '30 seconds'")
    assert (await register(web, session, form)).json()["status"] == "unclear" and len(crm.requests) == 1
    crm.answer = httpx.Response(200, json=saved())
    await change(form, updated_at="now() - interval '2 minutes'")     # the server stopped in the middle of it
    assert (await register(web, session, form)).json()["status"] == "registered"


async def test_a_double_tap_in_two_tabs_sends_one_lead(web, crm, form, monkeypatch):
    real = university_crm.create_lead

    async def slow(lead):
        await asyncio.sleep(0.4)
        return await real(lead)
    monkeypatch.setattr(university_crm, "create_lead", slow)
    session = new_session()
    answers = await asyncio.gather(*(register(web, session, form) for _ in range(3)))
    assert sorted(a.json()["status"] for a in answers) == ["registered", "unclear", "unclear"]
    assert len(crm.requests) == 1 and len(await rows(
        "SELECT id FROM prospective_leads WHERE phone=:phone", phone=form["mobile"])) == 1


@pytest.mark.parametrize("answer, status", [
    (httpx.ConnectError("no"), "unavailable"), (httpx.Response(401), "unavailable"), (httpx.Response(429), "unavailable"),
    (httpx.Response(200, json={"totalSavedData": 0, "errors": ["Invalid Course Name"]}), "refused")])
async def test_our_staff_have_the_student_when_the_crm_does_not(web, crm, form, answer, status):
    crm.answer = answer
    assert (await register(web, new_session(), form)).json() == {
        "status": status, "course": None, "system_id": None, "url": None}
    row = await stored(form)
    async with async_session_factory() as db:
        timeline = await crm_work.history(db, row["lead_id"])
    assert timeline.work["registration"] == status and timeline.work["registration_reason"] == row["reason"]
    assert row["reason"] in [item["detail"] for item in timeline.items]


async def test_the_student_gets_the_link_even_when_the_result_cannot_be_kept(web, crm, form, monkeypatch, caplog):
    async def broken(*_args):
        raise RuntimeError("Asha Rao")
    monkeypatch.setattr(crm_work, "activity", broken)
    assert (await register(web, new_session(), form)).json()["url"] == LOGIN
    assert "was not saved (RuntimeError)" in caplog.text


# ---- limits and privacy -----------------------------------------------------------------------------------------
async def test_a_few_attempts_a_day_for_each_browser_and_number(web, crm, form):
    crm.answer = httpx.Response(200, json=ALREADY)
    session = new_session()
    answers = [(await register(web, session, form)).status_code for _ in range(7)]
    assert answers == [200] * 6 + [429] and len(crm.requests) == 6
    assert (await register(web, new_session(), form)).status_code == 429        # the same number from another browser


async def test_the_link_is_asked_for_a_few_times_a_day_only(web, crm, form, monkeypatch):
    session = new_session()
    await register(web, session, form)
    monkeypatch.setattr(registration, "LINKS_A_DAY", 1)
    crm.answer = httpx.Response(200, json=saved(action="updated"))
    assert [(await resume(web, session)).json()["url"] for _ in range(2)] == [LOGIN, None]


async def test_nothing_private_reaches_the_log(web, crm, form, caplog):
    caplog.set_level(logging.INFO)
    session = new_session()
    await register(web, session, form)
    await resume(web, session)
    ours = "\n".join(r.getMessage() for r in caplog.records if not r.name.startswith(("sqlalchemy", "asyncpg")))
    assert "Registration: registered" in ours
    assert not any(value in ours for value in ("Asha", "asha.rao", form["mobile"], REFERENCE, "auto-login", session))


# ---- the staff's lead -------------------------------------------------------------------------------------------
async def test_a_registration_joins_the_students_open_lead(web, crm, form):
    from app.services.agent_bridge import agent_lead_saver

    asked = {"phone": form["mobile"], "source": "chat_inquiry", "metadata": {"request_type": "fee_enquiry", "consent": True}}
    first = await agent_lead_saver(asked)
    await register(web, new_session(), form)
    row = await stored(form)
    assert str(row["lead_id"]) == first["id"]
    await agent_lead_saver({**asked, "name": "Asha Rao", "email": "someone.else@example.com",
                            "metadata": {"request_type": "callback", "consent": True}})
    [lead] = await rows("SELECT email, metadata FROM prospective_leads WHERE phone=:phone", phone=form["mobile"])
    assert lead["email"] == "asha.rao@example.com"              # another browser fills in, it does not replace
    assert lead["metadata"]["request_type"] == "callback"       # what staff must act on stays in front
    assert lead["metadata"]["request_types"] == ["fee_enquiry", "registration", "callback"]
    async with async_session_factory() as db:                   # and staff find it under both
        for kind, found in (("registration", True), ("callback", True), ("fee_enquiry", False)):
            total, _ = await lead_service.list_leads(db, search=form["mobile"], request_type=kind)
            assert total == found, kind


def test_a_removed_lead_takes_its_registration_along():
    assert "university_registrations" in crm_cleanup.CHILDREN["lost_leads"]
    assert lead_service._stronger_type("registration", "fee_enquiry") == "registration"
