"""What SRU Buddy sends to SR University's own CRM and what it gets back (docs/126)."""

import re
from typing import Literal

from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.lead import normalize_phone

INDIA = "91"


def valid_email(value: str) -> str:
    try:
        return validate_email(value, check_deliverability=False).normalized
    except EmailNotValidError:
        raise ValueError("Enter a valid e-mail address.") from None


class UniversityLead(BaseModel):
    """One new lead. The fields stand in the order of the CRM team's document, which is the order they are sent in.

    An error never repeats what was typed: these are a student's personal details."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, hide_input_in_errors=True)

    name: str = Field(min_length=2, max_length=100)
    email: str = Field(max_length=254)
    mobile: str = Field(max_length=20)
    phone_code: str = INDIA
    course: str = Field(min_length=2, max_length=200, description="The CRM's exact course name (list in docs/126)")
    city: str | None = Field(None, max_length=100)
    state_code: str | None = Field(None, pattern=r"^[A-Z]{2}$",
                                   description="Required for an Indian number. Some codes differ from home_states.py")
    utm_source: Literal["SRU_Buddy"] = "SRU_Buddy"
    utm_medium: str = Field("lead-form", min_length=2, max_length=100)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return valid_email(value)

    @field_validator("phone_code")
    @classmethod
    def _code(cls, value: str) -> str:
        if not re.fullmatch(r"\+?[1-9]\d{0,3}", value):
            raise ValueError("Enter a valid country code.")
        return value.lstrip("+")

    @model_validator(mode="after")
    def _number_and_state(self):
        if self.phone_code == INDIA:
            self.mobile = normalize_phone(self.mobile)
            if not re.fullmatch(r"[6-9]\d{9}", self.mobile):
                raise ValueError("Enter a 10-digit Indian mobile number.")
            if not self.state_code:
                raise ValueError("An Indian number needs the state.")
        else:
            self.mobile = re.sub(r"[\s()-]", "", self.mobile)
            if not re.fullmatch(r"\d{4,14}", self.mobile):
                raise ValueError("Enter the mobile number without the country code.")
            self.state_code = None          # the CRM keeps no state for other countries
        return self


class SavedLead(BaseModel):
    """The CRM's answer for a lead it saved."""

    publisher_lead_id: str = Field(repr=False, description="Kept exactly as returned: later changes need it")
    action: Literal["created", "updated"]
    system_id: str | None = Field(None, description="The lead's number in that CRM, for staff to find it there")
    direct_login_url: str | None = Field(None, repr=False,
                                         description="Opens the applicant's own account: handle it like a password")
