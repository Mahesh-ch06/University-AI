-- Run after the CRM staff upgrade. Retains all staff, student and email records.
BEGIN;
SET LOCAL lock_timeout='5s';
LOCK TABLE public.alembic_version IN EXCLUSIVE MODE;
DO $guard$
DECLARE revision text;
BEGIN
    SELECT version_num INTO STRICT revision FROM public.alembic_version;
    IF revision IS DISTINCT FROM 'r8s9t0u1v234' OR to_regclass('public.crm_users') IS NULL THEN
        RAISE EXCEPTION 'Expected r8s9t0u1v234. Check alembic_version. Skip this script if already on s9t0u1v2w345.';
    END IF;
END $guard$;
CREATE TABLE public.crm_mail_versions (
    template_key varchar(48) NOT NULL,
    revision integer NOT NULL CHECK (revision > 0),
    changes jsonb NOT NULL CHECK (jsonb_typeof(changes) = 'object'),
    editor uuid NOT NULL REFERENCES public.crm_users(id),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (template_key, revision)
);

ALTER TABLE public.crm_mail_versions ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.crm_mail_versions FROM PUBLIC;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='anon') THEN REVOKE ALL ON public.crm_mail_versions FROM anon; END IF; END $$;

DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='authenticated') THEN REVOKE ALL ON public.crm_mail_versions FROM authenticated; END IF; END $$;

UPDATE alembic_version SET version_num='s9t0u1v2w345' WHERE alembic_version.version_num = 'r8s9t0u1v234';

COMMIT;

SELECT version_num AS installed_revision,
    (SELECT relrowsecurity FROM pg_class WHERE oid='public.crm_mail_versions'::regclass) AS history_rls
FROM public.alembic_version;
