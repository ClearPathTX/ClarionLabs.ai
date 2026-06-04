"""Add confidence column to bcbs_prefix_mappings for data-driven prefix resolution.

Revision ID: 218_bcbs_prefix_confidence
Revises: 237_crm_phone_unique_partial

NOTE (merge 2026-06-04): originally chained off 217_ctm_call_transfer_schema, but
main advanced the head to 237_crm_phone_unique_partial while this branch was open.
Re-chained off 237 to keep a single linear head. The revision ID is intentionally
left as "218_bcbs_prefix_confidence" so the deploy runbook's manual
`UPDATE alembic_version` recovery command stays valid; only the file prefix was
bumped to 238_ to reflect true chain order.

The bcbs_prefix_mappings table (migration 212) is being promoted from a
learned-only cache into the single source of truth for BCBS alpha-prefix → home
plan resolution (ClickUp 86e1g2x35). A `confidence` score lets the resolver
distinguish canonical rows (seeded from the curated list, confidence 100) from
observation-learned rows (confidence ~50, trusted only above a corroboration
threshold) and drives the quarterly review/promotion workflow.

Canonical seed rows are loaded separately by scripts/seed_bcbs_prefixes.py
(imports the live BCBS_ALPHA_PREFIX_MAP) so this migration stays self-contained
and immutable.

Idempotent: ADD COLUMN IF NOT EXISTS.
"""

from alembic import op


revision = "218_bcbs_prefix_confidence"
down_revision = "237_crm_phone_unique_partial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE bcbs_prefix_mappings ADD COLUMN IF NOT EXISTS confidence SMALLINT"
    )
    # Backfill any pre-existing rows so the resolver's confidence gate has a value
    # to evaluate: canonical/seed rows are fully trusted (100); learned/observed
    # rows get the observed floor (50) and are then additionally gated on seen_count.
    op.execute(
        """
        UPDATE bcbs_prefix_mappings
        SET confidence = CASE WHEN source IN ('manual', 'seed') THEN 100 ELSE 50 END
        WHERE confidence IS NULL
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE bcbs_prefix_mappings DROP COLUMN IF EXISTS confidence")
