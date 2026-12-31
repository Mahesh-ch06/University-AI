"""A student registers with SR University from the chat (docs/126)."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.lead import LeadAttribution
from app.schemas.university_crm import valid_email
from app.services import university_crm_lists as crm_lists


class RegistrationRequest(BaseModel):
    """What the form sends. An error never repeats what was typed: these are a student's personal details."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, hide_input_in_errors=True)

    name: str = Field(max_length=100)
    mobile: str = Field(max_length=20)
    email: str = Field(max_length=254)
    course: str = Field(max_length=200, description="A course name from GET /registrations/options")
    state_code: str = Field(max_length=2, description="A state code from GET /registrations/options")
    city: str | None = Field(None, max_length=100)
    consent: Literal[True]
    conversation_id: UUID | None = None
    attribution: LeadAttribution | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        from app.sru_agent import names
        name = names.full_name(value)
        if not name or not name.isascii():
            raise ValueError("Enter your full name in English letters.")
        return name

    @field_validator("mobile")
    @classmethod
    def _mobile(cls, value: str) -> str:
        from app.sru_agent.tools import clean_phone
        mobile = clean_phone(value)
        if not mobile:
            raise ValueError("Enter a 10-digit Indian mobile number.")
        return mobile

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return valid_email(value)

    @field_validator("course")
    @classmethod
    def _course(cls, value: str) -> str:
        if value not in crm_lists.COURSES:
            raise ValueError("Choose a programme from the list.")
        return value

    @field_validator("state_code")
    @classmethod
    def _state(cls, value: str) -> str:
        if value not in crm_lists.STATES:
            raise ValueError("Choose a state from the list.")
        return value


class Registration(BaseModel):
    """How it ended.

    registered: the student is in the university's CRM. already_registered: the CRM has this mobile number.
    refused: the CRM did not take the details. unclear: no clear answer yet, trying again is safe.
    unavailable: registration is not possible from the chat now, nothing was sent."""

    status: Literal["registered", "already_registered", "refused", "unclear", "unavailable"]
    course: str | None = None
    system_id: str | None = Field(None, description="The student's number at the university")
    url: str | None = Field(None, repr=False, description="Opens this student's own application, without a password. "
                                                          "Only for the browser that registered; never stored")


class Course(BaseModel):
    name: str
    level: Literal["ug", "pg"]
    programs: list[str] = Field(description="The fee card programmes it stands for")


class State(BaseModel):
    code: str
    name: str


class RegistrationOptions(BaseModel):
    open: bool = Field(description="Whether the chat may offer the form")
    courses: list[Course] = []
    states: list[State] = []
    consent: str = Field(description="What the student agrees to")
    sign_in_url: str = Field(description="Where a registered student signs in with e-mail and password")
    apply_url: str = Field(description="The university's own registration form")
