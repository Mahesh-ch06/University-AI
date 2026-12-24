"""Remember a staff browser for a few days, so the authenticator code is not asked at every sign-in."""

from alembic import op

revision = "t0u1v2w3x456"
down_revision = "s9t0u1v2w345"
branch_labels = None
depends_on = None

# Only a hash of the browser's random token is kept. It never signs anyone in without the password.
DDL = """CREATE TABLE public.crm_browsers (
    digest text PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES public.crm_users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL
)"""


def upgrade():
    op.execute(DDL)
    op.execute("CREATE INDEX ix_crm_browser_user ON public.crm_browsers(user_id)")
    op.execute("ALTER TABLE public.crm_browsers ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON public.crm_browsers FROM PUBLIC")
    for role in ("anon", "authenticated"):
        op.execute(
            f"DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='{role}') THEN REVOKE ALL ON public.crm_browsers FROM {role}; END IF; END $$"
        )


def downgrade():
    # Nothing to keep: staff enter their authenticator code at the next sign-in.
    op.execute("DROP TABLE public.crm_browsers")
