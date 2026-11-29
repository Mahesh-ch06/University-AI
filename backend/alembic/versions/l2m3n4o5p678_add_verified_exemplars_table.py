"""add verified_exemplars table

Revision ID: l2m3n4o5p678
Revises: k1l2m3n4o567
Create Date: 2026-11-29 11:25:00.000000
"""

from alembic import op

revision = "l2m3n4o5p678"
down_revision = "k1l2m3n4o567"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS verified_exemplars (
            id UUID PRIMARY KEY,
            question TEXT NOT NULL,
            answer TEXT NOT NULL,
            created_at TIMESTAMPTZ DEFAULT now(),
            updated_at TIMESTAMPTZ DEFAULT now()
        )
        """
    )
    op.execute("ALTER TABLE verified_exemplars ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS verified_exemplars")
