"""CRM login, one-time account setup and owner-only staff operations."""

from datetime import datetime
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


class Browser(Strict):
    browser: str = Field(
        default="", pattern=r"^(crmb_[a-zA-Z0-9_-]{43})?$", repr=False
    )
    remember: bool = False


class Login(Email, Browser):
    password: SecretStr = Field(min_length=1, max_length=128)
    # Asked in a second step (LoginCode). Pages from before that send it here.
    code: str = Field(default="", pattern=r"^([0-9]{6})?$", repr=False)


class LoginCode(Browser):
    ticket: str = Field(max_length=700, pattern=r"^[a-zA-Z0-9_=-]+$", repr=False)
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
    test_template: str = Field(default="details", max_length=48)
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


class SignInMode(BaseModel):
    email: bool
    remember_days: int


class SessionInfo(BaseModel):
    token: str = Field(repr=False)
    browser: str | None = Field(default=None, repr=False)
    expires: str
    actor: str
    role: str
    permissions: list[str]
    owner: bool


class CodeNeeded(BaseModel):
    """The password was right. The ticket stands for it in the second step."""

    detail: str
    ticket: str = Field(repr=False)


class LinkInfo(BaseModel):
    kind: Literal["invite", "reset"]
    secret: str | None = Field(default=None, repr=False)
    # The same key as an otpauth:// address. The staff page draws it as a QR code.
    uri: str | None = Field(default=None, repr=False)


class MailCopy(Strict):
    subject: str = Field(min_length=1, max_length=150)
    heading: str = Field(min_length=1, max_length=80)
    message: str = Field(min_length=1, max_length=900)
    note: str = Field(min_length=1, max_length=700)
    button: str = Field(min_length=1, max_length=60)
    enabled: bool = True


class MailPublish(Strict):
    content: MailCopy
    revision: int = Field(ge=0)
    code: str = Field(pattern=r"^[0-9]{6}$", repr=False)


class MailRevision(BaseModel):
    revision: int
    editor: str
    created_at: datetime
    content: MailCopy


class MailDesign(BaseModel):
    key: str
    group: str
    label: str
    subject: str
    trigger: str
    fields: list[str]
    preview: str
    source: str
    file: str
    content: MailCopy
    defaults: MailCopy
    revision: int
    optional: bool


class MailLibrary(BaseModel):
    items: list[MailDesign]
    images: dict[str, str]
    editable: bool
