"""Add Facebook Messenger fields to power_dialer_leads

Adds meta_psid (Page-Scoped User ID) and messenger tracking fields
to support two-way Facebook Messenger conversations with leads.

Revision ID: 056_add_fb_messenger_fields
Revises: 055_add_full_name_search_index
Create Date: 2026-02-20
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '056_add_fb_messenger_fields'
down_revision = '055_add_full_name_search_index'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_columns = {col['name'] for col in inspector.get_columns('power_dialer_leads')}

    if 'meta_psid' not in existing_columns:
        op.add_column('power_dialer_leads',
                       sa.Column('meta_psid', sa.String(50), nullable=True))
        op.create_index('ix_power_dialer_leads_meta_psid',
                        'power_dialer_leads', ['meta_psid'])

    if 'messenger_opted_in' not in existing_columns:
        op.add_column('power_dialer_leads',
                       sa.Column('messenger_opted_in', sa.Boolean,
                                 server_default='false', nullable=False))

    if 'messenger_welcome_sent_at' not in existing_columns:
        op.add_column('power_dialer_leads',
                       sa.Column('messenger_welcome_sent_at',
                                 sa.DateTime(timezone=True), nullable=True))

    if 'messenger_welcome_status' not in existing_columns:
        op.add_column('power_dialer_leads',
                       sa.Column('messenger_welcome_status',
                                 sa.String(50), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_columns = {col['name'] for col in inspector.get_columns('power_dialer_leads')}

    if 'messenger_welcome_status' in existing_columns:
        op.drop_column('power_dialer_leads', 'messenger_welcome_status')

    if 'messenger_welcome_sent_at' in existing_columns:
        op.drop_column('power_dialer_leads', 'messenger_welcome_sent_at')

    if 'messenger_opted_in' in existing_columns:
        op.drop_column('power_dialer_leads', 'messenger_opted_in')

    if 'meta_psid' in existing_columns:
        op.drop_index('ix_power_dialer_leads_meta_psid',
                       table_name='power_dialer_leads')
        op.drop_column('power_dialer_leads', 'meta_psid')
