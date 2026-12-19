"""Staff queue for consented callbacks. Changes are recorded by people, never inferred from a chat."""
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import func, select, true
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.followup import FollowUp
from app.models.lead import ProspectiveLead as Lead
from app.models.message import Message
from app.schemas.followup import Change, Dashboard, Filter, QueueItem, Task, TopicCount
from app.schemas.lead import LeadCreate
from app.sru_agent.followup_topics import GENERAL, TOPICS, classify


async def enqueue(db: AsyncSession, lead: Lead, data: LeadCreate) -> None:
    info = data.metadata or {}
    questions = info.get("update_questions")
    if (data.source != "chat_inquiry" or info.get("request_type") != "callback"
            or info.get("consent") is not True or not isinstance(questions, list)):
        return
    await db.flush()
    for value in questions:
        if not isinstance(value, str) or not value.strip():
            continue
        question = value.strip()[:500]
        topic = info.get("followup_topic")
        if not isinstance(topic, str) or topic not in TOPICS:
            topic = classify(question)
        await db.execute(insert(FollowUp).values(lead_id=lead.id, topic=topic, question=question)
                         .on_conflict_do_nothing(index_elements=["lead_id", "topic", "question"],
                                                 index_where=FollowUp.resolved_at.is_(None)))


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
    label = Message.metadata_["gap_topic"].astext
    allowed = TOPICS - {GENERAL}
    offers = dict((await db.execute(select(label, func.count()).where(
        Message.role == "user", Message.created_at >= since, label.in_(allowed),
        Message.metadata_["superseded"].astext.is_distinct_from("true")).group_by(label))).all())
    requests = dict((await db.execute(select(FollowUp.topic, func.count()).join(Lead).where(
        _eligible(), FollowUp.created_at >= since, FollowUp.topic.in_(allowed)).group_by(FollowUp.topic))).all())
    return [TopicCount(topic=t, offers=offers.get(t, 0), requests=requests.get(t, 0))
            for t in sorted(offers.keys() | requests.keys(), key=lambda t: (-offers.get(t, 0), -requests.get(t, 0), t))]


async def dashboard(db: AsyncSession, status: Filter, owner: str | None, page: int, size: int) -> Dashboard:
    now = datetime.now(timezone.utc)
    stages = _stages()
    scope = _eligible()
    if owner:
        scope &= FollowUp.owner == owner
    counts = (await db.execute(select(*(func.count().filter(condition).label(key) for key, condition in stages.items()))
                               .select_from(FollowUp).join(Lead).where(scope))).mappings().one()
    owners = await db.scalars(select(FollowUp.owner).join(Lead).where(
        _eligible(), FollowUp.owner.is_not(None)).distinct().order_by(FollowUp.owner))
    rows = await db.execute(select(FollowUp, Lead.name, Lead.phone, Lead.preferred_language).join(Lead)
                            .where(scope, stages[status]).order_by(FollowUp.created_at, FollowUp.id)
                            .offset((page - 1) * size).limit(size))
    items = [QueueItem(**Task.model_validate(task).model_dump(), name=name,
                       phone=phone[-4:] if task.resolved_at else phone, language=language)
             for task, name, phone, language in rows]
    return Dashboard(items=items, counts=dict(counts), total=counts[status], as_of=now, owners=list(owners),
                     topics=await _topics(db, now - timedelta(days=30)))


class Conflict(Exception):
    """An outdated screen or attempted transition out of order."""


def apply_action(task: FollowUp, change: Change) -> None:
    if task.version != change.version or task.resolved_at:
        raise Conflict
    now = datetime.now(timezone.utc)
    if change.action == "assign" and task.owner != change.owner:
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


async def update(db: AsyncSession, task_id: UUID, change: Change) -> Task | None:
    task = await db.scalar(select(FollowUp).join(Lead).where(FollowUp.id == task_id, _eligible())
                           .with_for_update().execution_options(populate_existing=True))
    if not task:
        return None
    apply_action(task, change)
    result = Task.model_validate(task)
    await db.commit()
    return result
