"""Add server_default to organization_id columns

Revision ID: 038_add_org_server_defaults
Revises: 037_enforce_not_null
Create Date: 2026-02-11

Adds a PostgreSQL-level DEFAULT on organization_id so that any INSERT
that omits the column automatically gets the ClearPath org UUID.
This is a safety net for Celery workers, external codebases, and
legacy data flows that don't yet set organization_id explicitly.

Also fixes tables missed or misnamed in migration 037:
- recommendation_feedback and audit_log (missing from 037)
- contacts (was 'website_contacts'), assessments (was 'website_assessments'),
  outbound_callbacks (was 'outbound_callback')
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text


# revision identifiers, used by Alembic.
revision = '038_add_org_server_defaults'
down_revision = '037_enforce_not_null'
branch_labels = None
depends_on = None

CLEARPATH_ORG_ID = '00000000-0000-4000-a000-000000000001'

# All tenant-scoped tables (corrected names + 2 previously missed)
TABLES = [
    # --- Google Ads ---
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
    # --- CRM ---
    'crm_enhancement',
    # --- Meta Ads ---
    'meta_ads_accounts',
    'meta_ads_campaigns',
    'meta_ads_ad_sets',
    'meta_ads_ads',
    'meta_ads_insights_daily',
    'meta_ads_insights_demographics',
    'meta_ads_creatives',
    'meta_ads_images',
    # --- Power Dialer ---
    'power_dialer_leads',
    'lead_messages',
    'message_templates',
    # --- Facilities ---
    'facilities',
    'facility_reps',
    'facility_rep_assignments',
    'ctm_transfer_correlations',
    # --- Rep Analytics ---
    'rep_dialer_sessions',
    'rep_active_calls',
    'dialer_call_attempts',
    'rep_session_events',
    'rep_daily_stats',
    # --- Outbound ---
    'outbound_facilities',
    'outbound_phone_numbers',
    'outbound_calls',
    'outbound_call_attempts',
    'outbound_callbacks',
    'outbound_daily_stats',
    'outbound_call_configs',
    'vapi_assistants',
    # --- B.E.N. ---
    'ben_patients',
    'ben_insurance_policies',
    'ben_eligibility_checks',
    'ben_benefits',
    'ben_check_history',
    'ben_check_notes',
    # --- Chat/Messaging ---
    'conversations',
    'messages',
    'notifications',
    'campaign_alerts',
    'direct_messages',
    'conversation_shares',
    'chat_rooms',
    'chat_room_members',
    'chat_room_messages',
    # --- Tasks ---
    'tasks',
    'task_tags',
    # --- Websites ---
    'websites',
    'website_pages',
    'website_assets',
    'website_deployments',
    'contacts',
    'assessments',
    # --- Media ---
    'generated_media',
    # --- Prospector ---
    'prospector_searches',
    'prospects',
    'prospector_custom_columns',
    'prospector_custom_column_values',
    'prospector_folders',
    'prospector_folder_assignments',
    # --- Recommendations ---
    'search_term_keyword_recommendations',
    'search_term_negative_recommendations',
    # --- Infrastructure ---
    'mac_mini_devices',
    'mac_mini_health_log',
    'llm_token_usage',
    'user_email_preferences',
    # --- Activity/Security ---
    'user_activities',
    'security_events',
    'facility_services',
    # --- Previously missed by 037 ---
    'recommendation_feedback',
    'audit_log',
]


def upgrade() -> None:
    """Add server_default to organization_id on all tenant-scoped tables."""
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = inspector.get_table_names()

    for table_name in TABLES:
        if table_name not in existing_tables:
            continue

        existing_columns = {c['name']: c for c in inspector.get_columns(table_name)}
        if 'organization_id' not in existing_columns:
            continue

        col_info = existing_columns['organization_id']
        is_nullable = col_info.get('nullable', True)

        # For tables missed by 037 (recommendation_feedback, audit_log)
        # or misnamed (contacts, assessments, outbound_callbacks):
        # backfill NULLs and enforce NOT NULL before adding default
        if is_nullable:
            # Backfill any NULLs
            null_count = conn.execute(
                text(f"SELECT COUNT(*) FROM {table_name} WHERE organization_id IS NULL")
            ).scalar()
            if null_count > 0:
                conn.execute(
                    text(
                        f"UPDATE {table_name} SET organization_id = :org_id "
                        f"WHERE organization_id IS NULL"
                    ),
                    {'org_id': CLEARPATH_ORG_ID},
                )

            # Enforce NOT NULL
            op.alter_column(
                table_name,
                'organization_id',
                existing_type=sa.String(36),
                nullable=False,
                server_default=CLEARPATH_ORG_ID,
            )
        else:
            # Already NOT NULL, just add server_default
            op.alter_column(
                table_name,
                'organization_id',
                existing_type=sa.String(36),
                server_default=CLEARPATH_ORG_ID,
                existing_nullable=False,
            )


def downgrade() -> None:
    """Remove server_default from organization_id columns."""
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
            server_default=None,
        )
