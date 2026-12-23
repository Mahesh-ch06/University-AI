"""One receipt per confirmed callback offer, a history for every staff change, and reviewed answers with an expiry.

Only adds: the version before it keeps working on the new tables, during the switch and after a rollback."""
from alembic import op

revision = "p6q7r8s9t012"
down_revision = "o5p6q7r8s901"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE public.counsellor_followups
            ADD COLUMN IF NOT EXISTS detail varchar(500),
            ADD COLUMN IF NOT EXISTS context varchar(300),
            ADD COLUMN IF NOT EXISTS language varchar(24),
            ADD COLUMN IF NOT EXISTS offer_id varchar(32)
    """)
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_followups_offer ON public.counsellor_followups (offer_id)")
    op.execute("""
        CREATE TABLE IF NOT EXISTS public.counsellor_followup_events (
            id uuid PRIMARY KEY,
            task_id uuid NOT NULL REFERENCES public.counsellor_followups(id) ON DELETE CASCADE,
            action varchar(24) NOT NULL, staff varchar(64),
            old_value varchar(64), new_value varchar(64), note varchar(500),
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("ALTER TABLE public.counsellor_followup_events ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE INDEX IF NOT EXISTS ix_followup_events_task ON public.counsellor_followup_events (task_id, created_at)")
    op.execute("""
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
        )
    """)
    op.execute("ALTER TABLE public.reviewed_answers ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE INDEX IF NOT EXISTS ix_reviewed_answers_live ON public.reviewed_answers (status, expires_on)")


def downgrade():
    op.drop_table("reviewed_answers")
    op.drop_table("counsellor_followup_events")
    op.execute("DROP INDEX IF EXISTS public.ix_followups_offer")
    op.execute("ALTER TABLE public.counsellor_followups DROP COLUMN IF EXISTS detail, DROP COLUMN IF EXISTS context, "
               "DROP COLUMN IF EXISTS language, DROP COLUMN IF EXISTS offer_id")
