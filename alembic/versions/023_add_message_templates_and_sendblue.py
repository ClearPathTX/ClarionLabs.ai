"""Add message_templates table and SendBlue tracking to power_dialer_leads

Revision ID: 023_add_message_templates_and_sendblue
Revises: 022_add_stripe_billing_fields
Create Date: 2026-01-22

Creates message_templates table for SendBlue auto-messaging and adds
SendBlue tracking fields to power_dialer_leads table.
"""
from alembic import op
import sqlalchemy as sa

revision = '023_add_message_templates_and_sendblue'
down_revision = '022_add_stripe_billing_fields'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create message_templates table
    op.create_table(
        'message_templates',
        sa.Column('id', sa.Integer, primary_key=True, index=True),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('facility_name', sa.String(255), nullable=True, index=True),
        sa.Column('form_id', sa.String(100), nullable=True, index=True),
        sa.Column('campaign_id', sa.String(100), nullable=True, index=True),
        sa.Column('content', sa.Text, nullable=False),
        sa.Column('media_url', sa.String(500), nullable=True),
        sa.Column('is_active', sa.Boolean, server_default='true', nullable=False, index=True),
        sa.Column('priority', sa.Integer, server_default='0', nullable=False),
        sa.Column('created_at', sa.DateTime, server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime, server_default=sa.func.now(), onupdate=sa.func.now()),
        sa.Column('created_by', sa.Integer, nullable=True),
    )

    # Create composite indexes for message_templates
    op.create_index(
        'ix_message_template_facility_form',
        'message_templates',
        ['facility_name', 'form_id']
    )
    op.create_index(
        'ix_message_template_active_priority',
        'message_templates',
        ['is_active', 'priority']
    )

    # Add SendBlue tracking columns to power_dialer_leads (if table exists)
    # Check if power_dialer_leads table exists before adding columns
    from sqlalchemy import inspect
    bind = op.get_bind()
    inspector = inspect(bind)

    if 'power_dialer_leads' in inspector.get_table_names():
        op.add_column(
            'power_dialer_leads',
            sa.Column('welcome_message_id', sa.String(100), nullable=True)
        )
        op.add_column(
            'power_dialer_leads',
            sa.Column('welcome_message_sent_at', sa.DateTime(timezone=True), nullable=True)
        )
        op.add_column(
            'power_dialer_leads',
            sa.Column('welcome_message_status', sa.String(50), nullable=True)
        )
        op.add_column(
            'power_dialer_leads',
            sa.Column('welcome_message_error', sa.Text, nullable=True)
        )


def downgrade() -> None:
    # Remove SendBlue tracking columns from power_dialer_leads (if table exists)
    from sqlalchemy import inspect
    bind = op.get_bind()
    inspector = inspect(bind)

    if 'power_dialer_leads' in inspector.get_table_names():
        columns = [col['name'] for col in inspector.get_columns('power_dialer_leads')]
        if 'welcome_message_error' in columns:
            op.drop_column('power_dialer_leads', 'welcome_message_error')
        if 'welcome_message_status' in columns:
            op.drop_column('power_dialer_leads', 'welcome_message_status')
        if 'welcome_message_sent_at' in columns:
            op.drop_column('power_dialer_leads', 'welcome_message_sent_at')
        if 'welcome_message_id' in columns:
            op.drop_column('power_dialer_leads', 'welcome_message_id')

    # Drop message_templates table
    op.drop_index('ix_message_template_active_priority', 'message_templates')
    op.drop_index('ix_message_template_facility_form', 'message_templates')
    op.drop_table('message_templates')
