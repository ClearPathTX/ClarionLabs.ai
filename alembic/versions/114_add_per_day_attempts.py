"""Add per-day attempt tracking to power_dialer_leads

Revision ID: 114_add_per_day_attempts
Revises: 112_add_ext_transfer
Create Date: 2026-04-17
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '114_add_per_day_attempts'
down_revision = '113_crm_vob_records'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_columns = [c['name'] for c in inspector.get_columns('power_dialer_leads')]

    if 'attempts_today' not in existing_columns:
        op.add_column('power_dialer_leads', sa.Column('attempts_today', sa.Integer(), nullable=True, server_default='0'))

    if 'last_attempt_date' not in existing_columns:
        op.add_column('power_dialer_leads', sa.Column('last_attempt_date', sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column('power_dialer_leads', 'last_attempt_date')
    op.drop_column('power_dialer_leads', 'attempts_today')
