"""Leads for SR University's own CRM (docs/126). A stand-in answers here: no test reaches the real CRM."""

import json
import logging

import httpx
import pytest
from pydantic import ValidationError

from app.config import Settings, settings
from app.schemas.university_crm import UniversityLead
from app.services import university_crm
from app.services.university_crm import LeadNotSaved, create_lead, sign_in_again

KEY = "test-key-not-a-real-one"
REFERENCE = "U2FsdGVkX1+a/b=="
LOGIN = "https://applicant.sru.edu.in/auto-login/abc"


def lead(**changes) -> UniversityLead:
    return UniversityLead(**{"name": "Asha Rao", "email": "asha.rao@example.com", "mobile": "9876501234",
                             "course": "B.Tech. (CSE)", "city": "Warangal", "state_code": "TG", **changes})


def saved(**data) -> dict:
    return {"message": "Saved 1 out of 1", "totalSavedData": 1, "totalCreatedData": 1, "totalUpdatedData": 0,
            "data": {"publisher_lead_id": REFERENCE, "action": "created", "system_id": "SRU27000001",
                     "name": "Asha Rao",
                     "email": "asha.rao@example.com", "direct_login_url": LOGIN, **data}, "errors": []}


@pytest.fixture
def crm(monkeypatch):
    """The CRM's stand-in: set crm.answer to a response or an exception; crm.requests holds what was sent."""
    class Crm:
        requests: list[httpx.Request] = []
        answer = httpx.Response(200, json=saved())

        def reply(self, request):
            self.requests.append(request)
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer

    stand_in = Crm()
    stand_in.requests = []
    real = university_crm._client()
    monkeypatch.setattr(settings, "UNIVERSITY_CRM_TOKEN", KEY)
    monkeypatch.setattr(university_crm, "_client", lambda: httpx.AsyncClient(
        transport=httpx.MockTransport(stand_in.reply), timeout=real.timeout, follow_redirects=real.follow_redirects))
    return stand_in


async def test_sends_the_payload_of_the_crm_team_in_its_order(crm):
    result = await create_lead(lead(mobile="+91 98765-01234"))
    [request] = crm.requests
    assert (request.method, str(request.url)) == ("POST", "https://api.sru.edu.in/publisher/save-leads")
    assert request.headers["auth-token"] == KEY and request.headers["content-type"] == "application/json"
    assert list(json.loads(request.content).items()) == [
        ("name", "Asha Rao"), ("email", "asha.rao@example.com"), ("mobile", "9876501234"), ("phone_code", "91"),
        ("course", "B.Tech. (CSE)"), ("city", "Warangal"), ("state_code", "TG"),
        ("utm_source", "SRU_Buddy"), ("utm_medium", "lead-form")]
    assert (result.publisher_lead_id, result.action, result.system_id, result.direct_login_url) == (
        REFERENCE, "created", "SRU27000001", LOGIN)


async def test_a_lead_without_a_number_in_the_crm_is_still_saved(crm):
    crm.answer = httpx.Response(200, json=saved(system_id=None))
    assert (await create_lead(lead())).system_id is None


async def test_a_number_of_another_country_has_no_state(crm):
    await create_lead(lead(mobile="513 146 449", phone_code="+971", city="Dubai"))
    sent = json.loads(crm.requests[0].content)
    assert (sent["mobile"], sent["phone_code"]) == ("513146449", "971") and "state_code" not in sent


@pytest.mark.parametrize("changes", [
    {"mobile": "701234567"},                        # nine digits: one is missing
    {"mobile": "98765012345"}, {"mobile": "1234567890"}, {"mobile": ""},
    {"state_code": None}, {"state_code": "Telangana"}, {"email": "asha.rao"}, {"email": ""}, {"name": " "},
    {"course": ""}, {"phone_code": "0"}, {"utm_source": "Other"}, {"publisher_lead_id": "1"}])
def test_wrong_details_are_refused_before_anything_is_sent(changes):
    with pytest.raises(ValidationError) as error:
        lead(**changes)
    assert "Asha" not in str(error.value) and "98765" not in str(error.value) and "asha.rao@" not in str(error.value)


@pytest.mark.parametrize("answer", [
    httpx.Response(200, json={"message": "Saved 0 out of 1", "totalSavedData": 0, "data": None, "errors": [
        {"row": 1, "message": "Asha Rao asha.rao@example.com 9876501234: course not found"}]}),
    # the real answer of 31 Dec 2026 to a wrong course name had this form
    httpx.Response(200, json={"message": "Saved 0 out of 1", "totalSavedData": 0, "totalCreatedData": 0,
                              "totalUpdatedData": 0, "data": None, "errors": ["course not found"]}),
    httpx.Response(422, json={"message": "course not found"})])
async def test_a_refused_lead_gives_the_reason_without_personal_details(crm, answer):
    crm.answer = answer
    with pytest.raises(LeadNotSaved) as error:
        await create_lead(lead())
    assert "course not found" in error.value.reason and error.value.outcome == "refused"
    assert not any(x in error.value.reason for x in ("Asha", "example.com", "98765"))


@pytest.mark.parametrize("answer", [
    httpx.ReadTimeout("late"), httpx.WriteTimeout("late"), TimeoutError(), httpx.ReadError("cut"), httpx.RemoteProtocolError("cut"),
    httpx.Response(500), httpx.Response(502, text="<html>"), httpx.Response(200, text="<html>"),
    httpx.Response(200, json=[]), httpx.Response(200, json={}),
    httpx.Response(200, json=saved(publisher_lead_id="")), httpx.Response(200, json=saved(action="queued")),
    httpx.Response(200, json={**saved(), "errors": ["something"]}),
    httpx.Response(200, json={**saved(), "totalSavedData": 2})])
async def test_without_a_clear_answer_the_lead_is_never_sent_again(crm, answer):
    crm.answer = answer
    with pytest.raises(LeadNotSaved) as error:
        await create_lead(lead())
    assert error.value.outcome == "unclear" and len(crm.requests) == 1


async def test_the_crm_knows_a_student_by_the_mobile_number(crm):
    """Its real answer when the test lead of 31 Dec 2026 was sent a second time."""
    crm.answer = httpx.Response(200, json={"message": "Saved 0 out of 1", "totalSavedData": 0, "data": None,
                                           "errors": ["mobile number 9876501234 is already registered!"]})
    with pytest.raises(LeadNotSaved, match="mobile number … is already registered") as error:
        await create_lead(lead())
    assert error.value.outcome == "already_registered"


async def test_the_sign_in_link_comes_again_with_a_change_that_changes_nothing(crm):
    crm.answer = httpx.Response(200, json=saved(action="updated"))
    result = await sign_in_again(REFERENCE)
    [request] = crm.requests
    assert json.loads(request.content) == {"publisher_lead_id": REFERENCE, "utm_medium": "lead-form"}
    assert (result.action, result.system_id, result.direct_login_url) == ("updated", "SRU27000001", LOGIN)
    crm.answer = httpx.Response(200, json={"totalSavedData": 0, "errors": [f"{REFERENCE} is not valid"]})
    with pytest.raises(LeadNotSaved) as error:
        await sign_in_again(REFERENCE)
    assert error.value.outcome == "refused" and REFERENCE not in error.value.reason


@pytest.mark.parametrize("answer", [httpx.ConnectError("no"), httpx.ConnectTimeout("no"), httpx.ProxyError("no")])
async def test_nothing_was_sent_when_the_crm_cannot_be_reached(crm, answer):
    crm.answer = answer
    with pytest.raises(LeadNotSaved, match="Nothing was sent") as error:
        await create_lead(lead())
    assert error.value.outcome == "unavailable"


@pytest.mark.parametrize("status, words", [(401, "key"), (403, "key"), (429, "limit"), (302, "HTTP 302"), (404, "404")])
async def test_a_refused_key_a_used_up_limit_and_a_moved_address(crm, status, words):
    crm.answer = httpx.Response(status, headers={"location": "https://elsewhere.example/"}, text="")
    with pytest.raises(LeadNotSaved, match=words) as error:
        await create_lead(lead())
    assert error.value.outcome == "unavailable"
    assert [r.url.host for r in crm.requests] == ["api.sru.edu.in"]     # a redirect never receives the key


@pytest.mark.parametrize("key", ["", " ", "short", "with a space inside", "line\nbreak-in-the-key"])
async def test_without_a_usable_key_nothing_is_sent(crm, monkeypatch, key):
    monkeypatch.setattr(settings, "UNIVERSITY_CRM_TOKEN", key)
    with pytest.raises(LeadNotSaved, match="not set"):
        await create_lead(lead())
    assert crm.requests == []


@pytest.mark.parametrize("link, kept", [
    (LOGIN, True), ("https://sru.edu.in/a", True), ("http://applicant.sru.edu.in/a", False),
    ("https://sru.edu.in.evil.example/a", False),
    ("https://evilsru.edu.in/a", False), ("https://sru.edu.in@evil.example/a", False), ("javascript:alert(1)", False),
    ("https://[", False), (None, False), (7, False)])
async def test_only_a_page_of_the_university_is_kept_as_sign_in_link(crm, link, kept):
    crm.answer = httpx.Response(200, json=saved(direct_login_url=link))
    assert (await create_lead(lead())).direct_login_url == (link if kept else None)


async def test_nothing_private_reaches_the_log_or_a_printout(crm, caplog):
    caplog.set_level(logging.DEBUG)
    result = await create_lead(lead())
    crm.answer = httpx.Response(200, json={"totalSavedData": 0, "errors": ["Asha Rao 9876501234 exists"]})
    with pytest.raises(LeadNotSaved):
        await create_lead(lead())
    crm.answer = httpx.ReadTimeout("Asha Rao 9876501234")
    with pytest.raises(LeadNotSaved) as error:
        await create_lead(lead())
    seen = caplog.text + repr(result) + repr(error.value) + repr(Settings(UNIVERSITY_CRM_TOKEN=KEY))
    assert "University CRM: lead created" in caplog.text and "lead not confirmed (unclear)" in caplog.text
    assert not any(x in seen for x in ("Asha", "98765", "asha.rao", KEY, REFERENCE, LOGIN))
