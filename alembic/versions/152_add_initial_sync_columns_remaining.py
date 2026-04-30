"""Add initial_sync_status / initial_sync_completed_at to the remaining
connected-account tables (Google Ads, GA4, Salesforce, CTM).

Revision ID: 152_add_initial_sync_columns_remaining
Revises: 151_meta_initial_sync_columns
Create Date: 2026-04-29

Symmetric counterpart to 151_meta_initial_sync_columns. Adds the same Phase-1
sync tracking pair to the other four connected-account tables so all platforms
share the historical_sync_* / initial_sync_* contract:
  - Phase 1 (structure + last 30d insights, ~minutes) -> initial_sync_*
  - Phase 2 (rest of historical range, slow background) -> historical_sync_*

NOTE: This migration was applied directly to prod RDS on 2026-04-29 via a
one-off ECS task (raw SQL + UPDATE alembic_version) and the chain was stamped
to '152_add_initial_sync_columns_remaining' the same day. The ADD COLUMN IF
NOT EXISTS / UPDATE-with-pending-filter guards make this safe to re-run on
staging / fresh dev DBs.

Column types mirror existing columns on each table:
  - google_ads / ga4: TIMESTAMP (DateTime without tz)
  - salesforce_objects / ctm: TIMESTAMPTZ (DateTime with tz)

The CTM table is owned by CPTS Backend and may not exist on a fresh local DB
of this repo; we guard with to_regclass so the migration is a no-op when
absent.

No DB-level enum / CHECK constraint exists on historical_sync_status, so the
new columns have none either.
"""
from alembic import op


revision = '152_add_initial_sync_columns_remaining'
down_revision = '151_meta_initial_sync_columns'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ---- organization_google_ads_accounts (TIMESTAMP) ----
    op.execute("""
        ALTER TABLE organization_google_ads_accounts
          ADD COLUMN IF NOT EXISTS initial_sync_status VARCHAR(50) NOT NULL DEFAULT 'pending',
          ADD COLUMN IF NOT EXISTS initial_sync_completed_at TIMESTAMP NULL
    """)
    op.execute("""
        UPDATE organization_google_ads_accounts
           SET initial_sync_status = 'completed',
               initial_sync_completed_at = historical_sync_completed_at
         WHERE historical_sync_status = 'completed'
           AND initial_sync_status = 'pending'
    """)

    # ---- organization_ga4_accounts (TIMESTAMP) ----
    op.execute("""
        ALTER TABLE organization_ga4_accounts
          ADD COLUMN IF NOT EXISTS initial_sync_status VARCHAR(50) NOT NULL DEFAULT 'pending',
          ADD COLUMN IF NOT EXISTS initial_sync_completed_at TIMESTAMP NULL
    """)
    op.execute("""
        UPDATE organization_ga4_accounts
           SET initial_sync_status = 'completed',
               initial_sync_completed_at = historical_sync_completed_at
         WHERE historical_sync_status = 'completed'
           AND initial_sync_status = 'pending'
    """)

    # ---- organization_salesforce_objects (TIMESTAMPTZ) ----
    op.execute("""
        ALTER TABLE organization_salesforce_objects
          ADD COLUMN IF NOT EXISTS initial_sync_status VARCHAR(50) NOT NULL DEFAULT 'pending',
          ADD COLUMN IF NOT EXISTS initial_sync_completed_at TIMESTAMPTZ NULL
    """)
    op.execute("""
        UPDATE organization_salesforce_objects
           SET initial_sync_status = 'completed',
               initial_sync_completed_at = historical_sync_completed_at
         WHERE historical_sync_status = 'completed'
           AND initial_sync_status = 'pending'
    """)

    # ---- organization_ctm_accounts (TIMESTAMPTZ, CPTS-owned table) ----
    op.execute("""
        DO $$
        BEGIN
          IF to_regclass('public.organization_ctm_accounts') IS NOT NULL THEN
            ALTER TABLE organization_ctm_accounts
              ADD COLUMN IF NOT EXISTS initial_sync_status VARCHAR(50) NOT NULL DEFAULT 'pending',
              ADD COLUMN IF NOT EXISTS initial_sync_completed_at TIMESTAMPTZ NULL;

            UPDATE organization_ctm_accounts
               SET initial_sync_status = 'completed',
                   initial_sync_completed_at = historical_sync_completed_at
             WHERE historical_sync_status = 'completed'
               AND initial_sync_status = 'pending';
          END IF;
        END$$;
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE organization_google_ads_accounts
          DROP COLUMN IF EXISTS initial_sync_completed_at,
          DROP COLUMN IF EXISTS initial_sync_status
    """)
    op.execute("""
        ALTER TABLE organization_ga4_accounts
          DROP COLUMN IF EXISTS initial_sync_completed_at,
          DROP COLUMN IF EXISTS initial_sync_status
    """)
    op.execute("""
        ALTER TABLE organization_salesforce_objects
          DROP COLUMN IF EXISTS initial_sync_completed_at,
          DROP COLUMN IF EXISTS initial_sync_status
    """)
    op.execute("""
        DO $$
        BEGIN
          IF to_regclass('public.organization_ctm_accounts') IS NOT NULL THEN
            ALTER TABLE organization_ctm_accounts
              DROP COLUMN IF EXISTS initial_sync_completed_at,
              DROP COLUMN IF EXISTS initial_sync_status;
          END IF;
        END$$;
    """)
