"""RBAC capability catalog v2 — seed new capabilities for manager/rep/biller roles

Revision ID: 193_rbac_capability_seed_v2
Revises: 192_backfill_vob_status_from_eligibility
Create Date: 2026-05-14

PR 1 of the RBAC refactor (see /Users/krod/.claude/plans/1-we-can-keep-steady-matsumoto.md).

This migration is additive only — it inserts the new capability rows added
to `app.core.capability_catalog.CAPABILITIES` (the v2 expansion that covers
dialer admin, dialer KPI, dialer rep mgmt, SynthReport, B.E.N., integrations,
audit log, etc.) into the `capabilities` table.

Uses the shared `seed_capabilities(bind)` helper so this migration and the
original 188 catalog seed call the same idempotent INSERT ... ON CONFLICT
DO NOTHING block. Re-running this migration is a no-op on existing rows.

It also includes a pre-flight assertion: there should be no `viewer` rows in
`organization_members` today (user confirmed in planning). The check is
informational — it logs a warning but does not raise — so the migration
remains replay-safe even if a future tenant somehow gets seeded with
`viewer`. The actual `viewer` rename happens in migration 194 (separate PR).
"""
import logging

import sqlalchemy as sa
from alembic import op


revision = "193_rbac_capability_seed_v2"
down_revision = "192_backfill_vob_status_from_eligibility"
branch_labels = None
depends_on = None


logger = logging.getLogger("alembic.runtime.migration")


def upgrade() -> None:
    bind = op.get_bind()

    # --- Pre-flight: surface any unexpected `viewer` rows ---
    # No tenant should have viewer members at this point per planning. If
    # there are any, the upcoming 193 backfill will map them to `rep`; log
    # them now so we can audit before that ships.
    result = bind.execute(
        sa.text("SELECT COUNT(*) FROM organization_members WHERE role = 'viewer'")
    ).scalar()
    if result and result > 0:
        logger.warning(
            "Migration 192: found %d organization_members with role='viewer'. "
            "Migration 193 will rename these to 'rep'. Audit the affected "
            "orgs before that backfill ships.",
            result,
        )

    # --- Seed the expanded catalog ---
    # Idempotent — ON CONFLICT (key) DO NOTHING leaves existing rows intact
    # and inserts only the new capability keys.
    from app.core.capability_catalog import seed_capabilities
    seed_capabilities(bind)


def downgrade() -> None:
    # No-op. The catalog v2 inserts are additive and harmless; the new
    # capability keys have no per-org RoleCapability rows yet (those are
    # written lazily on first matrix toggle), so leaving the seed rows
    # in place on downgrade is safe.
    pass
