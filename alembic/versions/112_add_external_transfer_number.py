"""Add external_transfer_number to facilities for rep-initiated call transfers

Revision ID: 112_add_ext_transfer
Revises: 111_add_source_sf_id
Create Date: 2026-04-15
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '112_add_ext_transfer'
down_revision = '111_add_source_sf_id'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)

    existing_columns = [c['name'] for c in inspector.get_columns('facilities')]

    if 'external_transfer_number' not in existing_columns:
        op.add_column('facilities', sa.Column('external_transfer_number', sa.String(20), nullable=True))


def downgrade() -> None:
    op.drop_column('facilities', 'external_transfer_number')
