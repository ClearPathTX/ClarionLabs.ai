"""Add organization_id to tenant-scoped tables

Revision ID: 026_add_organization_id_to_tables
Revises: 025_create_organization_tables
Create Date: 2026-01-26

This migration adds organization_id foreign key to all tenant-scoped data tables.
This is Phase 2 of the multi-tenant migration plan.

Tables that get organization_id:
- Marketing data (campaigns, keywords, search terms, ads, etc.)
- Meta Ads data
- GA4 data
- B.E.N. insurance data
- Power Dialer data
- CRM data
- Conversations and messages
- Notifications and alerts

Tables that do NOT get organization_id:
- users (linked via organization_members junction table)
- alembic_version (system table)
- saas_* tables (separate SaaS user model from colleague's testing)
- Organization tables themselves (they ARE the tenant)
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

# revision identifiers, used by Alembic.
revision = '026_add_organization_id_to_tables'
down_revision = '025_create_organization_tables'
branch_labels = None
depends_on = None


# =============================================================================
# TABLES TO ADD organization_id TO
# =============================================================================
# Organized by category for clarity

MARKETING_TABLES = [
    'campaign_performance',
    'keyword_performance',
    'search_term_performance',
    'ad_group_performance',
    'ads_performance',
    'audience_performance',
    'geographic_performance',
    'conversion_actions',
    'call_level_data',
    'crm_enhancement',
    'google_ads_data',
    'google_ads_change_events',
    'google_ads_change_status',
    'google_ads_customer_accounts',
    'customer_accounts',
]

META_ADS_TABLES = [
    'meta_ads_accounts',
    'meta_ads_campaigns',
    'meta_ads_ad_sets',
    'meta_ads_ads',
    'meta_ads_creatives',
    'meta_ads_images',
    'meta_ads_videos',
    'meta_ads_insights_daily',
    'meta_ads_insights_demographics',
    'meta_ads_sync_log',
    'meta_ad_insights',
    'meta_campaigns',
    'meta_demographics',
    'meta_leads',
    'meta_targeting_options',
]

GA4_TABLES = [
    'ga4_property_mapping',
    'ga4_summary_daily',
    'ga4_traffic_daily',
    'ga4_acquisition_daily',
    'ga4_geo_daily',
    'ga4_devices_daily',
    'ga4_pages_daily',
    'ga4_events_daily',
    'ga4_referrers_daily',
    'ga4_languages_daily',
    'ga4_content_groups_daily',
    'ga4_landing_pages_extended_daily',
    'ga4_outbound_clicks_daily',
    'ga4_file_downloads_daily',
    'ga4_video_engagement_daily',
    'ga4_scroll_depth_daily',
    'ga4_site_search_daily',
    'ga4_hourly_patterns_daily',
    'ga4_user_types_daily',
    'ga4_google_ads_daily',
    'ga4_sync_log',
]

BEN_TABLES = [
    'ben_patients',
    'ben_eligibility_checks',
    'ben_insurance_policies',
    'ben_benefits',
    'ben_payers',
    'ben_check_history',
    'ben_check_notes',
]

POWER_DIALER_TABLES = [
    'power_dialer_leads',
    'lead_messages',
    'message_templates',
    'facilities',
    'facility_reps',
    'facility_rep_assignments',
    'rep_dialer_sessions',
    'rep_active_calls',
    'dialer_accounts',
    'dialer_account_reps',
]

APP_TABLES = [
    'conversations',
    'messages',
    'notifications',
    'campaign_alerts',
    'tasks',
    'task_tags',
]

PROSPECTOR_TABLES = [
    'prospects',
    'prospector_searches',
    'prospector_folders',
    'prospector_custom_columns',
    'prospector_custom_column_values',
    'prospector_folder_assignments',
]

WEBSITE_TABLES = [
    'websites',
    'website_pages',
    'website_assets',
    'website_deployments',
    'generated_media',
]

ML_TABLES = [
    'search_term_learnings',
    'ml_change_learnings',
    'recommendation_feedback',
    'search_term_keyword_recommendations',
    'search_term_negative_recommendations',
    'manual_actions',
]

OTHER_TABLES = [
    'copy_generation_log',
    'copy_pattern_weights',
    'copy_performance_analysis',
    'ad_grades',
    'ml_image_features',
    'ml_visual_patterns',
    'clarity_sessions',
    'clarity_session_urls',
    'clarity_session_gclids',
    'facility_services',
    'user_email_preferences',
    'user_activities',
    'security_events',
    'contacts',
    'assessments',
    'chat_rooms',
    'chat_room_members',
    'chat_room_messages',
    'direct_messages',
    'conversation_shares',
]

# Combine all tables
ALL_TABLES = (
    MARKETING_TABLES +
    META_ADS_TABLES +
    GA4_TABLES +
    BEN_TABLES +
    POWER_DIALER_TABLES +
    APP_TABLES +
    PROSPECTOR_TABLES +
    WEBSITE_TABLES +
    ML_TABLES +
    OTHER_TABLES
)


def upgrade() -> None:
    # Get database connection to check which tables exist
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = inspector.get_table_names()

    print(f"\n📦 Adding organization_id to {len(ALL_TABLES)} tables...")

    added_count = 0
    skipped_count = 0

    for table_name in ALL_TABLES:
        if table_name not in existing_tables:
            print(f"  ⏭️  Skipping {table_name} (table does not exist)")
            skipped_count += 1
            continue

        # Check if organization_id column already exists
        columns = [col['name'] for col in inspector.get_columns(table_name)]
        if 'organization_id' in columns:
            print(f"  ⏭️  Skipping {table_name} (organization_id already exists)")
            skipped_count += 1
            continue

        # Add organization_id column (nullable initially for backfill)
        # Note: We don't use index=True here because Alembic's add_column with index=True
        # creates an auto-named index that we can't easily reference in downgrade.
        # Instead, we create a named index explicitly.
        op.add_column(
            table_name,
            sa.Column(
                'organization_id',
                UUID(as_uuid=True),
                sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                nullable=True  # Nullable for now, will be set NOT NULL after backfill
            )
        )

        # Create named index for performance (allows clean downgrade)
        op.create_index(
            f'ix_{table_name}_organization_id',
            table_name,
            ['organization_id']
        )

        print(f"  ✅ Added organization_id to {table_name}")
        added_count += 1

    print(f"\n✅ Migration complete: {added_count} tables updated, {skipped_count} skipped")


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = inspector.get_table_names()

    print(f"\n🔄 Removing organization_id from tables...")

    for table_name in ALL_TABLES:
        if table_name not in existing_tables:
            continue

        columns = [col['name'] for col in inspector.get_columns(table_name)]
        if 'organization_id' not in columns:
            continue

        # Drop index first
        try:
            op.drop_index(f'ix_{table_name}_organization_id', table_name)
        except Exception:
            pass  # Index might not exist

        # Drop column
        op.drop_column(table_name, 'organization_id')
        print(f"  ✅ Removed organization_id from {table_name}")

    print("\n✅ Downgrade complete")
