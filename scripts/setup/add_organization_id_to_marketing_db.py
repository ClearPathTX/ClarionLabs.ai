#!/usr/bin/env python3
"""
Add organization_id to Marketing Database Tables

This script adds organization_id column to all tenant-scoped tables in the
marketing database (clarion_postgres). The Alembic migrations run against the
app database, so we need this separate script for the marketing database.

Usage:
    python scripts/setup/add_organization_id_to_marketing_db.py

Prerequisites:
    1. Docker containers running: docker-compose -f docker-compose.local.yml up -d
    2. Organization tables created in app database (alembic upgrade head)
    3. .env.local configured with local database settings
"""

import os
import sys

# Add the project root to the path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

# Load local environment
from dotenv import load_dotenv
load_dotenv('.env.local', override=True)

from sqlalchemy import create_engine, text, inspect

# Marketing database tables that need organization_id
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
    'ad_grade_history',
    'ml_image_features',
    'ml_visual_patterns',
    'clarity_sessions',
    'clarity_session_urls',
    'clarity_session_gclids',
    # Tables that may exist in both databases - check for them
    'dialer_accounts',
    'dialer_account_reps',
    'facility_services',
    'campaign_alerts',
    'conversations',
]

ALL_TABLES = (
    MARKETING_TABLES +
    META_ADS_TABLES +
    GA4_TABLES +
    BEN_TABLES +
    ML_TABLES +
    OTHER_TABLES
)


def get_marketing_db_uri():
    """Get the marketing database URI."""
    server = os.getenv('POSTGRES_SERVER', 'localhost')
    port = os.getenv('POSTGRES_PORT', '5433')
    user = os.getenv('POSTGRES_USER', 'postgres')
    password = os.getenv('POSTGRES_PASSWORD', 'localdev123')
    db = os.getenv('POSTGRES_DB', 'clarion_postgres_local')

    return f"postgresql://{user}:{password}@{server}:{port}/{db}"


def main():
    print("=" * 60)
    print("📦 Adding organization_id to Marketing Database Tables")
    print("=" * 60)
    print()

    # Safety check - only run on local database
    server = os.getenv('POSTGRES_SERVER', '')
    if 'localhost' not in server and '127.0.0.1' not in server:
        print("❌ ERROR: This script should only run against localhost!")
        print(f"   Current POSTGRES_SERVER: {server}")
        sys.exit(1)

    db_uri = get_marketing_db_uri()
    print(f"📍 Database: {db_uri.replace(os.getenv('POSTGRES_PASSWORD', ''), '***')}")
    print()

    engine = create_engine(db_uri)
    inspector = inspect(engine)
    existing_tables = inspector.get_table_names()

    print(f"📊 Found {len(existing_tables)} tables in marketing database")
    print()

    added_count = 0
    skipped_count = 0

    with engine.begin() as conn:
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

            # Add organization_id column (nullable for backfill phase)
            # Note: We can't add FK to organizations table since it's in a different database
            # The FK will be enforced at application level until database consolidation
            conn.execute(text(f"""
                ALTER TABLE {table_name}
                ADD COLUMN organization_id UUID NULL
            """))

            # Create index for performance
            conn.execute(text(f"""
                CREATE INDEX ix_{table_name}_organization_id
                ON {table_name} (organization_id)
            """))

            print(f"  ✅ Added organization_id to {table_name}")
            added_count += 1

    print()
    print("=" * 60)
    print(f"✅ Migration complete: {added_count} tables updated, {skipped_count} skipped")
    print("=" * 60)
    print()
    print("Note: Foreign key to organizations table will be added after")
    print("database consolidation (Phase 6 of migration plan).")
    print()


if __name__ == "__main__":
    main()
