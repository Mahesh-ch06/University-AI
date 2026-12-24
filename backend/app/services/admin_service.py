"""Admin service — business logic for conversation inspection, bulk training export, and model improvement."""

import json
import logging
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import desc, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, selectinload

from app.models.conversation import Conversation
from app.models.document import Document
from app.models.feedback import Feedback
from app.models.message import Message
from app.providers.embedding_base import EmbeddingProvider
from app.schemas.admin import (
    AdminStudentSummary,
    AdminConversationDetailResponse,
    AdminConversationItem,
    AdminConversationListResponse,
    AdminMessageDetail,
    AdminMessageFeedback,
    FeedbackItem,
)
from app.services import crm_sources
from app.services.exemplar_service import ExemplarService

logger = logging.getLogger(__name__)


def _parse_sources_to_dict(sources_data: dict | list | None) -> list[dict] | None:
    """Parse stored sources JSON into serializable list of dictionaries."""
    if not sources_data:
        return None
    if isinstance(sources_data, dict):
        sources_data = sources_data.get("sources", [])
    if isinstance(sources_data, list):
        parsed = []
        for s in sources_data:
            if isinstance(s, dict):
                parsed.append(s)
            elif hasattr(s, "model_dump"):
                parsed.append(s.model_dump())
        return parsed
    return None


def _activity_filters(date_from=None, until=None):
    cond = [Message.metadata_["superseded"].as_string().is_distinct_from("true")]
    if date_from:
        cond.append(Message.created_at >= date_from)
    if until:
        cond.append(Message.created_at < until)
    return cond


# The numbers, the last message and the website of each chat on one page of the list.
CHAT_NUMBERS = f"""WITH {crm_sources.message_sites("SELECT unnest(cast(:ids AS uuid[]))")},
counted AS (
 SELECT * FROM sited WHERE NOT superseded
  AND (cast(:since AS timestamptz) IS NULL OR ts >= :since) AND (cast(:until AS timestamptz) IS NULL OR ts < :until)
), site AS (
 SELECT DISTINCT ON (conv) conv, host FROM counted WHERE role='user' ORDER BY conv, ts DESC
), total AS (
 SELECT conv, count(*) AS messages, count(*) FILTER(WHERE role='user') AS asked,
        count(*) FILTER(WHERE role='assistant') AS answered, (array_agg(id ORDER BY ts DESC))[1] AS last
 FROM counted GROUP BY conv
)
SELECT chat.id, site.host, coalesce(total.messages,0) AS messages, coalesce(asked,0) AS asked,
 coalesce(answered,0) AS answered, left(spoken.content,121) AS last_message,
 (SELECT count(*) FROM feedback WHERE conversation_id=chat.id AND rating=1) AS liked,
 (SELECT count(*) FROM feedback WHERE conversation_id=chat.id AND rating=-1) AS disliked
FROM unnest(cast(:ids AS uuid[])) AS chat(id) LEFT JOIN total ON total.conv=chat.id LEFT JOIN site ON site.conv=chat.id
LEFT JOIN messages spoken ON spoken.id=total.last"""


def _build_conversations_filter(
    search: str | None = None,
    feedback_filter: str | None = None,
    date_from=None, until=None, website=None, language=None,
):
    """Build reusable filter conditions for conversations."""
    conditions = []
    if website:
        period = {k: v for k, v in (("since", date_from), ("until", until)) if v}
        conditions.append(text(crm_sources.conversations_from(date_from, until)).bindparams(site=website, **period))
    elif date_from or until:
        conditions.append(Conversation.id.in_(
            select(Message.conversation_id).where(Message.role=="user",*_activity_filters(date_from,until))))
    if language:
        from app.models.lead import ProspectiveLead
        conditions.append(Conversation.id.in_(select(ProspectiveLead.conversation_id)
                                              .where(ProspectiveLead.preferred_language==language)))

    if search and search.strip():
        term = f"%{search.strip()}%"
        matching_msg_convs = select(Message.conversation_id).where(
            Message.content.ilike(term)
        )
        conditions.append(
            (Conversation.title.ilike(term))
            | (Conversation.session_id.ilike(term))
            | (Conversation.id.in_(matching_msg_convs))
        )

    if feedback_filter:
        flt = feedback_filter.strip().lower()
        if flt == "positive":
            convs_with_pos = select(Feedback.conversation_id).where(Feedback.rating == 1)
            conditions.append(Conversation.id.in_(convs_with_pos))
        elif flt == "negative":
            convs_with_neg = select(Feedback.conversation_id).where(Feedback.rating == -1)
            conditions.append(Conversation.id.in_(convs_with_neg))
        elif flt == "any":
            convs_with_fb = select(Feedback.conversation_id)
            conditions.append(Conversation.id.in_(convs_with_fb))
        elif flt == "none":
            convs_with_fb = select(Feedback.conversation_id)
            conditions.append(~Conversation.id.in_(convs_with_fb))

    return conditions


async def list_all_conversations(
    db: AsyncSession,
    page: int = 1,
    page_size: int = 50,
    search: str | None = None,
    feedback_filter: str | None = None,
    date_from=None, until=None, website=None, language=None,
) -> AdminConversationListResponse:
    """List all conversations with fast batch metrics calculation and flexible pagination."""
    page = max(1, page)
    page_size = min(max(1, page_size), 1000)
    offset = (page - 1) * page_size

    # Each question to the database is a trip of about 0.1 s, so the page and its total come together, and so do all
    # the numbers of its chats (docs/120).
    stmt = select(Conversation)
    for cond in _build_conversations_filter(search, feedback_filter,date_from,until,website,language):
        stmt = stmt.where(cond)
    found = (await db.execute(
        stmt.add_columns(func.count().over())
        .order_by(desc(Conversation.updated_at), Conversation.id).offset(offset).limit(page_size))).all()
    if not found:                                # a page after the last one still knows how many there are
        total = (await db.scalar(select(func.count()).select_from(stmt.subquery())) or 0) if page > 1 else 0
        return AdminConversationListResponse(conversations=[], total=total, page=page, page_size=page_size)
    conversations, total = [row[0] for row in found], found[0][1]

    details = {row.id: row for row in await db.execute(
        text(CHAT_NUMBERS), {"ids": [c.id for c in conversations], "since": date_from, "until": until})}
    try:
        students = await student_summaries(db, conversations)
    except Exception as exc:  # the list still works without the student details
        logger.warning("student summaries unavailable: %s", type(exc).__name__)
        students = {}
    items = []
    for c in conversations:
        chat = details[c.id]
        last = chat.last_message
        items.append(
            AdminConversationItem(
                id=c.id,
                website=chat.host,
                session_id=c.session_id,
                title=c.title or "Untitled Conversation",
                message_count=chat.messages,
                user_message_count=chat.asked,
                assistant_message_count=chat.answered,
                positive_feedback_count=chat.liked,
                negative_feedback_count=chat.disliked,
                created_at=c.created_at,
                updated_at=c.updated_at,
                last_message_preview=(last[:120] + "...") if last and len(last) > 120 else last,
                student=students.get(c.id),
            )
        )
    return AdminConversationListResponse(conversations=items, total=total, page=page, page_size=page_size)


async def student_summaries(db: AsyncSession, convs: list) -> dict:
    """{conversation id: AdminStudentSummary} for these conversations (v4.15.1), from the student profiles the chat
    saved (user_memories, "agent.*") and the leads for these conversations. Two queries for the whole page."""
    from app.models.lead import ProspectiveLead
    from app.models.memory import UserMemory
    from app.sru_agent import fees

    if not convs:
        return {}
    sessions = list({c.session_id for c in convs})
    keys = ["agent." + k for k in ("name", "phone", "program_interest", "percent", "raw_marks", "max_marks",
                                   "scholarship_percent", "last_lead_type", "is_parent")]
    rows = (await db.execute(select(UserMemory.session_id, UserMemory.memory_key, UserMemory.memory_value).where(
        UserMemory.session_id.in_(sessions), UserMemory.memory_key.in_(keys)))).all()
    profiles: dict[str, dict] = {}
    for sid, key, value in rows:
        try:
            profiles.setdefault(sid, {})[key[len("agent."):]] = json.loads(value)
        except (TypeError, ValueError):
            continue
    leads = (await db.execute(select(ProspectiveLead).where(
        ProspectiveLead.conversation_id.in_([c.id for c in convs])))).scalars().all()
    from app.services.crm_work import contactable
    lead_by_conv = {lead.conversation_id: lead for lead in sorted(leads,key=lambda row:row.created_at)}
    suppressed = {lead.conversation_id for lead in leads if lead.status=="do_not_contact" or (lead.metadata_ or {}).get("cancelled_at")}

    def marks_text(p: dict) -> str | None:
        def n(v):
            try:
                f = float(v)
            except (TypeError, ValueError):
                return None
            return str(int(f)) if f == int(f) else f"{f:g}"
        if p.get("raw_marks") and p.get("max_marks") and float(p["max_marks"]) > 100:
            return f"{n(p['raw_marks'])}/{n(p['max_marks'])}" + (f" ({n(p.get('percent'))}%)" if p.get("percent") else "")
        return f"{n(p['percent'])}%" if p.get("percent") is not None else None

    out = {}
    for c in convs:
        p = profiles.get(c.session_id, {})
        lead = lead_by_conv.get(c.id)
        prog = p.get("program_interest") or (lead.program_interest if lead else None)
        if prog and fees.find_program(str(prog)):
            prog = fees.short_name(fees.find_program(str(prog)))
        summary = AdminStudentSummary(
            name=(lead.name if lead else None) or p.get("name") or None,
            phone=lead.phone if lead and c.id not in suppressed and contactable(lead) else None,
            lead_id=lead.id if lead else None,
            language=lead.preferred_language if lead else None,
            program=prog or None,
            marks=marks_text(p),
            scholarship_percent=p.get("scholarship_percent"),
            request=((lead.metadata_ or {}).get("request_type") if lead else None) or p.get("last_lead_type"),
            lead_status=lead.status if lead else None,
            is_parent=p.get("is_parent"),
        )
        out[c.id] = summary if any(v not in (None, "") for v in summary.model_dump().values()) else None
    return out


async def get_conversation_detail(
    db: AsyncSession, conversation_id: UUID
) -> AdminConversationDetailResponse | None:
    """Retrieve full conversation transcript with messages, sources, and user feedback."""
    stmt = (
        select(Conversation)
        .options(selectinload(Conversation.messages))
        .where(Conversation.id == conversation_id)
    )
    result = await db.execute(stmt)
    conv = result.scalar_one_or_none()
    if conv is None:
        return None

    # Fetch feedback for all messages in this conversation
    fb_stmt = select(Feedback).where(Feedback.conversation_id == conversation_id)
    fb_result = await db.execute(fb_stmt)
    feedback_map: dict[UUID, Feedback] = {
        fb.message_id: fb for fb in fb_result.scalars().all()
    }

    message_details: list[AdminMessageDetail] = []
    for m in conv.messages:
        fb = feedback_map.get(m.id)
        fb_schema = (
            AdminMessageFeedback(
                id=fb.id,
                rating=fb.rating,
                comment=fb.comment,
                created_at=fb.created_at,
            )
            if fb
            else None
        )

        meta = m.metadata_ or {}
        message_details.append(
            AdminMessageDetail(
                id=m.id,
                role=m.role,
                content=m.content,
                model=m.model,
                sources=_parse_sources_to_dict(m.sources),
                feedback=fb_schema,
                cards=meta.get("cards") or [],
                suggestions=meta.get("suggestions") or [],
                metadata=meta,
                created_at=m.created_at,
            )
        )

    site = (await db.execute(text(crm_sources.CHAT_SITES),
                             {"ids": [conv.id], "since": None, "until": None})).first()
    return AdminConversationDetailResponse(
        id=conv.id,
        session_id=conv.session_id,
        title=conv.title or "Untitled Conversation",
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=message_details,
        student=(await _safe_student(db, conv)),
        website=site.host if site else None,
    )


async def _safe_student(db: AsyncSession, conv) -> AdminStudentSummary | None:
    try:
        return (await student_summaries(db, [conv])).get(conv.id)
    except Exception as exc:
        logger.warning("student summary unavailable: %s", type(exc).__name__)
        return None


async def delete_conversation_by_admin(
    db: AsyncSession, conversation_id: UUID
) -> bool:
    """Delete a conversation and all its messages."""
    stmt = select(Conversation).where(Conversation.id == conversation_id)
    result = await db.execute(stmt)
    conv = result.scalar_one_or_none()
    if conv is None:
        return False

    await db.delete(conv)
    await db.commit()
    return True


async def promote_qa_exemplar(
    embeddings: EmbeddingProvider,
    message_id: UUID,
    question: str,
    answer: str,
    db: AsyncSession | None = None,
) -> bool:
    """Register verified Q&A into ChromaDB verified_exemplars and persist to PostgreSQL."""
    service = ExemplarService(embeddings)
    ok = await service.register_exemplar(
        message_id=message_id,
        question=question,
        answer=answer,
    )
    if not ok:
        return False

    if db is not None:
        from app.models.exemplar import VerifiedExemplar

        existing = await db.get(VerifiedExemplar, message_id)
        if existing is not None:
            existing.question = question
            existing.answer = answer
        else:
            db.add(VerifiedExemplar(id=message_id, question=question, answer=answer))
        await db.commit()
    return True


async def export_all_conversations_markdown(
    db: AsyncSession,
    search: str | None = None,
    feedback_filter: str | None = None,
) -> str:
    """Export ALL student conversations into a unified Markdown document formatted for AI training and evaluation."""
    stmt = (
        select(Conversation)
        .options(selectinload(Conversation.messages))
        .order_by(desc(Conversation.created_at))
    )

    for cond in _build_conversations_filter(search, feedback_filter):
        stmt = stmt.where(cond)

    result = await db.execute(stmt)
    conversations = result.scalars().all()

    # Pre-fetch feedback
    fb_res = await db.execute(select(Feedback))
    feedback_map = {f.message_id: f for f in fb_res.scalars().all()}

    lines: list[str] = [
        "# University AI Companion — Student Conversation Training Dataset",
        f"**Generated:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}",
        f"**Total Conversations:** {len(conversations)}",
        "**Purpose:** Fine-tuning, prompt optimization, RAG retrieval verification, and benchmark evaluation.",
        "\n---\n",
    ]

    for idx, conv in enumerate(conversations, 1):
        lines.append(f"## [{idx}/{len(conversations)}] Conversation: {conv.title or 'Untitled'}")
        lines.append(f"- **Conversation ID:** `{conv.id}`")
        lines.append(f"- **Session ID:** `{conv.session_id}`")
        lines.append(f"- **Started At:** {conv.created_at.strftime('%Y-%m-%d %H:%M:%S') if conv.created_at else 'N/A'}")
        lines.append(f"- **Total Messages:** {len(conv.messages)}")
        lines.append("\n### Dialogue Transcript\n")

        if not conv.messages:
            lines.append("*(No messages in this conversation)*\n")
            lines.append("---\n")
            continue

        for msg in conv.messages:
            timestamp = msg.created_at.strftime('%H:%M:%S') if msg.created_at else ''
            if msg.role == "user":
                lines.append(f"**👤 Student** ({timestamp}):\n{msg.content}\n")
            else:
                model_info = f" [{msg.model}]" if msg.model else ""
                lines.append(f"**🤖 AI Companion{model_info}** ({timestamp}):\n{msg.content}\n")

                # Sources
                sources = _parse_sources_to_dict(msg.sources)
                if sources:
                    lines.append("*Retrieved Sources:*")
                    for s in sources:
                        title = s.get("title", "Unknown document")
                        page = f" (page {s.get('page')})" if s.get("page") else ""
                        dept = f" [{s.get('department')}]" if s.get("department") else ""
                        lines.append(f"- {title}{page}{dept}")
                    lines.append("")

                # Feedback
                fb = feedback_map.get(msg.id)
                if fb:
                    fb_str = "👍 Helpful" if fb.rating == 1 else "👎 Inaccurate"
                    comment_str = f' — "{fb.comment}"' if fb.comment else ""
                    lines.append(f"*Student Rating:* {fb_str}{comment_str}\n")

        lines.append("---\n")

    return "\n".join(lines)


async def export_all_conversations_json(
    db: AsyncSession,
    search: str | None = None,
    feedback_filter: str | None = None,
) -> str:
    """Export ALL student conversations into JSON format for direct LLM training pipelines."""
    stmt = (
        select(Conversation)
        .options(selectinload(Conversation.messages))
        .order_by(desc(Conversation.created_at))
    )

    for cond in _build_conversations_filter(search, feedback_filter):
        stmt = stmt.where(cond)

    result = await db.execute(stmt)
    conversations = result.scalars().all()

    fb_res = await db.execute(select(Feedback))
    feedback_map = {f.message_id: f for f in fb_res.scalars().all()}

    output = []
    for conv in conversations:
        msgs = []
        for m in conv.messages:
            fb = feedback_map.get(m.id)
            msgs.append({
                "id": str(m.id),
                "role": m.role,
                "content": m.content,
                "model": m.model,
                "sources": _parse_sources_to_dict(m.sources),
                "feedback": {
                    "rating": fb.rating,
                    "comment": fb.comment,
                } if fb else None,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            })
        output.append({
            "conversation_id": str(conv.id),
            "session_id": conv.session_id,
            "title": conv.title,
            "created_at": conv.created_at.isoformat() if conv.created_at else None,
            "updated_at": conv.updated_at.isoformat() if conv.updated_at else None,
            "messages": msgs,
        })

    return json.dumps(output, indent=2)


async def totals(db: AsyncSession) -> dict[str, int]:
    """The six totals of the Settings page, in one trip to the database."""
    def number(column, *when):
        return select(func.count(column)).where(*when).scalar_subquery()

    row = (await db.execute(select(
        number(Document.id).label("total_documents"),
        number(Document.id, Document.status == "active").label("active_documents"),
        number(Conversation.id).label("total_conversations"),
        number(Message.id).label("total_messages"),
        number(Feedback.id, Feedback.rating == 1).label("positive_feedback"),
        number(Feedback.id, Feedback.rating == -1).label("negative_feedback"),
    ))).mappings().one()
    return dict(row)


async def recent_feedback(db: AsyncSession, limit: int) -> list[FeedbackItem]:
    """The latest ratings, each with the answer and the question before it: one trip, not two for every rating."""
    asked = aliased(Message)
    question = (select(asked.content)
                .where(asked.conversation_id == Message.conversation_id, asked.role == "user",
                       asked.created_at <= Message.created_at)
                .order_by(asked.created_at.desc()).limit(1).correlate(Message).scalar_subquery())
    rows = await db.execute(
        select(Feedback, Message.content, question,
               text("EXISTS (SELECT FROM crm_reviews WHERE feedback_id=feedback.id)"))
        .outerjoin(Message, Message.id == Feedback.message_id)
        .order_by(Feedback.created_at.desc()).limit(limit))
    return [FeedbackItem(id=f.id, reviewed=reviewed, session_id=f.session_id, conversation_id=f.conversation_id,
                         message_id=f.message_id, rating=f.rating, comment=f.comment, question=question, answer=answer,
                         created_at=f.created_at)
            for f, answer, question, reviewed in rows]
