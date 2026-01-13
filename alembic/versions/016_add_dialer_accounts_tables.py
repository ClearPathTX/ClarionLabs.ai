"""Add dialer_accounts and dialer_account_reps tables

Revision ID: 016_add_dialer_accounts_tables
Revises: 015_add_power_dialer_leads_table (which revises 014)
Create Date: 2026-01-13

Creates tables for persistent account storage:
- dialer_accounts: Facilities/customers with their configuration
- dialer_account_reps: Rep assignments per account with priority routing

Previously accounts were stored in-memory and lost on server restart.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = '016_add_dialer_accounts_tables'
down_revision = '015_add_power_dialer_leads_table'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create dialer_accounts and dialer_account_reps tables"""

    # Create dialer_accounts table
    op.create_table(
        'dialer_accounts',
        sa.Column('id', sa.String(36), nullable=False),  # UUID
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),

        # Legacy single-rep fields (for backwards compatibility)
        sa.Column('transfer_phone', sa.String(50), nullable=True),
        sa.Column('rep_name', sa.String(255), nullable=True),
        sa.Column('rep_id', sa.Integer(), nullable=True),

        # Contact info
        sa.Column('contact_email', sa.String(255), nullable=True),
        sa.Column('contact_phone', sa.String(50), nullable=True),

        # Custom metadata
        sa.Column('custom_data', postgresql.JSONB(), nullable=True),

        # Timestamps
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=True),

        # Constraints
        sa.PrimaryKeyConstraint('id'),
    )

    # Indexes for dialer_accounts
    op.create_index('ix_dialer_accounts_name', 'dialer_accounts', ['name'])
    op.create_index('ix_dialer_accounts_is_active', 'dialer_accounts', ['is_active'])
    op.create_index('ix_dialer_accounts_created_at', 'dialer_accounts', ['created_at'])
    op.create_index('ix_dialer_account_name_active', 'dialer_accounts', ['name', 'is_active'])

    # Create dialer_account_reps table
    op.create_table(
        'dialer_account_reps',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('account_id', sa.String(36), nullable=False),

        # Rep info
        sa.Column('rep_id', sa.Integer(), nullable=False),
        sa.Column('rep_name', sa.String(255), nullable=False),
        sa.Column('transfer_phone', sa.String(50), nullable=False),
        sa.Column('priority', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),

        # Timestamps
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=True),

        # Constraints
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['account_id'], ['dialer_accounts.id'], ondelete='CASCADE'),
    )

    # Indexes for dialer_account_reps
    op.create_index('ix_dialer_account_reps_id', 'dialer_account_reps', ['id'])
    op.create_index('ix_dialer_account_reps_account_id', 'dialer_account_reps', ['account_id'])
    op.create_index('ix_dialer_account_reps_rep_id', 'dialer_account_reps', ['rep_id'])
    op.create_index('ix_dialer_account_rep_priority', 'dialer_account_reps', ['account_id', 'priority'])

    # Unique constraint for one rep per account
    op.create_unique_constraint(
        'uq_dialer_account_rep',
        'dialer_account_reps',
        ['account_id', 'rep_id']
    )


def downgrade() -> None:
    """Drop dialer_accounts and dialer_account_reps tables"""

    # Drop dialer_account_reps first (has FK to dialer_accounts)
    op.drop_constraint('uq_dialer_account_rep', 'dialer_account_reps', type_='unique')
    op.drop_index('ix_dialer_account_rep_priority', table_name='dialer_account_reps')
    op.drop_index('ix_dialer_account_reps_rep_id', table_name='dialer_account_reps')
    op.drop_index('ix_dialer_account_reps_account_id', table_name='dialer_account_reps')
    op.drop_index('ix_dialer_account_reps_id', table_name='dialer_account_reps')
    op.drop_table('dialer_account_reps')

    # Drop dialer_accounts
    op.drop_index('ix_dialer_account_name_active', table_name='dialer_accounts')
    op.drop_index('ix_dialer_accounts_created_at', table_name='dialer_accounts')
    op.drop_index('ix_dialer_accounts_is_active', table_name='dialer_accounts')
    op.drop_index('ix_dialer_accounts_name', table_name='dialer_accounts')
    op.drop_table('dialer_accounts')
