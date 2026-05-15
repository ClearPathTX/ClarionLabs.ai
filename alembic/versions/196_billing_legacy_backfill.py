"""Billing tier rollout: add is_legacy flag + backfill existing orgs to Operator.

Revision ID: 196_billing_legacy_backfill
Revises: 195_merge_rbac_and_vob_heads
Create Date: 2026-05-14

Phase (a) of the Clarion billing rollout. Three changes:

  1. Add `organizations.is_legacy BOOLEAN NOT NULL DEFAULT false`.
     Marks pre-launch customers so the UI shows a "Founding customer" badge
     and the Stripe webhook treats them as never-charge.

  2. Set `is_legacy = true` for every existing org. Any org created before
     this migration ran is, by definition, a pre-launch customer who
     shouldn't be charged.

  3. Backfill `subscription_tier` for legacy orgs:
        - 'operator' for every legacy org. They get full Operator-tier
          feature access (highest VOB + token caps in the self-serve
          catalog) at no charge. This honors the user's directive that
          existing orgs should not be getting charged.
     The legacy tier values 'internal', 'free', 'professional' are mapped:
        - 'internal'       → 'operator'  (ClearPath-internal staff org)
        - 'professional'   → 'operator'  (paying-like-Pro-tier value)
        - 'free'           → 'operator'  (trial-y value)
        - other / NULL     → 'operator'  (defensive)
     Stripe never charged any of these orgs (no Stripe account active yet),
     so we promote everyone to Operator-equivalent access uniformly.

  4. Set `subscription_status = 'active'` for every legacy org. The trial
     dunning ladder doesn't apply to grandfathered customers — they're not
     on a clock.

Idempotent: re-running the migration is a no-op because the column-add is
guarded by an information_schema check, and the UPDATE only flips rows
that aren't already legacy.

Future orgs (created after this migration runs) will default to
`is_legacy = false` via the column server_default; they'll go through the
normal Stripe-trial flow when that ships.
"""
import logging

import sqlalchemy as sa
from alembic import op


revision = "196_billing_legacy_backfill"
down_revision = "195_merge_rbac_and_vob_heads"
branch_labels = None
depends_on = None


logger = logging.getLogger("alembic.runtime.migration")


def upgrade() -> None:
    bind = op.get_bind()

    # --- 1. Add the column if it doesn't exist ---
    has_column = bind.execute(
        sa.text(
            "SELECT EXISTS ("
            "  SELECT 1 FROM information_schema.columns "
            "  WHERE table_name = 'organizations' AND column_name = 'is_legacy'"
            ")"
        )
    ).scalar()
    if not has_column:
        op.add_column(
            "organizations",
            sa.Column(
                "is_legacy",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("false"),
            ),
        )
        logger.info("Migration 196: added organizations.is_legacy column")

    # --- 2. Log the pre-backfill distribution so we can audit later ---
    pre_rows = bind.execute(
        sa.text(
            "SELECT subscription_tier, subscription_status, COUNT(*) "
            "FROM organizations GROUP BY subscription_tier, subscription_status "
            "ORDER BY subscription_tier, subscription_status"
        )
    ).fetchall()
    pre_summary = ", ".join(f"{r[0]}/{r[1]}={r[2]}" for r in pre_rows) or "(empty)"
    logger.info("Migration 196 BEFORE: %s", pre_summary)

    # --- 3. Backfill: every org currently in the table becomes legacy/operator/active ---
    # The WHERE clause guards re-runs by only touching rows that aren't
    # already marked legacy. The migration is run once in production, but
    # CPTS shares the DB and may replay the alembic_version table.
    result = bind.execute(
        sa.text(
            "UPDATE organizations "
            "SET is_legacy = TRUE, "
            "    subscription_tier = 'operator', "
            "    subscription_status = 'active' "
            "WHERE is_legacy = FALSE"
        )
    )
    logger.info(
        "Migration 196: backfilled %d organizations to legacy/operator/active",
        result.rowcount,
    )

    post_rows = bind.execute(
        sa.text(
            "SELECT subscription_tier, subscription_status, is_legacy, COUNT(*) "
            "FROM organizations GROUP BY subscription_tier, subscription_status, is_legacy "
            "ORDER BY is_legacy DESC, subscription_tier, subscription_status"
        )
    ).fetchall()
    post_summary = (
        ", ".join(f"{r[0]}/{r[1]}/legacy={r[2]}={r[3]}" for r in post_rows)
        or "(empty)"
    )
    logger.info("Migration 196 AFTER: %s", post_summary)


def downgrade() -> None:
    """Restore the pre-backfill subscription state on a best-effort basis.

    We can't perfectly reverse the rename (legacy tier strings 'internal',
    'free', 'professional' were collapsed into 'operator'), so downgrade
    leaves the tier values where they are and only drops the column. If
    a real revert is needed, restore from the pre-deploy pg_dump.
    """
    bind = op.get_bind()
    has_column = bind.execute(
        sa.text(
            "SELECT EXISTS ("
            "  SELECT 1 FROM information_schema.columns "
            "  WHERE table_name = 'organizations' AND column_name = 'is_legacy'"
            ")"
        )
    ).scalar()
    if has_column:
        op.drop_column("organizations", "is_legacy")
