"""Add power_dialer_leads table for Meta Ads lead ingestion via Zapier

Revision ID: 015_add_power_dialer_leads_table
Revises: 014_add_search_term_learnings_table
Create Date: 2026-01-08

Creates the power_dialer_leads table in clarion_postgres for:
- Storing leads from Meta Ads via Google Sheets/Zapier webhook
- Flexible column mapping for different sheet structures
- Duplicate detection and deduplication
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = '015_add_power_dialer_leads_table'
down_revision = '014_add_search_term_learnings_table'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create power_dialer_leads table for Meta Ads lead ingestion"""

    op.create_table(
        'power_dialer_leads',
        # Primary key
        sa.Column('id', sa.Integer(), nullable=False),

        # Meta Ads source identifiers (prefixes stripped)
        sa.Column('meta_lead_id', sa.String(50), nullable=True),
        sa.Column('form_id', sa.String(50), nullable=True),
        sa.Column('ad_id', sa.String(50), nullable=True),
        sa.Column('adset_id', sa.String(50), nullable=True),
        sa.Column('campaign_id', sa.String(50), nullable=True),

        # Ad info (names)
        sa.Column('ad_name', sa.String(500), nullable=True),
        sa.Column('adset_name', sa.String(500), nullable=True),
        sa.Column('campaign_name', sa.String(500), nullable=True),
        sa.Column('form_name', sa.String(500), nullable=True),

        # Contact information
        sa.Column('full_name', sa.String(500), nullable=True),
        sa.Column('phone_number', sa.String(50), nullable=False),
        sa.Column('phone_raw', sa.String(100), nullable=True),

        # Location
        sa.Column('state', sa.String(50), nullable=True),

        # Lead metadata
        sa.Column('created_time', sa.DateTime(timezone=True), nullable=True),
        sa.Column('platform', sa.String(20), nullable=True),
        sa.Column('is_organic', sa.Boolean(), nullable=False, server_default='false'),

        # Customer/Facility identification
        sa.Column('sheet_name', sa.String(255), nullable=False),
        sa.Column('facility_name', sa.String(255), nullable=True),

        # Status tracking
        sa.Column('meta_lead_status', sa.String(50), nullable=True),
        sa.Column('dialer_status', sa.String(50), nullable=False, server_default='new'),

        # Form responses (custom form questions - JSONB for flexibility)
        sa.Column('form_responses', postgresql.JSONB(), nullable=True),

        # Deduplication
        sa.Column('is_duplicate', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('duplicate_of_id', sa.Integer(), nullable=True),

        # Timestamps
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=True),

        # Constraints
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['duplicate_of_id'], ['power_dialer_leads.id'], ondelete='SET NULL'),
    )

    # Primary indexes
    op.create_index('ix_power_dialer_leads_id', 'power_dialer_leads', ['id'])
    op.create_index('ix_power_dialer_leads_meta_lead_id', 'power_dialer_leads', ['meta_lead_id'])
    op.create_index('ix_power_dialer_leads_form_id', 'power_dialer_leads', ['form_id'])
    op.create_index('ix_power_dialer_leads_ad_id', 'power_dialer_leads', ['ad_id'])
    op.create_index('ix_power_dialer_leads_adset_id', 'power_dialer_leads', ['adset_id'])
    op.create_index('ix_power_dialer_leads_campaign_id', 'power_dialer_leads', ['campaign_id'])
    op.create_index('ix_power_dialer_leads_phone_number', 'power_dialer_leads', ['phone_number'])
    op.create_index('ix_power_dialer_leads_state', 'power_dialer_leads', ['state'])
    op.create_index('ix_power_dialer_leads_created_time', 'power_dialer_leads', ['created_time'])
    op.create_index('ix_power_dialer_leads_sheet_name', 'power_dialer_leads', ['sheet_name'])
    op.create_index('ix_power_dialer_leads_facility_name', 'power_dialer_leads', ['facility_name'])
    op.create_index('ix_power_dialer_leads_meta_lead_status', 'power_dialer_leads', ['meta_lead_status'])
    op.create_index('ix_power_dialer_leads_dialer_status', 'power_dialer_leads', ['dialer_status'])
    op.create_index('ix_power_dialer_leads_is_duplicate', 'power_dialer_leads', ['is_duplicate'])
    op.create_index('ix_power_dialer_leads_created_at', 'power_dialer_leads', ['created_at'])

    # Composite indexes for common queries
    op.create_index('ix_power_dialer_lead_phone_facility', 'power_dialer_leads',
                    ['phone_number', 'facility_name'])
    op.create_index('ix_power_dialer_lead_status_created', 'power_dialer_leads',
                    ['dialer_status', 'created_at'])
    op.create_index('ix_power_dialer_lead_sheet_status', 'power_dialer_leads',
                    ['sheet_name', 'dialer_status'])

    # Unique constraint for deduplication (same lead from same form)
    op.create_unique_constraint(
        'uq_power_dialer_lead_source',
        'power_dialer_leads',
        ['meta_lead_id', 'form_id']
    )


def downgrade() -> None:
    """Drop power_dialer_leads table"""

    # Drop unique constraint
    op.drop_constraint('uq_power_dialer_lead_source', 'power_dialer_leads', type_='unique')

    # Drop composite indexes
    op.drop_index('ix_power_dialer_lead_sheet_status', table_name='power_dialer_leads')
    op.drop_index('ix_power_dialer_lead_status_created', table_name='power_dialer_leads')
    op.drop_index('ix_power_dialer_lead_phone_facility', table_name='power_dialer_leads')

    # Drop primary indexes
    op.drop_index('ix_power_dialer_leads_created_at', table_name='power_dialer_leads')
    op.drop_index('ix_power_dialer_leads_is_duplicate', table_name='power_dialer_leads')
    op.drop_index('ix_power_dialer_leads_dialer_status', table_name='power_dialer_leads')
    op.drop_index('ix_power_dialer_leads_meta_lead_status', table_name='power_dialer_leads')
    op.drop_index('ix_power_dialer_leads_facility_name', table_name='power_dialer_leads')
    op.drop_index('ix_power_dialer_leads_sheet_name', table_name='power_dialer_leads')
    op.drop_index('ix_power_dialer_leads_created_time', table_name='power_dialer_leads')
    op.drop_index('ix_power_dialer_leads_state', table_name='power_dialer_leads')
    op.drop_index('ix_power_dialer_leads_phone_number', table_name='power_dialer_leads')
    op.drop_index('ix_power_dialer_leads_campaign_id', table_name='power_dialer_leads')
    op.drop_index('ix_power_dialer_leads_adset_id', table_name='power_dialer_leads')
    op.drop_index('ix_power_dialer_leads_ad_id', table_name='power_dialer_leads')
    op.drop_index('ix_power_dialer_leads_form_id', table_name='power_dialer_leads')
    op.drop_index('ix_power_dialer_leads_meta_lead_id', table_name='power_dialer_leads')
    op.drop_index('ix_power_dialer_leads_id', table_name='power_dialer_leads')

    # Drop table
    op.drop_table('power_dialer_leads')
