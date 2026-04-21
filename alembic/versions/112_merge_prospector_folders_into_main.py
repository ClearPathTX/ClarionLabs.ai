"""Merge orphaned 101_add_prospector_folders branch into the main migration chain.

Two migrations independently revised 100_add_good_call_chunks:
- 101_add_prospector_folders_and_custom_columns
- 101_add_stage_mappings_and_sf_completed (which 102..111 chain off of)

This merge migration unifies both heads so `alembic upgrade head` works.
No schema changes — pure merge.

Revision ID: 112_merge_prospector_folders
Revises: 101_add_prospector_folders_and_custom_columns, 111_add_source_sf_id
Create Date: 2026-04-15
"""

revision = '112_merge_prospector_folders'
down_revision = ('101_add_prospector_folders_and_custom_columns', '111_add_source_sf_id')
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
