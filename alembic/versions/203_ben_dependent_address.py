"""Add ben_eligibility_checks.dependent_address JSONB column.

Revision ID: 203_ben_dependent_address
Revises: 202_ctm_reactor_tracking_source

When the patient is a dependent (e.g. a minor child on a parent's policy),
Stedi's 271 returns the patient's address under ``response.dependent.address``
rather than ``response.subscriber.address``. We were dropping it on the floor.
Storing it lets the VOB Details UI show the patient address regardless of
whether the patient sits in the subscriber or dependent slot.

Idempotent: ``ADD COLUMN IF NOT EXISTS``.
"""

from alembic import op


revision = "203_ben_dependent_address"
down_revision = "202_ctm_reactor_tracking_source"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE ben_eligibility_checks "
        "ADD COLUMN IF NOT EXISTS dependent_address JSONB"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE ben_eligibility_checks DROP COLUMN IF EXISTS dependent_address"
    )
