"""Students registered with SR University from the chat (docs/126)."""

from alembic import op

revision = "u1v2w3x4y567"
down_revision = "t0u1v2w3x456"
branch_labels = None
depends_on = None

# One row per mobile number. "reference" is the CRM's own id for later changes. The page that opens the application is
# never kept: its address works like a password.
DDL = """CREATE TABLE public.university_registrations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    phone text NOT NULL UNIQUE,
    email text NOT NULL,
    course text NOT NULL,
    session_id text,
    lead_id uuid NOT NULL REFERENCES public.prospective_leads(id) ON DELETE CASCADE,
    status text NOT NULL DEFAULT 'sending' CONSTRAINT university_registration_status CHECK (status IN
        ('sending', 'registered', 'already_registered', 'refused', 'unclear', 'unavailable')),
    reference text,
    system_id text,
    reason text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
)"""


def upgrade():
    op.execute(DDL)
    op.execute("CREATE INDEX ix_university_registration_lead ON public.university_registrations(lead_id)")
    op.execute("ALTER TABLE public.university_registrations ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON public.university_registrations FROM PUBLIC")
    for role in ("anon", "authenticated"):
        op.execute(
            f"DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='{role}') THEN REVOKE ALL ON public.university_registrations FROM {role}; END IF; END $$"
        )


def downgrade():
    # The university's CRM keeps the registrations themselves. Only our note of them goes.
    op.execute("DROP TABLE public.university_registrations")
