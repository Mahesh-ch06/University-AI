"""Stream one database cursor per export. No page-size limit or session credentials."""

import csv
import io
import json
from datetime import datetime

from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import literal_column, select

from app.models.conversation import Conversation
from app.models.lead import ProspectiveLead
from app.models.message import Message
from app.services import admin_service, crm_work, lead_service
from app.services.crm_reports import IST
from app.services.crm_sources import LEAD_SITE
from app.services.crm_tracking import host_of, tag


def _csv_cell(value):
    value = "" if value is None else str(value)
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def _response(iterator, kind, fmt):
    mime, ext = {
        "csv": ("text/csv", "csv"),
        "json": ("application/json", "json"),
        "markdown": ("text/markdown", "md"),
    }[fmt]
    day = datetime.now(IST).date()
    return StreamingResponse(
        iterator,
        media_type=mime,
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": f"attachment; filename=sru-buddy-{kind}_{day}_IST.{ext}",
        },
    )


async def _guard(db, key, masked, kind):
    if not masked and not crm_work.can_export_private(key):
        raise HTTPException(403, "Sign in as a named administrator for a private export.")
    await crm_work.audit(db, crm_work.actor(key), kind, "masked" if masked else "private", {})


def _source(where, key, masked):
    value = where.get(key)
    if not masked:
        return value or ""
    if not isinstance(value, str):
        return ""
    if key in ("page_url", "landing_url", "referrer"):
        return host_of(value)
    return tag(value) or ""


async def leads(db, key, masked, **filters):
    await _guard(db, key, masked, "export_leads")
    statement = (
        lead_service.lead_query(db, **filters)
        .add_columns(literal_column(LEAD_SITE), *lead_service.program_columns())
        .order_by(ProspectiveLead.created_at.desc(), ProspectiveLead.id)
    )
    rows = await db.stream(statement.execution_options(yield_per=500))
    return _response(_lead_csv(rows, masked), "leads", "csv")


async def _lead_csv(rows, masked):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "ID",
            "Name",
            "Phone",
            "Email",
            "Program Interest",
            "Score",
            "Exam Type",
            "Source",
            "Status",
            "Created At",
            "Home State",
            "Hostel Interested",
            "Hostel Interest At",
            "State Captured At",
            "Preferred Language (chosen)",
            "Preferred Script (chosen)",
            "Last Detected Language (automatic)",
            "Language Preference Updated At",
            # where the lead came from (Dec 2026; empty for older leads): see app/schemas/lead.py LeadAttribution
            "Request Type",
            "Captured On Page",
            "Landing Page",
            "Referrer",
            "UTM Source",
            "UTM Medium",
            "UTM Campaign",
            "UTM Term",
            "UTM Content",
            "Channel",
            "Placement",
            "Website",  # the same website or label as on the dashboard
            "Programme Asked About",  # named in the chat, not chosen
        ]
    )
    yield output.getvalue()
    async for l, website, profile, words in rows:
        output.seek(0)
        output.truncate()
        meta = l.metadata_ if isinstance(l.metadata_, dict) else {}
        where = meta.get("attribution") if isinstance(meta.get("attribution"), dict) else {}
        program, asked = lead_service.shown_program(l, profile, words)
        score, exam = lead_service.given_score(l)
        writer.writerow(
            [
                _csv_cell(v)
                for v in (
                    "" if masked else str(l.id),
                    "" if masked else l.name,
                    "" if masked else l.phone,
                    "" if masked else (l.email or ""),
                    "" if asked else program,
                    "" if masked else (score or ""),
                    exam or "",
                    l.source,
                    l.status,
                    l.created_at.astimezone(IST).isoformat() if l.created_at else "",
                    l.home_state or "",
                    "Yes" if l.hostel_interested else "No",
                    l.hostel_interest_at.isoformat() if l.hostel_interest_at else "",
                    l.state_captured_at.isoformat() if l.state_captured_at else "",
                    l.preferred_language or "",
                    l.preferred_script or "",
                    l.last_detected_language or "",
                    l.language_preference_updated_at.isoformat() if l.language_preference_updated_at else "",
                    meta.get("request_type") or "",
                    *(
                        _source(where, k, masked)
                        for k in (
                            "page_url",
                            "landing_url",
                            "referrer",
                            "utm_source",
                            "utm_medium",
                            "utm_campaign",
                            "utm_term",
                            "utm_content",
                            "channel",
                            "placement",
                        )
                    ),
                    website,
                    program if asked else "",
                )
            ]
        )

        yield output.getvalue()


async def chats(
    db, key, fmt, masked, search, feedback, date_from, until, website, language, conversation_id=None
):
    await _guard(db, key, masked, "export_chats")
    conditions = admin_service._build_conversations_filter(
        search, feedback, date_from, until, website, language
    )
    if conversation_id:
        conditions.append(Conversation.id == conversation_id)
    ids = select(Conversation.id).where(*conditions)
    stmt = (
        select(Message)
        .where(Message.conversation_id.in_(ids), *admin_service._activity_filters(date_from, until))
        .order_by(Message.conversation_id, Message.created_at, Message.role.desc(), Message.id)
    )
    rows = await db.stream_scalars(stmt.execution_options(yield_per=500))
    return _response(_chat_data(rows, fmt, masked), "chats", fmt)


async def _chat_data(rows, fmt, masked):
    yield {
        "json": "[",
        "markdown": "# University AI Companion · Student chats (IST)\n",
        "csv": "Thread,Role,Sent (IST),Content\r\n",
    }[fmt]
    previous = None
    index = 0
    async for msg in rows:
        new = previous != msg.conversation_id
        if new:
            index += 1
        data = {
            "role": msg.role,
            "created_at": msg.created_at.astimezone(IST).isoformat(),
            "content": "" if masked else msg.content,
        }
        thread = str(index) if masked else str(msg.conversation_id)
        if fmt == "json":
            if new:
                yield (
                    ("]}," if previous else "") + '{"conversation_id":' + json.dumps(thread) + ',"messages":['
                )
            else:
                yield ","
            yield json.dumps(data, ensure_ascii=False)
        elif fmt == "markdown":
            if new:
                yield f"\n## Conversation {thread}\n"
            yield f"\n**{msg.role} · {data['created_at']}**\n\n{data['content']}\n"
        else:
            out = io.StringIO()
            csv.writer(out).writerow([thread, data["role"], data["created_at"], _csv_cell(data["content"])])
            yield out.getvalue()
        previous = msg.conversation_id
    if fmt == "json":
        yield "]}]" if previous else "]"
