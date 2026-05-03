"""Add Phase 1 trust-metadata JSONB columns to messages.

Revision ID: 158_phase1_message_trust_metadata
Revises: 157_add_message_search_index

Phase 1 ("Trust & Feedback Foundations") adds three nullable JSONB columns
to the messages table so the analyst can persist:

  - time_window           (Track C) the resolved date range echoed back
                          to the frontend per turn so the chip survives
                          page reloads
  - methodology_callouts  (Track B) data-quality callouts emitted by the
                          methodology rules engine (e.g. Google
                          conversions caveat, Meta creative fatigue)
  - confidence_reasoning  (Track C) hover-explained reasoning per
                          quantitative claim, keyed by block_id

All three columns are nullable so the migration is risk-free for existing
rows. CPTS Backend shares this database, so the migration uses raw
``ADD COLUMN IF NOT EXISTS`` SQL to remain idempotent if CPTS races us
or replays the revision.
"""
from alembic import op
import sqlalchemy as sa


revision = '158_phase1_message_trust_metadata'
down_revision = '157_add_message_search_index'
branch_labels = None
depends_on = None


def upgrade():
    # ADD COLUMN IF NOT EXISTS keeps this safe under CPTS replay scenarios.
    op.execute(
        "ALTER TABLE messages "
        "ADD COLUMN IF NOT EXISTS time_window JSONB"
    )
    op.execute(
        "ALTER TABLE messages "
        "ADD COLUMN IF NOT EXISTS methodology_callouts JSONB"
    )
    op.execute(
        "ALTER TABLE messages "
        "ADD COLUMN IF NOT EXISTS confidence_reasoning JSONB"
    )


def downgrade():
    op.execute("ALTER TABLE messages DROP COLUMN IF EXISTS confidence_reasoning")
    op.execute("ALTER TABLE messages DROP COLUMN IF EXISTS methodology_callouts")
    op.execute("ALTER TABLE messages DROP COLUMN IF EXISTS time_window")
