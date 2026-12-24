"""Staff queue for consented callbacks. Changes are recorded by people, never inferred from a chat."""
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import func, literal, select, true, union_all
from sqlalchemy.dialects.postgresql import aggregate_order_by, insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.followup import FollowUp, FollowUpEvent
from app.models.lead import ProspectiveLead as Lead
from app.models.message import Message
from app.schemas.followup import Change, Dashboard, Event, Filter, QueueItem, Task, TopicCount
from app.schemas.lead import LeadCreate
from app.sru_agent.followup_topics import GENERAL, TOPICS, classify

ASKED = "followup"        # lead request metadata: what the confirmed offer was about (never kept on the lead itself)


def _asked(data: LeadCreate) -> dict:
    asked = (data.metadata or {}).get(ASKED)
    return asked if isinstance(asked, dict) else {}


def _short(value, size: int) -> str | None:
    return " ".join(value.split())[:size] or None if isinstance(value, str) else None


async def enqueue(db: AsyncSession, lead: Lead, data: LeadCreate) -> None:
    """One task per consented question, in the same transaction as the lead: both are saved or neither is."""
    info = data.metadata or {}
    questions = info.get("update_questions")
    if (data.source != "chat_inquiry" or info.get("request_type") != "callback"
            or info.get("consent") is not True or not isinstance(questions, list)):
        return
    await db.flush()
    asked = _asked(data) if len(questions) == 1 else {}        # the detail belongs to this one question
    for value in questions:
        if not isinstance(value, str) or not value.strip():
            continue
        question = value.strip()[:500]
        topic = info.get("followup_topic")
        if not isinstance(topic, str) or topic not in TOPICS:
            topic = classify(question)
        detail = _short(asked.get("detail"), 500)
        if detail and await db.scalar(select(FollowUp.id).where(
                FollowUp.lead_id == lead.id, FollowUp.topic == topic, FollowUp.question == question,
                FollowUp.resolved_at.is_(None), FollowUp.detail.is_distinct_from(detail)).limit(1)):
            question = f"{question} ({detail})"[:500]       # "What about Sunday?" twice, about two different things
        await db.execute(insert(FollowUp).values(
            lead_id=lead.id, topic=topic, question=question, detail=detail,
            context=_short(asked.get("context"), 300), language=_short(asked.get("language"), 24),
            offer_id=_short(asked.get("offer_id"), 32)).on_conflict_do_nothing())


async def lead_for_offer(db: AsyncSession, data: LeadCreate) -> Lead | None:
    """The lead this confirmed offer already produced: the first answer was lost on the way, or it was sent twice."""
    offer = _short(_asked(data).get("offer_id"), 32)
    if not offer:
        return None
    return await db.scalar(select(Lead).join(FollowUp, FollowUp.lead_id == Lead.id).where(FollowUp.offer_id == offer))


async def withdraw(db: AsyncSession, lead_id: UUID) -> None:
    """The student no longer wants a call. The queue hides the tasks; their history says why."""
    tasks = await db.scalars(select(FollowUp.id).where(FollowUp.lead_id == lead_id, FollowUp.resolved_at.is_(None)))
    db.add_all([FollowUpEvent(task_id=task, action="withdrawn", note="The student asked not to be called.") for task in tasks])


def _eligible():
    return ((Lead.status != "do_not_contact") & (Lead.source == "chat_inquiry")
            & Lead.metadata_.contains({"consent": True, "request_type": "callback"})
            & Lead.metadata_["cancelled_at"].astext.is_(None))


def _stages():
    opened = FollowUp.resolved_at.is_(None)
    return {
        "all": true(), "open": opened, "resolved": ~opened,
        "unassigned": opened & FollowUp.owner.is_(None),
        "assigned": opened & FollowUp.owner.is_not(None) & FollowUp.waiting_at.is_(None) & FollowUp.reached_at.is_(None),
        "waiting": opened & FollowUp.waiting_at.is_not(None) & FollowUp.replied_at.is_(None),
        "ready": opened & FollowUp.replied_at.is_not(None) & FollowUp.reached_at.is_(None),
        "reached": opened & FollowUp.reached_at.is_not(None),
    }


async def _topics(db: AsyncSession, since: datetime) -> list[TopicCount]:
    """Unanswered questions, offers that were shown, confirmed requests and students reached, counted apart.

    A gap comes from an anonymous chat and is only ever a number here. Before Dec 2026 a gap was stored only when
    its offer was shown, so a message counts as both unless it says that the offer was held back."""
    label, allowed = Message.metadata_["gap_topic"].astext, TOPICS - {GENERAL}
    shown = Message.metadata_["offer_held"].astext.is_distinct_from("true")
    asked, wanted = {}, {}
    for kind, topic, one, two in await db.execute(union_all(
            select(literal("asked"), label, func.count(), func.count().filter(shown)).where(
                Message.role == "user", Message.created_at >= since, label.in_(allowed),
                Message.metadata_["superseded"].astext.is_distinct_from("true")).group_by(label),
            select(literal("wanted"), FollowUp.topic, func.count(), func.count(FollowUp.reached_at)).join(Lead).where(
                _eligible(), FollowUp.created_at >= since, FollowUp.topic.in_(allowed)).group_by(FollowUp.topic))):
        (asked if kind == "asked" else wanted)[topic] = (one, two)
    rows = [TopicCount(topic=t, gaps=asked.get(t, (0, 0))[0], offers=asked.get(t, (0, 0))[1],
                       requests=wanted.get(t, (0, 0))[0], reached=wanted.get(t, (0, 0))[1]) for t in asked.keys() | wanted.keys()]
    return sorted(rows, key=lambda row: (-row.gaps, -row.requests, row.topic))


async def dashboard(db: AsyncSession, status: Filter, owner: str | None, page: int, size: int,
                    topic: str | None = None, min_days: int = 0, *, today: bool = False) -> Dashboard:
    now = datetime.now(timezone.utc)
    stages = _stages()
    scope = _eligible()
    if today:
        from app.services.crm_reports import bounds
        begin, end = bounds(None, None, now)
        scope &= (FollowUp.created_at >= begin) & (FollowUp.created_at < end)
    if owner:
        scope &= FollowUp.owner == owner
    if topic:
        scope &= FollowUp.topic == topic
    if min_days:
        scope &= FollowUp.created_at <= now - timedelta(days=min_days)
    # Three questions to the database, each a trip of about 0.1 s: the numbers, this page and the topics.
    everyone = (select(func.array_agg(FollowUp.owner.distinct())).join(Lead)
                .where(_eligible(), FollowUp.owner.is_not(None)).scalar_subquery())
    counts = dict((await db.execute(
        select(everyone.label("owners"), *(func.count().filter(condition).label(key) for key, condition in stages.items()))
        .select_from(FollowUp).join(Lead).where(scope))).mappings().one())
    owners = sorted(counts.pop("owners") or [])
    said = (select(func.json_agg(aggregate_order_by(
                func.json_build_object(*(part for name in Event.model_fields for part in (
                    literal(name), getattr(FollowUpEvent, name)))), FollowUpEvent.created_at, FollowUpEvent.id)))
            .where(FollowUpEvent.task_id == FollowUp.id).correlate(FollowUp).scalar_subquery())
    rows = (await db.execute(select(FollowUp, Lead.name, Lead.phone, Lead.preferred_language, said).join(Lead)
                             .where(scope, stages[status]).order_by(FollowUp.created_at, FollowUp.id)
                             .offset((page - 1) * size).limit(size))).all()
    items = [QueueItem(**Task.model_validate(task).model_dump(), name=name,
                       phone=phone[-4:] if task.resolved_at else phone, language=task.language or language,
                       history=[Event.model_validate(event) for event in history or []])
             for task, name, phone, language, history in rows]
    return Dashboard(items=items, counts=counts, total=counts[status], as_of=now, owners=owners,
                     topics=await _topics(db, now - timedelta(days=30)), topic_names=sorted(TOPICS))


class Conflict(Exception):
    """An outdated screen or attempted transition out of order."""


def apply_action(task: FollowUp, change: Change) -> FollowUpEvent:
    """Make one allowed change and return its history row. Anything else is a Conflict and changes nothing."""
    if task.version != change.version or task.resolved_at and change.action not in ("topic", "note"):
        raise Conflict
    now = datetime.now(timezone.utc)
    event = FollowUpEvent(task_id=task.id, action=change.action, staff=change.staff or change.owner or task.owner, note=change.note)
    if change.action == "note":
        pass                                    # private to staff: it never becomes an answer by itself
    elif change.action == "topic":
        if task.topic == change.topic:
            raise Conflict
        event.old_value, event.new_value = task.topic, change.topic
        task.topic = change.topic               # the student's own words are never edited
    elif change.action == "assign" and task.owner != change.owner:
        event.old_value, event.new_value = task.owner, change.owner
        task.owner, task.assigned_at = change.owner, now
    elif not task.owner:
        raise Conflict
    elif change.action == "wait" and not task.waiting_at and not task.reached_at:
        task.waiting_at = now
    elif change.action == "reply" and task.waiting_at and not task.replied_at:
        task.replied_at = now
    elif change.action == "reach" and not task.reached_at and (not task.waiting_at or task.replied_at):
        task.reached_at = now
    elif change.action == "resolve" and task.reached_at:
        task.resolved_at = now
    else:
        raise Conflict
    task.version += 1
    return event


async def update(db: AsyncSession, task_id: UUID, change: Change) -> Task | None:
    task = await db.scalar(select(FollowUp).join(Lead).where(FollowUp.id == task_id, _eligible())
                           .with_for_update().execution_options(populate_existing=True))
    if not task:
        return None
    db.add(apply_action(task, change))
    result = Task.model_validate(task)
    try:
        await db.commit()
    except IntegrityError:                      # the same open question already has a task under that topic
        await db.rollback()
        raise Conflict from None
    return result
