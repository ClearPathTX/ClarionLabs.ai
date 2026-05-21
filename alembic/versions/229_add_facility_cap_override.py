"""Add facility_cap_override to organizations (Epic 12 Phase 6).

Sales/admin override path for the per-tier facility cap. NULL means "use
the tier default from `app/core/tiers.py`"; an integer overrides it.

Used by `app/services/facility_tier_service.get_facility_cap` to grandfather
enterprise customers without forcing a tier upgrade.

Idempotent: uses `ADD COLUMN IF NOT EXISTS` so CPTS replays are safe.

Revision ID: 229_add_facility_cap_override
Revises: 228_create_facility_goals
Create Date: 2026-05-21
"""
from typing import Sequence, Union

from alembic import op
from sqlalchemy import text


# revision identifiers, used by Alembic.
revision: str = "229_add_facility_cap_override"
down_revision: Union[str, None] = "228_create_facility_goals"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        text(
            """
            ALTER TABLE organizations
            ADD COLUMN IF NOT EXISTS facility_cap_override INTEGER
            """
        )
    )


def downgrade() -> None:
    op.execute(
        text(
            """
            ALTER TABLE organizations
            DROP COLUMN IF EXISTS facility_cap_override
            """
        )
    )
