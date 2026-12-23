"""supabase/full_schema.sql (15 Dec 2026): the complete schema for the Supabase SQL Editor stays in step with the
models and the Alembic migrations. Regenerate it with backend/scripts/make_supabase_schema_sql.py after a new
migration (the steps are in that script's docstring).

The script itself was run on an empty database (twice), on a database at head (no change) and on a partly migrated
database with rows (brought to head, rows kept, Alembic had nothing left to apply)."""
from __future__ import annotations

import re
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

import app.models  # noqa: F401  (registers every model on Base.metadata)
from app.db.base import Base

ROOT = Path(__file__).resolve().parents[2]
SQL = (ROOT / "supabase" / "full_schema.sql").read_text(encoding="utf-8")


def _head() -> str:
    cfg = Config(str(ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "backend" / "alembic"))
    return ScriptDirectory.from_config(cfg).get_current_head()


def _import_models():
    import importlib
    import pkgutil

    import app.models as pkg
    for mod in pkgutil.iter_modules(pkg.__path__):
        importlib.import_module(f"app.models.{mod.name}")


def test_the_sql_is_at_the_alembic_head():
    head = _head()
    assert f"up to {head}" in SQL
    assert f"SET version_num = '{head}'" in SQL and f"VALUES ('{head}')" in SQL


def test_every_model_table_and_column_is_in_the_sql():
    _import_models()
    for table in Base.metadata.sorted_tables:
        assert f"CREATE TABLE IF NOT EXISTS public.{table.name} (" in SQL, table.name
        for column in table.columns:
            assert re.search(rf"ALTER TABLE public\.{table.name} ADD COLUMN IF NOT EXISTS {column.name} ", SQL), \
                f"{table.name}.{column.name}"


def test_the_sql_only_adds_and_keeps_rls_on_with_no_api_role_access():
    body = "\n".join(line for line in SQL.splitlines() if not line.lstrip().startswith("--"))
    # no DROP, TRUNCATE or DELETE statements ("ON DELETE CASCADE" on a foreign key is only a rule, not a statement)
    assert not re.search(r"\b(?:DROP|TRUNCATE)\b|(?<!ON )\bDELETE\b", body, re.IGNORECASE)
    assert body.count("BEGIN;") == 1 and body.rstrip().endswith("COMMIT;")
    assert "ENABLE ROW LEVEL SECURITY" in body
    assert "REVOKE ALL ON public.%I FROM anon" in body and "REVOKE ALL ON public.%I FROM authenticated" in body
    assert "CREATE POLICY" not in body and "GRANT " not in body
    # every CREATE in the script is conditional (or replaces a function), so running it twice is safe;
    # the event trigger sits inside an IF NOT EXISTS (SELECT ... FROM pg_event_trigger) check
    for line in (ln.strip() for ln in body.splitlines()):
        if line.startswith("CREATE "):
            assert "IF NOT EXISTS" in line or line.startswith(("CREATE OR REPLACE ", "CREATE EVENT TRIGGER ")), line


def test_a_check_inside_a_table_is_added_as_a_constraint_not_as_a_column():
    """pg_dump writes a CHECK between the columns. As "ADD COLUMN" it is a syntax error that stops the whole script."""
    assert "ADD COLUMN IF NOT EXISTS CONSTRAINT" not in SQL
    for name in ("reviewed_answers_dates", "reviewed_answers_status"):
        assert f"ADD CONSTRAINT {name} CHECK" in SQL
