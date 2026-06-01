"""Pitch 1 / Pitch 2 rep user-FK columns (Issue 7 follow-up).

Revision ID: 230_pitch_by_user_fk
Revises: 229_perf_myleads_indexes
Create Date: 2026-06-01

What this does
--------------
Flagler client feedback 2026-06-01: the Pitch 1 / Pitch 2 slots in the Lead
Information section need a "who pitched" rep selector alongside the existing
pitch script text columns. Pattern matches Closer / Insurance Obtained By /
PA Completed By from migration 225.

    pitch_1_by_user_id  INTEGER  — rep who delivered pitch 1
    pitch_2_by_user_id  INTEGER  — rep who delivered pitch 2

Each gets a partial index for cheap resolveUserName JOINs.

The existing pitch_1 / pitch_2 TEXT columns are kept (no data migration).
The UI renders the rep dropdown alongside the script text.

Idempotency
-----------
ADD COLUMN IF NOT EXISTS — safe to replay.
"""
from alembic import op
import sqlalchemy as sa


revision = "230_pitch_by_user_fk"
down_revision = "229_perf_myleads_indexes"
branch_labels = None
depends_on = None


_NEW_USER_FK_COLUMNS = [
    "pitch_1_by_user_id",
    "pitch_2_by_user_id",
]


def upgrade() -> None:
    conn = op.get_bind()

    for col_name in _NEW_USER_FK_COLUMNS:
        conn.execute(sa.text(
            f"ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS "
            f"{col_name} INTEGER NULL"
        ))
        index_name = f"ix_crm_enh_{col_name[:-8]}"  # strip "_user_id" suffix
        if len(index_name) > 63:
            index_name = index_name[:63]
        conn.execute(sa.text(
            f"CREATE INDEX IF NOT EXISTS {index_name} "
            f"ON crm_enhancement ({col_name}) "
            f"WHERE {col_name} IS NOT NULL"
        ))


def downgrade() -> None:
    conn = op.get_bind()

    for col_name in reversed(_NEW_USER_FK_COLUMNS):
        index_name = f"ix_crm_enh_{col_name[:-8]}"
        if len(index_name) > 63:
            index_name = index_name[:63]
        conn.execute(sa.text(f"DROP INDEX IF EXISTS {index_name}"))
        conn.execute(sa.text(
            f"ALTER TABLE crm_enhancement DROP COLUMN IF EXISTS {col_name}"
        ))
