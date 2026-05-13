"""Add ben_eligibility_check_id to crm_vob_records.

Revision ID: 174_vob_record_ben_check_link
Revises: 173_ben_payer_error_surfacing

Links each VOB workflow record to the BenEligibilityCheck that spawned it,
so the biller queue drawer can display read-only Stedi data alongside
editable biller fields.  Manual VOBs (no B.E.N. check) will have NULL.

Re-numbered from 173 to 174 to resolve a dual-head situation where two
migrations both pointed at 172 as their down_revision. Re-parented to
173_ben_payer_error_surfacing so the chain stays linear.
"""

from alembic import op
import sqlalchemy as sa

revision = "174_vob_record_ben_check_link"
down_revision = "173_ben_payer_error_surfacing"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "crm_vob_records",
        sa.Column("ben_eligibility_check_id", sa.String(36), nullable=True),
    )
    op.create_index(
        "ix_crm_vob_records_ben_check_id",
        "crm_vob_records",
        ["ben_eligibility_check_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_crm_vob_records_ben_check_id", table_name="crm_vob_records")
    op.drop_column("crm_vob_records", "ben_eligibility_check_id")
