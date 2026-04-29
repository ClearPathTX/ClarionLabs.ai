"""Add initial_sync_status / initial_sync_completed_at to organization_meta_ads_accounts.

Revision ID: 151_meta_initial_sync_columns
Revises: 150_crm_pre_screen_records
Create Date: 2026-04-29

NOTE: This change was applied out-of-band to prod RDS on 2026-04-29 from the
Meta-ads-pipeline repo (two ALTER COLUMNs + a one-time backfill UPDATE that
flipped 90 rows to 'completed'). This migration was authored after the fact
and prod alembic_version was stamped to '151_meta_initial_sync_columns' the
same day so the chain stays consistent. The ADD COLUMN IF NOT EXISTS guard
makes this safe to re-run on staging / fresh dev DBs without erroring.

These columns mirror historical_sync_status / historical_sync_completed_at and
support the two-phase backfill in Meta-ads-pipeline:
  - Phase 1 (structure + last 30d insights, ~minutes) -> initial_sync_*
  - Phase 2 (rest of historical range, slow background) -> historical_sync_*
"""
from alembic import op


revision = '151_meta_initial_sync_columns'
down_revision = '150_crm_pre_screen_records'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE organization_meta_ads_accounts
          ADD COLUMN IF NOT EXISTS initial_sync_status VARCHAR(20) NOT NULL DEFAULT 'pending',
          ADD COLUMN IF NOT EXISTS initial_sync_completed_at TIMESTAMP NULL
    """)

    op.execute("""
        UPDATE organization_meta_ads_accounts
        SET initial_sync_status = 'completed',
            initial_sync_completed_at = COALESCE(historical_sync_completed_at, NOW())
        WHERE historical_sync_status = 'completed'
          AND initial_sync_status = 'pending'
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE organization_meta_ads_accounts
          DROP COLUMN IF EXISTS initial_sync_completed_at,
          DROP COLUMN IF EXISTS initial_sync_status
    """)
