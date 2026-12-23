"""Staff reporting, first-party event and data control contracts."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.schemas.lead import LeadAttribution


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Event(Strict):
    id: UUID
    kind: Literal["seen", "launcher", "open", "click", "close", "heartbeat"]
    action: (
        Literal[
            "fees",
            "programme",
            "scholarship",
            "callback",
            "hostel",
            "call",
            "whatsapp",
            "apply",
            "campus",
            "suggestion",
            "link",
            "placement",
            "language",
            "automatic",
            "manual",
            "greeting",
            "register",
            "page",
            "api",
        ]
        | None
    ) = None
    attribution: LeadAttribution


class Batch(Strict):
    events: list[Event] = Field(min_length=1, max_length=20)


class Metric(BaseModel):
    label: str
    opened: int
    clicked: int
    chats: int
    active: int
    leads: int
    messages: int
    replies: int
    conversations: int
    launcher_clicks: int
    clicks: int
    seen: int
    opens: int
    automatic: int
    callbacks: int
    visits: int
    live: int


class Report(BaseModel):
    start: datetime
    end: datetime
    as_of: datetime
    tracking_since: datetime | None
    tracking: bool
    total: Metric
    series: list[Metric]
    sources: list[Metric]
    actions: list[Metric]
    funnel: dict[str, int]
    work: dict[str, int]


class Update(Strict):
    version: int = Field(ge=0)
    owner: str = Field(default="", max_length=64)
    due_at: AwareDatetime | None = None
    next_action: str = Field(default="", max_length=120)
    note: str = Field(default="", max_length=1400)
    country: str = Field(default="", max_length=64)
    timezone: str = Field(default="", max_length=64)
    hours: str = Field(default="", max_length=80)

    @model_validator(mode="after")
    def check(self):
        if self.due_at and not self.next_action:
            raise ValueError("Enter the next action for this reminder.")
        if self.timezone:
            try:
                ZoneInfo(self.timezone)
            except (ValueError, ZoneInfoNotFoundError):
                raise ValueError("Enter an IANA time zone.") from None
        return self


class Timeline(BaseModel):
    work: dict
    items: list[dict]


class Scope(Strict):
    resource: Literal["chats", "lost_leads", "events"]
    before: date
    conversation_id: UUID | None = None
    reason: Literal["retention", "test_data", "duplicate"]


class Impact(BaseModel):
    id: UUID
    token: str
    counts: dict[str, int]
    protected: int
    expires: datetime
    phrase: str


class Confirm(Strict):
    id: UUID
    token: str = Field(min_length=30, max_length=128)
    code: str = Field(pattern=r"^[0-9]{6}$")
    phrase: str = Field(max_length=60)
    scope: Scope


class Receipt(BaseModel):
    id: UUID
    counts: dict[str, int]
    outcome: str
