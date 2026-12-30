"""Never sends actual emails. Database cases use a clean, disposable CRM_TEST_DATABASE_URL."""

import os
import secrets
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pyotp
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.config import settings
from app.db.session import get_db
from app.main import app
from app.services import staff_access as access
from app.services import staff_delivery as delivery
from app.services import staff_management

ROOT = "/api/v1"
AUTH = ROOT + "/crm-auth"
CRM = ROOT + "/admin/crm"


@pytest.fixture
def config(monkeypatch):
    for k, v in {
        "CRM_EMAIL_AUTH": True,
        "CRM_OWNER_EMAIL": "owner@example.org",
        "CRM_SECURITY_KEY": secrets.token_urlsafe(32),
        "CRM_LOGIN_URL": "https://crm.example.org/#staff",
        "CRM_SUPABASE_URL": "https://fake.supabase.co",
        "CRM_SUPABASE_SECRET_KEY": "sb_secret_" + secrets.token_hex(),
        "RESEND_API_KEY": secrets.token_hex(),
        "RESEND_FROM_EMAIL": "accounts@example.org",
    }.items():
        monkeypatch.setattr(settings, k, v)
    monkeypatch.setattr(delivery.resend, "api_key", None)
    monkeypatch.setattr(delivery.resend, "default_http_client", None)


@pytest.mark.asyncio
async def test_send_reuses_idempotency_key_and_keeps_token_in_fragment(
    config, monkeypatch
):
    calls = []
    mid = str(uuid4())

    def send(params, opts):
        calls.append((params, opts))
        if len(calls) == 1:
            raise delivery.ResendError(429, "rate", "wait", "", {"retry-after": "2"})
        return {"id": mid}

    async def delay(seconds):
        assert seconds == 2

    monkeypatch.setattr(delivery.resend.Emails, "send", send)
    monkeypatch.setattr(delivery.asyncio, "sleep", delay)
    token = secrets.token_urlsafe(32)
    assert await delivery.send("invite@example.org", "invite", token, mid) == mid
    assert calls[0] == calls[1]
    payload, opts = calls[0]
    assert opts["idempotency_key"] == "crm-invite/" + mid
    assert (
        "template" not in payload
        and payload["from"] == "SRU Buddy <accounts@example.org>"
    )
    assert settings.CRM_LOGIN_URL + "?ticket=" + token in payload["text"]
    assert settings.CRM_LOGIN_URL + "?ticket=" + token in payload["html"]
    monkeypatch.setattr(settings, "RESEND_API_KEY", "")
    assert not await delivery.send("invite@example.org", "invite", token, mid)
    assert len(calls) == 2


def test_role_whitelist_denies_unknown_actions_and_sensitive_routes():
    for role in ["Manager", "Admin", "Super admin", "Custom", "Analyst"]:
        who = access.Principal(
            "opaque",
            SimpleNamespace(
                id=uuid4(),
                handle="test",
                role=role,
                permissions=access.PERMISSIONS,
                primary_owner=False,
                mfa_encrypted="",
            ),
        )
        assert who.permits("sites")
        who.grants = {"assigned"}
        assert not who.permits("sites")
        who.grants = access.PERMISSIONS
        for route in (
            "new_route",
            "access_panel",
            "manage_access",
            "preview",
            "confirm",
        ):
            assert not who.permits(route)


@pytest_asyncio.fixture(loop_scope="function")
async def isolated(monkeypatch, config):
    url = os.environ.get("CRM_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Specify a clean, migrated CRM_TEST_DATABASE_URL")
    engine = create_async_engine(url)
    async with engine.connect() as conn:
        outer = await conn.begin()

        def factory():
            return AsyncSession(
                bind=conn,
                expire_on_commit=False,
                join_transaction_mode="create_savepoint",
            )

        async def dependency():
            async with factory() as db:
                yield db
                await db.commit()

        monkeypatch.setattr(access, "async_session_factory", factory)
        monkeypatch.setitem(app.dependency_overrides, get_db, dependency)
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="https://localhost"
            ) as client:
                yield conn, client
        finally:
            await outer.rollback()
    await engine.dispose()


@pytest.mark.asyncio
async def test_staff_lifecycle(isolated, monkeypatch):
    conn, client = isolated
    inbox = {}
    sent = []
    users = {}

    async def send(email, kind, token, attempt, **kwargs):
        sent.append((email, kind, token, kwargs))
        if token:
            inbox[email] = token
        return str(uuid4())

    async def auth(method, path, payload):
        if path == "admin/users":
            users[payload["email"]] = uuid4()
        if method in ("GET", "PUT") and path.startswith("admin/users/"):
            return users[settings.CRM_OWNER_EMAIL], settings.CRM_OWNER_EMAIL
        return users[payload["email"]], payload["email"]

    monkeypatch.setattr(delivery, "send", send)
    monkeypatch.setattr(delivery, "auth_request", auth)

    async def post(path, status=200, session=None, **args):
        res = await client.post(
            path, json=args, headers={"X-Admin-Key": session} if session else {}
        )
        assert res.status_code == status, (path, res.status_code, res.text[:180])
        return res.json() if res.content else None

    async def fresh(handle, seed):
        await conn.execute(
            text("UPDATE crm_mfa SET last_counter=last_counter-1 WHERE actor=:handle"),
            {"handle": handle},
        )
        return pyotp.TOTP(seed).now()

    password = secrets.token_urlsafe(24)

    async def enroll(email, handle):
        token = inbox[email]
        details = await post(AUTH + "/link", token=token)
        seed = details["secret"]
        assert seed and details["kind"] == "invite"
        # What the QR code holds: the app reads the same key and shows whose account it is.
        scanned = pyotp.parse_uri(details["uri"])
        assert (scanned.secret, scanned.name, scanned.issuer) == (
            seed,
            email,
            "SRU Buddy",
        )
        assert (scanned.digits, scanned.interval) == (6, 30)
        code = pyotp.TOTP(seed).now()
        await post(AUTH + "/activate", 204, token=token, password=password, code=code)
        await post(AUTH + "/link", 410, token=token)
        await post(AUTH + "/login", 403, email=email, password=password, code=code)
        auth = await post(
            AUTH + "/login",
            email=email,
            password=password,
            code=await fresh(handle, seed),
        )
        return auth["token"], seed

    await post(AUTH + "/request", 202, email="other@example.org")
    assert not inbox
    await post(AUTH + "/request", 202, email=settings.CRM_OWNER_EMAIL)
    owner, seed = await enroll(settings.CRM_OWNER_EMAIL, "owner")
    headers = {"X-Admin-Key": owner}
    assert (
        await client.get(
            CRM + "/access", headers={"X-Admin-Key": settings.ADMIN_API_KEY}
        )
    ).status_code == 401
    initial = await client.get(CRM + "/access", headers=headers)
    assert initial.status_code == 200
    first = initial.json()["users"]
    assert (
        len(first) == 1
        and first[0]["primary_owner"]
        and seed not in initial.text
        and owner not in initial.text
    )
    manage = CRM + "/access"
    assert sent[-1][1] == "activated" and sent[-1][2] is None
    gallery = await client.get(CRM + "/mail", headers=headers)
    assert gallery.status_code == 200 and len(gallery.json()["items"]) == 32
    assert not any(
        value in gallery.text
        for value in [settings.RESEND_API_KEY, settings.CRM_OWNER_EMAIL, owner, seed]
    )

    await post(
        manage,
        403,
        owner,
        action="suspend",
        user_id=first[0]["id"],
        code=await fresh("owner", seed),
    )
    await post(
        manage,
        422,
        owner,
        action="role",
        role="Tester",
        permissions=["super"],
        code=await fresh("owner", seed),
    )
    await post(
        manage,
        200,
        owner,
        action="role",
        role="Tester",
        permissions=["reports"],
        code=await fresh("owner", seed),
    )
    await post(
        manage,
        200,
        owner,
        action="invite",
        role="Counsellor",
        name="Test Staff",
        handle="staff",
        email="staff@example.org",
        code=await fresh("owner", seed),
    )
    staff, _ = await enroll("staff@example.org", "staff")
    staff_headers = {"X-Admin-Key": staff}
    for endpoint in [
        CRM + "/access",
        CRM + "/mail",
        CRM + "/mail/invite/history",
        CRM + "/report",
        ROOT + "/admin/leads",
        ROOT + "/admin/conversations/export",
        ROOT + "/conversations/" + str(uuid4()) + "?session_id=sample-student-12345",
    ]:
        assert (await client.get(endpoint, headers=staff_headers)).status_code == 403, (
            endpoint
        )
    assert (await client.get(CRM + "/assigned", headers=staff_headers)).json() == []
    assert (
        await client.get(CRM + "/assigned/" + str(uuid4()), headers=staff_headers)
    ).status_code == 404
    uid = (await client.get(manage, headers=headers)).json()["users"][1]["id"]
    await post(manage, 403, staff, action="test", code="000000")
    await post(
        manage,
        422,
        owner,
        action="notice",
        user_id=uid,
        message="https://example.org",
        code=await fresh("owner", seed),
    )
    await post(
        manage, 200, owner, action="test", user_id=uid, code=await fresh("owner", seed)
    )
    assert sent[-1][0] == settings.CRM_OWNER_EMAIL and sent[-1][3]["test"]
    notice = "Check your assignments before noon."
    await post(
        manage,
        200,
        owner,
        action="notice",
        user_id=uid,
        message=notice,
        code=await fresh("owner", seed),
    )
    assert sent[-1][0:3] == ("staff@example.org", "notice", None)
    await post(
        manage,
        200,
        owner,
        action="details",
        user_id=uid,
        code=await fresh("owner", seed),
    )
    assert sent[-1][0:3] == ("staff@example.org", "details", None)
    activity = (await client.get(manage, headers=headers)).text
    assert notice not in activity and "mail_notice_accepted" in activity
    lead = uuid4()
    await conn.execute(
        text(
            "INSERT INTO prospective_leads(id,name,phone) VALUES(:id,'Demo','0000000000')"
        ),
        {"id": lead},
    )
    assigned = await client.patch(
        CRM + f"/students/{lead}",
        headers=headers,
        json={"version": 0, "owner": "staff"},
    )
    assert assigned.status_code == 200
    roster = (await client.get(CRM + "/assigned", headers=staff_headers)).json()
    assert [r["id"] for r in roster] == [str(lead)] and "phone" not in roster[0]
    detail = await post(CRM + f"/assigned/{lead}", 200, staff, note="Office follow-up")
    assert "Office follow-up" in [
        item["detail"] for item in detail["timeline"]["items"]
    ]
    await post(
        manage,
        200,
        owner,
        action="transfer",
        user_id=uid,
        recipient_id=first[0]["id"],
        code=await fresh("owner", seed),
    )
    assert (
        await client.get(CRM + f"/assigned/{lead}", headers=staff_headers)
    ).status_code == 404
    await post(
        manage,
        200,
        owner,
        action="invite",
        role="Super Admin",
        name="Second administrator",
        handle="second",
        email="second@example.org",
        code=await fresh("owner", seed),
    )
    second, second_seed = await enroll("second@example.org", "second")
    second_panel = await client.get(manage, headers={"X-Admin-Key": second})
    assert second_panel.status_code == 200
    assert sum(u["primary_owner"] for u in second_panel.json()["users"]) == 1
    await post(
        manage,
        403,
        second,
        action="suspend",
        user_id=first[0]["id"],
        code=await fresh("second", second_seed),
    )

    await post(
        manage, 200, owner, action="reset", user_id=uid, code=await fresh("owner", seed)
    )
    link = inbox["staff@example.org"]
    assert (await post(AUTH + "/link", token=link)) == {
        "kind": "reset",
        "secret": None,
        "uri": None,
    }
    await post(
        manage,
        200,
        owner,
        action="suspend",
        user_id=uid,
        code=await fresh("owner", seed),
    )
    assert (
        await client.get(CRM + "/assigned", headers=staff_headers)
    ).status_code == 401
    assert sent[-1][1] == "suspend"
    await post(
        manage,
        409,
        owner,
        action="details",
        user_id=uid,
        code=await fresh("owner", seed),
    )
    await post(AUTH + "/link", 410, token=link)
    await post(AUTH + "/request", 202, email=settings.CRM_OWNER_EMAIL)
    reset = inbox[settings.CRM_OWNER_EMAIL]
    assert (await post(AUTH + "/link", token=reset))["secret"] is None
    await post(
        AUTH + "/activate",
        204,
        token=reset,
        password=password,
        code=await fresh("owner", seed),
    )
    assert sent[-1][1] == "password"
    assert (await client.get(manage, headers=headers)).status_code == 401


@pytest_asyncio.fixture(loop_scope="function")
async def team(isolated, monkeypatch):
    """Two active staff members and a clock that the test sets."""
    conn, client = isolated
    password = secrets.token_urlsafe(24)
    people = {}
    clock = SimpleNamespace(now=datetime.now(UTC).replace(second=5))

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock.now

    async def one(sql, **values):
        return (await conn.execute(text(sql), values)).first()

    for handle, role in (("first", "Super Admin"), ("second", "Counsellor")):
        seed, auth_id = pyotp.random_base32(), uuid4()
        row = await one(
            """INSERT INTO crm_users(email,display_name,handle,role,team,phone,status,auth_id,mfa_encrypted)
            VALUES(:email,:h,:h,:role,'','','active',:auth,:mfa) RETURNING id""",
            email=handle + "@example.org",
            h=handle,
            role=role,
            auth=auth_id,
            mfa=access.cipher().encrypt(seed.encode()).decode(),
        )
        people[handle] = SimpleNamespace(
            id=row.id, seed=seed, auth_id=auth_id, email=handle + "@example.org"
        )

    async def credentials(email, given):
        ids = {p.email: p.auth_id for p in people.values()}
        return (ids[email], email) if email in ids and given == password else None

    async def quiet(*args, **kwargs):
        return str(uuid4())

    monkeypatch.setattr(delivery, "credentials", credentials)
    monkeypatch.setattr(delivery, "send", quiet)

    async def post(path, status, body):
        res = await client.post(AUTH + path, json=body)
        assert res.status_code == status, (path, res.status_code, res.text[:180])
        return res.json()

    async def step1(handle="first", status=428, **extra):
        email = people[handle].email if handle in people else handle
        return await post("/login", status, {"email": email, "password": password, **extra})

    async def step2(ticket, code, status=200, **extra):
        return await post("/code", status, {"ticket": ticket, "code": code, **extra})

    def shown(handle="first", seconds=0):
        """What the authenticator app shows, on a phone whose clock is this many seconds off."""
        return pyotp.TOTP(people[handle].seed).at(clock.now + timedelta(seconds=seconds))

    def later(seconds):
        clock.now += timedelta(seconds=seconds)

    def use_clock():
        monkeypatch.setattr(access, "datetime", Clock)

    return SimpleNamespace(
        conn=conn, client=client, one=one, people=people, password=password,
        step1=step1, step2=step2, shown=shown, later=later, use_clock=use_clock,
    )


@pytest.mark.asyncio
async def test_a_second_phone_signs_in_and_both_stay_signed_in(team):
    team.use_clock()
    laptop = await team.step2((await team.step1())["ticket"], team.shown())

    # Ten seconds later the app still shows the same code. It works once, and the reply says what to do.
    team.later(10)
    ticket = (await team.step1())["ticket"]
    refused = await team.step2(ticket, team.shown(), 403)
    assert refused["detail"] == access.USED_CODE and "Wait until your app shows a new one" in refused["detail"]
    # The next code is enough: the password is not asked again.
    team.later(20)
    phone = await team.step2(ticket, team.shown())

    assert laptop["token"] != phone["token"]
    for info in (laptop, phone):
        res = await team.client.get(CRM + "/permissions", headers={"X-Admin-Key": info["token"]})
        assert res.status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("seconds", [-30, -4, 0, 25, 30])
async def test_a_code_that_is_a_little_late_or_early_is_accepted(team, seconds):
    team.use_clock()
    await team.step2((await team.step1())["ticket"], team.shown(seconds=seconds))


@pytest.mark.asyncio
@pytest.mark.parametrize("seconds", [-90, 90])
async def test_an_old_or_future_code_is_refused_as_a_wrong_code(team, seconds):
    team.use_clock()
    refused = await team.step2((await team.step1())["ticket"], team.shown(seconds=seconds), 403)
    assert refused["detail"] == access.WRONG_CODE
    assert (await team.one("SELECT count(*) AS n FROM crm_mfa WHERE actor='first'")).n == 0


@pytest.mark.asyncio
async def test_a_mistyped_password_is_named_and_costs_no_code(team):
    team.use_clock()
    code = team.shown()
    wrong = await team.step1(status=401, password="mistyped")
    assert wrong == {"detail": "The email or password is not correct."}
    # Nobody learns which addresses have access.
    assert await team.step1("stranger@example.org", status=401) == wrong
    # A page that was opened before the update sends everything together. The code is still good after the mistake.
    assert await team.step1(status=401, password="mistyped", code=code) == wrong
    assert (await team.step1(status=200, code=code))["token"].startswith("crm1_")
    log = await team.conn.execute(text("SELECT action FROM crm_security_events ORDER BY occurred_at"))
    assert set(log.scalars()) == {"sign_in_failed", "signed_in"}


@pytest.mark.asyncio
async def test_a_ticket_works_for_one_account_for_ten_minutes(team):
    team.use_clock()
    ticket = (await team.step1())["ticket"]
    assert team.people["first"].email not in ticket and team.password not in ticket
    await team.step2(ticket, team.shown("second"), 403)

    lock, email = access.cipher(), team.people["first"].email
    now = int(time.time())
    for bad in (
        lock.encrypt_at_time(b"sign-in|" + email.encode(), now - 601).decode(),
        lock.encrypt(email.encode()).decode(),
        lock.encrypt(team.people["first"].seed.encode()).decode(),
        ticket[:-4] + "AAAA",
        "nonsense",
    ):
        gone = await team.step2(bad, team.shown(), 401)
        assert gone["detail"] == "That took too long. Enter your password again."
    await team.conn.execute(text("UPDATE crm_users SET status='suspended' WHERE handle='first'"))
    await team.step2(ticket, team.shown(), 401)


@pytest.mark.asyncio
async def test_only_failures_count_towards_the_limit(team):
    team.use_clock()
    # One office, one internet address: many sign-ins in ten minutes are normal.
    for _ in range(20):
        await team.step2((await team.step1())["ticket"], team.shown())
        team.later(30)
    # A full sign-in clears the mistakes before it.
    for _ in range(2):
        for _ in range(6):
            await team.step1(status=401, password="mistyped")
        await team.step2((await team.step1())["ticket"], team.shown())
        team.later(30)
    # Knowing the password gives no extra guesses at the code.
    ticket = (await team.step1())["ticket"]
    wrong = f"{(int(team.shown()) + 1) % 10**6:06d}"
    for _ in range(7):
        await team.step2(ticket, wrong, 403)
        ticket = (await team.step1())["ticket"]
    await team.step2(ticket, wrong, 403)
    blocked = await team.step2(ticket, team.shown(), 429)
    assert blocked["detail"] == "Too many attempts. Try again in ten minutes."
    await team.step1(status=429)
    await team.step1("second")
    await team.conn.execute(text("UPDATE crm_access_limits SET expires_at=now()-interval '1 second'"))
    await team.step2((await team.step1())["ticket"], team.shown())


@pytest.mark.asyncio
async def test_an_administrator_can_invite_many_colleagues_in_a_row(team):
    team.use_clock()
    info = await team.step2((await team.step1())["ticket"], team.shown())
    for n in range(18):
        team.later(30)
        res = await team.client.post(
            CRM + "/access",
            headers={"X-Admin-Key": info["token"]},
            json={"action": "invite", "code": team.shown(), "email": f"new{n}@example.org", "name": f"New {n}",
                  "handle": f"new{n}", "role": "Counsellor"},
        )
        assert res.status_code == 200, (n, res.text[:180])


@pytest.mark.asyncio
async def test_two_people_can_be_remembered_on_one_browser(team):
    team.use_clock()
    tokens = {}
    for handle, other in (("first", "second"), ("second", "first")):
        # The second person's page may still send the token of the first.
        info = await team.step2(
            (await team.step1(handle))["ticket"], team.shown(handle), remember=True, browser=tokens.get(other, "")
        )
        tokens[handle] = info["browser"]
    for handle, token in tokens.items():
        assert (await team.step1(handle, 200, browser=token))["actor"] == handle


@pytest.mark.asyncio
async def test_a_browser_is_asked_for_the_code_about_twice_a_month(team, monkeypatch):
    conn, client, one, people, password = team.conn, team.client, team.one, team.people, team.password

    async def code(handle):
        await conn.execute(
            text("UPDATE crm_mfa SET last_counter=last_counter-1 WHERE actor=:h"),
            {"h": handle},
        )
        return pyotp.TOTP(people[handle].seed).now()

    async def sign_in(handle="first", status=200, **extra):
        # This test is not about the attempt limit.
        await conn.execute(text("DELETE FROM crm_access_limits"))
        return await team.step1(handle, status, **extra)

    async def known():
        """Sign in with a code and have this browser remembered."""
        info = await sign_in(code=await code("first"), remember=True)
        assert info["browser"].startswith("crmb_")
        return info

    mode = await client.get(AUTH + "/mode")
    assert mode.json() == {"email": True, "remember_days": 14}

    # Without the box ticked nothing is remembered.
    assert (await sign_in(code=await code("first")))["browser"] is None
    asked = await sign_in(status=428)
    assert "6-digit code" in asked["detail"]

    info = await known()
    browser = info["browser"]
    saved = await one("SELECT digest, expires_at - created_at AS days FROM crm_browsers")
    assert browser not in saved.digest and round(saved.days.total_seconds() / 86400) == 14

    # The password alone is enough now, as often as needed, and it does not push the days further.
    for _ in range(2):
        again = await sign_in(browser=browser)
        assert again["token"].startswith("crm1_") and again["browser"] is None
    assert (await one("SELECT count(*) AS n FROM crm_browsers")).n == 1

    # The browser never replaces the password, and it is no use to anybody else.
    wrong = await sign_in(browser=browser, password="not-the-password", status=401)
    assert "code" not in wrong["detail"]
    await sign_in("second", browser=browser, status=428)
    await sign_in(browser="crmb_" + "x" * 43, status=428)
    for bad in ({"browser": "crm1_" + "x" * 43}, {"browser": "x"}, {"code": "12345"}):
        await sign_in(status=422, **bad)

    # A staff change still needs a fresh code.
    refused = await client.post(
        CRM + "/access",
        json={"action": "test", "code": "000000"},
        headers={"X-Admin-Key": again["token"]},
    )
    assert refused.status_code == 403

    # After those days the code is asked again, and the new one takes the place of the old.
    await conn.execute(text("UPDATE crm_browsers SET expires_at=now()"))
    await sign_in(browser=browser, status=428)
    renewed = await sign_in(browser=browser, code=await code("first"), remember=True)
    assert renewed["browser"] != browser
    assert (await one("SELECT count(*) AS n FROM crm_browsers")).n == 1

    # A normal sign-out keeps the browser. "Sign out everywhere" forgets every browser.
    out = CRM + "/session/logout?everywhere="
    headers = {"X-Admin-Key": renewed["token"]}
    assert (await client.post(out + "false", headers=headers)).status_code == 204
    kept = await sign_in(browser=renewed["browser"])
    headers = {"X-Admin-Key": kept["token"]}
    assert (await client.post(out + "true", headers=headers)).status_code == 204
    await sign_in(browser=renewed["browser"], status=428)

    # So do a suspension, a role change and a new password (all of them end the account's sessions).
    browser = (await known())["browser"]
    async with access.async_session_factory() as db:
        await staff_management.revoke(db, people["first"].id)
        await db.commit()
    await sign_in(browser=browser, status=428)

    browser = (await known())["browser"]
    await client.post(AUTH + "/request", json={"email": people["first"].email})
    ticket = secrets.token_urlsafe(32)
    await conn.execute(
        text("UPDATE crm_invitations SET digest=:d WHERE user_id=:id"),
        {"d": access.digest(ticket), "id": people["first"].id},
    )

    async def saved_password(*args, **kwargs):
        return people["first"].auth_id, people["first"].email

    monkeypatch.setattr(delivery, "auth_request", saved_password)
    done = await client.post(
        AUTH + "/activate",
        json={"token": ticket, "password": password, "code": await code("first")},
    )
    assert done.status_code == 204, done.text[:180]
    await sign_in(browser=browser, status=428)


@pytest.mark.asyncio
async def test_real_resend_sdk_request_shape(config, monkeypatch):
    import json

    calls = []
    message_id = str(uuid4())
    attempt = uuid4()
    ticket = secrets.token_urlsafe(32)

    def intercept(self, method, url, headers, **kwargs):
        calls.append(
            (
                method.lower(),
                url,
                {k.lower(): v for k, v in headers.items()},
                kwargs["json"],
            )
        )
        if len(calls) == 1:
            return (
                json.dumps({"id": message_id}).encode(),
                200,
                {"Content-Type": "application/json"},
            )
        return (
            b'{"name":"validation_error","message":"invalid","statusCode":422}',
            422,
            {"Content-Type": "application/json"},
        )

    monkeypatch.setattr(
        delivery.resend.http_client_requests.RequestsClient, "request", intercept
    )
    assert (
        await delivery.send("test@example.org", "reset", ticket, attempt) == message_id
    )
    method, url, headers, payload = calls[0]
    assert (method, url) == ("post", "https://api.resend.com/emails")
    assert headers["authorization"] == "Bearer " + settings.RESEND_API_KEY
    assert headers["idempotency-key"] == "crm-reset/" + str(attempt)
    assert "template" not in payload
    assert settings.CRM_LOGIN_URL + "?ticket=" + ticket in payload["html"]
    assert {part["content_id"] for part in payload["attachments"]} == {
        "sru.png",
        "buddy.png",
        "book.png",
    }
    assert not await delivery.send("test@example.org", "reset", ticket, uuid4())
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_require_https_and_disable_legacy_access(config, monkeypatch):
    from app import security

    monkeypatch.setattr(security, "is_production", lambda: True)
    monkeypatch.setattr(settings, "ADMIN_API_KEY", secrets.token_hex(32))
    assert not security.admin_key_matches(settings.ADMIN_API_KEY)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://localhost"
    ) as client:
        for path in [AUTH + "/mode", CRM + "/access"]:
            response = await client.get(path)
            assert response.status_code == 403
            assert response.headers["cache-control"] == "no-store"


def test_catalog_uses_local_images_and_disabled_examples(config):
    from app.services import mail_catalog

    library = mail_catalog.catalog()
    assert len(library.items) == len({m.key for m in library.items}) == 32
    for design in library.items:
        mail_catalog.check(design.key, design.content)
        assert set(mail_catalog.VARIABLE.findall(design.source)) == set(design.fields)
        assert "{{" not in design.preview
        assert "href=" not in design.preview and "ticket=" not in design.preview
        assert "script>" not in design.source
        for image in ["sru.png", "buddy.png", "book.png"]:
            assert "cid:" + image in design.source and library.images[
                "cid:" + image
            ].startswith("data:image/png;base64,")


@pytest.mark.asyncio
async def test_local_staff_html_and_text_escape_recipients_and_contain_inline_art(
    config, monkeypatch
):
    from app.services import mail_catalog

    sent = []

    def capture(params, opts):
        sent.append(params)
        return {"id": str(uuid4())}

    monkeypatch.setattr(delivery.resend.Emails, "send", capture)
    for kind, spec in mail_catalog.STAFF.items():
        token = secrets.token_urlsafe(32) if kind in ("invite", "reset") else None
        assert await delivery.send(
            "member@example.org", kind, token, uuid4(), name="<img>", role="Admin"
        )
        payload = sent[-1]
        assert payload["subject"] == spec["subject"]
        assert "template" not in payload
        assert (
            "member@example.org" in payload["html"] and "<img>" not in payload["html"]
        )
        assert "&lt;img&gt;" in payload["html"] and "{{" not in payload["html"]
        for part in payload["attachments"]:
            assert f"cid:{part['content_id']}" in payload["html"]
            assert part["content_type"] == "image/png" and part["content"].startswith(
                "iVBOR"
            )
        for part in ["text", "html"]:
            assert ("?ticket=" in payload[part]) == bool(token)
    assert (
        await delivery.send("member@example.org", "admission-1", None, uuid4()) is None
    )
    assert len(sent) == len(mail_catalog.STAFF)


@pytest.mark.asyncio
async def test_edit_preview_revisions_and_restore(isolated, monkeypatch):
    from app.services import mail_catalog

    conn, client = isolated
    # Exercise the same session before and after a demotion.
    seed = pyotp.random_base32()
    uid = uuid4()
    await conn.execute(
        text("""INSERT INTO crm_users(id,email,display_name,handle,auth_id,mfa_encrypted,role,status)
        VALUES(:uid,'admin@example.org','Test','editor',:identity,:secret,'Super Admin','active')"""),
        {
            "uid": uid,
            "identity": uuid4(),
            "secret": access.cipher().encrypt(seed.encode()).decode(),
        },
    )
    token = "crm1_" + secrets.token_urlsafe(32)
    await conn.execute(
        text(
            "INSERT INTO crm_sessions(digest,user_id,expires_at) VALUES(:d,:u,now()+interval '1 hour')"
        ),
        {"d": access.digest(token), "u": uid},
    )
    headers = {"X-Admin-Key": token}
    base = CRM + "/mail/"

    async def save(key, content, rev=0, code=None):
        return await client.put(
            base + key,
            headers=headers,
            json={
                "revision": rev,
                "content": content,
                "code": code or pyotp.TOTP(seed).now(),
            },
        )

    async def next_code():
        await conn.execute(
            text("UPDATE crm_mfa SET last_counter=last_counter-1 WHERE actor='editor'")
        )

    default = mail_catalog.defaults("details").model_dump()
    custom = dict(
        default,
        subject="Welcome to the staff portal",
        message="Welcome {{Name}}, sign in below.",
    )
    preview = await client.post(base + "details/preview", headers=headers, json=custom)
    assert preview.status_code == 200 and "Welcome Aarav" in preview.json()["preview"]
    assert (await client.get(base + "details/history", headers=headers)).json() == []
    assert (await save("details", dict(custom, message="<script>"))).status_code == 422
    assert (
        await save("details", dict(custom, subject="Invalid\nSubject"))
    ).status_code == 422
    assert (await save("details", dict(custom, enabled=False))).status_code == 422
    assert (
        await save("details", dict(custom, message="{{ActionURL}}"))
    ).status_code == 422
    assert (await save("details", custom)).json() == {"revision": 1}
    assert (await save("details", default, 1)).status_code == 403
    await next_code()
    assert (await save("details", default, 0)).status_code == 409
    delivered = []

    def fake(params, opts):
        delivered.append(params)
        return {"id": str(uuid4())}

    monkeypatch.setattr(delivery.resend.Emails, "send", fake)
    member = (
        await conn.execute(text("SELECT * FROM crm_users WHERE id=:u"), {"u": uid})
    ).first()
    async with access.async_session_factory() as db:
        await access.send_notice(db, member, "details", uid)
        assert (
            delivered[0]["subject"] == custom["subject"]
            and "Welcome Test" in delivered[0]["html"]
        )
    assert (await save("details", default, 1)).json() == {"revision": 2}
    versions = (await client.get(base + "details/history", headers=headers)).json()
    assert [v["revision"] for v in versions] == [2, 1] and versions[0][
        "content"
    ] == default
    await next_code()
    disabled = dict(mail_catalog.defaults("transfer").model_dump(), enabled=False)
    assert (await save("transfer", disabled)).status_code == 200
    async with access.async_session_factory() as db:
        assert await access.send_notice(db, member, "transfer", uid) == "disabled"
        assert len(delivered) == 1
        assert (
            await access.send_notice(db, member, "test", uid, test_template="reset")
            == "accepted"
        )
        assert (
            "[Test]" in delivered[-1]["subject"]
            and "ticket=" not in delivered[-1]["html"]
        )
    await conn.execute(
        text("UPDATE crm_users SET role='Admin' WHERE id=:u"), {"u": uid}
    )
    assert (await save("details", custom, 2)).status_code == 403
    assert (
        await client.post(base + "details/preview", headers=headers, json=custom)
    ).status_code == 403
