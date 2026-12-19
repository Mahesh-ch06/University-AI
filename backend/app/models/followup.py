"""One consented question per open callback, linked to its lead."""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class FollowUp(Base):
    __tablename__ = "counsellor_followups"
    __table_args__ = (
        Index("ix_followups_open", "lead_id", "topic", "question", unique=True,
              postgresql_where=text("resolved_at IS NULL")),
        Index("ix_followups_queue", "resolved_at", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("prospective_leads.id", ondelete="CASCADE"))
    topic: Mapped[str] = mapped_column(String(64))
    question: Mapped[str] = mapped_column(String(500))
    owner: Mapped[str | None] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    waiting_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reached_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
