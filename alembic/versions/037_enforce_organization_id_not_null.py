"""Enforce NOT NULL on organization_id columns

Revision ID: 037_enforce_not_null
Revises: 036_backfill_org_ids
Create Date: 2026-02-10

After backfill is complete, tighten organization_id to NOT NULL
on all tenant-scoped tables. Includes safety check to verify
zero NULL rows remain before altering.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text


# revision identifiers, used by Alembic.
revision = '037_enforce_not_null'
down_revision = '036_backfill_org_ids'
branch_labels = None
depends_on = None

# Same table list as migrations 035 and 036
TABLES = [
    'campaign_performance',
    'keyword_performance',
    'search_term_performance',
    'ad_group_performance',
    'ads_performance',
    'google_ads_data',
    'google_ads_change_events',
    'call_level_data',
    'conversion_actions',
    'change_events',
    'crm_enhancement',
    'meta_ads_accounts',
    'meta_ads_campaigns',
    'meta_ads_ad_sets',
    'meta_ads_ads',
    'meta_ads_insights_daily',
    'meta_ads_insights_demographics',
    'meta_ads_creatives',
    'meta_ads_images',
    'power_dialer_leads',
    'lead_messages',
    'message_templates',
    'facilities',
    'facility_reps',
    'facility_rep_assignments',
    'ctm_transfer_correlations',
    'rep_dialer_sessions',
    'rep_active_calls',
    'dialer_call_attempts',
    'rep_session_events',
    'rep_daily_stats',
    'outbound_facilities',
    'outbound_phone_numbers',
    'outbound_calls',
    'outbound_call_attempts',
    'outbound_callback',
    'outbound_daily_stats',
    'outbound_call_configs',
    'vapi_assistants',
    'ben_patients',
    'ben_insurance_policies',
    'ben_eligibility_checks',
    'ben_benefits',
    'ben_check_history',
    'ben_check_notes',
    'conversations',
    'messages',
    'notifications',
    'campaign_alerts',
    'direct_messages',
    'conversation_shares',
    'chat_rooms',
    'chat_room_members',
    'chat_room_messages',
    'tasks',
    'task_tags',
    'websites',
    'website_pages',
    'website_assets',
    'website_deployments',
    'website_contacts',
    'website_assessments',
    'generated_media',
    'prospector_searches',
    'prospects',
    'prospector_custom_columns',
    'prospector_custom_column_values',
    'prospector_folders',
    'prospector_folder_assignments',
    'search_term_keyword_recommendations',
    'search_term_negative_recommendations',
    'mac_mini_devices',
    'mac_mini_health_log',
    'llm_token_usage',
    'user_email_preferences',
    'user_activities',
    'security_events',
    'facility_services',
]


def upgrade() -> None:
    """Enforce NOT NULL on organization_id after verifying backfill."""
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = inspector.get_table_names()

    for table_name in TABLES:
        if table_name not in existing_tables:
            continue

        existing_columns = {c['name']: c for c in inspector.get_columns(table_name)}
        if 'organization_id' not in existing_columns:
            continue

        # Skip if already NOT NULL
        if not existing_columns['organization_id'].get('nullable', True):
            continue

        # Safety check: verify zero NULL rows
        null_count = conn.execute(
            text(f"SELECT COUNT(*) FROM {table_name} WHERE organization_id IS NULL")
        ).scalar()

        if null_count > 0:
            raise RuntimeError(
                f"Cannot enforce NOT NULL on {table_name}.organization_id: "
                f"{null_count} rows still have NULL. Run migration 036 first."
            )

        op.alter_column(
            table_name,
            'organization_id',
            existing_type=sa.String(36),
            nullable=False,
        )


def downgrade() -> None:
    """Revert organization_id to nullable."""
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = inspector.get_table_names()

    for table_name in TABLES:
        if table_name not in existing_tables:
            continue

        existing_columns = [c['name'] for c in inspector.get_columns(table_name)]
        if 'organization_id' not in existing_columns:
            continue

        op.alter_column(
            table_name,
            'organization_id',
            existing_type=sa.String(36),
            nullable=True,
        )
