# ON HOLD, do not merge this branch as it is. The lead part went to main on its own (pull request 233) with this same
# revision and WITHOUT the payment columns below, so a server that already has it will never add them.
# To go on: merge main into this branch, take main's version of this file, and put the payment columns in a new migration.
"""Students registered with SR University from the chat (docs/126)."""

from alembic import op

revision = "u1v2w3x4y567"
down_revision = "t0u1v2w3x456"
branch_labels = None
depends_on = None

# One row per mobile number. "reference" is the CRM's own id for later changes. The page that opens the application is
# never kept: its address works like a password. The payment columns hold what the CRM reported about the application fee
# (payment_told: the state the chat has told the student; receipt_mail: our own e-mail about it). No card or bank details.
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
    payment_status text CONSTRAINT university_payment_status CHECK (payment_status IN
        ('pending', 'failed', 'cancelled', 'paid')),
    payment_reference text,
    payment_amount numeric(12, 2),
    payment_method text,
    paid_at timestamptz,
    payment_updated_at timestamptz,
    payment_told text,
    receipt_mail text CONSTRAINT university_receipt_mail CHECK (receipt_mail IN ('sending', 'sent', 'failed')),
    receipt_mail_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
)"""


def upgrade():
    op.execute(DDL)
    op.execute("CREATE INDEX ix_university_registration_lead ON public.university_registrations(lead_id)")
    op.execute("CREATE INDEX ix_university_registration_session ON public.university_registrations(session_id)")
    op.execute("CREATE INDEX ix_university_registration_system ON public.university_registrations(upper(system_id))")
    op.execute("ALTER TABLE public.university_registrations ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON public.university_registrations FROM PUBLIC")
    for role in ("anon", "authenticated"):
        op.execute(
            f"DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname='{role}') THEN REVOKE ALL ON public.university_registrations FROM {role}; END IF; END $$"
        )


def downgrade():
    # The university's CRM keeps the registrations themselves. Only our note of them goes.
    op.execute("DROP TABLE public.university_registrations")
