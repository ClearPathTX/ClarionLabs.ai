"""Merge 046 heads (analytics indexes + mac mini commands)

Revision ID: 047_merge_046_heads
Revises: 046_add_analytics_composite_indexes, 046_add_mac_mini_commands
Create Date: 2026-02-16
"""
from alembic import op
import sqlalchemy as sa


revision = '047_merge_046_heads'
down_revision = ('046_add_analytics_composite_indexes', '046_add_mac_mini_commands')
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
