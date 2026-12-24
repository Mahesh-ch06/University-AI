"""Keep an append-only revision history of Super Admin email customizations."""

from alembic import op

revision = "s9t0u1v2w345"
down_revision = "r8s9t0u1v234"
branch_labels = None
depends_on = None

DDL = """CREATE TABLE public.crm_mail_versions (
    template_key varchar(48) NOT NULL,
    revision integer NOT NULL CHECK (revision > 0),
    changes jsonb NOT NULL CHECK (jsonb_typeof(changes) = 'object'),
    editor uuid NOT NULL REFERENCES public.crm_users(id),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (template_key, revision)
)"""


def upgrade():
    op.execute(DDL)
    op.execute("ALTER TABLE public.crm_mail_versions ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON public.crm_mail_versions FROM PUBLIC")
    for role in ("anon", "authenticated"):
        op.execute(
            f"DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='{role}') THEN REVOKE ALL ON public.crm_mail_versions FROM {role}; END IF; END $$"
        )


def downgrade():
    raise RuntimeError("Export mail revisions before planning a destructive rollback.")
