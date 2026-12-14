"""Online application journey records (docs/96, migration o5p6q7r8s901).

SR University's CRM is the source of truth for applicants, applications, application numbers, fees, payments and
receipts. These tables hold only what SRU Buddy needs to run the journey safely: where the student is in it, the
CRM's identifiers and its last reported statuses, idempotency records for every CRM write, verified webhook events
and an audit trail. Amounts are integers in paise and are copied from the CRM's quotation, never computed here.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# Where the student is in the journey (SRU Buddy's own steps; the CRM's statuses are kept apart).
STAGES = ("offer", "details", "verify", "creating", "payment", "submitted", "declined", "closed")
OPEN_STAGES = ("offer", "details", "verify", "creating", "payment")


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        # one open application journey per chat session and academic year (no duplicate journeys or double clicks)
        Index("uq_applications_open_session_year", "session_id", "academic_year", unique=True,
              postgresql_where=text("stage NOT IN ('declined', 'closed')")),
        Index("idx_applications_created", "created_at"),
        Index("idx_applications_stage", "stage", "payment_status"),
        Index("idx_applications_crm_application", "crm_application_id"),
        Index("idx_applications_mobile", "mobile"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[str] = mapped_column(String(64), nullable=False)
    conversation_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    environment: Mapped[str] = mapped_column(String(16), nullable=False)          # "sandbox" | "live"
    stage: Mapped[str] = mapped_column(String(16), nullable=False, default="offer")
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="sru_buddy")
    language: Mapped[str | None] = mapped_column(String(16), nullable=True)

    program_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    specialisation: Mapped[str | None] = mapped_column(String(120), nullable=True)
    academic_year: Mapped[str] = mapped_column(String(16), nullable=False)
    programme_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # the details the student confirmed on the application card (PII: masked in lists, never logged)
    first_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    last_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    mobile: Mapped[str | None] = mapped_column(String(20), nullable=True)            # E.164
    email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    state_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    state_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    district: Mapped[str | None] = mapped_column(String(80), nullable=True)
    details_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consent_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    marketing_opt_in: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # mobile verification (the code itself is never stored here: only the CRM's request id)
    mobile_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    otp_request_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    otp_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    otp_send_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    otp_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # the CRM's identifiers and last reported statuses
    crm_lead_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    crm_applicant_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    crm_application_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    application_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    crm_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    shared_mobile: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # the CRM's quotation (paise)
    quotation_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    fee_original_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    fee_concession_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    fee_payable_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    offer_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    offer_label: Mapped[str | None] = mapped_column(String(200), nullable=True)

    # payment (Easebuzz through the CRM)
    payment_status: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    payment_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    payment_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    payment_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    payment_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    amount_paid_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    transaction_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    return_nonce: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    return_nonce_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # what SRU Buddy knew from the chat (fee estimate, eligibility, where each detail came from): kept for staff,
    # never sent to the CRM as an official fact
    journey_snapshot: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    sync_error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    sync_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicates_prevented: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    declined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now(), nullable=False)


class ApplicationEvent(Base):
    """The audit trail of one application: every step, CRM call result and staff action (no contact details)."""
    __tablename__ = "application_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True),
                                                      ForeignKey("applications.id", ondelete="CASCADE"),
                                                      nullable=False, index=True)
    event: Mapped[str] = mapped_column(String(48), nullable=False)
    actor: Mapped[str] = mapped_column(String(32), nullable=False)          # student | system | crm | staff
    detail: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class CrmOperation(Base):
    """One CRM write and its idempotency key. A retry (timeout, restart, double click) reuses the key, so the CRM
    returns the first result instead of creating a second lead, application or payment link."""
    __tablename__ = "crm_operations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True),
                                                      ForeignKey("applications.id", ondelete="CASCADE"),
                                                      nullable=False, index=True)
    operation: Mapped[str] = mapped_column(String(32), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="started")   # started|succeeded|failed
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    result: Mapped[dict | None] = mapped_column(JSONB, nullable=True)       # CRM ids only
    error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now(), nullable=False)


class CrmWebhookEvent(Base):
    """A verified CRM webhook. The event id is unique: a replayed or duplicated event is acknowledged and ignored."""
    __tablename__ = "crm_webhook_events"

    event_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    crm_application_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(64), nullable=True)


class AdmissionFunnelEvent(Base):
    """One step of a chat's admissions funnel (eligible, fee card, application interest), for Admin -> Applications.
    One row per conversation and step: the unique index keeps repeats out of the counts."""
    __tablename__ = "admission_funnel_events"
    __table_args__ = (
        Index("uq_funnel_conversation_step", "conversation_key", "step", unique=True),
        Index("idx_funnel_created", "created_at", "step"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_key: Mapped[str] = mapped_column(String(64), nullable=False)
    step: Mapped[str] = mapped_column(String(32), nullable=False)
    program_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    academic_year: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
