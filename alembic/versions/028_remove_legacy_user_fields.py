"""Remove legacy user fields moved to Organization model

Phase 7 of multi-tenant migration: Drop columns from users table
that are now handled by Organization model + RLS.

Removed columns:
- allowed_campaign_ids, allowed_customer_ids → replaced by RLS + organization_id
- facility_name, facility_npi, facility_taxonomy, facility_address,
  facility_phone, facility_tax_id, facility_service_codes → moved to Organization model

Revision ID: 028_remove_legacy_user_fields
Revises: 027_enable_row_level_security
Create Date: 2026-01-27
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, ARRAY

# revision identifiers, used by Alembic.
revision = '028_remove_legacy_user_fields'
down_revision = '027_enable_row_level_security'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Drop legacy columns from users table
    op.drop_column('users', 'allowed_campaign_ids')
    op.drop_column('users', 'allowed_customer_ids')
    op.drop_column('users', 'facility_name')
    op.drop_column('users', 'facility_npi')
    op.drop_column('users', 'facility_taxonomy')
    op.drop_column('users', 'facility_address')
    op.drop_column('users', 'facility_phone')
    op.drop_column('users', 'facility_tax_id')
    op.drop_column('users', 'facility_service_codes')


def downgrade() -> None:
    # Re-add legacy columns (nullable, no data restored)
    op.add_column('users', sa.Column('facility_service_codes', JSONB, nullable=True))
    op.add_column('users', sa.Column('facility_tax_id', sa.String(20), nullable=True))
    op.add_column('users', sa.Column('facility_phone', sa.String(20), nullable=True))
    op.add_column('users', sa.Column('facility_address', sa.String(500), nullable=True))
    op.add_column('users', sa.Column('facility_taxonomy', sa.String(20), nullable=True))
    op.add_column('users', sa.Column('facility_npi', sa.String(10), nullable=True))
    op.add_column('users', sa.Column('facility_name', sa.String(255), nullable=True))
    op.add_column('users', sa.Column('allowed_customer_ids', JSONB, nullable=True))
    op.add_column('users', sa.Column('allowed_campaign_ids', JSONB, nullable=True))
