"""CRM login, one-time account setup and owner-only staff operations."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, field_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Email(Strict):
    email: EmailStr = Field(max_length=254)

    @field_validator("email")
    @classmethod
    def normalize(cls, value):
        return value.lower()


class Login(Email):
    password: SecretStr = Field(min_length=1, max_length=128)
    code: str = Field(pattern=r"^[0-9]{6}$", repr=False)


class Ticket(Strict):
    token: str = Field(pattern=r"^[a-zA-Z0-9_-]{43}$", repr=False)


class Activate(Ticket):
    password: SecretStr = Field(min_length=12, max_length=128)
    code: str = Field(pattern=r"^[0-9]{6}$", repr=False)

    @field_validator("password")
    @classmethod
    def length(cls, value):
        if len(value.get_secret_value().encode()) > 72:
            raise ValueError("Use at most 72 UTF-8 bytes")
        return value


class StaffChange(Strict):
    action: Literal[
        "invite",
        "resend",
        "reset",
        "edit",
        "suspend",
        "restore",
        "revoke",
        "role",
        "transfer",
        "details",
        "notice",
        "test",
    ]
    message: str = Field(default="", max_length=500, repr=False)
    user_id: UUID | None = None
    recipient_id: UUID | None = None
    name: str = Field(default="", max_length=64)
    email: EmailStr | None = Field(default=None, max_length=254)
    handle: str = Field(default="", pattern=r"^[a-z0-9][a-z0-9._-]{1,47}$")
    role: str = Field(default="", max_length=40)
    team: str = Field(default="", max_length=64)
    phone: str = Field(default="", pattern=r"^[0-9+(). -]{0,32}$")
    permissions: list[str] = Field(default_factory=list, max_length=10)
    code: str = Field(pattern=r"^[0-9]{6}$", repr=False)


class AssignedNote(Strict):
    note: str = Field(min_length=1, max_length=1200)


class SessionInfo(BaseModel):
    token: str = Field(repr=False)
    expires: str
    actor: str
    role: str
    permissions: list[str]
    owner: bool


class LinkInfo(BaseModel):
    kind: Literal["invite", "reset"]
    secret: str | None = Field(default=None, repr=False)


class MailDesign(BaseModel):
    key: str
    group: str
    label: str
    subject: str
    trigger: str
    fields: list[str]
    preview: str
    source: str | None = None
    file: str


class MailLibrary(BaseModel):
    master: str
    items: list[MailDesign]
    assets: str
