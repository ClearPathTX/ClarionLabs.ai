"""Add Mac mini fleet support to messaging system

Revision ID: 029_add_mac_mini_fleet_support
Revises: 028_add_hnsw_index
Create Date: 2026-02-06

Adds support for Mac mini iMessage fleet as alternative to SendBlue:
- Renames sendblue_message_id to message_provider_id (more generic)
- Adds message_provider enum field (sendblue or mac_mini)
- Adds mac_mini_device_id and mac_mini_phone_number fields
- Creates mac_mini_devices table for fleet management
- Creates mac_mini_health_log table for monitoring
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '029_add_mac_mini_fleet_support'
down_revision = '028_add_hnsw_index'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)

    # Add new columns to lead_messages table
    # Check if columns already exist to support idempotent migrations
    existing_columns = {col['name'] for col in inspector.get_columns('lead_messages')}

    # Rename sendblue_message_id to message_provider_id (if it exists)
    if 'sendblue_message_id' in existing_columns:
        with op.batch_alter_table('lead_messages', schema=None) as batch_op:
            batch_op.alter_column(
                'sendblue_message_id',
                new_column_name='message_provider_id'
            )

    # Add new columns
    with op.batch_alter_table('lead_messages', schema=None) as batch_op:
        if 'message_provider' not in existing_columns:
            batch_op.add_column(
                sa.Column('message_provider', sa.String(20), server_default='sendblue', nullable=False)
            )

        if 'mac_mini_device_id' not in existing_columns:
            batch_op.add_column(
                sa.Column('mac_mini_device_id', sa.Integer, nullable=True)
            )

        if 'mac_mini_phone_number' not in existing_columns:
            batch_op.add_column(
                sa.Column('mac_mini_phone_number', sa.String(50), nullable=True)
            )

    # Create mac_mini_devices table
    existing_tables = inspector.get_table_names()

    if 'mac_mini_devices' not in existing_tables:
        op.create_table(
            'mac_mini_devices',
            sa.Column('id', sa.Integer, primary_key=True),
            sa.Column('device_name', sa.String(50), nullable=False),
            sa.Column('hostname', sa.String(255), nullable=False, unique=True),
            sa.Column('phone_number', sa.String(50), nullable=False, unique=True),
            sa.Column('is_active', sa.Boolean, server_default='true', nullable=False),
            sa.Column('is_healthy', sa.Boolean, server_default='true', nullable=False),
            sa.Column('last_health_check', sa.DateTime(timezone=True), nullable=True),
            sa.Column('last_used_at', sa.DateTime(timezone=True), nullable=True),
            sa.Column('total_messages_sent', sa.Integer, server_default='0', nullable=False),
            sa.Column('total_messages_failed', sa.Integer, server_default='0', nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False, onupdate=sa.func.now()),
        )
        op.create_index('ix_mac_mini_device_health', 'mac_mini_devices', ['is_active', 'is_healthy'])
        op.create_index('ix_mac_mini_device_usage', 'mac_mini_devices', ['last_used_at'])

    if 'mac_mini_health_log' not in existing_tables:
        op.create_table(
            'mac_mini_health_log',
            sa.Column('id', sa.Integer, primary_key=True),
            sa.Column('device_id', sa.Integer, sa.ForeignKey('mac_mini_devices.id', ondelete='CASCADE'), nullable=False),
            sa.Column('check_type', sa.String(50), nullable=False),
            sa.Column('status', sa.String(20), nullable=False),
            sa.Column('error_message', sa.Text, nullable=True),
            sa.Column('response_time_ms', sa.Integer, nullable=True),
            sa.Column('checked_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index('ix_mac_mini_health_device_checked', 'mac_mini_health_log', ['device_id', 'checked_at'])
        op.create_index('ix_mac_mini_health_status', 'mac_mini_health_log', ['status', 'checked_at'])

    # Create composite index on lead_messages for message provider queries
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_lead_message_provider
        ON lead_messages (message_provider, mac_mini_device_id)
    """)


def downgrade() -> None:
    # Drop indexes on lead_messages
    op.drop_index('ix_lead_message_provider', 'lead_messages')

    # Drop tables
    op.drop_index('ix_mac_mini_health_status', 'mac_mini_health_log')
    op.drop_index('ix_mac_mini_health_device_checked', 'mac_mini_health_log')
    op.drop_table('mac_mini_health_log')

    op.drop_index('ix_mac_mini_device_usage', 'mac_mini_devices')
    op.drop_index('ix_mac_mini_device_health', 'mac_mini_devices')
    op.drop_table('mac_mini_devices')

    # Remove columns from lead_messages
    with op.batch_alter_table('lead_messages', schema=None) as batch_op:
        batch_op.drop_column('message_provider')
        batch_op.drop_column('mac_mini_device_id')
        batch_op.drop_column('mac_mini_phone_number')

        # Rename message_provider_id back to sendblue_message_id
        batch_op.alter_column(
            'message_provider_id',
            new_column_name='sendblue_message_id'
        )
