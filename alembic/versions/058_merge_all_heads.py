"""Merge all migration branches into single head

Revision ID: 058_merge_all_heads
Revises: 057_merge_054_branches, 049_add_template_type
Create Date: 2026-02-24

Merges the remaining branch from 047:
- 057_merge_054_branches (main chain + messenger features)
- 049_add_template_type (template type support, branched from 047)
"""

revision = "058_merge_all_heads"
down_revision = ("057_merge_054_branches", "049_add_template_type")
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
