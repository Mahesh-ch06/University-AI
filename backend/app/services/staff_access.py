"""Verified email + Supabase password + independent CRM authenticator. Sessions are revocable."""

import base64
import hashlib
import hmac
import re
import secrets
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pyotp
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from sqlalchemy import text

from app.config import settings
from app.db.session import async_session_factory, only_reading
from app.services import mail_catalog, mail_versions
from app.services import staff_delivery as delivery

SUPER = "Super Admin"
# How long a browser may sign in with the password alone after one authenticator code: about twice a month.
REMEMBER = timedelta(days=14)
# From the right password to the code. Long enough to open the app, also on the same phone.
TICKET = timedelta(minutes=10)
WRONG_DETAILS = "The email or password is not correct."
CODE_NEEDED = "Enter the 6-digit code from your authenticator app."
WRONG_CODE = "That code did not match. Enter the 6 digits that your app shows now."
USED_CODE = "That code was already used. Wait until your app shows a new one (30 seconds at most), then enter it."
PERMISSIONS = {
    "students",
    "chats",
    "followups",
    "reports",
    "assigned",
    "settings",
    "knowledge",
    "feedback",
    "exports",
}
# Deny unclassified handlers even if a custom role name resembles an existing role.
ROUTES = {
    "reports": "report",
    "students": "student contact save list_leads get_lead_stats update_lead_status hostel_insights language_insights copilot_draft copilot_priorities directory",
    "chats": "list_conversations get_conversation",
    "followups": "follow_ups record_follow_up",
    "knowledge": "list_documents upload_document deactivate_document promote_exemplar run_evaluations list_evaluations reviewed_answers draft_reviewed_answer change_reviewed_answer enqueue_evaluation_job enqueue_document_ingestion_job list_admin_jobs get_admin_job",
    "settings": "get_chat_settings admin_video_list upload_media update_chat_settings get_live_requests accept_live_request get_agent_runs get_calculations get_finance_rules replace_finance_rules get_telemetry",
    "feedback": "list_admin_feedback review",
    "assigned": "assigned assigned_detail assigned_note",
}
ALLOWED = {name: group for group, names in ROUTES.items() for name in names.split()}
ALLOWED.update(
    {
        "permissions": "account",
        "sign_out": "account",
        "user_log": "account",
        "get_admin_stats": "stats",
        "sites": "website_filter",
        "export_leads": "students",
        "export_language_insights": "students",
        "export_all_conversations": "chats",
        "preview": "super",
        "confirm": "super",
        "access_panel": "super",
        "manage_access": "super",
        "mail_library": "super",
        "mail_history": "super",
        "mail_preview": "super",
        "mail_publish": "super",
        "delete_conversation": "super",
    }
)
EXPORTS = {"export_leads", "export_language_insights", "export_all_conversations"}


class Principal(str):
    """Keep compatibility with the existing admin header while carrying server-derived identity."""

    def __new__(cls, key, row):
        obj = super().__new__(cls, key)
        obj.uid = row.id
        obj.actor = row.handle
        obj.role = row.role
        obj.grants = set(row.permissions)
        obj.primary = row.primary_owner
        obj.encrypted = row.mfa_encrypted
        return obj

    def __repr__(self):
        return "<CRM session>"

    @property
    def superuser(self):
        return self.role == SUPER

    def permits(self, route):
        need = ALLOWED.get(route)
        if not need:
            return False
        if self.superuser or need == "account":
            return True
        if need == "website_filter":
            return bool(self.grants & {"students", "chats"})
        if need == "stats":
            return bool(self.grants & {"knowledge", "feedback"})
        if route in EXPORTS and "exports" not in self.grants:
            return False
        return need in self.grants


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def cipher():
    if len(settings.CRM_SECURITY_KEY) < 32:
        raise HTTPException(503, "CRM encryption key not configured.")
    return Fernet(
        base64.urlsafe_b64encode(
            hashlib.sha256(settings.CRM_SECURITY_KEY.encode()).digest()
        )
    )


def decrypt(value):
    try:
        return cipher().decrypt(value.encode()).decode()
    except (InvalidToken, AttributeError):
        raise HTTPException(
            503, "Authenticator configuration needs attention."
        ) from None


def enabled():
    if not settings.CRM_EMAIL_AUTH:
        raise HTTPException(404, "Email access disabled.")
    cipher()


async def event(db, action, actor=None, target=None):
    await db.execute(
        text("INSERT INTO crm_security_events(actor,target,action) VALUES(:a,:t,:s)"),
        {"a": actor, "t": target, "s": action},
    )


def buckets(group, ip, subject):
    return [digest(f"{group}|{label}") for label in [ip, *(["account:" + subject] if subject else [])]]


async def throttle(db, group, ip, subject="", limit=8):
    """Counts the attempt before anything is checked, so guesses sent together cannot slip past the limit."""
    keys = buckets(group, ip, subject)
    rows = await db.execute(
        text("""WITH old AS (DELETE FROM crm_access_limits WHERE expires_at<now() AND bucket<>ALL(CAST(:keys AS text[])))
           INSERT INTO crm_access_limits AS l SELECT key,1,now()+interval '10 minutes' FROM unnest(CAST(:keys AS text[])) key
           ON CONFLICT (bucket) DO UPDATE SET attempts=CASE WHEN l.expires_at<now() THEN 1 ELSE l.attempts+1 END,
           expires_at=CASE WHEN l.expires_at<now() THEN excluded.expires_at ELSE l.expires_at END
           RETURNING bucket,attempts"""),
        {"keys": keys},
    )
    attempts = {row.bucket: row.attempts for row in rows}
    await db.commit()
    if any(attempts[key] > n for key, n in zip(keys, (limit * 4, limit), strict=False)):
        raise HTTPException(429, "Too many attempts. Try again in ten minutes.")


async def not_a_failure(db, group, ip, subject, signed_in=False):
    """Only failures count. A whole office may share one address, and a full sign-in clears the account."""
    keys = buckets(group, ip, subject)
    await db.execute(
        # Locked in the same order as in throttle(): the address, then the account.
        text("""WITH mine AS (SELECT bucket FROM crm_access_limits WHERE bucket=ANY(CAST(:keys AS text[]))
             ORDER BY bucket=:account FOR UPDATE)
           UPDATE crm_access_limits l SET attempts=CASE WHEN :clear AND l.bucket=:account THEN 0
           ELSE greatest(attempts-1,0) END FROM mine WHERE l.bucket=mine.bucket"""),
        {"keys": keys, "account": keys[-1], "clear": signed_in},
    )


async def spend(db, actor, seed, code, at=None):
    """Uses up one authenticator code. Returns None when it is good, otherwise what the person should do.

    The codes just before and just after the current one are good too (RFC 6238, 5.2): a phone's clock, typing and
    a slow line all cost seconds. Each code still works only once.
    """
    now = int((at or datetime.now(UTC)).timestamp()) // 30
    app = pyotp.TOTP(seed)
    steps = [n for n in (now - 1, now, now + 1) if hmac.compare_digest(app.generate_otp(n), code)]
    if not steps:
        return WRONG_CODE
    new = await db.scalar(
        text("""INSERT INTO crm_mfa VALUES(:actor,:counter)
         ON CONFLICT (actor) DO UPDATE SET last_counter=excluded.last_counter
         WHERE crm_mfa.last_counter<excluded.last_counter RETURNING true"""),
        {"actor": actor, "counter": max(steps)},
    )
    return None if new else USED_CODE


async def authenticate(key, route):
    enabled()
    if not re.fullmatch(r"crm1_[A-Za-z0-9_-]{43}", key):
        raise HTTPException(401, "Please sign in with your email.")
    async with async_session_factory() as db:
        await only_reading(db)      # every staff request starts here: one trip to the database, not three
        row = (
            await db.execute(
                text("""SELECT u.*,r.permissions FROM crm_users u JOIN crm_roles r ON r.name=u.role
           JOIN crm_sessions s ON s.user_id=u.id WHERE s.digest=:digest AND s.expires_at>now()
           AND u.status='active'"""),
                {"digest": digest(key)},
            )
        ).first()
    if not row:
        raise HTTPException(401, "Session expired or revoked. Please sign in.")
    who = Principal(key, row)
    if not who.permits(route):
        raise HTTPException(403, "Your role does not allow this action.")
    return who


def enrollment(member):
    """The authenticator key of a first setup, to type in or to scan. A password reset keeps the old one."""
    if not member.enrollment:
        return {}
    secret = decrypt(member.enrollment)
    uri = pyotp.TOTP(secret).provisioning_uri(member.email, issuer_name="SRU Buddy")
    return {"secret": secret, "uri": uri}


async def remembered(db, uid, token):
    """This browser gave this person's authenticator code in the last few days."""
    return bool(
        token
        and await db.scalar(
            text(
                "SELECT 1 FROM crm_browsers WHERE digest=:d AND user_id=:id AND expires_at>now()"
            ),
            {"d": digest(token), "id": uid},
        )
    )


async def remember(db, uid, previous):
    """One row per person and browser. The days count from the code, not from the latest sign-in."""
    token = "crmb_" + secrets.token_urlsafe(32)
    await db.execute(
        text("DELETE FROM crm_browsers WHERE expires_at<=now() OR (digest=:d AND user_id=:id)"),
        {"d": digest(previous), "id": uid},
    )
    await db.execute(
        text("INSERT INTO crm_browsers(digest,user_id,expires_at) VALUES(:d,:id,:e)"),
        {"d": digest(token), "id": uid, "e": datetime.now(UTC) + REMEMBER},
    )
    return token


async def forget_browsers(db, uid):
    await db.execute(text("DELETE FROM crm_browsers WHERE user_id=:id"), {"id": uid})


async def active_member(db, email):
    return (
        await db.execute(
            text("""SELECT u.*,r.permissions FROM crm_users u JOIN crm_roles r ON r.name=u.role
         WHERE u.email=:email AND u.status='active' FOR UPDATE OF u"""),
            {"email": email},
        )
    ).first()


async def refuse(db, action, row, status, message):
    await event(db, action, row.id if row else None)
    await db.commit()
    raise HTTPException(status, message)


async def login(db, data, ip):
    """Step 1: email and password. A remembered browser is in; any other gets a ticket for step 2, the code."""
    enabled()
    at = datetime.now(UTC)
    await throttle(db, "login", ip, data.email)
    # No database connection is held while waiting for the provider. It is asked for unknown addresses as well.
    identity = await delivery.credentials(data.email, data.password.get_secret_value())
    row = await active_member(db, data.email)
    if not row or identity != (row.auth_id, data.email):
        await refuse(db, "sign_in_failed", row, 401, WRONG_DETAILS)
    if data.code:  # a page from before the two steps sends everything together
        return await check_code(db, row, data, ip, at)
    if await remembered(db, row.id, data.browser):
        return await open_session(db, row, ip, "signed_in_remembered_browser")
    await not_a_failure(db, "login", ip, data.email)
    await db.commit()
    return {"detail": CODE_NEEDED, "ticket": cipher().encrypt(b"sign-in|" + data.email.encode()).decode()}


async def finish_login(db, data, ip):
    """Step 2: the code. The ticket proves the password, so it is not sent or kept again."""
    enabled()
    at = datetime.now(UTC)
    try:
        purpose, _, email = cipher().decrypt(data.ticket.encode(), ttl=int(TICKET.total_seconds())).decode().partition("|")
    except InvalidToken:
        purpose, email = "", ""
    row = None
    if purpose == "sign-in":
        await throttle(db, "login", ip, email)
        row = await active_member(db, email)
    if not row:
        raise HTTPException(401, "That took too long. Enter your password again.")
    return await check_code(db, row, data, ip, at)


async def check_code(db, row, data, ip, at):
    problem = await spend(db, row.handle, decrypt(row.mfa_encrypted), data.code, at)
    if problem:
        action = "sign_in_code_used_before" if problem == USED_CODE else "sign_in_wrong_code"
        await refuse(db, action, row, 403, problem)
    browser = await remember(db, row.id, data.browser) if data.remember else None
    return await open_session(db, row, ip, "signed_in", browser)


async def open_session(db, row, ip, action, browser=None):
    key = "crm1_" + secrets.token_urlsafe(32)
    expires = datetime.now(UTC) + timedelta(hours=4)
    await db.execute(
        text("""WITH old AS (DELETE FROM crm_sessions WHERE expires_at<=now()),
           seen AS (UPDATE crm_users SET last_login=now() WHERE id=:id)
           INSERT INTO crm_sessions(digest,user_id,expires_at) VALUES(:d,:id,:expires)"""),
        {"d": digest(key), "id": row.id, "expires": expires},
    )
    await not_a_failure(db, "login", ip, row.email, signed_in=True)
    await event(db, action, row.id)
    await db.commit()
    return {
        "token": key,
        "browser": browser,
        "actor": row.handle,
        "expires": expires.isoformat(),
        "role": row.role,
        "owner": row.primary_owner,
        "permissions": row.permissions,
    }


async def signout(db, who, everywhere):
    await db.execute(
        text("DELETE FROM crm_sessions WHERE user_id=:id AND (:all OR digest=:d)"),
        {"id": who.uid, "all": everywhere, "d": digest(who)},
    )
    if everywhere:
        await forget_browsers(db, who.uid)
    await event(db, "signed_out_all" if everywhere else "signed_out", who.uid)
    await db.commit()


async def issue(db, member, actor=None):
    kind = "invite" if member.status == "pending" else "reset"
    seed = (
        cipher().encrypt(pyotp.random_base32().encode()).decode()
        if kind == "invite"
        else None
    )
    token = secrets.token_urlsafe(32)
    attempt = uuid4()
    expires = datetime.now(UTC) + timedelta(minutes=1440 if seed else 15)
    await expire(db, member.id)
    await db.execute(
        text("""INSERT INTO crm_invitations(id,user_id,kind,digest,enrollment,expires_at)
                 VALUES(:id,:uid,:kind,:d,:seed,:exp)"""),
        {
            "id": attempt,
            "uid": member.id,
            "kind": kind,
            "d": digest(token),
            "seed": seed,
            "exp": expires,
        },
    )
    _, changes = await mail_versions.current(db, kind)
    await event(db, kind + "_requested", actor, member.id)
    await db.commit()
    result = await delivery.send(
        member.email,
        kind,
        token,
        attempt,
        name=member.display_name,
        role=member.role,
        changes=changes,
    )
    state = "accepted" if result else "failed"
    await db.execute(
        text(
            """UPDATE crm_invitations SET delivery=:state,email_id=:email_id WHERE id=:id"""
        ),
        {"state": state, "email_id": result, "id": attempt},
    )
    await event(db, kind + "_" + state, actor, member.id)
    await db.commit()
    return state


async def expire(db, uid):
    await db.execute(
        text("""UPDATE crm_invitations SET used_at=now(),enrollment=NULL
                  WHERE user_id=:id AND used_at IS NULL"""),
        {"id": uid},
    )


async def request_link(email):
    """Background path hides whether an address has membership. Never invites strangers."""
    async with async_session_factory() as db:
        if email == settings.CRM_OWNER_EMAIL.strip().lower():
            await db.execute(
                text("""INSERT INTO crm_users(email,display_name,handle,role,primary_owner)
                SELECT :email,'Primary owner','owner','Super Admin',true
                WHERE NOT EXISTS(SELECT FROM crm_users) ON CONFLICT DO NOTHING"""),
                {"email": email},
            )
        row = (
            await db.execute(
                text(
                    "SELECT * FROM crm_users WHERE email=:email AND status IN ('active','pending') FOR UPDATE"
                ),
                {"email": email},
            )
        ).first()
        if row:
            await issue(db, row)


async def lookup(db, token, ip, submit=False):
    enabled()
    await throttle(db, "activate" if submit else "lookup", ip, digest(token))
    row = (
        await db.execute(
            text("""SELECT u.*,i.enrollment,i.kind FROM crm_users u JOIN crm_invitations i ON i.user_id=u.id
         WHERE i.digest=:d AND i.used_at IS NULL AND i.expires_at>clock_timestamp() AND i.delivery='accepted'
         AND ((i.kind='invite' AND u.status='pending') OR (i.kind='reset' AND u.status='active'))
         FOR UPDATE OF u,i"""),
            {"d": digest(token)},
        )
    ).first()
    if not row:
        raise HTTPException(410, "Link unavailable or expired. Request a new email.")
    return row


async def activate(db, data, ip, tasks):
    member = await lookup(db, data.token, ip, True)
    encrypted = member.enrollment or member.mfa_encrypted
    problem = await spend(db, member.handle, decrypt(encrypted), data.code)
    if problem:
        await event(db, "activation_denied", target=member.id)
        await db.commit()
        raise HTTPException(403, problem)
    auth_id = await delivery.set_password(member, data.password.get_secret_value())
    await db.execute(
        text(
            """UPDATE crm_users SET auth_id=:auth,status='active',mfa_encrypted=:mfa WHERE id=:id"""
        ),
        {"auth": auth_id, "mfa": encrypted, "id": member.id},
    )
    await expire(db, member.id)
    await db.execute(
        text("DELETE FROM crm_sessions WHERE user_id=:id"), {"id": member.id}
    )
    await forget_browsers(db, member.id)
    await event(db, "activated" if member.enrollment else "password_reset", member.id)
    await db.commit()
    queue_notification(
        tasks, "activated" if member.enrollment else "password", member.id, member.id
    )


def queue_notification(tasks, kind, uid, actor):
    if delivery.email_ready():
        tasks.add_task(notify_after_commit, kind, uid, actor)


async def notify_after_commit(kind, uid, actor):
    """Deliver only after the staff change is durable. Never send pending users a sign-in notice."""
    async with async_session_factory() as db:
        member = (
            await db.execute(
                text(
                    "SELECT * FROM crm_users WHERE id=:uid AND auth_id IS NOT NULL AND status=:state"
                ),
                {"uid": uid, "state": "suspended" if kind == "suspend" else "active"},
            )
        ).first()
        if member:
            await send_notice(db, member, kind, actor)


async def send_notice(db, member, kind, actor, message="", test_template="details"):
    test = kind == "test"
    key = test_template if test else kind
    if key not in mail_catalog.STAFF:
        raise HTTPException(422, "Select a staff email.")
    _, changes = await mail_versions.current(db, key)
    if not test and key in mail_catalog.OPTIONAL and changes.get("enabled") is False:
        await event(db, f"mail_{kind}_disabled", actor, member.id)
        await db.commit()
        return "disabled"
    # Never hold a role-change lock or database connection while waiting on the provider.
    await event(db, f"mail_{kind}_requested", actor, member.id)
    await db.commit()
    result = await delivery.send(
        member.email,
        key,
        None,
        uuid4(),
        name=member.display_name,
        role=member.role,
        message=message,
        test=test,
        changes=changes,
    )
    state = "accepted" if result else "failed"
    action = f"mail_{kind}_{state}" + (f" {result}" if result else "")
    await event(db, action, actor, member.id)
    await db.commit()
    return state
