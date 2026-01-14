"""Add facility_transfer_number column to power_dialer_leads

Revision ID: 019_add_facility_transfer_number
Revises: 018_replace_accounts_with_facility_assignments
Create Date: 2026-01-14

Adds a phone number column for call transfers per facility.
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '019_add_facility_transfer_number'
down_revision = '018_replace_accounts_with_facility_assignments'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add facility_transfer_number column to power_dialer_leads"""
    # Column may already exist if added directly to production
    try:
        op.add_column(
            'power_dialer_leads',
            sa.Column('facility_transfer_number', sa.String(20), nullable=True)
        )
    except Exception:
        # Column already exists, skip
        pass


def downgrade() -> None:
    """Remove facility_transfer_number column from power_dialer_leads"""
    op.drop_column('power_dialer_leads', 'facility_transfer_number')
