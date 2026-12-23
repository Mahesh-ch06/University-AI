"""Admissions CRM. Keep the SQL frozen here for reproducible upgrades."""

from alembic import op

revision = "q7r8s9t0u123"
down_revision = "p6q7r8s9t012"
branch_labels = None
depends_on = None

TABLES = (
    "crm_events",
    "crm_presence",
    "crm_activity",
    "crm_work",
    "crm_reviews",
    "crm_previews",
    "crm_audit",
    "crm_mfa",
    "crm_retired",
)
# The existing messages and leads are the receipts for chat and lead conversions.
# Only UI interactions live here. No session credential or unbounded payload.
DDL = """
CREATE TABLE public.crm_events (
    id uuid PRIMARY KEY,
    visit_id uuid NOT NULL,
    occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    kind varchar(24) NOT NULL CHECK (kind IN ('seen','launcher','open','click','close')),
    action varchar(40),
    host varchar(253) NOT NULL,
    surface varchar(8) NOT NULL,
    placement varchar(64) NOT NULL,
    path varchar(200),
    landing varchar(253),
    referral varchar(253),
    campaign varchar(80),
    medium varchar(80),
    source varchar(80)
);
CREATE INDEX ix_crm_time ON public.crm_events (occurred_at, kind);
CREATE INDEX ix_crm_visit ON public.crm_events (visit_id, occurred_at);
CREATE INDEX ix_crm_host ON public.crm_events (host, occurred_at);
CREATE INDEX ix_crm_user_time ON public.messages (created_at, conversation_id) WHERE role = 'user';
CREATE TABLE public.crm_presence (
    visit_id uuid PRIMARY KEY,
    seen_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX ix_crm_presence ON public.crm_presence (seen_at);
CREATE TABLE public.crm_work (
    lead_id uuid PRIMARY KEY REFERENCES public.prospective_leads(id) ON DELETE CASCADE,
    owner varchar(64),
    next_action varchar(120),
    due_at timestamptz,
    country varchar(64),
    timezone varchar(64),
    hours varchar(80),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 1
);
CREATE INDEX ix_crm_due ON public.crm_work (owner, due_at);
CREATE TABLE public.crm_activity (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    lead_id uuid NOT NULL REFERENCES public.prospective_leads(id) ON DELETE CASCADE,
    actor varchar(64) NOT NULL,
    kind varchar(24) NOT NULL,
    detail varchar(1500) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_crm_history ON public.crm_activity (lead_id, created_at);
CREATE TABLE public.crm_reviews (
    feedback_id uuid PRIMARY KEY REFERENCES public.feedback(id) ON DELETE CASCADE,
    reviewed_at timestamptz NOT NULL DEFAULT now(),
    actor varchar(64) NOT NULL
);
CREATE TABLE public.crm_previews (
    id uuid PRIMARY KEY,
    actor varchar(64) NOT NULL,
    digest varchar(64) NOT NULL,
    token_digest varchar(64) NOT NULL,
    expires_at timestamptz NOT NULL,
    attempts integer NOT NULL DEFAULT 0,
    consumed boolean NOT NULL DEFAULT false
);
CREATE INDEX ix_crm_expiry ON public.crm_previews (expires_at);
CREATE TABLE public.crm_mfa (
    actor varchar(64) PRIMARY KEY,
    last_counter bigint NOT NULL
);
CREATE TABLE public.crm_audit (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    operation_id uuid NOT NULL,
    actor varchar(64) NOT NULL,
    action varchar(32) NOT NULL,
    outcome varchar(32) NOT NULL,
    counts jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX ix_crm_once ON public.crm_audit (operation_id) WHERE outcome = 'committed';
CREATE INDEX ix_crm_audit_time ON public.crm_audit (created_at);
CREATE TABLE public.crm_retired (
    conversation_id uuid PRIMARY KEY,
    retired_at timestamptz NOT NULL DEFAULT now()
)
"""


def upgrade():
    for statement in DDL.split(";"):
        op.execute(statement.strip())
    for name in TABLES:
        op.execute(f"ALTER TABLE public.{name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON public.{name} FROM PUBLIC")
        for role in ("anon", "authenticated"):
            op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = '{role}') THEN
                 REVOKE ALL ON public.{name} FROM {role};
            END IF; END $$""")


def downgrade():
    # Never silently erase CRM records on rollback.
    for name in TABLES:
        op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT FROM public.{name}) THEN
            RAISE EXCEPTION 'Archive and verify CRM data before removing {name}';
        END IF; END $$""")
    op.drop_index("ix_crm_user_time", table_name="messages")
    for name in reversed(TABLES):
        op.drop_table(name)
