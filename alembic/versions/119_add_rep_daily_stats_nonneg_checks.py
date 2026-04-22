"""Add CHECK constraints to reject negative session times in rep_daily_stats.

Background: observed in prod, `rep_daily_stats.total_available_time_seconds`
can go deeply negative (-3,027,476s across one org last week). Root cause
is the UPSERT accumulator in `auto_dialer_service.stop()` + orphaned
pause/resume events. Until the accumulator is rewritten, we want the DB to
reject future negative writes loudly instead of silently storing impossible
values.

Constraints are added with NOT VALID so existing negative rows are not
rejected — they stay in place until a separate cleanup pass re-derives
those values from `rep_session_events`. All NEW writes are checked.

Guarded by information_schema lookup so re-running the migration is a
no-op (idempotent).

Revision ID: 119_add_rep_daily_stats_nonneg_checks
Revises: 118_backfill_legacy_transfer_outcomes
Create Date: 2026-04-21
"""

from alembic import op
import sqlalchemy as sa


revision = '119_add_rep_daily_stats_nonneg_checks'
down_revision = '118_backfill_legacy_transfer_outcomes'
branch_labels = None
depends_on = None


TABLE = 'rep_daily_stats'

CHECKS = [
    ('ck_rep_daily_stats_session_time_nonneg', 'total_session_time_seconds >= 0'),
    ('ck_rep_daily_stats_available_time_nonneg', 'total_available_time_seconds >= 0'),
    ('ck_rep_daily_stats_paused_time_nonneg', 'total_paused_time_seconds >= 0'),
]


def upgrade() -> None:
    for name, expr in CHECKS:
        # Idempotent via Postgres DO block — swallows duplicate_object
        # so re-running the migration is a no-op.
        op.execute(
            f"DO $$ BEGIN "
            f"  ALTER TABLE {TABLE} "
            f"  ADD CONSTRAINT {name} CHECK ({expr}) NOT VALID; "
            f"EXCEPTION WHEN duplicate_object THEN NULL; "
            f"END $$;"
        )


def downgrade() -> None:
    for name, _ in CHECKS:
        op.execute(f"ALTER TABLE {TABLE} DROP CONSTRAINT IF EXISTS {name}")
