"""Add iMessage infrastructure tables for self-hosted Mac Mini fleet

Revision ID: 029_add_imessage_infrastructure
Revises: 028_remove_legacy_user_fields
Create Date: 2026-01-28

Creates infrastructure for self-hosted iMessage system:
- imessage_phones: Mac Mini phone registry with daily limits
- imessage_queue: Message queue for paced sending
- Adds imessage_phone_id to power_dialer_leads for permanent assignment
- Adds provider and imessage_phone_id to lead_messages
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.dialects.postgresql import UUID

revision = '029_add_imessage_infrastructure'
down_revision = '028_remove_legacy_user_fields'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = inspector.get_table_names()

    # =========================================================================
    # CREATE imessage_phones TABLE (Mac Mini registry)
    # =========================================================================
    if 'imessage_phones' not in existing_tables:
        op.create_table(
            'imessage_phones',
            sa.Column('id', sa.String(36), primary_key=True),  # UUID
            sa.Column('hostname', sa.String(100), nullable=False, unique=True),
            sa.Column('api_url', sa.String(255), nullable=False),
            sa.Column('phone_number', sa.String(20), nullable=False, unique=True),

            # Daily limits
            sa.Column('messages_today', sa.Integer, server_default='0', nullable=False),
            sa.Column('max_messages_per_day', sa.Integer, server_default='50', nullable=False),
            sa.Column('last_reset_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),

            # Health tracking
            sa.Column('is_active', sa.Boolean, server_default='true', nullable=False, index=True),
            sa.Column('is_healthy', sa.Boolean, server_default='true', nullable=False),
            sa.Column('last_health_check', sa.DateTime(timezone=True), nullable=True),
            sa.Column('last_error', sa.Text, nullable=True),
            sa.Column('consecutive_failures', sa.Integer, server_default='0', nullable=False),

            # Usage stats
            sa.Column('messages_total', sa.Integer, server_default='0', nullable=False),
            sa.Column('leads_assigned', sa.Integer, server_default='0', nullable=False),

            # Timestamps
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )

        # Composite index for finding available phones
        op.create_index(
            'ix_imessage_phones_active_healthy',
            'imessage_phones',
            ['is_active', 'is_healthy']
        )

    # =========================================================================
    # CREATE imessage_queue TABLE (Message queue)
    # =========================================================================
    if 'imessage_queue' not in existing_tables:
        op.create_table(
            'imessage_queue',
            sa.Column('id', sa.Integer, primary_key=True, autoincrement=True),

            # Message relationships
            sa.Column('lead_id', sa.Integer, nullable=False, index=True),
            sa.Column('phone_id', sa.String(36), sa.ForeignKey('imessage_phones.id', ondelete='SET NULL'), nullable=True, index=True),

            # Message content
            sa.Column('content', sa.Text, nullable=False),
            sa.Column('media_url', sa.String(500), nullable=True),
            sa.Column('to_phone', sa.String(50), nullable=False),

            # Queue management
            sa.Column('status', sa.String(20), server_default='queued', nullable=False, index=True),
            sa.Column('priority', sa.Integer, server_default='0', nullable=False),

            # Scheduling
            sa.Column('scheduled_for', sa.DateTime(timezone=True), nullable=True),
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False, index=True),
            sa.Column('processed_at', sa.DateTime(timezone=True), nullable=True),

            # Retry tracking
            sa.Column('attempt_count', sa.Integer, server_default='0', nullable=False),
            sa.Column('max_attempts', sa.Integer, server_default='3', nullable=False),
            sa.Column('error_message', sa.Text, nullable=True),

            # Link to LeadMessage once sent
            sa.Column('lead_message_id', sa.Integer, nullable=True),

            # Metadata
            sa.Column('triggered_by', sa.String(50), nullable=True),
            sa.Column('sent_by_user_id', sa.Integer, nullable=True),
        )

        # Add FK to power_dialer_leads if it exists
        if 'power_dialer_leads' in existing_tables:
            op.create_foreign_key(
                'fk_imessage_queue_lead_id',
                'imessage_queue', 'power_dialer_leads',
                ['lead_id'], ['id'],
                ondelete='CASCADE'
            )

        # Add FK to lead_messages if it exists
        if 'lead_messages' in existing_tables:
            op.create_foreign_key(
                'fk_imessage_queue_lead_message_id',
                'imessage_queue', 'lead_messages',
                ['lead_message_id'], ['id'],
                ondelete='SET NULL'
            )

        # Composite indexes
        op.create_index(
            'ix_imessage_queue_status_scheduled',
            'imessage_queue',
            ['status', 'scheduled_for']
        )
        op.create_index(
            'ix_imessage_queue_phone_status',
            'imessage_queue',
            ['phone_id', 'status']
        )

    # =========================================================================
    # ADD imessage_phone_id TO power_dialer_leads
    # =========================================================================
    if 'power_dialer_leads' in existing_tables:
        existing_columns = [col['name'] for col in inspector.get_columns('power_dialer_leads')]

        if 'imessage_phone_id' not in existing_columns:
            op.add_column(
                'power_dialer_leads',
                sa.Column('imessage_phone_id', sa.String(36), nullable=True)
            )
            op.create_index(
                'ix_power_dialer_leads_imessage_phone',
                'power_dialer_leads',
                ['imessage_phone_id']
            )
            # Add FK constraint
            op.create_foreign_key(
                'fk_power_dialer_leads_imessage_phone',
                'power_dialer_leads', 'imessage_phones',
                ['imessage_phone_id'], ['id'],
                ondelete='SET NULL'
            )

    # =========================================================================
    # ADD provider AND imessage_phone_id TO lead_messages
    # =========================================================================
    if 'lead_messages' in existing_tables:
        existing_columns = [col['name'] for col in inspector.get_columns('lead_messages')]

        if 'provider' not in existing_columns:
            op.add_column(
                'lead_messages',
                sa.Column('provider', sa.String(20), server_default='sendblue', nullable=False)
            )
            op.create_index(
                'ix_lead_messages_provider',
                'lead_messages',
                ['provider']
            )

        if 'imessage_phone_id' not in existing_columns:
            op.add_column(
                'lead_messages',
                sa.Column('imessage_phone_id', sa.String(36), nullable=True)
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = inspector.get_table_names()

    # Remove columns from lead_messages
    if 'lead_messages' in existing_tables:
        existing_columns = [col['name'] for col in inspector.get_columns('lead_messages')]
        if 'imessage_phone_id' in existing_columns:
            op.drop_column('lead_messages', 'imessage_phone_id')
        if 'provider' in existing_columns:
            op.drop_index('ix_lead_messages_provider', 'lead_messages')
            op.drop_column('lead_messages', 'provider')

    # Remove column from power_dialer_leads
    if 'power_dialer_leads' in existing_tables:
        existing_columns = [col['name'] for col in inspector.get_columns('power_dialer_leads')]
        if 'imessage_phone_id' in existing_columns:
            op.drop_constraint('fk_power_dialer_leads_imessage_phone', 'power_dialer_leads', type_='foreignkey')
            op.drop_index('ix_power_dialer_leads_imessage_phone', 'power_dialer_leads')
            op.drop_column('power_dialer_leads', 'imessage_phone_id')

    # Drop tables
    if 'imessage_queue' in existing_tables:
        op.drop_table('imessage_queue')
    if 'imessage_phones' in existing_tables:
        op.drop_table('imessage_phones')
