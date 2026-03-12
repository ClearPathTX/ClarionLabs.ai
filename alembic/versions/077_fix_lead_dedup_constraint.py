"""Add partial unique index on (organization_id, meta_lead_id) to
power_dialer_leads to prevent duplicate Meta leads at the DB level.

The existing constraint uq_power_dialer_lead_source on (meta_lead_id, form_id)
is missing organization_id and doesn't handle NULLs properly. This partial
index only covers rows WHERE meta_lead_id IS NOT NULL, so non-Meta leads
(manual imports, etc.) are unaffected.

Revision ID: 077_fix_lead_dedup_constraint
Revises: 076_meta_ads_composite_pks
Create Date: 2026-03-11
"""
from alembic import op
from sqlalchemy import text

# revision identifiers
revision = '077_fix_lead_dedup_constraint'
down_revision = '076_meta_ads_composite_pks'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()

    # Check if index already exists (idempotent)
    result = conn.execute(text(
        "SELECT 1 FROM pg_indexes WHERE indexname = 'uq_power_dialer_leads_org_meta_lead'"
    )).fetchone()

    if not result:
        op.execute(text("""
            CREATE UNIQUE INDEX uq_power_dialer_leads_org_meta_lead
            ON power_dialer_leads (organization_id, meta_lead_id)
            WHERE meta_lead_id IS NOT NULL
        """))


def downgrade() -> None:
    op.execute(text("DROP INDEX IF EXISTS uq_power_dialer_leads_org_meta_lead"))
