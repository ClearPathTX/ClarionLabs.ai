"""Replace dialer_accounts with facility_rep_assignments

Revision ID: 018_replace_accounts_with_facility_assignments
Revises: 017_add_per_rep_dialer_sessions
Create Date: 2026-01-13

Removes the dialer_accounts and dialer_account_reps tables.
Creates a simpler facility_rep_assignments table that links reps to facility names
directly from power_dialer_leads.

The facility names come from leads, so we don't need a separate accounts table.
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '018_replace_accounts_with_facility_assignments'
down_revision = '017_add_per_rep_dialer_sessions'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create facility_rep_assignments table and drop account tables"""

    # ==========================================================================
    # 1. Create facility_rep_assignments table
    # ==========================================================================
    op.create_table(
        'facility_rep_assignments',
        sa.Column('id', sa.Integer(), nullable=False, autoincrement=True),
        sa.Column('facility_name', sa.String(255), nullable=False),
        sa.Column('rep_id', sa.Integer(), nullable=False),
        sa.Column('rep_name', sa.String(255), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('facility_name', 'rep_id', name='uq_facility_rep_assignment'),
    )

    # Indexes
    op.create_index('ix_facility_rep_facility_name', 'facility_rep_assignments', ['facility_name'])
    op.create_index('ix_facility_rep_rep_id', 'facility_rep_assignments', ['rep_id'])

    # ==========================================================================
    # 2. Drop old account tables (if they exist)
    # ==========================================================================
    # Drop dialer_account_reps first (has FK to dialer_accounts)
    try:
        op.drop_index('ix_dialer_account_rep_priority', table_name='dialer_account_reps')
    except:
        pass
    try:
        op.drop_table('dialer_account_reps')
    except:
        pass

    # Drop dialer_accounts
    try:
        op.drop_index('ix_dialer_account_name_active', table_name='dialer_accounts')
    except:
        pass
    try:
        op.drop_table('dialer_accounts')
    except:
        pass


def downgrade() -> None:
    """Recreate account tables and drop facility_rep_assignments"""

    # Drop facility_rep_assignments
    op.drop_index('ix_facility_rep_rep_id', table_name='facility_rep_assignments')
    op.drop_index('ix_facility_rep_facility_name', table_name='facility_rep_assignments')
    op.drop_table('facility_rep_assignments')

    # Recreate dialer_accounts
    op.create_table(
        'dialer_accounts',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('is_active', sa.Boolean(), server_default='true'),
        sa.Column('transfer_phone', sa.String(50), nullable=True),
        sa.Column('rep_name', sa.String(255), nullable=True),
        sa.Column('rep_id', sa.Integer(), nullable=True),
        sa.Column('contact_email', sa.String(255), nullable=True),
        sa.Column('contact_phone', sa.String(50), nullable=True),
        sa.Column('custom_data', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_dialer_account_name_active', 'dialer_accounts', ['name', 'is_active'])

    # Recreate dialer_account_reps
    op.create_table(
        'dialer_account_reps',
        sa.Column('id', sa.Integer(), nullable=False, autoincrement=True),
        sa.Column('account_id', sa.String(36), nullable=False),
        sa.Column('rep_id', sa.Integer(), nullable=False),
        sa.Column('rep_name', sa.String(255), nullable=False),
        sa.Column('transfer_phone', sa.String(50), nullable=True),
        sa.Column('priority', sa.Integer(), server_default='1'),
        sa.Column('is_active', sa.Boolean(), server_default='true'),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['account_id'], ['dialer_accounts.id'], ondelete='CASCADE'),
        sa.UniqueConstraint('account_id', 'rep_id', name='uq_dialer_account_rep'),
    )
    op.create_index('ix_dialer_account_rep_priority', 'dialer_account_reps', ['account_id', 'priority'])
