"""Add user activity monitoring tables

Revision ID: 020_add_activity_monitoring
Revises: 019_add_facility_transfer_number
Create Date: 2026-01-15

This migration creates the activity monitoring system tables in clearpath_app_db:
- user_activities: Usage analytics and request tracking
- security_events: Security monitoring and incident tracking

Supports:
- Real-time presence tracking (via Redis)
- Usage analytics dashboard
- Security monitoring and alerting
- Rate limiting enforcement
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision = '020_add_activity_monitoring'
down_revision = '019_add_facility_transfer_number'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # =========================================================================
    # Table 1: user_activities - Usage Analytics
    # =========================================================================
    op.create_table(
        'user_activities',
        sa.Column('id', sa.BigInteger(), nullable=False, autoincrement=True),
        sa.Column('user_id', sa.Integer(), nullable=True),  # Nullable for unauthenticated requests

        # Request details
        sa.Column('endpoint', sa.String(255), nullable=False),
        sa.Column('method', sa.String(10), nullable=False),
        sa.Column('status_code', sa.Integer(), nullable=True),
        sa.Column('response_time_ms', sa.Integer(), nullable=True),

        # Context
        sa.Column('ip_address', sa.String(45), nullable=True),  # Supports IPv6
        sa.Column('user_agent', sa.String(500), nullable=True),

        # Optional metadata for resource tracking
        sa.Column('resource_type', sa.String(50), nullable=True),  # 'conversation', 'campaign', 'lead', etc.
        sa.Column('resource_id', sa.String(255), nullable=True),  # ID of accessed resource
        sa.Column('extra_data', JSONB(), nullable=True),  # Flexible additional context

        # Timestamp
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('NOW()')),

        # Primary key
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    )

    # Indexes for user_activities
    op.create_index('ix_user_activities_id', 'user_activities', ['id'])
    op.create_index('ix_user_activities_user_id', 'user_activities', ['user_id'])
    op.create_index('ix_user_activities_endpoint', 'user_activities', ['endpoint'])
    op.create_index('ix_user_activities_created_at', 'user_activities', ['created_at'])
    op.create_index('ix_user_activities_status_code', 'user_activities', ['status_code'])

    # Composite indexes for common queries
    op.create_index('ix_user_activities_user_created', 'user_activities', ['user_id', 'created_at'])
    op.create_index('ix_user_activities_endpoint_created', 'user_activities', ['endpoint', 'created_at'])
    op.create_index('ix_user_activities_resource', 'user_activities', ['resource_type', 'resource_id', 'created_at'])

    # =========================================================================
    # Table 2: security_events - Security Monitoring
    # =========================================================================
    op.create_table(
        'security_events',
        sa.Column('id', sa.BigInteger(), nullable=False, autoincrement=True),
        sa.Column('user_id', sa.Integer(), nullable=True),  # Nullable for events without user context

        # Event classification
        sa.Column('event_type', sa.String(50), nullable=False),  # 'failed_login', 'rate_limit', 'suspicious_activity'
        sa.Column('severity', sa.String(20), nullable=False),  # 'low', 'medium', 'high', 'critical'

        # Context
        sa.Column('ip_address', sa.String(45), nullable=False),
        sa.Column('user_agent', sa.String(500), nullable=True),
        sa.Column('endpoint', sa.String(255), nullable=True),

        # Details
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('event_metadata', JSONB(), nullable=True),

        # Resolution tracking
        sa.Column('is_resolved', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('resolved_by', sa.Integer(), nullable=True),
        sa.Column('resolution_notes', sa.Text(), nullable=True),

        # Timestamp
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('NOW()')),

        # Primary key and foreign keys
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['resolved_by'], ['users.id'], ondelete='SET NULL'),
    )

    # Indexes for security_events
    op.create_index('ix_security_events_id', 'security_events', ['id'])
    op.create_index('ix_security_events_user_id', 'security_events', ['user_id'])
    op.create_index('ix_security_events_event_type', 'security_events', ['event_type'])
    op.create_index('ix_security_events_severity', 'security_events', ['severity'])
    op.create_index('ix_security_events_ip_address', 'security_events', ['ip_address'])
    op.create_index('ix_security_events_created_at', 'security_events', ['created_at'])
    op.create_index('ix_security_events_is_resolved', 'security_events', ['is_resolved'])

    # Composite indexes for common queries
    op.create_index('ix_security_events_type_created', 'security_events', ['event_type', 'created_at'])
    op.create_index('ix_security_events_severity_created', 'security_events', ['severity', 'created_at'])
    op.create_index('ix_security_events_ip_created', 'security_events', ['ip_address', 'created_at'])

    # Partial index for unresolved events (most common query)
    op.execute("""
        CREATE INDEX ix_security_events_unresolved
        ON security_events (created_at DESC)
        WHERE is_resolved = FALSE
    """)


def downgrade() -> None:
    # Drop security_events table
    op.execute("DROP INDEX IF EXISTS ix_security_events_unresolved")
    op.drop_index('ix_security_events_ip_created', table_name='security_events')
    op.drop_index('ix_security_events_severity_created', table_name='security_events')
    op.drop_index('ix_security_events_type_created', table_name='security_events')
    op.drop_index('ix_security_events_is_resolved', table_name='security_events')
    op.drop_index('ix_security_events_created_at', table_name='security_events')
    op.drop_index('ix_security_events_ip_address', table_name='security_events')
    op.drop_index('ix_security_events_severity', table_name='security_events')
    op.drop_index('ix_security_events_event_type', table_name='security_events')
    op.drop_index('ix_security_events_user_id', table_name='security_events')
    op.drop_index('ix_security_events_id', table_name='security_events')
    op.drop_table('security_events')

    # Drop user_activities table
    op.drop_index('ix_user_activities_resource', table_name='user_activities')
    op.drop_index('ix_user_activities_endpoint_created', table_name='user_activities')
    op.drop_index('ix_user_activities_user_created', table_name='user_activities')
    op.drop_index('ix_user_activities_status_code', table_name='user_activities')
    op.drop_index('ix_user_activities_created_at', table_name='user_activities')
    op.drop_index('ix_user_activities_endpoint', table_name='user_activities')
    op.drop_index('ix_user_activities_user_id', table_name='user_activities')
    op.drop_index('ix_user_activities_id', table_name='user_activities')
    op.drop_table('user_activities')
