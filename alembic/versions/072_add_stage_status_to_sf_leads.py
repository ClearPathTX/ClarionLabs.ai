"""Add stage_status column to organization_salesforce_leads and backfill
from custom_fields->>'Stage_Status__c'.

Revision ID: 072_add_stage_status_to_sf_leads
Revises: 071_add_campaign_keyword_perf_indexes
Create Date: 2026-03-06
"""
from alembic import op
import sqlalchemy as sa

# revision identifiers
revision = '072_add_stage_status_to_sf_leads'
down_revision = '071_add_campaign_keyword_perf_indexes'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'organization_salesforce_leads',
        sa.Column('stage_status', sa.String(100), nullable=True),
    )

    op.create_index(
        'ix_user_sf_leads_stage_status',
        'organization_salesforce_leads',
        ['organization_id', 'stage_status'],
    )

    # Backfill from custom_fields JSONB
    op.execute(
        "UPDATE organization_salesforce_leads "
        "SET stage_status = custom_fields->>'Stage_Status__c' "
        "WHERE custom_fields->>'Stage_Status__c' IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_index('ix_user_sf_leads_stage_status', table_name='organization_salesforce_leads')
    op.drop_column('organization_salesforce_leads', 'stage_status')
