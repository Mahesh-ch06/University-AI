"""Admin-only follow-up contracts."""
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.sru_agent.followup_topics import TOPICS

Filter = Literal["open", "unassigned", "assigned", "waiting", "ready", "reached", "resolved", "all"]


def _person(value: str | None, message: str) -> str:
    name = " ".join((value or "").split())
    if not name.isprintable() or not any(c.isalpha() for c in name):
        raise ValueError(message)
    return name


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["assign", "wait", "reply", "reach", "resolve", "topic", "note"]
    version: int = Field(strict=True, ge=1)
    owner: str | None = Field(default=None, max_length=64)
    topic: str | None = Field(default=None, max_length=64)
    note: str | None = Field(default=None, max_length=500)       # why a topic was changed, or a private staff note
    staff: str | None = Field(default=None, max_length=64)       # who made the change

    @model_validator(mode="after")
    def valid_fields(self):
        if self.action == "assign":
            self.owner = _person(self.owner, "Enter a counsellor name.")
        elif self.owner is not None:
            raise ValueError("Only assignments can change the owner.")
        if (self.action == "topic") != (self.topic is not None):
            raise ValueError("Choose a topic only when you correct one.")
        if self.topic is not None and self.topic not in TOPICS:
            raise ValueError("Choose a topic from the list.")
        self.note = (self.note or "").strip() or None
        if self.action in ("topic", "note"):
            if not self.note:
                raise ValueError("Write a short reason." if self.action == "topic" else "Write the note.")
            self.staff = _person(self.staff, "Enter your name.")
        elif self.staff is not None:
            self.staff = _person(self.staff, "Enter your name.")
        return self


class Event(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    action: str
    staff: str | None
    old_value: str | None
    new_value: str | None
    note: str | None
    created_at: datetime


class Task(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    topic: str
    question: str
    detail: str | None = None
    context: str | None = None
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
    history: list[Event] = []


class TopicCount(BaseModel):
    """Four different things. A gap is not an offer, an offer is not a request, a request is not a finished call."""
    topic: str
    gaps: int = 0
    offers: int
    requests: int
    reached: int = 0


class Dashboard(BaseModel):
    items: list[QueueItem]
    counts: dict[str, int]
    as_of: datetime
    total: int
    owners: list[str]
    topics: list[TopicCount]
    topic_names: list[str] = []


# ---- reviewed answers ----

class AnswerDraft(BaseModel):
    """Written by staff on purpose. A private note or a chat reply is never turned into one."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    task_id: UUID | None = None
    topic: str = Field(max_length=64)
    question: str = Field(min_length=8, max_length=300)
    answer: str = Field(min_length=8, max_length=1000)
    source: str = Field(min_length=3, max_length=300)
    scope: str = Field(min_length=3, max_length=200)
    owner: str = Field(max_length=64)
    effective_from: date
    expires_on: date
    staff: str = Field(max_length=64)

    @field_validator("topic")
    @classmethod
    def known_topic(cls, value):
        if value not in TOPICS:
            raise ValueError("Choose a topic from the list.")
        return value

    @model_validator(mode="after")
    def valid(self):
        self.owner = _person(self.owner, "Enter who at the university confirmed it.")
        self.staff = _person(self.staff, "Enter your name.")
        if self.expires_on < self.effective_from:
            raise ValueError("The end date must be after the start date.")
        return self


class AnswerChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["approve", "withdraw"]
    version: int = Field(strict=True, ge=1)
    staff: str = Field(max_length=64)

    @field_validator("staff")
    @classmethod
    def person(cls, value):
        return _person(value, "Enter your name.")


class ReviewedAnswerItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    task_id: UUID | None
    topic: str
    question: str
    answer: str
    source: str
    scope: str
    owner: str
    effective_from: date
    expires_on: date
    status: str
    live: bool = False                  # students can see it today
    version: int
    created_by: str
    created_at: datetime
    approved_by: str | None
    approved_at: datetime | None
    withdrawn_by: str | None
    withdrawn_at: datetime | None
