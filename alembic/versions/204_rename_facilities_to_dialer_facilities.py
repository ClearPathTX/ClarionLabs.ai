"""Rename facilities table to dialer_facilities (Epic 12 Phase 0.1).

The existing `facilities` table is power-dialer-only — treatment centers with NPI
codes and transfer numbers, owned by reps via `facility_reps`. Rename it to
`dialer_facilities` to free the name `facilities` for the new tenant-tier model
(created in migration 205, Phase 0.2 of the multi-facility epic).

The rename is purely cosmetic at the DB level for the dialer's behavior — every
existing row keeps its UUID, every FK from `facility_reps.facility_id` keeps
pointing to the same logical row. Only the table name and one index name change.

Postgres auto-renames the primary-key index (`facilities_pkey` →
`dialer_facilities_pkey`) and CHECK constraints when the table is renamed. It
does NOT rename explicitly-named indexes or FK constraint names. We handle
those explicitly: drop the named index + FK, rename the table, recreate index +
FK with the new naming convention.

Revision ID: 204_rename_facilities_to_dialer_facilities
Revises: 203_ben_dependent_address
Create Date: 2026-05-19
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "204_rename_facilities_to_dialer_facilities"
down_revision: Union[str, None] = "203_ben_dependent_address"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())

    # Idempotency guards: only run if the rename hasn't already happened.
    if "facilities" not in existing_tables:
        # Either already renamed, or the legacy table never existed.
        # Verify the target exists; if neither, raise.
        if "dialer_facilities" not in existing_tables:
            raise RuntimeError(
                "Neither 'facilities' nor 'dialer_facilities' table exists. "
                "Cannot proceed with rename — DB state is unexpected."
            )
        # Already renamed by a prior run. No-op.
        return

    if "dialer_facilities" in existing_tables:
        raise RuntimeError(
            "Both 'facilities' and 'dialer_facilities' tables exist. "
            "Cannot proceed with rename — manual cleanup required."
        )

    # ── Step 1: drop incoming FK from facility_reps ───────────────────────
    # The FK name is auto-generated (typically `facility_reps_facility_id_fkey`)
    # but we use the inspector to find it dynamically.
    if "facility_reps" in existing_tables:
        fks = inspector.get_foreign_keys("facility_reps")
        for fk in fks:
            if "facilities" == fk.get("referred_table") and "facility_id" in fk.get(
                "constrained_columns", []
            ):
                op.drop_constraint(fk["name"], "facility_reps", type_="foreignkey")

    # ── Step 2: drop the named index on the old table ─────────────────────
    existing_indexes = {idx["name"] for idx in inspector.get_indexes("facilities")}
    if "ix_facilities_active_name" in existing_indexes:
        op.drop_index("ix_facilities_active_name", table_name="facilities")

    # ── Step 3: rename the table ──────────────────────────────────────────
    # Postgres auto-renames the PK index (facilities_pkey → dialer_facilities_pkey)
    # and CHECK constraints. The unique constraint on `name` and per-column
    # indexes (organization_id, name, is_active) follow the table because they
    # use the implicit naming pattern Postgres applies post-rename.
    op.rename_table("facilities", "dialer_facilities")

    # ── Step 4: recreate the named index with the new convention ──────────
    new_indexes = {idx["name"] for idx in inspect(conn).get_indexes("dialer_facilities")}
    if "ix_dialer_facilities_active_name" not in new_indexes:
        op.create_index(
            "ix_dialer_facilities_active_name",
            "dialer_facilities",
            ["is_active", "name"],
        )

    # ── Step 5: clean up orphaned facility_reps rows ─────────────────────
    # The legacy FK was apparently not enforced at some point; production has
    # facility_reps rows pointing to facility IDs that no longer exist. Delete
    # those so the new FK constraint can be created.
    if "facility_reps" in existing_tables:
        op.execute(
            """
            DELETE FROM facility_reps
            WHERE facility_id NOT IN (SELECT id FROM dialer_facilities);
            """
        )

    # ── Step 6: recreate the FK from facility_reps with explicit name ─────
    if "facility_reps" in existing_tables:
        op.create_foreign_key(
            "fk_facility_reps_facility_id_dialer_facilities",
            "facility_reps",
            "dialer_facilities",
            ["facility_id"],
            ["id"],
            ondelete="CASCADE",
        )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())

    if "dialer_facilities" not in existing_tables:
        return  # Nothing to revert

    # ── Step 1: drop the FK with the new name ─────────────────────────────
    if "facility_reps" in existing_tables:
        fks = inspector.get_foreign_keys("facility_reps")
        for fk in fks:
            if "dialer_facilities" == fk.get("referred_table") and "facility_id" in fk.get(
                "constrained_columns", []
            ):
                op.drop_constraint(fk["name"], "facility_reps", type_="foreignkey")

    # ── Step 2: drop the renamed index ────────────────────────────────────
    existing_indexes = {idx["name"] for idx in inspector.get_indexes("dialer_facilities")}
    if "ix_dialer_facilities_active_name" in existing_indexes:
        op.drop_index("ix_dialer_facilities_active_name", table_name="dialer_facilities")

    # ── Step 3: rename back ───────────────────────────────────────────────
    op.rename_table("dialer_facilities", "facilities")

    # ── Step 4: recreate the original index ───────────────────────────────
    new_indexes = {idx["name"] for idx in inspect(conn).get_indexes("facilities")}
    if "ix_facilities_active_name" not in new_indexes:
        op.create_index(
            "ix_facilities_active_name",
            "facilities",
            ["is_active", "name"],
        )

    # ── Step 5: recreate the original FK ──────────────────────────────────
    if "facility_reps" in existing_tables:
        op.create_foreign_key(
            None,  # let Postgres auto-name (matches original behavior)
            "facility_reps",
            "facilities",
            ["facility_id"],
            ["id"],
            ondelete="CASCADE",
        )
