"""Merge the rbac-rename and vob-queue branches into a single head.

Revision ID: 197_merge_rbac_and_vob_heads
Revises: 194_rbac_role_rename, 196_unique_vob_ben_check

After PR 4 of the RBAC refactor (194_rbac_role_rename) and the VOB queue
manual-create fix (196_unique_vob_ben_check) both landed on main, alembic
saw two unmerged heads:

    192 ─┬─ 193_rbac_capability_seed_v2 ── 194_rbac_role_rename ───────┐
         │                                                              │ <- this merge
         └─ 193_vob_expanded_columns ── 195_vob_full_parsed_columns ──┐ │
                                          196_unique_vob_ben_check ───┴─┘

`alembic upgrade head` errors with "Multiple head revisions" until they
are joined. This is a pure-merge migration: no schema changes; both
parent revisions are full upgrades already applied via their own
chains. Future migrations should chain off this one.
"""

revision = "197_merge_rbac_and_vob_heads"
down_revision = ("194_rbac_role_rename", "196_unique_vob_ben_check")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
