"""Add lead source mappings and saved views

Revision ID: 102_add_lead_source_mappings_and_saved_views
Revises: 100_add_good_call_chunks
Create Date: 2026-03-30

Stub migration — this revision was applied directly to production.
The file is required so Alembic can resolve the revision chain.
"""
from alembic import op
import sqlalchemy as sa

revision = "102_add_lead_source_mappings_and_saved_views"
down_revision = "100_add_good_call_chunks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
