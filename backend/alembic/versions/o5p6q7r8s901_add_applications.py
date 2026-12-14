"""online application journey: applications, events, CRM operations, webhook events, funnel events

Revision ID: o5p6q7r8s901
Revises: n4o5p6q7r890
Create Date: 2026-12-15 10:00:00.000000

docs/96. New tables only; nothing existing is changed. Idempotent (IF NOT EXISTS). Row level security is enabled
with no policy (the API connects as the owner) and anon/authenticated lose access, like every other table
(j0k1l2m3n456).
"""

from alembic import op

revision = "o5p6q7r8s901"
down_revision = "n4o5p6q7r890"
branch_labels = None
depends_on = None

_TABLES = ("applications", "application_events", "crm_operations", "crm_webhook_events", "admission_funnel_events")


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS applications (
            id UUID PRIMARY KEY,
            session_id VARCHAR(64) NOT NULL,
            conversation_id VARCHAR(64),
            environment VARCHAR(16) NOT NULL,
            stage VARCHAR(16) NOT NULL DEFAULT 'offer',
            source VARCHAR(32) NOT NULL DEFAULT 'sru_buddy',
            language VARCHAR(16),
            program_key VARCHAR(64),
            specialisation VARCHAR(120),
            academic_year VARCHAR(16) NOT NULL,
            programme_confirmed_at TIMESTAMPTZ,
            first_name VARCHAR(80),
            last_name VARCHAR(80),
            mobile VARCHAR(20),
            email VARCHAR(254),
            state_code VARCHAR(16),
            state_name VARCHAR(80),
            district VARCHAR(80),
            details_confirmed_at TIMESTAMPTZ,
            consent_at TIMESTAMPTZ,
            consent_version VARCHAR(32),
            marketing_opt_in BOOLEAN NOT NULL DEFAULT FALSE,
            mobile_verified_at TIMESTAMPTZ,
            otp_request_id VARCHAR(80),
            otp_sent_at TIMESTAMPTZ,
            otp_send_count INTEGER NOT NULL DEFAULT 0,
            otp_attempts INTEGER NOT NULL DEFAULT 0,
            crm_lead_id VARCHAR(80),
            crm_applicant_id VARCHAR(80),
            crm_application_id VARCHAR(80),
            application_number VARCHAR(80),
            crm_status VARCHAR(32),
            shared_mobile BOOLEAN NOT NULL DEFAULT FALSE,
            quotation_id VARCHAR(80),
            fee_original_minor BIGINT,
            fee_concession_minor BIGINT,
            fee_payable_minor BIGINT,
            currency VARCHAR(3),
            offer_code VARCHAR(64),
            offer_label VARCHAR(200),
            payment_status VARCHAR(16) NOT NULL DEFAULT 'none',
            payment_id VARCHAR(80),
            payment_url TEXT,
            payment_expires_at TIMESTAMPTZ,
            payment_attempts INTEGER NOT NULL DEFAULT 0,
            amount_paid_minor BIGINT,
            transaction_ref VARCHAR(120),
            paid_at TIMESTAMPTZ,
            return_nonce VARCHAR(64) UNIQUE,
            return_nonce_expires_at TIMESTAMPTZ,
            journey_snapshot JSONB,
            sync_error VARCHAR(300),
            sync_failures INTEGER NOT NULL DEFAULT 0,
            duplicates_prevented INTEGER NOT NULL DEFAULT 0,
            last_synced_at TIMESTAMPTZ,
            submitted_at TIMESTAMPTZ,
            declined_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_applications_open_session_year ON applications "
               "(session_id, academic_year) WHERE stage NOT IN ('declined', 'closed')")
    op.execute("CREATE INDEX IF NOT EXISTS idx_applications_created ON applications (created_at)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_applications_stage ON applications (stage, payment_status)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_applications_crm_application ON applications (crm_application_id)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_applications_mobile ON applications (mobile)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS application_events (
            id UUID PRIMARY KEY,
            application_id UUID NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
            event VARCHAR(48) NOT NULL,
            actor VARCHAR(32) NOT NULL,
            detail JSONB,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_application_events_application_id ON application_events (application_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS crm_operations (
            id UUID PRIMARY KEY,
            application_id UUID NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
            operation VARCHAR(32) NOT NULL,
            idempotency_key VARCHAR(120) NOT NULL UNIQUE,
            status VARCHAR(16) NOT NULL DEFAULT 'started',
            attempts INTEGER NOT NULL DEFAULT 0,
            result JSONB,
            error VARCHAR(300),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_crm_operations_application_id ON crm_operations (application_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS crm_webhook_events (
            event_id VARCHAR(120) PRIMARY KEY,
            event_type VARCHAR(64) NOT NULL,
            crm_application_id VARCHAR(80),
            payload_sha256 VARCHAR(64) NOT NULL,
            received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            processed_at TIMESTAMPTZ,
            outcome VARCHAR(64)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_crm_webhook_events_crm_application_id "
               "ON crm_webhook_events (crm_application_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS admission_funnel_events (
            id UUID PRIMARY KEY,
            conversation_key VARCHAR(64) NOT NULL,
            step VARCHAR(32) NOT NULL,
            program_key VARCHAR(64),
            academic_year VARCHAR(16),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_funnel_conversation_step ON admission_funnel_events "
               "(conversation_key, step)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_funnel_created ON admission_funnel_events (created_at, step)")
    for table in _TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"""
            DO $$
            BEGIN
              IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                EXECUTE 'REVOKE ALL ON public.{table} FROM anon';
              END IF;
              IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                EXECUTE 'REVOKE ALL ON public.{table} FROM authenticated';
              END IF;
            END $$;
            """
        )


def downgrade() -> None:
    for table in ("admission_funnel_events", "crm_webhook_events", "crm_operations", "application_events",
                  "applications"):
        op.execute(f"DROP TABLE IF EXISTS {table}")
