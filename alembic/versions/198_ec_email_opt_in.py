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


def _target_table(conn) -> str:
    """Return the actual lead-detail table name in this DB.

    Epic 12 (feature/multi-facility-epic) renames `crm_enhancement` →
    `crm_leads` in migration 218. When 198 runs ahead of 218 (main's
    original order) the original name is correct; when 198 runs *after*
    218 (the order alembic picks after Epic 12 merges main back in via
    230), the table is already `crm_leads`. Detect at runtime so this
    migration works under both orderings.
    """
    from sqlalchemy import text as _text

    row = conn.execute(
        _text("SELECT to_regclass('public.crm_enhancement')")
    ).fetchone()
    if row and row[0]:
        return "crm_enhancement"
    return "crm_leads"


def upgrade() -> None:
    conn = op.get_bind()
    tbl = _target_table(conn)
    op.execute(
        f"ALTER TABLE {tbl} "
        "ADD COLUMN IF NOT EXISTS ec1_email_opt_in BOOLEAN NOT NULL DEFAULT TRUE"
    )
    op.execute(
        f"ALTER TABLE {tbl} "
        "ADD COLUMN IF NOT EXISTS ec2_email_opt_in BOOLEAN NOT NULL DEFAULT TRUE"
    )


def downgrade() -> None:
    conn = op.get_bind()
    tbl = _target_table(conn)
    op.execute(f"ALTER TABLE {tbl} DROP COLUMN IF EXISTS ec2_email_opt_in")
    op.execute(f"ALTER TABLE {tbl} DROP COLUMN IF EXISTS ec1_email_opt_in")
