"""Add per-rep dialer session tables and lead assignment

Revision ID: 017_add_per_rep_dialer_sessions
Revises: 016_add_dialer_accounts_tables
Create Date: 2026-01-13

Creates tables for per-rep dialer sessions:
- rep_dialer_sessions: Track each rep's independent dialer session state
- rep_active_calls: Real-time call tracking for admin dashboard
- Adds assigned_rep_id column to power_dialer_leads for lead assignment

Note: rep_id columns reference users table in app DB (clearpath_app_db),
but these tables are in marketing DB (clarion_postgres), so no FK constraint.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = '017_add_per_rep_dialer_sessions'
down_revision = '016_add_dialer_accounts_tables'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create per-rep dialer session tables and add lead assignment column"""

    # ==========================================================================
    # 1. Create rep_dialer_sessions table
    # ==========================================================================
    op.create_table(
        'rep_dialer_sessions',
        sa.Column('id', sa.Integer(), nullable=False, autoincrement=True),
        sa.Column('rep_id', sa.Integer(), nullable=False),  # User ID (no FK - cross-db)

        # Session state
        sa.Column('status', sa.String(20), nullable=False, server_default='stopped'),
        sa.Column('is_available', sa.Boolean(), nullable=False, server_default='false'),

        # Stats (reset daily or on session start)
        sa.Column('active_calls', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('completed_today', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('transferred_today', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('no_answers_today', sa.Integer(), nullable=False, server_default='0'),

        # Timestamps
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('paused_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_call_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('stats_reset_at', sa.DateTime(timezone=True), nullable=True),

        # Rep config
        sa.Column('transfer_phone', sa.String(50), nullable=True),
        sa.Column('rep_name', sa.String(255), nullable=True),

        # Timestamps
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=True),

        # Constraints
        sa.PrimaryKeyConstraint('id'),
    )

    # Indexes for rep_dialer_sessions
    op.create_index('ix_rep_dialer_sessions_rep_id', 'rep_dialer_sessions', ['rep_id'], unique=True)
    op.create_index('ix_rep_dialer_sessions_status', 'rep_dialer_sessions', ['status'])
    op.create_index('ix_rep_dialer_sessions_status_available', 'rep_dialer_sessions', ['status', 'is_available'])

    # ==========================================================================
    # 2. Create rep_active_calls table
    # ==========================================================================
    op.create_table(
        'rep_active_calls',
        sa.Column('id', sa.Integer(), nullable=False, autoincrement=True),
        sa.Column('rep_id', sa.Integer(), nullable=False),  # User ID (no FK - cross-db)
        sa.Column('session_id', sa.Integer(), nullable=True),

        # Call identifiers
        sa.Column('call_sid', sa.String(50), nullable=False),
        sa.Column('lead_id', sa.Integer(), nullable=True),

        # Phone numbers
        sa.Column('from_number', sa.String(50), nullable=True),
        sa.Column('to_number', sa.String(50), nullable=True),

        # Status tracking
        sa.Column('status', sa.String(30), nullable=False),  # dialing, ringing, answered, transferred, completed
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('answered_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('transferred_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('duration_seconds', sa.Integer(), nullable=True),

        # Lead context (denormalized for quick dashboard display)
        sa.Column('lead_name', sa.String(255), nullable=True),
        sa.Column('lead_state', sa.String(10), nullable=True),
        sa.Column('facility_name', sa.String(255), nullable=True),

        # Timestamps
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),

        # Constraints
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['session_id'], ['rep_dialer_sessions.id'], ondelete='SET NULL'),
        # Note: No FK to power_dialer_leads - it's in the marketing DB (cross-db FK not supported)
    )

    # Indexes for rep_active_calls
    op.create_index('ix_rep_active_calls_rep_id', 'rep_active_calls', ['rep_id'])
    op.create_index('ix_rep_active_calls_call_sid', 'rep_active_calls', ['call_sid'], unique=True)
    op.create_index('ix_rep_active_calls_session_id', 'rep_active_calls', ['session_id'])
    op.create_index('ix_rep_active_calls_status', 'rep_active_calls', ['status'])
    op.create_index('ix_rep_active_calls_rep_status', 'rep_active_calls', ['rep_id', 'status'])

    # ==========================================================================
    # 3. Add assigned_rep_id column to power_dialer_leads
    # ==========================================================================
    op.add_column(
        'power_dialer_leads',
        sa.Column('assigned_rep_id', sa.Integer(), nullable=True)
    )

    # Index for efficient querying of leads by assigned rep
    op.create_index(
        'ix_power_dialer_lead_assigned_rep',
        'power_dialer_leads',
        ['assigned_rep_id', 'dialer_status']
    )


def downgrade() -> None:
    """Drop per-rep dialer session tables and remove lead assignment column"""

    # 1. Remove assigned_rep_id from power_dialer_leads
    op.drop_index('ix_power_dialer_lead_assigned_rep', table_name='power_dialer_leads')
    op.drop_column('power_dialer_leads', 'assigned_rep_id')

    # 2. Drop rep_active_calls table
    op.drop_index('ix_rep_active_calls_rep_status', table_name='rep_active_calls')
    op.drop_index('ix_rep_active_calls_status', table_name='rep_active_calls')
    op.drop_index('ix_rep_active_calls_session_id', table_name='rep_active_calls')
    op.drop_index('ix_rep_active_calls_call_sid', table_name='rep_active_calls')
    op.drop_index('ix_rep_active_calls_rep_id', table_name='rep_active_calls')
    op.drop_table('rep_active_calls')

    # 3. Drop rep_dialer_sessions table
    op.drop_index('ix_rep_dialer_sessions_status_available', table_name='rep_dialer_sessions')
    op.drop_index('ix_rep_dialer_sessions_status', table_name='rep_dialer_sessions')
    op.drop_index('ix_rep_dialer_sessions_rep_id', table_name='rep_dialer_sessions')
    op.drop_table('rep_dialer_sessions')
