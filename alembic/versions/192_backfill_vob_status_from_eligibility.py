"""Backfill crm_vob_records.status from linked BenEligibilityCheck.

Revision ID: 192_backfill_vob_status_from_eligibility
Revises: 191_ben_policy_ranking

Historical auto-created VOB records hardcoded status='sent' even when the
linked eligibility check already had a clear Active/Inactive/error verdict.
This migration walks the existing rows and applies the same derivation logic
the new auto-create path uses (app/services/vob_status_service.py).

Scope guards:
  * Only touches crm_vob_records with status='sent' AND non-null
    ben_eligibility_check_id (i.e. only auto-created, never-touched rows).
  * Skips rows whose linked check has status != 'success' AND has no
    is_active / coverage_status data — those are mid-flight checks that
    should stay 'sent' until the request completes.
  * Updates lead.vob_status / vob_verified in lockstep so the two columns
    stop disagreeing about vocabulary.

Idempotent: re-running is a no-op because the WHERE clause requires
status='sent', which we move rows out of.
"""

from alembic import op
import sqlalchemy as sa


revision = "192_backfill_vob_status_from_eligibility"
down_revision = "191_ben_policy_ranking"
branch_labels = None
depends_on = None


# Mirrors app/services/vob_status_service.derive_vob_status_from_eligibility.
# Kept inline so the migration is self-contained and survives later refactors
# of the service module.
_DERIVATION_SQL = """
WITH derived AS (
    SELECT
        v.id AS vob_id,
        v.lead_id,
        CASE
            WHEN LOWER(COALESCE(c.status, '')) IN ('error', 'timeout')
                THEN 'in_progress'
            WHEN c.is_active IS TRUE
                THEN 'pending_approval'
            WHEN c.is_active IS FALSE
                THEN 'denied'
            WHEN LOWER(TRIM(COALESCE(c.coverage_status, ''))) = 'inactive'
                THEN 'denied'
            ELSE 'in_progress'
        END AS new_status,
        CASE
            WHEN LOWER(COALESCE(c.status, '')) IN ('error', 'timeout') THEN FALSE
            WHEN c.is_active IS FALSE THEN FALSE
            WHEN LOWER(TRIM(COALESCE(c.coverage_status, ''))) = 'inactive' THEN FALSE
            ELSE NULL
        END AS new_vob_verified
    FROM crm_vob_records v
    -- `ben_eligibility_checks.id` is uuid in prod; `crm_vob_records.ben_eligibility_check_id`
    -- is varchar(36). Postgres refuses the implicit cast — apply ::text.
    JOIN ben_eligibility_checks c ON c.id::text = v.ben_eligibility_check_id
    WHERE v.status = 'sent'
      AND v.ben_eligibility_check_id IS NOT NULL
      -- Skip mid-flight checks: only backfill when we actually have a verdict.
      AND (
          c.status IN ('success', 'error', 'timeout')
          OR c.is_active IS NOT NULL
          OR c.coverage_status IS NOT NULL
      )
)
"""


def upgrade() -> None:
    bind = op.get_bind()

    # 1) Update crm_vob_records.status
    bind.execute(sa.text(_DERIVATION_SQL + """
        UPDATE crm_vob_records v
        SET status = d.new_status,
            updated_at = NOW()
        FROM derived d
        WHERE v.id = d.vob_id
          AND v.status = 'sent';
    """))

    # 2) Update lead.vob_status to the canonical VOB vocabulary, in lockstep.
    #    Only writes when the lead currently has a coverage_status-vocabulary
    #    value (Active / Inactive / Mixed / Unknown / checked / NULL) — we
    #    leave canonical values alone because they came from a manual PATCH
    #    that's already authoritative.
    bind.execute(sa.text(_DERIVATION_SQL + """
        UPDATE crm_enhancement l
        SET vob_status = d.new_status,
            vob_verified = COALESCE(d.new_vob_verified, l.vob_verified)
        FROM derived d
        WHERE l.id = d.lead_id
          AND (
              l.vob_status IS NULL
              OR l.vob_status IN ('Active', 'Inactive', 'Mixed', 'Unknown', 'checked')
          );
    """))


def downgrade() -> None:
    # No reliable rollback — we don't know which rows were originally 'sent'
    # vs reached non-'sent' through this migration. Leaving a no-op so a
    # downgrade doesn't silently revert legitimate manual workflow moves.
    pass
