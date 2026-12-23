-- Optional SQL Editor upgrade for University-AI at the current main or the #209 revision.
-- Alternative to 'alembic upgrade head'. Back up first. No existing data is removed.
BEGIN;
SET LOCAL search_path = public, pg_catalog;
SET LOCAL lock_timeout = '5s';
LOCK TABLE public.alembic_version IN EXCLUSIVE MODE;
DO $validate$
DECLARE ver text;
BEGIN
    SELECT version_num INTO STRICT ver FROM public.alembic_version;
    IF ver NOT IN ('o5p6q7r8s901','p6q7r8s9t012') OR to_regclass('public.crm_events') IS NOT NULL THEN
        RAISE EXCEPTION 'Unexpected or already upgraded schema. Check alembic current.';
    END IF;
    IF ver='p6q7r8s9t012' AND (to_regclass('public.reviewed_answers') IS NULL OR
        to_regclass('public.counsellor_followup_events') IS NULL) THEN
        RAISE EXCEPTION 'Revision does not match the callback and reviewed answer migration.';
    END IF;
END $validate$;
-- The #209 statements below use IF NOT EXISTS. Its revision update only applies to o5p6q7r8s901.

-- Running upgrade o5p6q7r8s901 -> p6q7r8s9t012

ALTER TABLE public.counsellor_followups
            ADD COLUMN IF NOT EXISTS detail varchar(500),
            ADD COLUMN IF NOT EXISTS context varchar(300),
            ADD COLUMN IF NOT EXISTS language varchar(24),
            ADD COLUMN IF NOT EXISTS offer_id varchar(32);

CREATE UNIQUE INDEX IF NOT EXISTS ix_followups_offer ON public.counsellor_followups (offer_id);

CREATE TABLE IF NOT EXISTS public.counsellor_followup_events (
            id uuid PRIMARY KEY,
            task_id uuid NOT NULL REFERENCES public.counsellor_followups(id) ON DELETE CASCADE,
            action varchar(24) NOT NULL, staff varchar(64),
            old_value varchar(64), new_value varchar(64), note varchar(500),
            created_at timestamptz NOT NULL DEFAULT now()
        );

ALTER TABLE public.counsellor_followup_events ENABLE ROW LEVEL SECURITY;

CREATE INDEX IF NOT EXISTS ix_followup_events_task ON public.counsellor_followup_events (task_id, created_at);

CREATE TABLE IF NOT EXISTS public.reviewed_answers (
            id uuid PRIMARY KEY,
            task_id uuid REFERENCES public.counsellor_followups(id) ON DELETE SET NULL,
            topic varchar(64) NOT NULL, question varchar(300) NOT NULL, answer varchar(1000) NOT NULL,
            source varchar(300) NOT NULL, scope varchar(200) NOT NULL, owner varchar(64) NOT NULL,
            effective_from date NOT NULL, expires_on date NOT NULL,
            status varchar(16) NOT NULL DEFAULT 'draft', version integer NOT NULL DEFAULT 1,
            created_by varchar(64) NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
            approved_by varchar(64), approved_at timestamptz,
            withdrawn_by varchar(64), withdrawn_at timestamptz,
            CONSTRAINT reviewed_answers_status CHECK (status IN ('draft', 'approved', 'withdrawn')),
            CONSTRAINT reviewed_answers_dates CHECK (expires_on >= effective_from)
        );

ALTER TABLE public.reviewed_answers ENABLE ROW LEVEL SECURITY;

CREATE INDEX IF NOT EXISTS ix_reviewed_answers_live ON public.reviewed_answers (status, expires_on);

UPDATE alembic_version SET version_num='p6q7r8s9t012' WHERE alembic_version.version_num = 'o5p6q7r8s901';

-- Running upgrade p6q7r8s9t012 -> q7r8s9t0u123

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
);

ALTER TABLE public.crm_events ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.crm_events FROM PUBLIC;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'anon') THEN
                 REVOKE ALL ON public.crm_events FROM anon;
            END IF; END $$;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') THEN
                 REVOKE ALL ON public.crm_events FROM authenticated;
            END IF; END $$;

ALTER TABLE public.crm_presence ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.crm_presence FROM PUBLIC;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'anon') THEN
                 REVOKE ALL ON public.crm_presence FROM anon;
            END IF; END $$;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') THEN
                 REVOKE ALL ON public.crm_presence FROM authenticated;
            END IF; END $$;

ALTER TABLE public.crm_activity ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.crm_activity FROM PUBLIC;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'anon') THEN
                 REVOKE ALL ON public.crm_activity FROM anon;
            END IF; END $$;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') THEN
                 REVOKE ALL ON public.crm_activity FROM authenticated;
            END IF; END $$;

ALTER TABLE public.crm_work ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.crm_work FROM PUBLIC;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'anon') THEN
                 REVOKE ALL ON public.crm_work FROM anon;
            END IF; END $$;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') THEN
                 REVOKE ALL ON public.crm_work FROM authenticated;
            END IF; END $$;

ALTER TABLE public.crm_reviews ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.crm_reviews FROM PUBLIC;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'anon') THEN
                 REVOKE ALL ON public.crm_reviews FROM anon;
            END IF; END $$;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') THEN
                 REVOKE ALL ON public.crm_reviews FROM authenticated;
            END IF; END $$;

ALTER TABLE public.crm_previews ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.crm_previews FROM PUBLIC;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'anon') THEN
                 REVOKE ALL ON public.crm_previews FROM anon;
            END IF; END $$;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') THEN
                 REVOKE ALL ON public.crm_previews FROM authenticated;
            END IF; END $$;

ALTER TABLE public.crm_audit ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.crm_audit FROM PUBLIC;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'anon') THEN
                 REVOKE ALL ON public.crm_audit FROM anon;
            END IF; END $$;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') THEN
                 REVOKE ALL ON public.crm_audit FROM authenticated;
            END IF; END $$;

ALTER TABLE public.crm_mfa ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.crm_mfa FROM PUBLIC;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'anon') THEN
                 REVOKE ALL ON public.crm_mfa FROM anon;
            END IF; END $$;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') THEN
                 REVOKE ALL ON public.crm_mfa FROM authenticated;
            END IF; END $$;

ALTER TABLE public.crm_retired ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.crm_retired FROM PUBLIC;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'anon') THEN
                 REVOKE ALL ON public.crm_retired FROM anon;
            END IF; END $$;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') THEN
                 REVOKE ALL ON public.crm_retired FROM authenticated;
            END IF; END $$;

UPDATE alembic_version SET version_num='q7r8s9t0u123' WHERE alembic_version.version_num = 'p6q7r8s9t012';

COMMIT;
