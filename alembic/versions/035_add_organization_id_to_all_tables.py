"""Add organization_id to all tenant-scoped tables

Revision ID: 035_add_org_id
Revises: 034_align_schema
Create Date: 2026-02-10

Adds organization_id (String(36), FK to organizations.id, nullable=True)
and an index to every tenant-scoped table. Pure DDL, no data changes.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision = '035_add_org_id'
down_revision = '034_align_schema'
branch_labels = None
depends_on = None

# All tables that should receive organization_id
TABLES = [
    # Google Ads
    'campaign_performance',
    'keyword_performance',
    'search_term_performance',
    'ad_group_performance',
    'ads_performance',
    'google_ads_data',
    'google_ads_change_events',
    # Google Ads Other
    'call_level_data',
    'conversion_actions',
    'change_events',
    'crm_enhancement',
    # Meta Ads
    'meta_ads_accounts',
    'meta_ads_campaigns',
    'meta_ads_ad_sets',
    'meta_ads_ads',
    'meta_ads_insights_daily',
    'meta_ads_insights_demographics',
    'meta_ads_creatives',
    'meta_ads_images',
    # Power Dialer
    'power_dialer_leads',
    'lead_messages',
    'message_templates',
    'facilities',
    'facility_reps',
    'facility_rep_assignments',
    'ctm_transfer_correlations',
    # Rep Tracking
    'rep_dialer_sessions',
    'rep_active_calls',
    'dialer_call_attempts',
    'rep_session_events',
    'rep_daily_stats',
    # Outbound
    'outbound_facilities',
    'outbound_phone_numbers',
    'outbound_calls',
    'outbound_call_attempts',
    'outbound_callback',
    'outbound_daily_stats',
    'outbound_call_configs',
    'vapi_assistants',
    # B.E.N.
    'ben_patients',
    'ben_insurance_policies',
    'ben_eligibility_checks',
    'ben_benefits',
    'ben_check_history',
    'ben_check_notes',
    # Conversations
    'conversations',
    'messages',
    'notifications',
    'campaign_alerts',
    'direct_messages',
    'conversation_shares',
    'chat_rooms',
    'chat_room_members',
    'chat_room_messages',
    # Tasks
    'tasks',
    'task_tags',
    # Websites
    'websites',
    'website_pages',
    'website_assets',
    'website_deployments',
    'website_contacts',
    'website_assessments',
    'generated_media',
    # Prospector
    'prospector_searches',
    'prospects',
    'prospector_custom_columns',
    'prospector_custom_column_values',
    'prospector_folders',
    'prospector_folder_assignments',
    # ML/Recs
    'search_term_keyword_recommendations',
    'search_term_negative_recommendations',
    # Infra
    'mac_mini_devices',
    'mac_mini_health_log',
    'llm_token_usage',
    'user_email_preferences',
    # Activity
    'user_activities',
    'security_events',
    # Facility services
    'facility_services',
]


def upgrade() -> None:
    """Add organization_id column and index to all tenant-scoped tables."""
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = inspector.get_table_names()

    for table_name in TABLES:
        if table_name not in existing_tables:
            continue

        existing_columns = [c['name'] for c in inspector.get_columns(table_name)]

        if 'organization_id' not in existing_columns:
            op.add_column(
                table_name,
                sa.Column(
                    'organization_id',
                    sa.String(36),
                    sa.ForeignKey('organizations.id'),
                    nullable=True,
                ),
            )

        # Create index (idempotent check)
        existing_indexes = [idx['name'] for idx in inspector.get_indexes(table_name)]
        index_name = f'ix_{table_name}_org_id'
        if index_name not in existing_indexes and 'organization_id' in [
            c['name'] for c in inspector.get_columns(table_name)
        ]:
            op.create_index(index_name, table_name, ['organization_id'])


def downgrade() -> None:
    """Remove organization_id column and index from all tenant-scoped tables."""
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = inspector.get_table_names()

    for table_name in reversed(TABLES):
        if table_name not in existing_tables:
            continue

        existing_columns = [c['name'] for c in inspector.get_columns(table_name)]
        if 'organization_id' not in existing_columns:
            continue

        existing_indexes = [idx['name'] for idx in inspector.get_indexes(table_name)]
        index_name = f'ix_{table_name}_org_id'
        if index_name in existing_indexes:
            op.drop_index(index_name, table_name)

        op.drop_column(table_name, 'organization_id')
