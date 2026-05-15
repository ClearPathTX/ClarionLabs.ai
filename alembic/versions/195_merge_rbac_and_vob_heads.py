"""Merge the two 193_/194_ branches into a single head.

Revision ID: 195_merge_rbac_and_vob_heads
Revises: 193_vob_expanded_columns, 194_rbac_role_rename
Create Date: 2026-05-14

After migration 192_backfill_vob_status_from_eligibility, two parallel
branches landed independently:

  192 ──┬── 193_vob_expanded_columns   (parser-field column promotion)
        └── 193_rbac_capability_seed_v2 → 194_rbac_role_rename

Alembic refuses to `upgrade head` when multiple heads exist. This empty
merge migration declares both 193_vob_expanded_columns and 194_rbac_role_rename
as parents, collapsing the DAG back into a single head so subsequent
migrations (billing tier backfill in 196 onwards) chain cleanly.

No DDL — Alembic handles the merge bookkeeping in `alembic_version`.
"""
from alembic import op  # noqa: F401  (kept for symmetry with other migrations)


revision = "195_merge_rbac_and_vob_heads"
down_revision = ("193_vob_expanded_columns", "194_rbac_role_rename")
branch_labels = None
depends_on = None


def upgrade() -> None:
    """No-op merge — Alembic tracks the linearization in alembic_version."""
    pass


def downgrade() -> None:
    """No-op merge — `alembic downgrade <one of the parents>` will branch back."""
    pass
