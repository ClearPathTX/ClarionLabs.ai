"""Schedule slots — clock-in / clock-out timestamps.

Revision ID: 210_schedule_slot_clock_times
Revises: 209_schedule_drop_requests

Adds two nullable timestamp columns to schedule_slots so reps can punch
in/out of their shifts:

  clocked_in_at   — when the rep started the shift
  clocked_out_at  — when the rep finished the shift

A non-null `clocked_in_at` with null `clocked_out_at` means the rep is
currently on the clock. Both nullable + idempotent (ADD COLUMN IF NOT
EXISTS) so CPTS Backend can safely replay this migration.

Indexed for the "who is on the clock right now?" admin dashboard query.
"""

from alembic import op


revision = "210_schedule_slot_clock_times"
down_revision = "209_schedule_drop_requests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE schedule_slots ADD COLUMN IF NOT EXISTS clocked_in_at TIMESTAMP"
    )
    op.execute(
        "ALTER TABLE schedule_slots ADD COLUMN IF NOT EXISTS clocked_out_at TIMESTAMP"
    )
    # Partial index for "on the clock right now" queries.
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_schedule_slots_clocked_in_active
        ON schedule_slots (assigned_user_id, clocked_in_at)
        WHERE clocked_in_at IS NOT NULL AND clocked_out_at IS NULL
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_schedule_slots_clocked_in_active")
    op.execute("ALTER TABLE schedule_slots DROP COLUMN IF EXISTS clocked_out_at")
    op.execute("ALTER TABLE schedule_slots DROP COLUMN IF EXISTS clocked_in_at")
