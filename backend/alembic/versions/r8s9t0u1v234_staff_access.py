"""Invite-only CRM membership. Supabase Auth owns passwords. No staff secrets in SQL."""

from alembic import op

revision = "r8s9t0u1v234"
down_revision = "q7r8s9t0u123"
branch_labels = None
depends_on = None

TABLES = (
    "crm_roles",
    "crm_users",
    "crm_invitations",
    "crm_sessions",
    "crm_security_events",
    "crm_access_limits",
)
DDL = """
CREATE TABLE public.crm_roles (
    name varchar(40) PRIMARY KEY,
    permissions text[] NOT NULL DEFAULT '{}',
    built_in boolean NOT NULL DEFAULT false
);
INSERT INTO public.crm_roles(name,permissions,built_in) VALUES
('Super Admin',ARRAY['students','chats','reports','followups','knowledge','settings','feedback','exports'],true),
('Admin',ARRAY['students','chats','reports','followups','knowledge','settings','feedback','exports'],true),
('Manager',ARRAY['students','chats','reports','followups','feedback','exports'],true),
('Counsellor',ARRAY['assigned'],true),
('Analyst',ARRAY['reports'],true);
CREATE UNIQUE INDEX ix_crm_role_case ON public.crm_roles(lower(name));
CREATE TABLE public.crm_users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    auth_id uuid UNIQUE,
    email varchar(254) UNIQUE NOT NULL CHECK (email=lower(email)),
    display_name varchar(64) NOT NULL,
    handle varchar(48) UNIQUE NOT NULL,
    team varchar(64) NOT NULL DEFAULT '',
    phone varchar(32) NOT NULL DEFAULT '',
    role varchar(40) NOT NULL REFERENCES public.crm_roles(name),
    primary_owner boolean NOT NULL DEFAULT false,
    status varchar(16) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','active','suspended')),
    mfa_encrypted text,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_login timestamptz,
    CHECK (NOT primary_owner OR (role='Super Admin' AND status <> 'suspended')),
    CHECK (status <> 'active' OR (auth_id IS NOT NULL AND mfa_encrypted IS NOT NULL))
);
CREATE UNIQUE INDEX ix_crm_single_owner ON public.crm_users(primary_owner) WHERE primary_owner;
ALTER TABLE public.crm_work ADD COLUMN assignee_id uuid REFERENCES public.crm_users(id);
CREATE INDEX ix_crm_assignee ON public.crm_work(assignee_id);
CREATE TABLE public.crm_invitations (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES public.crm_users(id),
    kind varchar(12) NOT NULL CHECK (kind IN ('invite','reset')),
    digest text UNIQUE NOT NULL,
    enrollment text,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    used_at timestamptz,
    delivery varchar(12) NOT NULL DEFAULT 'pending',
    email_id varchar(100)
);
CREATE INDEX ix_crm_invites ON public.crm_invitations(user_id,created_at);
CREATE TABLE public.crm_sessions (
    digest text PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES public.crm_users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL
);
CREATE INDEX ix_crm_session_user ON public.crm_sessions(user_id);
CREATE TABLE public.crm_security_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    actor uuid REFERENCES public.crm_users(id),
    target uuid REFERENCES public.crm_users(id),
    action varchar(64) NOT NULL,
    occurred_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX ix_crm_security_time ON public.crm_security_events(occurred_at);
CREATE TABLE public.crm_access_limits (
    bucket text PRIMARY KEY,
    attempts integer NOT NULL,
    expires_at timestamptz NOT NULL
);
"""


def upgrade():
    for statement in DDL.split(";"):
        if statement.strip():
            op.execute(statement)
    for table in TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON public.{table} FROM PUBLIC")
        for role in ("anon", "authenticated"):
            op.execute(
                f"DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='{role}') THEN REVOKE ALL ON public.{table} FROM {role}; END IF; END $$"
            )


def downgrade():
    raise RuntimeError(
        "Back up staff identity and revocation data. Never drop access controls on an active service."
    )
