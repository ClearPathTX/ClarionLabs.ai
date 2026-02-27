"""Merge 060 heads: composite PK + drop legacy saas tables

Revision ID: 061_merge_060_heads
Revises: 060_call_level_data_composite_pk, 060_drop_legacy_saas_tables
Create Date: 2026-02-26
"""

revision = '061_merge_060_heads'
down_revision = ('060_call_level_data_composite_pk', '060_drop_legacy_saas_tables')
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
