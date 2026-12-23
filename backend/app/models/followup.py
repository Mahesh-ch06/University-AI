"""One consented question per open callback, linked to its lead, with what staff did about it."""
import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class FollowUp(Base):
    __tablename__ = "counsellor_followups"
    __table_args__ = (
        Index("ix_followups_open", "lead_id", "topic", "question", unique=True,
              postgresql_where=text("resolved_at IS NULL")),
        Index("ix_followups_offer", "offer_id", unique=True),
        Index("ix_followups_queue", "resolved_at", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("prospective_leads.id", ondelete="CASCADE"))
    topic: Mapped[str] = mapped_column(String(64))
    question: Mapped[str] = mapped_column(String(500))          # the student's own words, without contact details
    detail: Mapped[str | None] = mapped_column(String(500))     # what is missing, as one complete question
    context: Mapped[str | None] = mapped_column(String(300))    # the message before it, when the question is short
    language: Mapped[str | None] = mapped_column(String(24))
    offer_id: Mapped[str | None] = mapped_column(String(32))    # the confirmed offer: a repeat can't add a second task
    owner: Mapped[str | None] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    waiting_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reached_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FollowUpEvent(Base):
    """What was done, by whom and why. Rows are only ever added."""
    __tablename__ = "counsellor_followup_events"
    __table_args__ = (Index("ix_followup_events_task", "task_id", "created_at"),)
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("counsellor_followups.id", ondelete="CASCADE"))
    action: Mapped[str] = mapped_column(String(24))
    staff: Mapped[str | None] = mapped_column(String(64))
    old_value: Mapped[str | None] = mapped_column(String(64))
    new_value: Mapped[str | None] = mapped_column(String(64))
    note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ReviewedAnswer(Base):
    """An answer the university gave, reusable only after approval and only between its two dates."""
    __tablename__ = "reviewed_answers"
    __table_args__ = (
        Index("ix_reviewed_answers_live", "status", "expires_on"),
        CheckConstraint("status IN ('draft', 'approved', 'withdrawn')", name="reviewed_answers_status"),
        CheckConstraint("expires_on >= effective_from", name="reviewed_answers_dates"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("counsellor_followups.id", ondelete="SET NULL"))
    topic: Mapped[str] = mapped_column(String(64))
    question: Mapped[str] = mapped_column(String(300))
    answer: Mapped[str] = mapped_column(String(1000))
    source: Mapped[str] = mapped_column(String(300))            # the document, notice or office it came from
    scope: Mapped[str] = mapped_column(String(200))             # what it covers: place, days, programme, year
    owner: Mapped[str] = mapped_column(String(64))              # who at the university is responsible for it
    effective_from: Mapped[date] = mapped_column(Date)
    expires_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), server_default="draft", default="draft")
    version: Mapped[int] = mapped_column(server_default="1", default=1)
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    approved_by: Mapped[str | None] = mapped_column(String(64))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_by: Mapped[str | None] = mapped_column(String(64))
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
