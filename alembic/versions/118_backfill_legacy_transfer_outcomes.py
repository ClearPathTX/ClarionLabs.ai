"""Backfill legacy 'transferred' / 'transferred_not_claimed' outcomes to 'completed'.

Background: Prior to commit 9769b29 (2026-04-15), the lead-decision endpoint
overwrote `dialer_call_attempts.outcome` with 'transferred' or
'transferred_not_claimed' when a rep hit the claim modal. That commit
removed the overwrite. The post-commit state machine finalizes successful
transfers as 'completed'.

This migration re-labels the historical rows written by the old code so the
outcome column reflects a single, consistent vocabulary across all time.
The rows being re-labelled represent calls where a rep connected with a
lead — semantically equivalent to 'completed' under the current model.

Row counts observed pre-migration (ClearPath Solutions org):
  transferred_not_claimed : 885
  transferred             :  57

The UPDATE is idempotent: re-running finds no matching rows.

Revision ID: 118_backfill_legacy_transfer_outcomes
Revises: 117_scaling_composite_indexes
Create Date: 2026-04-21
"""

from alembic import op
import sqlalchemy as sa


revision = '118_backfill_legacy_transfer_outcomes'
down_revision = '117_scaling_composite_indexes'
branch_labels = None
depends_on = None


LEGACY_OUTCOMES = ('transferred', 'transferred_not_claimed')


def upgrade() -> None:
    op.execute(
        "UPDATE dialer_call_attempts SET outcome = 'completed' "
        "WHERE outcome IN ('transferred', 'transferred_not_claimed')"
    )


def downgrade() -> None:
    # Irreversible: the original 'transferred' vs 'transferred_not_claimed'
    # distinction was lost when we merged both into 'completed'. Leaving as
    # a no-op rather than pretending we can restore it.
    pass
