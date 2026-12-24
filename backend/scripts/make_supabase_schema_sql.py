"""Write supabase/full_schema.sql: the complete schema for the Supabase SQL Editor (docs/11, 15 Dec 2026).

Input is a pg_dump --schema-only of a fresh database built with `alembic upgrade head`, so the script is the exact
schema the migrations give: every table, column, constraint, index and column note, plus the Row Level Security
rules of migration j0k1l2m3n456. The output is safe on an empty database, on a partly migrated one and on one already
at head (then it changes nothing). Regenerate it after every new migration (tests/test_supabase_full_schema_sql.py
fails until then):

    createdb sru_sqlgen && DATABASE_URL=.../sru_sqlgen alembic upgrade head
    pg_dump "postgresql://.../sru_sqlgen" --schema-only --no-owner --no-privileges --schema=public -f /tmp/schema.sql
    python scripts/make_supabase_schema_sql.py /tmp/schema.sql ../supabase/full_schema.sql <head revision>
"""
import re
import runpy
import sys
from pathlib import Path

dump_path, out_path, head = sys.argv[1], sys.argv[2], sys.argv[3]
dump = Path(dump_path).read_text(encoding="utf-8")

tables = {}            # name -> [column definition lines]
order = []
checks = []
for m in re.finditer(r"CREATE TABLE public\.(\w+) \(\n(.*?)\n\);", dump, re.DOTALL):
    name, body = m.group(1), m.group(2)
    cols = [c.strip().rstrip(",") for c in body.split("\n") if c.strip()]
    for col in cols:
        if col.startswith("CONSTRAINT "):
            _, identifier, expression = col.split(" ", 2)
            checks.append((name, identifier, expression))
    tables[name] = [col for col in cols if not col.startswith("CONSTRAINT ")]
    order.append(name)

constraints = checks + re.findall(r"ALTER TABLE ONLY public\.(\w+)\n    ADD CONSTRAINT (\w+) (.*?);", dump, re.DOTALL)
indexes = re.findall(r"^CREATE (UNIQUE )?INDEX (\w+) ON (.*?);$", dump, re.MULTILINE)
comments = re.findall(r"^(COMMENT ON COLUMN public\.\w+\.\w+ IS .*?;)$", dump, re.MULTILINE | re.DOTALL)

out = []
w = out.append
w(f"""-- SRU Buddy: the complete database schema for the Supabase SQL Editor (generated {__import__('datetime').date.today()}
-- by backend/scripts/make_supabase_schema_sql.py; do not edit by hand).
-- Same schema as the Alembic migrations up to {head} ({len(order) - 1} tables + alembic_version).
--
-- Safe to run more than once, and safe on a database that already has some or all of it:
--   * tables, columns and indexes are created only when missing (IF NOT EXISTS); constraints only when missing;
--   * adds outstanding consented callbacks once and updates the alembic_version marker;
--   * nothing is dropped.
-- Security (as migration j0k1l2m3n456): Row Level Security is on for every table, with no policies, and the
-- Supabase API roles (anon, authenticated) get no rights on them. The API connects as the table owner, which RLS
-- does not restrict; the frontend never receives database credentials or the service-role key.
--
-- Not included: external application processing. The admissions workspace is included.

BEGIN;

-- 1. Tables (a table that already exists is left as it is; its missing columns are added in step 2)
""")
for t in order:
    w(f"CREATE TABLE IF NOT EXISTS public.{t} (\n    " + ",\n    ".join(tables[t]) + "\n);\n")

w("-- 2. Columns added by later migrations (a no-op for each column that is already there)")
for t in order:
    for col in tables[t]:
        cname = col.split()[0]
        coldef = col
        if " NOT NULL" in col and " DEFAULT " not in col:
            # only original columns are NOT NULL without a default; they exist wherever the table exists
            coldef = col.replace(" NOT NULL", "")
        w(f"ALTER TABLE public.{t} ADD COLUMN IF NOT EXISTS {coldef};")
    w("")

w("-- 3. Column type changed by migration i9j0k1l2m345 (only when it is not text yet)")
w("""DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'user_memories'
             AND column_name = 'memory_value' AND data_type <> 'text') THEN
    ALTER TABLE public.user_memories ALTER COLUMN memory_value TYPE text;
  END IF;
END $$;
""")

w("-- 4. Keys and links between tables (each added only when missing)")
for table, name, body in constraints:
    body = " ".join(body.split())
    if body.startswith("PRIMARY KEY"):
        cond = f"SELECT 1 FROM pg_constraint WHERE conrelid = 'public.{table}'::regclass AND contype = 'p'"
    else:
        cond = f"SELECT 1 FROM pg_constraint WHERE conrelid = 'public.{table}'::regclass AND conname = '{name}'"
    w(f"DO $$ BEGIN IF NOT EXISTS ({cond}) THEN\n  ALTER TABLE ONLY public.{table} ADD CONSTRAINT {name} {body};\nEND IF; END $$;")
w("")

w("-- 5. Indexes")
for uniq, name, rest in indexes:
    w(f"CREATE {uniq or ''}INDEX IF NOT EXISTS {name} ON {' '.join(rest.split())};")
w("")

w("-- 6. Column notes")
for c in comments:
    w(c)
w("")

w("""-- 7. Row Level Security on every table, no rights for the Supabase API roles (migration j0k1l2m3n456)
DO $$
DECLARE t record;
BEGIN
  FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t.tablename);
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
      EXECUTE format('REVOKE ALL ON public.%I FROM anon', t.tablename);
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
      EXECUTE format('REVOKE ALL ON public.%I FROM authenticated', t.tablename);
    END IF;
  END LOOP;
END $$;

-- tables created later get RLS too (skipped with a notice where event triggers are not allowed)
CREATE OR REPLACE FUNCTION public.sru_enable_rls_on_new_tables() RETURNS event_trigger
LANGUAGE plpgsql AS $$
DECLARE obj record;
BEGIN
  FOR obj IN SELECT * FROM pg_event_trigger_ddl_commands()
             WHERE command_tag = 'CREATE TABLE' AND schema_name = 'public' LOOP
    EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', obj.object_identity);
  END LOOP;
END $$;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_event_trigger WHERE evtname = 'sru_enable_rls_on_new_tables') THEN
    BEGIN
      CREATE EVENT TRIGGER sru_enable_rls_on_new_tables ON ddl_command_end
        WHEN TAG IN ('CREATE TABLE') EXECUTE FUNCTION public.sru_enable_rls_on_new_tables();
    EXCEPTION WHEN insufficient_privilege THEN
      RAISE NOTICE 'event trigger not created (needs superuser); new tables need RLS enabled by their migration';
    END;
  END IF;
END $$;
""")

if "counsellor_followups" in tables:
    migration = Path(__file__).resolve().parents[1] / "alembic/versions/o5p6q7r8s901_counsellor_followups.py"
    w(runpy.run_path(str(migration))["BACKFILL"])

if "crm_roles" in tables:
    migration = Path(__file__).resolve().parents[1] / "alembic/versions/r8s9t0u1v234_staff_access.py"
    staff = runpy.run_path(str(migration))
    seed = "INSERT INTO public.crm_roles" + staff["DDL"].split("INSERT INTO public.crm_roles",1)[1].split(";",1)[0]
    w(seed + " ON CONFLICT DO NOTHING;")
    private_tables = list(staff["TABLES"])
    private_tables += [name for name in ("crm_mail_versions", "crm_browsers") if name in tables]
    for table in private_tables:
        w(f"REVOKE ALL ON public.{table} FROM PUBLIC;")
        for role in ("anon","authenticated"):
            w(f"DO $$ BEGIN IF EXISTS(SELECT FROM pg_roles WHERE rolname='{role}') THEN REVOKE ALL ON public.{table} FROM {role}; END IF; END $$;")

w(f"""-- 8. Schema version marker: the API reads it at start-up and then has nothing left to apply
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM public.alembic_version) THEN
    UPDATE public.alembic_version SET version_num = '{head}';
  ELSE
    INSERT INTO public.alembic_version (version_num) VALUES ('{head}');
  END IF;
END $$;

COMMIT;

-- Check (optional, read-only): expect {len(order)} rows, all with rls_on = true, and version {head}.
-- SELECT tablename, rowsecurity AS rls_on FROM pg_tables WHERE schemaname = 'public' ORDER BY 1;
-- SELECT version_num FROM public.alembic_version;
""")
Path(out_path).write_text("\n".join(out), encoding="utf-8")
print(f"{len(order)} tables, {sum(len(v) for v in tables.values())} columns, {len(constraints)} constraints, "
      f"{len(indexes)} indexes, {len(comments)} comments")
