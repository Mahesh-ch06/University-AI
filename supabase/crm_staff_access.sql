-- SRU Buddy staff access, after admissions_crm.sql. Run this file once as a whole.
-- Keep credentials and your primary owner's email in Render only.
BEGIN;
SET LOCAL search_path=public,pg_catalog;
SET LOCAL lock_timeout='5s';
LOCK TABLE public.alembic_version IN EXCLUSIVE MODE;
DO $guard$
DECLARE revision text;
BEGIN
    SELECT version_num INTO STRICT revision FROM public.alembic_version;
    IF revision IS DISTINCT FROM 'q7r8s9t0u123' OR to_regclass('public.crm_users') IS NOT NULL THEN
        RAISE EXCEPTION 'Expected q7r8s9t0u123. Inspect alembic_version before running an upgrade.';
    END IF;
END $guard$;

-- Running upgrade q7r8s9t0u123 -> r8s9t0u1v234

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

ALTER TABLE public.crm_roles ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.crm_roles FROM PUBLIC;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='anon') THEN REVOKE ALL ON public.crm_roles FROM anon; END IF; END $$;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='authenticated') THEN REVOKE ALL ON public.crm_roles FROM authenticated; END IF; END $$;

ALTER TABLE public.crm_users ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.crm_users FROM PUBLIC;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='anon') THEN REVOKE ALL ON public.crm_users FROM anon; END IF; END $$;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='authenticated') THEN REVOKE ALL ON public.crm_users FROM authenticated; END IF; END $$;

ALTER TABLE public.crm_invitations ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.crm_invitations FROM PUBLIC;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='anon') THEN REVOKE ALL ON public.crm_invitations FROM anon; END IF; END $$;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='authenticated') THEN REVOKE ALL ON public.crm_invitations FROM authenticated; END IF; END $$;

ALTER TABLE public.crm_sessions ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.crm_sessions FROM PUBLIC;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='anon') THEN REVOKE ALL ON public.crm_sessions FROM anon; END IF; END $$;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='authenticated') THEN REVOKE ALL ON public.crm_sessions FROM authenticated; END IF; END $$;

ALTER TABLE public.crm_security_events ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.crm_security_events FROM PUBLIC;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='anon') THEN REVOKE ALL ON public.crm_security_events FROM anon; END IF; END $$;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='authenticated') THEN REVOKE ALL ON public.crm_security_events FROM authenticated; END IF; END $$;

ALTER TABLE public.crm_access_limits ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.crm_access_limits FROM PUBLIC;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='anon') THEN REVOKE ALL ON public.crm_access_limits FROM anon; END IF; END $$;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='authenticated') THEN REVOKE ALL ON public.crm_access_limits FROM authenticated; END IF; END $$;

UPDATE alembic_version SET version_num='r8s9t0u1v234' WHERE alembic_version.version_num = 'q7r8s9t0u123';

COMMIT;

SELECT version_num AS installed_revision,
       (SELECT count(*) FROM public.crm_roles WHERE built_in) AS built_in_roles,
       (SELECT count(*) FROM public.crm_users WHERE primary_owner) AS primary_owners
FROM public.alembic_version;
