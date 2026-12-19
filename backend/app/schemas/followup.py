"""Admin-only follow-up contracts."""
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

Filter = Literal["open", "unassigned", "assigned", "waiting", "ready", "reached", "resolved", "all"]


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["assign", "wait", "reply", "reach", "resolve"]
    version: int = Field(strict=True, ge=1)
    owner: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def valid_owner(self):
        if self.action == "assign":
            name = (self.owner or "").strip()
            if not name.isprintable() or not any(c.isalpha() for c in name):
                raise ValueError("Enter a counsellor name.")
            self.owner = name
        elif self.owner is not None:
            raise ValueError("Only assignments can change the owner.")
        return self


class Task(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    topic: str
    question: str
    version: int
    owner: str | None
    created_at: datetime
    assigned_at: datetime | None
    waiting_at: datetime | None
    replied_at: datetime | None
    reached_at: datetime | None
    resolved_at: datetime | None


class QueueItem(Task):
    name: str
    phone: str
    language: str | None


class TopicCount(BaseModel):
    topic: str
    offers: int
    requests: int


class Dashboard(BaseModel):
    items: list[QueueItem]
    counts: dict[str, int]
    as_of: datetime
    total: int
    owners: list[str]
    topics: list[TopicCount]
