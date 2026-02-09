"""Add lead_messages table for two-way conversations

Revision ID: 024_add_lead_messages_table
Revises: 023_add_message_templates_and_sendblue
Create Date: 2026-01-23

Creates lead_messages table to store two-way conversation history
between reps and leads via SendBlue.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '024_add_lead_messages_table'
down_revision = '023_add_message_templates_and_sendblue'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = inspector.get_table_names()

    # Check if power_dialer_leads exists for FK constraint
    has_power_dialer_leads = 'power_dialer_leads' in existing_tables

    # Create lead_messages table (FK only if power_dialer_leads exists)
    columns = [
        sa.Column('id', sa.Integer, primary_key=True, index=True),
        sa.Column('lead_id', sa.Integer, nullable=False, index=True),
        sa.Column('direction', sa.String(10), nullable=False, index=True),  # inbound or outbound
        sa.Column('content', sa.Text, nullable=False),
        sa.Column('media_url', sa.String(500), nullable=True),
        sa.Column('sendblue_message_id', sa.String(100), nullable=True, index=True),
        sa.Column('status', sa.String(50), server_default='pending', nullable=False, index=True),
        sa.Column('error_message', sa.Text, nullable=True),
        sa.Column('from_phone', sa.String(50), nullable=True),
        sa.Column('to_phone', sa.String(50), nullable=True),
        sa.Column('sent_by_user_id', sa.Integer, nullable=True, index=True),
        sa.Column('is_read', sa.Boolean, server_default='false', nullable=False, index=True),
        sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('read_by_user_id', sa.Integer, nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False, index=True),
        sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
    ]

    if 'lead_messages' not in existing_tables:
        op.create_table('lead_messages', *columns)

        # Add FK constraint only if power_dialer_leads exists
        if has_power_dialer_leads:
            op.create_foreign_key(
                'fk_lead_messages_lead_id',
                'lead_messages', 'power_dialer_leads',
                ['lead_id'], ['id'],
                ondelete='CASCADE'
            )

        # Create composite indexes
        op.create_index(
            'ix_lead_message_lead_created',
            'lead_messages',
            ['lead_id', 'created_at']
        )
        op.create_index(
            'ix_lead_message_direction_status',
            'lead_messages',
            ['direction', 'status']
        )
        op.create_index(
            'ix_lead_message_unread',
            'lead_messages',
            ['is_read', 'direction']
        )


def downgrade() -> None:
    op.drop_index('ix_lead_message_unread', 'lead_messages')
    op.drop_index('ix_lead_message_direction_status', 'lead_messages')
    op.drop_index('ix_lead_message_lead_created', 'lead_messages')
    op.drop_table('lead_messages')
