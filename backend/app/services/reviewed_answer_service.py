"""Reviewed answers: written by staff, approved by a named person, used only between their dates."""
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.followup import FollowUp, ReviewedAnswer
from app.schemas.followup import AnswerChange, AnswerDraft, ReviewedAnswerItem
from app.services.followup_service import Conflict
from app.sru_agent import reviewed


def _item(row: ReviewedAnswer) -> ReviewedAnswerItem:
    item = ReviewedAnswerItem.model_validate(row)
    item.live = row.status == "approved" and row.effective_from <= reviewed.today() <= row.expires_on
    return item


async def listing(db: AsyncSession) -> list[ReviewedAnswerItem]:
    rows = await db.scalars(select(ReviewedAnswer).order_by(ReviewedAnswer.created_at.desc()).limit(200))
    return [_item(row) for row in rows]


async def create(db: AsyncSession, draft: AnswerDraft) -> ReviewedAnswerItem | None:
    """Saved as a draft. Students cannot see it until it is approved."""
    if draft.task_id and not await db.get(FollowUp, draft.task_id):
        return None
    row = ReviewedAnswer(**draft.model_dump(exclude={"staff"}), created_by=draft.staff)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return _item(row)


async def change(db: AsyncSession, answer_id: UUID, request: AnswerChange) -> ReviewedAnswerItem | None:
    row = await db.scalar(select(ReviewedAnswer).where(ReviewedAnswer.id == answer_id).with_for_update()
                          .execution_options(populate_existing=True))
    if row is None:
        return None
    now = datetime.now(timezone.utc)
    if row.version != request.version:
        raise Conflict
    if request.action == "approve" and row.status == "draft" and row.expires_on >= reviewed.today():
        row.status, row.approved_by, row.approved_at = "approved", request.staff, now
    elif request.action == "withdraw" and row.status != "withdrawn":
        row.status, row.withdrawn_by, row.withdrawn_at = "withdrawn", request.staff, now
    else:
        raise Conflict
    row.version += 1
    await db.commit()
    await db.refresh(row)
    reviewed.refresh()                     # the next student sees the change, not the copy loaded before it
    return _item(row)


async def approved() -> list[reviewed.Reviewed]:
    """For the chat: everything approved that has not expired yet."""
    from app.db.session import async_session_factory
    async with async_session_factory() as db:
        rows = await db.scalars(select(ReviewedAnswer).where(ReviewedAnswer.status == "approved",
                                                             ReviewedAnswer.expires_on >= reviewed.today()))
        return [reviewed.Reviewed(str(r.id), r.question, r.answer, r.source, r.scope, r.effective_from, r.expires_on) for r in rows]
