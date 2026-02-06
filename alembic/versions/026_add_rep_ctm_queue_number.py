"""Add ctm_queue_number to rep_dialer_sessions

Revision ID: 026_add_rep_ctm_queue_number
Revises: 025_add_ctm_transfer_correlations
Create Date: 2026-01-27

Adds a per-rep CTM tracking number so the dialer can route
transferred calls to the correct rep's CTM queue/softphone.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '026_add_rep_ctm_queue_number'
down_revision = '025_add_ctm_transfer_correlations'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    columns = [col['name'] for col in inspector.get_columns('rep_dialer_sessions')]

    if 'ctm_queue_number' not in columns:
        op.add_column('rep_dialer_sessions', sa.Column('ctm_queue_number', sa.String(50), nullable=True))


def downgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    columns = [col['name'] for col in inspector.get_columns('rep_dialer_sessions')]

    if 'ctm_queue_number' in columns:
        op.drop_column('rep_dialer_sessions', 'ctm_queue_number')
