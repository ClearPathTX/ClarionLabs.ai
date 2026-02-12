"""Merge heads 043 and 044

Revision ID: 045_merge_043_and_044
Revises: 043_drop_legacy_permission_fields, 044_add_tiered_learning
Create Date: 2026-02-12

Merges the two alembic heads:
- 043_drop_legacy_permission_fields (multi-tenant cleanup branch)
- 044_add_tiered_learning (tiered learning branch)
"""
from alembic import op
import sqlalchemy as sa


revision = '045_merge_043_and_044'
down_revision = ('043_drop_legacy_permission_fields', '044_add_tiered_learning')
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
