"""The application fee of a student who registered from the chat: what SR University's CRM reports about it, and
telling the student (docs/126).

  * The student pays on the university's own page. SRU Buddy never sees a card, an account or a UPI id, and cannot ask
    for the state of a payment. It knows only what the CRM reports (api/v1/registration_payments.py).
  * A report is matched by the application number that the CRM gave us at registration, never by mobile number or e-mail.
  * Paid is final. The student is told once in the chat and gets one e-mail, however often a report arrives.
"""

import asyncio
import logging
from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import text

from app.db.session import async_session_factory
from app.schemas.chat import MessageResponse
from app.schemas.payment import PaymentReport, PaymentStatus, Progress
from app.services import agent_bridge, conversation_service, crm_work, mail_catalog, mail_versions, staff_delivery
from app.services.registration import SIGN_IN_PAGE
from app.sru_agent import application_fee, companion, fees, language_turn, memory
from app.sru_agent.application_fee import Application
from app.sru_agent.lingo.localize import localize
from app.sru_agent.lingo.resolve import resolve

logger = logging.getLogger(__name__)

RECEIPT = "admission-20"            # "Payment received" in the console's e-mail library
CHAT_TITLE = "Application fee"      # of a chat that starts with the news
PROGRESS_PAUSE = 600                # seconds between two "not paid yet" messages after a visit to the university's page
_DETAILS = ("payment_reference", "payment_amount", "payment_method", "paid_at")
_OWN = """SELECT id, system_id, course, email, payment_status, payment_told, payment_reference, payment_amount,
        payment_method, paid_at, (SELECT name FROM prospective_leads WHERE id = lead_id) AS name,
        coalesce(receipt_mail = 'sent', false) AS mailed,
        coalesce(receipt_mail = 'sending' AND receipt_mail_at > now() - interval '60 seconds', false) AS mail_on_its_way,
        EXISTS (SELECT 1 FROM university_registrations WHERE payment_updated_at > now() - interval '30 days') AS connected
    FROM university_registrations WHERE status = 'registered' AND """


async def record(report: PaymentReport, status: PaymentStatus) -> str:
    """Keep what the CRM reported (see PaymentReceived for the answer). The same report again changes nothing."""
    said = {"payment_reference": report.payment_reference, "payment_amount": report.amount,
            "payment_method": report.payment_method, "paid_at": report.paid_at}
    async with async_session_factory() as db, db.begin():
        rows = (await db.execute(text(f"""SELECT id, lead_id, payment_status, {", ".join(_DETAILS)},
                receipt_mail IS NULL OR receipt_mail = 'failed'
                    OR (receipt_mail = 'sending' AND receipt_mail_at < now() - interval '2 minutes') AS mail_due
            FROM university_registrations WHERE status = 'registered' AND upper(system_id) = ANY(:numbers)
            FOR UPDATE"""), {"numbers": report.application_numbers})).all()
        if not rows:
            return "not_ours"
        if len(rows) > 1:
            raise ValueError("This names two applications. Send one application at a time.")
        row = rows[0]
        kept = {key: getattr(row, key) for key in _DETAILS}
        news = status != row.payment_status or bool(
            said["payment_reference"] and row.payment_reference and said["payment_reference"] != row.payment_reference)
        if row.payment_status == "paid":
            if news:                        # a late word about an earlier attempt
                return "already_recorded"
        if not news:
            said = {key: kept[key] if kept[key] is not None else said[key] for key in _DETAILS}
        mail = status == "paid" and row.mail_due and staff_delivery.student_mail_ready()
        if not (news or mail or said != kept):
            return "already_recorded"
        await db.execute(text("""UPDATE university_registrations SET payment_status = :status,
                payment_reference = :payment_reference, payment_amount = :payment_amount,
                payment_method = :payment_method, paid_at = :paid_at, payment_updated_at = now(),
                payment_told = CASE WHEN :news THEN NULL ELSE payment_told END,
                receipt_mail = CASE WHEN :mail THEN 'sending' ELSE receipt_mail END,
                receipt_mail_at = CASE WHEN :mail THEN now() ELSE receipt_mail_at END
            WHERE id = :id"""), {"id": row.id, "status": status, "news": news, "mail": mail, **said})
        if news:
            await crm_work.activity(db, row.lead_id, "SRU Buddy", "Application fee", " · ".join(filter(None, (
                status.capitalize(), said["payment_amount"] and application_fee.rupees(said["payment_amount"]),
                said["payment_method"], said["payment_reference"]))))
    if mail:
        memory.in_background(_send_receipt(row.id), "receipt e-mail")
    return "recorded"


async def applications(session_id: str) -> list[Application]:
    """Every registration from this chat, the newest first: a parent may have registered two children."""
    return [_application(row) for row in await _registrations(session_id)]


async def _registrations(session_id: str):
    async with async_session_factory() as db:
        return (await db.execute(text(_OWN + "session_id = :session ORDER BY updated_at DESC"), {"session": session_id})).all()


def _application(row) -> Application:
    return Application(number=row.system_id, course=row.course, connected=row.connected, status=row.payment_status,
                       amount=row.payment_amount, reference=row.payment_reference, method=row.payment_method,
                       paid_at=row.paid_at, mailed_to=row.email if row.mailed else None)


async def progress(session_id: str, conversation_id: UUID | None, came_back: bool) -> Progress:
    """What Buddy says by itself: a payment that went through or did not, once, and how far it is when the student
    comes back from the university's page."""
    rows = await _registrations(session_id)
    if not rows:
        return Progress(registered=False)
    result = Progress(registered=True, paid=all(row.payment_status == "paid" for row in rows))
    news = next((row for row in rows if row.payment_status and row.payment_told != row.payment_status), None)
    if news and news.mail_on_its_way:
        result.ask_again = True             # the message says that the receipt was e-mailed only when it was
    elif news or (came_back and not result.paid
                  and await memory.allow_in_window(f"application-progress:{session_id}", 1, PROGRESS_PAUSE)):
        await _tell(session_id, conversation_id, result, news or next(row for row in rows if row.payment_status != "paid"),
                    is_news=bool(news))
    return result


async def _tell(session_id: str, conversation_id: UUID | None, result: Progress, row, *, is_news: bool) -> None:
    from app.sru_agent.agent import _translator
    from app.sru_agent.router import _conv_lock, turns_saved

    async with _conv_lock(session_id), memory.turn_reads():         # never in the middle of an answer
        conversation = await agent_bridge.agent_conversation_resolver(
            session_id, conversation_id and str(conversation_id), CHAT_TITLE)
        if not conversation:
            return
        await turns_saved(session_id, conversation)
        if creating := agent_bridge._creating_conversations.get(conversation):
            await creating
        profile = await memory.get_profile(session_id)
        history = await memory.get_history(session_id, conversation)
        language = resolve("", profile, await memory.get_conversation_state(session_id, conversation), "button")
        language_turn.set_current(language)
        content, native = application_fee.reply(_application(row), name=companion.first_name(profile, history))
        if not native:
            content = (await localize([content], language.language, language.script, _translator()))[0]
        message = MessageResponse(id=uuid4(), role="assistant", content=content, cards=[application_fee.BUTTON],
                                  created_at=datetime.now(timezone.utc))
        async with async_session_factory() as db, db.begin():
            if is_news and not await db.scalar(text("""UPDATE university_registrations SET payment_told = payment_status
                    WHERE id = :id AND payment_status = :status AND payment_told IS DISTINCT FROM payment_status
                    RETURNING id"""), {"id": row.id, "status": row.payment_status}):
                return                      # another tab was faster
            await conversation_service.add_message(
                db, UUID(conversation), "assistant", content, message_id=message.id, created_at=message.created_at,
                metadata={"cards": message.cards, "tools_used": []})
        await memory.add_to_last_reply(session_id, content, conversation)
        result.conversation_id, result.message = UUID(conversation), message


async def _send_receipt(registration: UUID) -> None:
    """Our own receipt, to the address in the form. The provider sends a message with the same key only once."""
    async with async_session_factory() as db:
        row = (await db.execute(text(_OWN + "id = :id AND receipt_mail = 'sending'"), {"id": registration})).one_or_none()
        _, wording = await mail_versions.current(db, RECEIPT)
    if row is None:
        return
    receipt = dict(_application(row).receipt())
    fields = {"ApplicationNumber": "number", "Programme": "programme", "Paid": "amount", "Reference": "reference",
              "Method": "method", "Date": "date"}
    sent = await staff_delivery.deliver(row.email, mail_catalog.to_student(RECEIPT, SIGN_IN_PAGE, {
        "Name": row.name or "Student", "Intake": fees.load_data()["academic_year"][:4],
        **{field: receipt[key] for field, key in fields.items() if key in receipt}}, wording), f"application-fee/{registration}")
    async with async_session_factory() as db, db.begin():
        await db.execute(text("""UPDATE university_registrations SET receipt_mail = :state, receipt_mail_at = now()
            WHERE id = :id AND receipt_mail = 'sending'"""), {"id": registration, "state": "sent" if sent else "failed"})
    logger.info("Receipt e-mail: %s", "sent" if sent else "not sent")


async def finish_receipts(wait: float = 150) -> None:
    """After a start: the e-mails that were on their way when the server stopped."""
    await asyncio.sleep(wait)
    try:
        async with async_session_factory() as db:
            left = (await db.scalars(text("""SELECT id FROM university_registrations WHERE receipt_mail = 'sending'
                AND receipt_mail_at BETWEEN now() - interval '23 hours' AND now() - interval '2 minutes'"""))).all()
        for registration in left:
            await _send_receipt(registration)
    except Exception as exc:
        logger.warning("Receipt e-mails were not checked (%s)", type(exc).__name__)
