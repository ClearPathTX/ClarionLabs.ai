"""Add rep analytics tracking tables

Revision ID: 030_add_rep_analytics_tracking
Revises: 029_add_mac_mini_fleet_support
Create Date: 2026-02-06

Creates tables for comprehensive rep analytics:
- dialer_call_attempts: Historical call records with timing metrics
- rep_session_events: Session state change audit log
- rep_daily_stats: Pre-aggregated daily metrics per rep

Note: rep_id columns reference users table in app DB (clearpath_app_db),
but these tables are in marketing DB (clarion_postgres), so no FK constraint.
All tables stored in marketing DB for proximity to power_dialer_leads.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

revision = '030_add_rep_analytics_tracking'
down_revision = '029_add_mac_mini_fleet_support'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create rep analytics tracking tables"""
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = inspector.get_table_names()

    # ==========================================================================
    # 1. Create dialer_call_attempts table
    # ==========================================================================
    if 'dialer_call_attempts' in existing_tables:
        return

    op.create_table(
        'dialer_call_attempts',
        sa.Column('id', sa.BigInteger(), nullable=False, autoincrement=True),

        # Call identifiers
        sa.Column('call_sid', sa.String(50), nullable=False, unique=True),
        sa.Column('lead_id', sa.Integer(), nullable=True),

        # Rep/Session linkage (cross-db references - no FK)
        sa.Column('rep_id', sa.Integer(), nullable=False),
        sa.Column('session_id', sa.Integer(), nullable=True),

        # Phone numbers
        sa.Column('from_number', sa.String(50), nullable=False),
        sa.Column('to_number', sa.String(50), nullable=False),

        # Call timing (seconds)
        sa.Column('ring_time', sa.Integer(), nullable=True),
        sa.Column('wait_time', sa.Integer(), nullable=True),
        sa.Column('talk_time', sa.Integer(), nullable=True),
        sa.Column('total_duration', sa.Integer(), nullable=True),

        # Status and outcome
        sa.Column('status', sa.String(30), nullable=False),
        sa.Column('outcome', sa.String(50), nullable=True),

        # Timestamps (timezone-aware)
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('ringing_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('answered_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('transferred_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),

        # Lead context (denormalized)
        sa.Column('lead_name', sa.String(255), nullable=True),
        sa.Column('lead_state', sa.String(10), nullable=True),
        sa.Column('facility_name', sa.String(255), nullable=True),

        # Attempt tracking
        sa.Column('attempt_number', sa.Integer(), nullable=True),
        sa.Column('total_attempts', sa.Integer(), nullable=True),

        # Transfer details
        sa.Column('transfer_to_number', sa.String(50), nullable=True),
        sa.Column('transfer_success', sa.Boolean(), nullable=True),

        # Metadata
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),

        # Primary key
        sa.PrimaryKeyConstraint('id'),
    )

    # Indexes for dialer_call_attempts
    op.create_index('ix_dialer_call_attempts_call_sid', 'dialer_call_attempts', ['call_sid'], unique=True)
    op.create_index('ix_dialer_call_attempts_lead_id', 'dialer_call_attempts', ['lead_id'])
    op.create_index('ix_dialer_call_attempts_rep_id', 'dialer_call_attempts', ['rep_id'])
    op.create_index('ix_dialer_call_attempts_session_id', 'dialer_call_attempts', ['session_id'])
    op.create_index('ix_dialer_call_attempts_status', 'dialer_call_attempts', ['status'])
    op.create_index('ix_dialer_call_attempts_outcome', 'dialer_call_attempts', ['outcome'])
    op.create_index('ix_dialer_call_attempts_started_at', 'dialer_call_attempts', ['started_at'])
    op.create_index('ix_dialer_call_attempts_ended_at', 'dialer_call_attempts', ['ended_at'])
    op.create_index('ix_dialer_call_attempts_lead_state', 'dialer_call_attempts', ['lead_state'])
    op.create_index('ix_dialer_call_attempts_facility_name', 'dialer_call_attempts', ['facility_name'])

    # Composite indexes for common queries
    op.create_index('ix_dialer_call_attempts_rep_date', 'dialer_call_attempts', ['rep_id', 'started_at'])
    op.create_index('ix_dialer_call_attempts_status_outcome', 'dialer_call_attempts', ['status', 'outcome'])
    op.create_index('ix_dialer_call_attempts_rep_status', 'dialer_call_attempts', ['rep_id', 'status', 'started_at'])
    op.create_index('ix_dialer_call_attempts_rep_outcome', 'dialer_call_attempts', ['rep_id', 'outcome', 'started_at'])
    op.create_index('ix_dialer_call_attempts_facility_date', 'dialer_call_attempts', ['facility_name', 'started_at'])
    op.create_index('ix_dialer_call_attempts_lead_date', 'dialer_call_attempts', ['lead_id', 'started_at'])

    # ==========================================================================
    # 2. Create rep_session_events table
    # ==========================================================================
    op.create_table(
        'rep_session_events',
        sa.Column('id', sa.BigInteger(), nullable=False, autoincrement=True),

        # Session linkage
        sa.Column('session_id', sa.Integer(), nullable=False),
        sa.Column('rep_id', sa.Integer(), nullable=False),

        # Event details
        sa.Column('event_type', sa.String(20), nullable=False),
        sa.Column('previous_status', sa.String(20), nullable=True),
        sa.Column('new_status', sa.String(20), nullable=False),
        sa.Column('previous_availability', sa.Boolean(), nullable=True),
        sa.Column('new_availability', sa.Boolean(), nullable=False),

        # Metadata
        sa.Column('event_timestamp', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('triggered_by', sa.String(50), nullable=True),
        sa.Column('reason', sa.String(255), nullable=True),

        # Stats snapshot
        sa.Column('active_calls_at_event', sa.Integer(), nullable=True),
        sa.Column('completed_today_at_event', sa.Integer(), nullable=True),
        sa.Column('transferred_today_at_event', sa.Integer(), nullable=True),

        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),

        # Primary key and foreign key
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['session_id'], ['rep_dialer_sessions.id'], ondelete='CASCADE'),
    )

    # Indexes for rep_session_events
    op.create_index('ix_rep_session_events_session_id', 'rep_session_events', ['session_id'])
    op.create_index('ix_rep_session_events_rep_id', 'rep_session_events', ['rep_id'])
    op.create_index('ix_rep_session_events_event_type', 'rep_session_events', ['event_type'])
    op.create_index('ix_rep_session_events_event_timestamp', 'rep_session_events', ['event_timestamp'])
    op.create_index('ix_rep_session_events_session_time', 'rep_session_events', ['session_id', 'event_timestamp'])
    op.create_index('ix_rep_session_events_rep_time', 'rep_session_events', ['rep_id', 'event_timestamp'])
    op.create_index('ix_rep_session_events_type_time', 'rep_session_events', ['event_type', 'event_timestamp'])
    op.create_index('ix_rep_session_events_status_transition', 'rep_session_events',
                    ['previous_status', 'new_status', 'event_timestamp'])

    # ==========================================================================
    # 3. Create rep_daily_stats table
    # ==========================================================================
    op.create_table(
        'rep_daily_stats',
        sa.Column('id', sa.BigInteger(), nullable=False, autoincrement=True),
        sa.Column('rep_id', sa.Integer(), nullable=False),
        sa.Column('stat_date', sa.Date(), nullable=False),

        # Session metrics
        sa.Column('total_session_time_seconds', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('total_available_time_seconds', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('total_paused_time_seconds', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('login_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('logout_count', sa.Integer(), nullable=False, server_default='0'),

        # Call volume
        sa.Column('total_calls', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('calls_answered', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('calls_transferred', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('calls_completed', sa.Integer(), nullable=False, server_default='0'),

        # Outcome breakdown
        sa.Column('no_answers', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('busy_signals', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('voicemails', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('screening_detected', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('failed_calls', sa.Integer(), nullable=False, server_default='0'),

        # Timing aggregates
        sa.Column('total_ring_time', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('total_wait_time', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('total_talk_time', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('avg_ring_time', sa.Integer(), nullable=True),
        sa.Column('avg_wait_time', sa.Integer(), nullable=True),
        sa.Column('avg_talk_time', sa.Integer(), nullable=True),

        # Performance metrics
        sa.Column('answer_rate', sa.Float(), nullable=True),
        sa.Column('transfer_rate', sa.Float(), nullable=True),
        sa.Column('completion_rate', sa.Float(), nullable=True),

        # Lead metrics
        sa.Column('unique_leads_called', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('leads_claimed', sa.Integer(), nullable=False, server_default='0'),

        # JSONB columns
        sa.Column('calls_by_facility', postgresql.JSONB(), nullable=True),
        sa.Column('transfers_by_facility', postgresql.JSONB(), nullable=True),
        sa.Column('calls_by_hour', postgresql.JSONB(), nullable=True),

        # Timestamps
        sa.Column('first_call_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_call_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now(), onupdate=sa.func.now()),

        # Primary key and unique constraint
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('rep_id', 'stat_date', name='uq_rep_daily_stats_rep_date'),
    )

    # Indexes for rep_daily_stats
    op.create_index('ix_rep_daily_stats_rep_id', 'rep_daily_stats', ['rep_id'])
    op.create_index('ix_rep_daily_stats_stat_date', 'rep_daily_stats', ['stat_date'])
    op.create_index('ix_rep_daily_stats_rep_date', 'rep_daily_stats', ['rep_id', 'stat_date'])
    op.create_index('ix_rep_daily_stats_answer_rate', 'rep_daily_stats', ['answer_rate', 'stat_date'])
    op.create_index('ix_rep_daily_stats_transfer_rate', 'rep_daily_stats', ['transfer_rate', 'stat_date'])


def downgrade() -> None:
    """Drop rep analytics tracking tables"""

    # Drop rep_daily_stats
    op.drop_index('ix_rep_daily_stats_transfer_rate', table_name='rep_daily_stats')
    op.drop_index('ix_rep_daily_stats_answer_rate', table_name='rep_daily_stats')
    op.drop_index('ix_rep_daily_stats_rep_date', table_name='rep_daily_stats')
    op.drop_index('ix_rep_daily_stats_stat_date', table_name='rep_daily_stats')
    op.drop_index('ix_rep_daily_stats_rep_id', table_name='rep_daily_stats')
    op.drop_table('rep_daily_stats')

    # Drop rep_session_events
    op.drop_index('ix_rep_session_events_status_transition', table_name='rep_session_events')
    op.drop_index('ix_rep_session_events_type_time', table_name='rep_session_events')
    op.drop_index('ix_rep_session_events_rep_time', table_name='rep_session_events')
    op.drop_index('ix_rep_session_events_session_time', table_name='rep_session_events')
    op.drop_index('ix_rep_session_events_event_timestamp', table_name='rep_session_events')
    op.drop_index('ix_rep_session_events_event_type', table_name='rep_session_events')
    op.drop_index('ix_rep_session_events_rep_id', table_name='rep_session_events')
    op.drop_index('ix_rep_session_events_session_id', table_name='rep_session_events')
    op.drop_table('rep_session_events')

    # Drop dialer_call_attempts
    op.drop_index('ix_dialer_call_attempts_lead_date', table_name='dialer_call_attempts')
    op.drop_index('ix_dialer_call_attempts_facility_date', table_name='dialer_call_attempts')
    op.drop_index('ix_dialer_call_attempts_rep_outcome', table_name='dialer_call_attempts')
    op.drop_index('ix_dialer_call_attempts_rep_status', table_name='dialer_call_attempts')
    op.drop_index('ix_dialer_call_attempts_status_outcome', table_name='dialer_call_attempts')
    op.drop_index('ix_dialer_call_attempts_rep_date', table_name='dialer_call_attempts')
    op.drop_index('ix_dialer_call_attempts_facility_name', table_name='dialer_call_attempts')
    op.drop_index('ix_dialer_call_attempts_lead_state', table_name='dialer_call_attempts')
    op.drop_index('ix_dialer_call_attempts_ended_at', table_name='dialer_call_attempts')
    op.drop_index('ix_dialer_call_attempts_started_at', table_name='dialer_call_attempts')
    op.drop_index('ix_dialer_call_attempts_outcome', table_name='dialer_call_attempts')
    op.drop_index('ix_dialer_call_attempts_status', table_name='dialer_call_attempts')
    op.drop_index('ix_dialer_call_attempts_session_id', table_name='dialer_call_attempts')
    op.drop_index('ix_dialer_call_attempts_rep_id', table_name='dialer_call_attempts')
    op.drop_index('ix_dialer_call_attempts_lead_id', table_name='dialer_call_attempts')
    op.drop_index('ix_dialer_call_attempts_call_sid', table_name='dialer_call_attempts')
    op.drop_table('dialer_call_attempts')
