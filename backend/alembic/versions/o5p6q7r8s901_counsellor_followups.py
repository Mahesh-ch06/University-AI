"""Open one staff task per consented question, including outstanding legacy callbacks."""
from alembic import op

revision = "o5p6q7r8s901"
down_revision = "n4o5p6q7r890"
branch_labels = None
depends_on = None

BACKFILL = """
INSERT INTO public.counsellor_followups (id, lead_id, topic, question, created_at)
SELECT gen_random_uuid(), l.id,
       CASE WHEN q.value = 'General admissions callback' THEN 'General callback' ELSE 'Other enquiries' END,
       left(btrim(q.value), 500), l.created_at
FROM public.prospective_leads l
CROSS JOIN LATERAL jsonb_array_elements_text(
    CASE WHEN jsonb_typeof(l.metadata->'update_questions') = 'array'
         THEN l.metadata->'update_questions' ELSE '[]'::jsonb END) q
WHERE l.status = 'new' AND l.source = 'chat_inquiry'
  AND l.metadata->'consent' = 'true'::jsonb AND l.metadata->>'request_type' = 'callback'
  AND NOT (l.metadata ? 'cancelled_at') AND btrim(q.value) <> ''
  AND NOT EXISTS (SELECT 1 FROM public.counsellor_followups f WHERE f.lead_id = l.id)
ON CONFLICT DO NOTHING;
"""


def upgrade():
    op.execute("""
        CREATE TABLE IF NOT EXISTS public.counsellor_followups (
            id uuid PRIMARY KEY,
            lead_id uuid NOT NULL REFERENCES public.prospective_leads(id) ON DELETE CASCADE,
            topic varchar(64) NOT NULL, question varchar(500) NOT NULL,
            owner varchar(64), version integer NOT NULL DEFAULT 1,
            created_at timestamptz NOT NULL DEFAULT now(),
            assigned_at timestamptz, waiting_at timestamptz, replied_at timestamptz,
            reached_at timestamptz, resolved_at timestamptz
        )
    """)
    op.execute("ALTER TABLE public.counsellor_followups ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_followups_open ON public.counsellor_followups "
               "(lead_id, topic, question) WHERE resolved_at IS NULL")
    op.execute("CREATE INDEX IF NOT EXISTS ix_followups_queue ON public.counsellor_followups (resolved_at, created_at)")
    op.execute(BACKFILL)


def downgrade():
    op.drop_table("counsellor_followups")
