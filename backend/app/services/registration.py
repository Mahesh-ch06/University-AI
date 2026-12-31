"""A student registers with SR University from the chat (docs/126).

The details are saved as our own lead first, so the admissions team has them whatever happens next, and then go to the
university's CRM. It answers with the student's own sign-in link, where the application is completed and paid.

  * Nothing is sent without the student's consent, and only the form's routes send it: the AI model has no tool for it.
  * One attempt at a time per mobile number, also with two tabs or two servers: the row in university_registrations is
    taken before anything is sent, and the CRM itself refuses a number it already has.
  * The sign-in link works like a password. It goes to the browser that registered, and is never stored or logged. That
    browser can have it again for LINK_DAYS; "Not {name}?" ends that at once. Everybody else signs in with a password.
"""

import logging
from datetime import datetime, timezone

from sqlalchemy import text

from app.db.session import async_session_factory
from app.schemas.registration import Registration, RegistrationOptions, RegistrationRequest
from app.schemas.university_crm import UniversityLead
from app.services import agent_bridge, app_settings, crm_work, university_crm
from app.services import university_crm_lists as crm_lists
from app.services.university_crm import LeadNotSaved
from app.sru_agent import config as agent_config
from app.sru_agent import memory, names, tools

logger = logging.getLogger(__name__)

SIGN_IN_PAGE = "https://applicant.sru.edu.in/"
CONSENT = ("I agree to share these details with SR University, which may contact me by phone, message or e-mail about my "
           "application and admission.")
LINK_DAYS = 7
LINKS_A_DAY = 10            # each one counts towards SRU Buddy's daily limit in the CRM


def is_open() -> bool:
    return university_crm.ready() and app_settings.get("registration_enabled")


def options() -> RegistrationOptions:
    return RegistrationOptions(open=is_open(), consent=CONSENT, sign_in_url=SIGN_IN_PAGE, apply_url=agent_config.APPLY_URL,
                               courses=list(crm_lists.COURSES.values()),
                               states=[{"code": code, "name": name} for code, name in crm_lists.STATES.items()])


async def register(session_id: str, data: RegistrationRequest) -> Registration:
    if not is_open():
        return Registration(status="unavailable")
    lead_id = await _own_lead(session_id, data)
    attempt = await _start(session_id, data, lead_id)
    if attempt is None:
        return await _known(session_id, data.mobile)
    try:
        saved = await university_crm.create_lead(UniversityLead(
            name=data.name, email=data.email, mobile=data.mobile, course=data.course, state_code=data.state_code,
            city=crm_lists.city(data.state_code, data.city)))
    except LeadNotSaved as problem:
        await _finish(attempt, problem.outcome, reason=problem.reason)
        return Registration(status=problem.outcome)
    await _finish(attempt, "registered", reference=saved.publisher_lead_id, system_id=saved.system_id)
    await memory.update_profile(session_id, application=saved.system_id or data.course)     # "Is my payment done?"
    return Registration(status="registered", course=data.course, system_id=saved.system_id, url=saved.direct_login_url)


async def resume(session_id: str, mobile: str | None = None) -> Registration | None:
    """The sign-in link once more, for the browser that registered. None when it did not, or too long ago."""
    async with async_session_factory() as db:
        row = (await db.execute(text("""SELECT reference, system_id, course FROM university_registrations
            WHERE session_id=:session AND status='registered' AND phone=coalesce(:phone, phone)
              AND updated_at > now() - make_interval(days => :days) ORDER BY updated_at DESC LIMIT 1"""),
            {"session": session_id, "phone": mobile, "days": LINK_DAYS})).one_or_none()
    if row is None:
        return None
    url = None
    if await memory.allow_in_window(f"registration-link:{session_id}", LINKS_A_DAY, 86400):
        try:
            url = (await university_crm.sign_in_again(row.reference)).direct_login_url
        except LeadNotSaved:
            pass                # logged there. The student can still sign in with e-mail and password.
    return Registration(status="registered", course=row.course, system_id=row.system_id, url=url)


async def forget(session_id: str) -> None:
    """The next person at this computer must not reach the application."""
    async with async_session_factory() as db, db.begin():
        await db.execute(text("UPDATE university_registrations SET session_id=NULL WHERE session_id=:session"),
                         {"session": session_id})


async def _own_lead(session_id: str, data: RegistrationRequest) -> str:
    saved = await agent_bridge.agent_lead_saver({
        "name": _chat_name(data.name), "phone": data.mobile, "email": data.email,
        "program_interest": _programme(data.course), "home_state": crm_lists.STATES[data.state_code],
        "conversation_id": data.conversation_id, "session_id_check": session_id, "source": "chat_inquiry",
        "attribution": data.attribution,
        "metadata": {"request_type": "registration", "contact_form": "registration", "consent": True,
                     "consent_text": CONSENT, "city": data.city}})
    profile = await memory.get_profile(session_id)
    known = {} if profile.get("name") else {"name": _chat_name(data.name)}
    if tools.clean_phone(profile.get("phone")) in (None, data.mobile):
        known |= {"phone": data.mobile, "contact_lead_phone": data.mobile, "contact_lead_id": saved["id"],
                  "contact_consent_at": datetime.now(timezone.utc).isoformat()}
    await memory.update_profile(session_id, **known)        # Buddy does not ask for them again
    return saved["id"]


def _chat_name(name: str) -> str | None:
    """A long name is cut to what a lead and the chat take."""
    words = name.split()[:names.MAX_WORDS]
    while len(" ".join(words)) > names.MAX_LENGTH:
        words.pop()
    return names.storable(" ".join(words))


def _programme(course: str) -> str:
    """As on the fee card, unless the CRM has several courses for that programme."""
    key = crm_lists.COURSES[course]["programs"][0]
    return key if sum(key in c["programs"] for c in crm_lists.COURSES.values()) == 1 else course


async def _start(session_id: str, data: RegistrationRequest, lead_id: str):
    """Take the number for one attempt. None: it is registered already, or an attempt is running."""
    async with async_session_factory() as db, db.begin():
        return await db.scalar(text("""INSERT INTO university_registrations AS r(phone, email, course, session_id, lead_id)
            VALUES (:phone, :email, :course, :session, :lead)
            ON CONFLICT (phone) DO UPDATE SET email=excluded.email, course=excluded.course, lead_id=excluded.lead_id,
                session_id=excluded.session_id, status='sending', reason=NULL, updated_at=now()
            WHERE r.status <> 'registered' AND (r.status <> 'sending' OR r.updated_at < now() - interval '60 seconds')
            RETURNING id"""), {"phone": data.mobile, "email": data.email, "course": data.course, "session": session_id,
                               "lead": lead_id})


async def _known(session_id: str, mobile: str) -> Registration:
    async with async_session_factory() as db:
        status = await db.scalar(text("SELECT status FROM university_registrations WHERE phone=:phone"), {"phone": mobile})
    if status == "sending":
        return Registration(status="unclear")
    return await resume(session_id, mobile) or Registration(status="already_registered")


async def _finish(attempt, status: str, *, reference: str | None = None, system_id: str | None = None,
                  reason: str | None = None) -> None:
    """Keep the result for staff and for "continue". The student gets the answer even when this fails."""
    for _ in range(2):
        try:
            async with async_session_factory() as db, db.begin():
                row = (await db.execute(text("""UPDATE university_registrations SET status=:status, reference=:reference,
                    system_id=:system_id, reason=:reason, updated_at=now() WHERE id=:id RETURNING lead_id, course"""),
                    {"id": attempt, "status": status, "reference": reference, "system_id": system_id,
                     "reason": reason})).one_or_none()
                if row:
                    await crm_work.activity(db, row.lead_id, "SRU Buddy", "Registration", reason or " · ".join(
                        filter(None, ("Registered with the university", system_id, row.course))))
            logger.info("Registration: %s", status)
            return
        except Exception as exc:
            logger.error("Registration: the result (%s) was not saved (%s)", status, type(exc).__name__)
