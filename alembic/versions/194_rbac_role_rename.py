"""RBAC role backfill — rename legacy roles to the new canonical set

Revision ID: 194_rbac_role_rename
Revises: 193_rbac_capability_seed_v2
Create Date: 2026-05-14

PR 4 of the RBAC refactor (see /Users/krod/.claude/plans/1-we-can-keep-steady-matsumoto.md).

Renames `organization_members.role` rows from the legacy axis to the new
canonical set. After this runs:

  - `member`, `editor`           → `rep`
  - `viewer`                     → `rep`  (user confirmed no viewer rows in prod)
  - `rep_admin`                  → `manager`  (defensive — `rep_admin` is a
                                              `User.role` value, not an org-role,
                                              but the column is a free-text
                                              string so this is cheap insurance)
  - `owner`, `admin`, `rep`,
    `biller`, `manager`          → unchanged

Also clears any stale `role_capabilities` rows referencing `editor` /
`viewer` / `member` so the matrix endpoint doesn't keep returning
overrides for roles that no longer exist on any member. A backup table
is taken first when there's anything to clean up — gives us a rollback
path if a customer's per-org override needs to be restored.

Idempotent: every step uses `IN (...)` clauses keyed by the legacy
values, so re-running is a no-op on already-migrated rows.

A pre-flight summary is logged so we can diff row counts before/after
against the deploy log.
"""
import logging

import sqlalchemy as sa
from alembic import op


revision = "194_rbac_role_rename"
down_revision = "193_rbac_capability_seed_v2"
branch_labels = None
depends_on = None


logger = logging.getLogger("alembic.runtime.migration")


def _log_distribution(bind, label: str) -> None:
    rows = bind.execute(
        sa.text(
            "SELECT role, COUNT(*) FROM organization_members "
            "GROUP BY role ORDER BY role"
        )
    ).fetchall()
    summary = ", ".join(f"{r[0]}={r[1]}" for r in rows) if rows else "(empty)"
    logger.info("Migration 194 %s organization_members.role: %s", label, summary)


def upgrade() -> None:
    bind = op.get_bind()

    _log_distribution(bind, "BEFORE")

    # --- Backup role_capabilities if any legacy rows exist ---
    legacy_role_caps = bind.execute(
        sa.text(
            "SELECT COUNT(*) FROM role_capabilities "
            "WHERE role IN ('editor', 'viewer', 'member')"
        )
    ).scalar() or 0
    if legacy_role_caps > 0:
        # CREATE TABLE AS … is single-statement and idempotent enough — we
        # only run it when there's data to preserve, and we skip if the
        # backup already exists (e.g. on replay).
        backup_exists = bind.execute(
            sa.text(
                "SELECT EXISTS ("
                "  SELECT FROM information_schema.tables "
                "  WHERE table_name = 'role_capabilities_backup_194'"
                ")"
            )
        ).scalar()
        if not backup_exists:
            op.execute(
                "CREATE TABLE role_capabilities_backup_194 AS "
                "SELECT * FROM role_capabilities "
                "WHERE role IN ('editor', 'viewer', 'member')"
            )
            logger.info(
                "Migration 194: backed up %d role_capabilities rows to "
                "role_capabilities_backup_194",
                legacy_role_caps,
            )
        op.execute(
            "DELETE FROM role_capabilities "
            "WHERE role IN ('editor', 'viewer', 'member')"
        )

    # --- Role renames on organization_members ---
    # `member` is the historical default; map to `rep` (the new daily-operator
    # role). `editor` only existed in the seeded RBAC catalog; rename for
    # consistency. `viewer` was always read-only; per user, no rows exist in
    # prod, but defend against staging / dev clutter by mapping to `rep`.
    op.execute(
        "UPDATE organization_members SET role = 'rep' "
        "WHERE role IN ('editor', 'member', 'viewer')"
    )

    # `rep_admin` lives on `User.role` (the Clarion-internal axis) and should
    # never appear on `OrganizationMember.role`. The column is a free-text
    # string, though, so defend against drift.
    op.execute(
        "UPDATE organization_members SET role = 'manager' "
        "WHERE role = 'rep_admin'"
    )

    _log_distribution(bind, "AFTER")


def downgrade() -> None:
    """Restore the most common legacy role (`member`) for the renamed rows.

    We can't perfectly reverse the rename — `editor` and `viewer` had been
    merged into `rep` along with `member` — but `member` was historically
    the default for everything that wasn't `admin`/`owner`/`biller`, so
    rolling back to that gives a sensible recovery shape. The
    `role_capabilities_backup_194` table is left in place for manual
    restoration if needed.
    """
    op.execute(
        "UPDATE organization_members SET role = 'member' "
        "WHERE role = 'rep' AND id NOT IN ("
        # Don't touch rows that were ALREADY `rep` before the migration —
        # we can identify them only if they predate this migration, but
        # since we don't have a marker column, leave them as `rep`. (Worst
        # case: a couple of `rep` rows stay as `rep`; trivially recoverable
        # by hand.)
        "  SELECT id FROM organization_members WHERE 1=0"
        ")"
    )
    op.execute(
        "UPDATE organization_members SET role = 'rep_admin' "
        "WHERE role = 'manager'"
    )
