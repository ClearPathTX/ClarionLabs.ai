"""Make crm_vob_records.ben_eligibility_check_id uniquely-mappable.

Revision ID: 196_unique_vob_ben_check
Revises: 195_vob_full_parsed_columns

Replaces the non-unique index from migration 174 with a partial UNIQUE
index. Manual VOBs (no eligibility check) keep NULL and remain unique-
exempt; promoted-from-check VOBs can't double up.

Why partial: many manual VOB records have ben_eligibility_check_id=NULL.
A plain UNIQUE constraint would reject more than one NULL on most
backends, breaking historical and future manual creates.

Why now: the auto-create-on-Stedi path was replaced with an explicit
"Add to VOB Queue" button. Two simultaneous clicks could otherwise
insert two CRMVOBRecord rows pointing at the same eligibility check.

Pre-flight: rejects the upgrade if any duplicates already exist (from
the old auto-create race window). Operator resolves manually, then
re-runs.
"""

import sqlalchemy as sa
from alembic import op


revision = "196_unique_vob_ben_check"
down_revision = "195_vob_full_parsed_columns"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    dupes = bind.execute(
        sa.text(
            """
            SELECT ben_eligibility_check_id, COUNT(*) AS n
            FROM crm_vob_records
            WHERE ben_eligibility_check_id IS NOT NULL
            GROUP BY ben_eligibility_check_id
            HAVING COUNT(*) > 1
            LIMIT 20
            """
        )
    ).fetchall()
    if dupes:
        raise RuntimeError(
            "Cannot create unique index — found "
            f"{len(dupes)} duplicate ben_eligibility_check_id values in "
            f"crm_vob_records. Examples (check_id, count): {dupes}. "
            "Resolve duplicates manually (keep newest per check_id, delete "
            "older rows) and re-run migration 196."
        )

    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_crm_vob_records_ben_check_id "
        "ON crm_vob_records (ben_eligibility_check_id) "
        "WHERE ben_eligibility_check_id IS NOT NULL"
    )
    op.execute("DROP INDEX IF EXISTS ix_crm_vob_records_ben_check_id")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_crm_vob_records_ben_check_id")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_crm_vob_records_ben_check_id "
        "ON crm_vob_records (ben_eligibility_check_id)"
    )
