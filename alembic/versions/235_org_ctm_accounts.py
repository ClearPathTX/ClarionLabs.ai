"""Multi-account CTM support: extend organization_ctm_accounts + per-account reactors.

Revision ID: 235_org_ctm_accounts
Revises: 234_flagler_status_bulk_reassign
Create Date: 2026-06-02

Adds support for connecting MORE THAN ONE CallTrackingMetrics account to the
Meta -> CTM module. Reuses the EXISTING `organization_ctm_accounts` table (the
connected-account table the Connections page already uses to store CTM OAuth
connections — integer PK, sync-tracking columns, sibling of the Google Ads /
GA4 / Salesforce account tables). We do NOT create a parallel table.

Feature columns added to organization_ctm_accounts (guarded ADD COLUMN):
  - encrypted_access_key / encrypted_secret_key  (NULL on the env-backed default)
  - selected_ctm_reactor_ids (JSONB)             (NULL = sync all)
  - is_default (bool)                            (the env-backed Clearpath row)

ctm_form_reactors gets organization_ctm_account_id (INTEGER FK -> the table's
integer PK). Uniqueness moves from (organization_id, ctm_reactor_id) to
(organization_ctm_account_id, ctm_reactor_id) — the same reactor id can exist
under two accounts.

Data (Postgres only; SQLite/tests skip): mark the ClearPath org's existing CTM
account row as is_default, then backfill existing reactors to it.

Idempotent: ADD COLUMN IF NOT EXISTS, column/constraint guards, and
WHERE-filtered updates make this safe to re-run. The CTM table is guarded with
to_regclass so a fresh local DB without it is a no-op (mirrors migration 152).
"""
from alembic import op
import sqlalchemy as sa


revision = "235_org_ctm_accounts"
down_revision = "234_flagler_status_bulk_reassign"
branch_labels = None
depends_on = None


CLEARPATH_ORG_ID = "00000000-0000-4000-a000-000000000001"


def upgrade() -> None:
    conn = op.get_bind()
    is_pg = conn.dialect.name == "postgresql"

    if not is_pg:
        # SQLite/tests build the schema from the model metadata directly, so the
        # feature columns + FK already exist there. Nothing to do.
        return

    # ---- 1) Add feature columns to the existing organization_ctm_accounts ----
    # JSONB column type matches the model's JSON under Postgres. Guarded by
    # to_regclass so a DB without the (externally-created) table is a no-op.
    op.execute(
        """
        DO $$
        BEGIN
          IF to_regclass('public.organization_ctm_accounts') IS NOT NULL THEN
            ALTER TABLE organization_ctm_accounts
              ADD COLUMN IF NOT EXISTS encrypted_access_key TEXT NULL,
              ADD COLUMN IF NOT EXISTS encrypted_secret_key TEXT NULL,
              ADD COLUMN IF NOT EXISTS selected_ctm_reactor_ids JSONB NULL,
              ADD COLUMN IF NOT EXISTS is_default BOOLEAN NOT NULL DEFAULT false;
          END IF;
        END$$;
        """
    )

    # ---- 2) Add integer FK column on ctm_form_reactors -----------------------
    op.execute(
        """
        DO $$
        BEGIN
          IF to_regclass('public.ctm_form_reactors') IS NOT NULL THEN
            ALTER TABLE ctm_form_reactors
              ADD COLUMN IF NOT EXISTS organization_ctm_account_id INTEGER NULL;

            IF NOT EXISTS (
              SELECT 1 FROM pg_constraint WHERE conname = 'fk_ctm_reactor_org_ctm_account'
            ) THEN
              ALTER TABLE ctm_form_reactors
                ADD CONSTRAINT fk_ctm_reactor_org_ctm_account
                FOREIGN KEY (organization_ctm_account_id)
                REFERENCES organization_ctm_accounts (id) ON DELETE CASCADE;
            END IF;

            CREATE INDEX IF NOT EXISTS ix_ctm_form_reactors_org_ctm_account
              ON ctm_form_reactors (organization_ctm_account_id);
          END IF;
        END$$;
        """
    )

    # ---- 3) Mark the ClearPath org's CTM account row as the default ----------
    # The row already exists (created via the Connections flow). Pick the
    # earliest row for the org if there are several; only set when none is
    # flagged yet so re-runs are stable.
    op.execute(
        f"""
        DO $$
        DECLARE
          v_default_id INTEGER;
        BEGIN
          IF to_regclass('public.organization_ctm_accounts') IS NOT NULL THEN
            IF NOT EXISTS (
              SELECT 1 FROM organization_ctm_accounts
              WHERE organization_id = '{CLEARPATH_ORG_ID}' AND is_default = true
            ) THEN
              SELECT id INTO v_default_id
                FROM organization_ctm_accounts
               WHERE organization_id = '{CLEARPATH_ORG_ID}'
               ORDER BY id ASC
               LIMIT 1;

              IF v_default_id IS NOT NULL THEN
                UPDATE organization_ctm_accounts
                   SET is_default = true
                 WHERE id = v_default_id;
              END IF;
            END IF;

            -- ---- 4) Backfill existing reactors to the default account ----
            SELECT id INTO v_default_id
              FROM organization_ctm_accounts
             WHERE organization_id = '{CLEARPATH_ORG_ID}' AND is_default = true
             LIMIT 1;

            IF v_default_id IS NOT NULL AND to_regclass('public.ctm_form_reactors') IS NOT NULL THEN
              UPDATE ctm_form_reactors
                 SET organization_ctm_account_id = v_default_id
               WHERE organization_ctm_account_id IS NULL
                 AND organization_id = '{CLEARPATH_ORG_ID}';
            END IF;
          END IF;
        END$$;
        """
    )

    # ---- 5) Swap unique constraint on ctm_form_reactors ----------------------
    op.execute(
        """
        DO $$
        BEGIN
          IF to_regclass('public.ctm_form_reactors') IS NOT NULL THEN
            IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_ctm_form_reactor_org_id') THEN
              ALTER TABLE ctm_form_reactors DROP CONSTRAINT uq_ctm_form_reactor_org_id;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_ctm_form_reactor_account_id') THEN
              ALTER TABLE ctm_form_reactors
                ADD CONSTRAINT uq_ctm_form_reactor_account_id
                UNIQUE (organization_ctm_account_id, ctm_reactor_id);
            END IF;
          END IF;
        END$$;
        """
    )


def downgrade() -> None:
    conn = op.get_bind()
    if conn.dialect.name != "postgresql":
        return

    op.execute(
        """
        DO $$
        BEGIN
          IF to_regclass('public.ctm_form_reactors') IS NOT NULL THEN
            IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_ctm_form_reactor_account_id') THEN
              ALTER TABLE ctm_form_reactors DROP CONSTRAINT uq_ctm_form_reactor_account_id;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_ctm_form_reactor_org_id') THEN
              ALTER TABLE ctm_form_reactors
                ADD CONSTRAINT uq_ctm_form_reactor_org_id
                UNIQUE (organization_id, ctm_reactor_id);
            END IF;
            DROP INDEX IF EXISTS ix_ctm_form_reactors_org_ctm_account;
            IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_ctm_reactor_org_ctm_account') THEN
              ALTER TABLE ctm_form_reactors DROP CONSTRAINT fk_ctm_reactor_org_ctm_account;
            END IF;
            ALTER TABLE ctm_form_reactors DROP COLUMN IF EXISTS organization_ctm_account_id;
          END IF;

          IF to_regclass('public.organization_ctm_accounts') IS NOT NULL THEN
            ALTER TABLE organization_ctm_accounts
              DROP COLUMN IF EXISTS is_default,
              DROP COLUMN IF EXISTS selected_ctm_reactor_ids,
              DROP COLUMN IF EXISTS encrypted_secret_key,
              DROP COLUMN IF EXISTS encrypted_access_key;
          END IF;
        END$$;
        """
    )
