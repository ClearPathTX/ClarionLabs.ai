"""Add facility_id to notifications (Epic 12 Phase D2).

Anomaly notifications are detected per campaign/account, which maps to a
facility via the FacilityResolver. Stamping that facility on the
notification at write time lets Pulse's /anomalies endpoint filter by the
selected facility cheaply (no read-time entity resolution).

NULL = not facility-attributable (org-level notification) or a legacy row
written before this column existed. The /anomalies read keeps a resolver
fallback for NULL legacy rows so nothing disappears mid-transition.

Idempotent: ADD COLUMN IF NOT EXISTS + CREATE INDEX IF NOT EXISTS.

Revision ID: 239_add_facility_id_to_notifications
Revises: 238_add_facility_id_to_command_center_snapshots
Create Date: 2026-05-30
"""
from typing import Sequence, Union

from alembic import op
from sqlalchemy import text


revision: str = "239_add_facility_id_to_notifications"
down_revision: Union[str, None] = "238_add_facility_id_to_command_center_snapshots"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        text(
            """
            ALTER TABLE notifications
              ADD COLUMN IF NOT EXISTS facility_id VARCHAR(36)
              REFERENCES facilities(id) ON DELETE SET NULL
            """
        )
    )
    op.execute(
        text(
            """
            CREATE INDEX IF NOT EXISTS ix_notifications_facility_id
              ON notifications(facility_id)
            """
        )
    )


def downgrade() -> None:
    op.execute(text("DROP INDEX IF EXISTS ix_notifications_facility_id"))
    op.execute(text("ALTER TABLE notifications DROP COLUMN IF EXISTS facility_id"))
