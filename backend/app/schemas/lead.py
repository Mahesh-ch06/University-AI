"""Pydantic schemas for prospective student leads and admissions inquiries."""

import re
from datetime import datetime
from uuid import UUID

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator

# ---- Where a lead came from (Dec 2026) ----------------------------------------------------------------------------
# The page the student was on (the website page that embeds the widget, or the srubuddy page), the page they first
# landed on, the site that sent them and the campaign (UTM) tags. Anything odd is dropped rather than refused: a
# student's lead must never fail because of a strange link.
URL_MAX = 1000
TAG_MAX = 150
LEAD_CHANNELS = ("page", "widget")
# Only the campaign tags of a link are stored: other query values (search words, login codes, a number typed into a
# form) can hold personal data or secrets. The browser sends links this way too (frontend/src/utils/attributionCore.ts).
_KEEP_PARAMS = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content"}
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def clean_link(value) -> str | None:
    """An http(s) link without login details, fragment or any query value but the campaign tags, at most URL_MAX
    characters; else None."""
    if not isinstance(value, str):
        return None
    text = _CONTROL.sub("", value).strip()
    if not text:
        return None
    try:
        parts = urlsplit(text)
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        return None
    host = parts.hostname.lower()
    try:
        netloc = host if parts.port in (None, 80, 443) else f"{host}:{parts.port}"
    except ValueError:
        return None
    query = urlencode([(k, v[:TAG_MAX]) for k, v in parse_qsl(parts.query) if k.strip().lower() in _KEEP_PARAMS])
    link = urlunsplit((parts.scheme.lower(), netloc, parts.path or "/", query, ""))
    return link[:URL_MAX]


def clean_tag(value) -> str | None:
    """A campaign tag (utm_source=...) as plain text of at most TAG_MAX characters; else None."""
    if not isinstance(value, str):
        return None
    text = " ".join(_CONTROL.sub(" ", value).split())
    return text[:TAG_MAX] or None


class LeadAttribution(BaseModel):
    """Where the student was when the lead was captured. Every field is optional and cleaned, never refused."""

    model_config = ConfigDict(extra="ignore")

    visit_id: str | None = None
    placement: str | None = None

    @field_validator("visit_id", mode="before")
    @classmethod
    def _visit(cls, value):
        try:
            return str(UUID(str(value))) if value else None
        except ValueError:
            return None

    @field_validator("placement", mode="before")
    @classmethod
    def _placement(cls, value):
        return value if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", value) else None

    page_url: str | None = Field(None, description="The page the student was on (for the widget: the host page)")
    landing_url: str | None = Field(None, description="The first page of this visit")
    referrer: str | None = Field(None, description="The site that sent the student (another site only)")
    utm_source: str | None = None
    utm_medium: str | None = None
    utm_campaign: str | None = None
    utm_term: str | None = None
    utm_content: str | None = None
    channel: str | None = Field(None, description="'widget' (chat bubble on a website) or 'page' (srubuddy page)")

    @field_validator("page_url", "landing_url", "referrer", mode="before")
    @classmethod
    def _link(cls, v):
        return clean_link(v)

    @field_validator("utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", mode="before")
    @classmethod
    def _tag(cls, v):
        return clean_tag(v)

    @field_validator("channel", mode="before")
    @classmethod
    def _channel(cls, v):
        return v if v in LEAD_CHANNELS else None

    def stored(self) -> dict | None:
        """What is kept on the lead (metadata.attribution): only the values that are present."""
        from app.config import settings
        data = self.model_dump(exclude_none=True)
        if not settings.CRM_TRACKING:
            data.pop("visit_id", None)
        return data or None


def normalize_phone(value: str) -> str:
    """'+91 98765-43210', '09876543210' and '9876543210' are the same Indian mobile: kept as its 10 digits, so a
    repeat request finds the open lead. Other numbers keep their digits (and a leading +)."""
    digits = re.sub(r"\D", "", value or "")
    if len(digits) == 12 and digits.startswith("91") and digits[2] in "6789":
        return digits[2:]
    if len(digits) == 11 and digits.startswith("0") and digits[1] in "6789":
        return digits[1:]
    if len(digits) == 10 and digits[0] in "6789":
        return digits
    return ("+" if (value or "").strip().startswith("+") else "") + digits


class LeadCreate(BaseModel):
    """Payload to capture a prospective student lead.

    The name is optional here: a student who only adds their mobile number (the fee step, "save my number") is a
    lead too. The public form requires it (PublicLeadCreate)."""

    name: str | None = Field(None, max_length=255, description="Full name of prospective student")
    phone: str = Field(..., min_length=10, max_length=20, description="Contact phone or mobile number")
    email: str | None = Field(None, max_length=255, description="Optional email address")
    program_interest: str | None = Field(None, max_length=255, description="Program/branch interested in")
    score: str | None = Field(None, max_length=100, description="Marks, percentage, or rank")
    exam_type: str | None = Field(None, max_length=100, description="Board or qualifying exam (Inter, CBSE, JEE, etc.)")
    source: str = Field("chat_inquiry", max_length=50, description="Lead source: chat_inquiry or scholarship_calculator")
    conversation_id: UUID | None = Field(None, description="Associated chat conversation ID")
    metadata: dict | None = Field(None, description="Optional additional context")
    # Hostel interest and regional personalization (docs/74). Optional: a lead without them is unchanged.
    home_state: str | None = Field(None, max_length=100, description="Home state from the approved list")
    hostel_interested: bool | None = Field(None, description="The student confirmed they plan to stay in the hostel")
    hostel_interest_at: datetime | None = None
    state_captured_at: datetime | None = None
    # Adaptive Language Intelligence (docs/75): the student's explicit language choice and, apart, the detected one
    preferred_language: str | None = Field(None, max_length=16, description="BCP 47 tag the student chose")
    preferred_script: str | None = Field(None, max_length=8, description="ISO 15924 script code the student chose")
    last_detected_language: str | None = Field(None, max_length=16, description="Detected, not chosen")
    language_preference_updated_at: datetime | None = None
    # Where the student was when the lead was captured (stored as metadata.attribution, first visit kept)
    attribution: LeadAttribution | None = None

    @field_validator("preferred_language", "last_detected_language")
    @classmethod
    def known_language(cls, v: str | None) -> str | None:
        if v in (None, ""):
            return None
        from app.sru_agent.lingo import registry
        lang = registry.get(v)
        if lang is None:
            raise ValueError("unknown language code")
        return lang.code

    @field_validator("preferred_script")
    @classmethod
    def known_script(cls, v: str | None) -> str | None:
        if v in (None, ""):
            return None
        from app.sru_agent.lingo import registry
        if not registry.is_known_script(v):
            raise ValueError("unknown script code")
        return v

    @field_validator("home_state")
    @classmethod
    def validate_home_state(cls, v: str | None) -> str | None:
        return canonical_home_state(v)

    @model_validator(mode="after")
    def script_fits_language(self):
        """A script the chosen language is not written in (Telugu letters for Hindi) is refused (docs/75)."""
        if self.preferred_language and self.preferred_script:
            from app.sru_agent.lingo import registry
            lang = registry.get(self.preferred_language)
            if lang is not None and not lang.script_ok(self.preferred_script):
                raise ValueError("preferred_script is not used for preferred_language")
        return self

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Student name must be at least 2 characters")
        # docs/80: the same server-side check as the chat (no numbers, abuse, "ChatGPT", instructions, placeholders).
        from app.sru_agent import names
        checked = names.storable(cleaned)
        if checked is None:
            raise ValueError("Please enter the student's own name (letters only)")
        return checked

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        digits = re.sub(r"[^\d]", "", v)
        if len(digits) < 10:
            raise ValueError("Phone number must contain at least 10 digits")
        if len(digits) > 15:
            raise ValueError("Phone number has too many digits")
        return normalize_phone(v)


class PublicLeadCreate(LeadCreate):
    """The public lead form requires the student's name and affirmative consent."""

    name: str = Field(..., min_length=2, max_length=255, description="Full name of prospective student")

    @model_validator(mode="after")
    def confirmed_contact(self):
        data = self.metadata or {}
        flags = [data[key] for key in ("consent_given", "consent") if key in data]
        if not flags or not all(flag is True for flag in flags):
            raise ValueError("Explicit consent is required for an admissions lead")
        return self


def canonical_home_state(v: str | None) -> str | None:
    """The approved name for a home state ("telangana", "TS" -> "Telangana"); anything else is refused."""
    if v is None or not str(v).strip():
        return None
    from app.sru_agent import home_states

    state = home_states.by_name(str(v).strip()) or home_states.normalize(str(v))
    if state is None:
        raise ValueError("home_state must be one of the 28 states, 8 union territories or 'Outside India'")
    return state.name


class LeadStatusUpdate(BaseModel):
    """Payload to update conversion status of a lead."""

    previous: str | None = None
    status: str = Field(..., description="Lead status: interested, contacted, applied, enrolled, rejected")


class LeadCreatedResponse(BaseModel):
    """What the public lead form gets back: only that the request was saved, with its reference id.

    The form is public and a repeat request from the same mobile number is merged into the open lead that
    already exists, so returning the full record would hand anyone who knows a student's number that student's
    saved details (Dec 2026 security review). The id is all it returns: no public route takes a lead id, and
    status / created_at are left out because an earlier created_at would tell the sender that this number
    already asked for a callback. Staff see the full record in the admin panel (LeadResponse).
    """

    id: UUID
    received: bool = True

    model_config = ConfigDict(from_attributes=True)


class LeadResponse(BaseModel):
    """Full prospective lead record (admin only)."""

    id: UUID
    name: str
    phone: str
    email: str | None = None
    program_interest: str | None = None
    score: str | None = None
    exam_type: str | None = None
    source: str
    conversation_id: UUID | None = None
    status: str
    created_at: datetime
    metadata: dict | None = Field(None, validation_alias=AliasChoices("metadata_", "metadata"))
    # Lists only: the website the lead came from, or why none is known (services/crm_sources.py)
    website: str | None = None
    # Lists only: the student asked about this programme and did not choose one yet
    program_asked: bool = False
    home_state: str | None = None
    hostel_interested: bool = False
    hostel_interest_at: datetime | None = None
    state_captured_at: datetime | None = None
    # docs/75: explicit choice (preferred_*) and the automatically detected language, shown apart to staff
    preferred_language: str | None = None
    preferred_script: str | None = None
    last_detected_language: str | None = None
    language_preference_updated_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    @field_validator("hostel_interested", mode="before")
    @classmethod
    def unsaved_is_false(cls, v) -> bool:
        return bool(v)          # a lead object not yet saved has None (the database default is FALSE)


class LeadListResponse(BaseModel):
    """Paginated list of prospective student leads."""

    total: int
    items: list[LeadResponse]


class LeadStatsResponse(BaseModel):
    """Summary KPI metrics for admissions leads."""

    total_leads: int
    chat_leads: int
    calculator_leads: int
    today_leads: int
    enrolled_leads: int


class HostelStateCount(BaseModel):
    """Unique hostel-interested students from one home state."""

    state: str
    code: str
    count: int


class HostelInsightsResponse(BaseModel):
    """Admin: Hostel Interest & Regional Insights (docs/74). Counts are unique students (one per mobile number)."""

    total_interested: int
    telangana: int
    other_states: int
    outside_india: int
    not_provided: int
    states_represented: int
    completion_rate: float = Field(..., description="Share of interested students who gave their home state, 0-100")
    by_state: list[HostelStateCount]
    date_from: datetime | None = None
    date_to: datetime | None = None


# ---- Language & Regional Insights (docs/75) -----------------------------------------------------------------------
class LanguageCount(BaseModel):
    code: str
    name: str
    count: int


class LanguageTurns(BaseModel):
    code: str
    name: str
    turns: int


class StateLanguages(BaseModel):
    state: str
    total: int
    languages: list[LanguageCount]


class LanguageTrendPoint(BaseModel):
    date: str
    languages: dict[str, int]


class LanguageChange(BaseModel):
    from_: str = Field(..., alias="from")
    from_name: str
    to: str
    to_name: str
    count: int

    model_config = ConfigDict(populate_by_name=True)


class LanguageInsightsResponse(BaseModel):
    """Admin: Language & Regional Insights. `by_language`, `scripts`, `modes`, `by_state` count students with an
    EXPLICIT choice; `detected_languages` counts students whose messages were automatically detected in a language;
    `reply_languages` counts chat turns answered in each language."""
    explicit_users: int
    users_without_explicit: int
    active_users: int
    by_language: list[LanguageCount]
    detected_languages: list[LanguageCount]
    reply_languages: list[LanguageTurns]
    scripts: dict[str, int]
    modes: dict[str, int]
    by_state: list[StateLanguages]
    trend: list[LanguageTrendPoint]
    changes: list[LanguageChange]
    change_sources: dict[str, int]
    total_changes: int
    date_from: datetime | None = None
    date_to: datetime | None = None

    model_config = ConfigDict(populate_by_name=True)
