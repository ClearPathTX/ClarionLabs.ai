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
    # NOTE: power_dialer_leads is in the MARKETING database (clarion_postgres),
    # but Alembic runs against the APP database (clearpath_app_db).
    # The column was added directly via SQL to the marketing database.
    # This migration is a no-op placeholder to maintain version history.
    pass


def downgrade() -> None:
    """Remove facility_transfer_number column from power_dialer_leads"""
    # NOTE: Column is in marketing database, not managed by Alembic.
    pass
