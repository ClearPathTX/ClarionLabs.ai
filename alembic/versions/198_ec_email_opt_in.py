"""Add EC email opt-in flags to crm_enhancement.

Revision ID: 198_ec_email_opt_in
Revises: 197_merge_rbac_and_vob_heads

Adds ec1_email_opt_in and ec2_email_opt_in boolean columns so the admit
trigger can respect each emergency contact's consent independently
(mirrors the existing patient_email_opt_in gate). Default TRUE preserves
current behavior — welcome letters keep going out to ECs whose email is
on file unless someone explicitly unchecks the opt-in on the lead detail.

Idempotent: ADD COLUMN IF NOT EXISTS so CPTS Backend can replay safely.
"""

import sqlalchemy as sa
from alembic import op


revision = "198_ec_email_opt_in"
down_revision = "197_merge_rbac_and_vob_heads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE crm_enhancement "
        "ADD COLUMN IF NOT EXISTS ec1_email_opt_in BOOLEAN NOT NULL DEFAULT TRUE"
    )
    op.execute(
        "ALTER TABLE crm_enhancement "
        "ADD COLUMN IF NOT EXISTS ec2_email_opt_in BOOLEAN NOT NULL DEFAULT TRUE"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE crm_enhancement DROP COLUMN IF EXISTS ec2_email_opt_in")
    op.execute("ALTER TABLE crm_enhancement DROP COLUMN IF EXISTS ec1_email_opt_in")
