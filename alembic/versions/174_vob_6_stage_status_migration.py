"""Migrate VOB records from 5-status to 6-stage workflow.

Revision ID: 174_vob_6_stage_status_migration
Revises: 173_vob_record_ben_check_link

Maps old statuses to new:
  working  -> in_progress
  complete -> approved

No schema change needed — status is String(50), not an enum.
New valid statuses: sent, in_progress, pending_approval, approved, approved_with_funds, denied, expired
"""

from alembic import op
import sqlalchemy as sa

revision = "174_vob_6_stage_status_migration"
down_revision = "173_vob_record_ben_check_link"


def upgrade():
    # Migrate existing records to new status values
    op.execute("UPDATE crm_vob_records SET status = 'in_progress' WHERE status = 'working'")
    op.execute("UPDATE crm_vob_records SET status = 'approved' WHERE status = 'complete'")

    # Update default from 'working' to 'sent'
    op.alter_column(
        "crm_vob_records",
        "status",
        server_default="sent",
    )


def downgrade():
    # Revert status values
    op.execute("UPDATE crm_vob_records SET status = 'working' WHERE status IN ('sent', 'in_progress', 'pending_approval')")
    op.execute("UPDATE crm_vob_records SET status = 'complete' WHERE status IN ('approved', 'approved_with_funds')")
    op.execute("UPDATE crm_vob_records SET status = 'denied' WHERE status = 'denied'")  # no-op, kept for completeness
    op.execute("UPDATE crm_vob_records SET status = 'expired' WHERE status = 'expired'")  # no-op, kept for completeness

    op.alter_column(
        "crm_vob_records",
        "status",
        server_default="working",
    )
