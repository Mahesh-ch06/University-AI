-- Run after crm_email_library.sql. Retains all staff, student and email records.
BEGIN;
SET LOCAL lock_timeout='5s';
LOCK TABLE public.alembic_version IN EXCLUSIVE MODE;
DO $guard$
DECLARE revision text;
BEGIN
    SELECT version_num INTO STRICT revision FROM public.alembic_version;
    IF revision IS DISTINCT FROM 's9t0u1v2w345' OR to_regclass('public.crm_users') IS NULL THEN
        RAISE EXCEPTION 'Expected s9t0u1v2w345. Check alembic_version. Skip this script if already on t0u1v2w3x456.';
    END IF;
END $guard$;
CREATE TABLE public.crm_browsers (
    digest text PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES public.crm_users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL
);

CREATE INDEX ix_crm_browser_user ON public.crm_browsers(user_id);

ALTER TABLE public.crm_browsers ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.crm_browsers FROM PUBLIC;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='anon') THEN REVOKE ALL ON public.crm_browsers FROM anon; END IF; END $$;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='authenticated') THEN REVOKE ALL ON public.crm_browsers FROM authenticated; END IF; END $$;

UPDATE alembic_version SET version_num='t0u1v2w3x456' WHERE alembic_version.version_num = 's9t0u1v2w345';

COMMIT;

SELECT version_num AS installed_revision,
    (SELECT relrowsecurity FROM pg_class WHERE oid='public.crm_browsers'::regclass) AS browsers_rls
FROM public.alembic_version;
