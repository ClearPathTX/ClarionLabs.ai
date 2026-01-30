#!/usr/bin/env python3
"""
Phase 6: Database Consolidation Script

This script consolidates the two separate databases (clearpath_app_db and clarion_postgres)
into a single unified database (clarion_postgres).

Strategy:
1. Copy app-only tables to marketing database
2. For overlapping tables, determine which DB has the master copy
3. Migrate data from the master copy
4. Drop duplicate tables from the source
5. Add foreign key constraints
6. Enable RLS on newly added tables

Prerequisites:
    1. Docker containers running: docker-compose -f docker-compose.local.yml up -d
    2. Both databases have organization_id columns (Phase 2 complete)
    3. Data migration complete (Phase 3 complete)

Usage:
    python scripts/migrations/consolidate_databases.py [--dry-run]
"""

import os
import sys
import argparse

# Add the project root to the path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

# Load local environment
from dotenv import load_dotenv
load_dotenv('.env.local', override=True)

from sqlalchemy import create_engine, text, inspect
from sqlalchemy.orm import sessionmaker

# =============================================================================
# Configuration
# =============================================================================

# Tables that exist ONLY in app database (need to be created in marketing DB)
APP_ONLY_TABLES = [
    'assessments',
    'audit_log',
    'chat_room_members',
    'chat_room_messages',
    'chat_rooms',
    'contacts',
    'conversation_shares',
    'direct_messages',
    'facilities',
    'facility_reps',
    'lead_messages',
    'message_templates',
    'notifications',
    'organization_google_ads_accounts',
    'organization_members',
    'organization_meta_ads_accounts',
    'organizations',
    'prospector_custom_column_values',
    'prospector_custom_columns',
    'prospector_folder_assignments',
    'prospector_folders',
    'saas_billing_events',
    'saas_oauth_connections',
    'saas_refresh_tokens',
    'saas_users',
    'security_events',
    'user_activities',
    'user_email_preferences',
]

# Tables that exist in BOTH databases - specify which is master
# Format: table_name: 'app' or 'marketing'
OVERLAPPING_TABLES = {
    'users': 'app',  # App DB has 26 users, marketing has 2
    'power_dialer_leads': 'marketing',  # Marketing has 6581, app has 1
    'conversations': 'app',  # App has 266, marketing has 5
    'messages': 'app',  # App has 1140, marketing has 16
    'tasks': 'app',  # App has 1343, marketing has 0
    'prospects': 'app',  # App has 13921, marketing has 0
    'websites': 'app',  # App has 1, marketing has 0
    'website_assets': 'app',  # Check counts
    'campaign_alerts': 'app',  # Check counts
    'generated_media': 'app',  # Check counts
    'facility_rep_assignments': 'app',  # Check counts
    'facility_services': 'app',  # Check counts
    'prospector_searches': 'app',  # Check counts
    'rep_active_calls': 'app',  # Check counts
    'rep_dialer_sessions': 'app',  # Check counts
}

# Tables to skip (system tables or already handled)
SKIP_TABLES = ['alembic_version']


def get_app_db_uri():
    """Get the app database URI."""
    server = os.getenv('APP_DB_SERVER', 'localhost')
    port = os.getenv('APP_DB_PORT', '5433')
    user = os.getenv('APP_DB_USER', 'postgres')
    password = os.getenv('APP_DB_PASSWORD', 'localdev123')
    db = os.getenv('APP_DB_NAME', 'clearpath_app_local')
    return f"postgresql://{user}:{password}@{server}:{port}/{db}"


def get_marketing_db_uri():
    """Get the marketing database URI."""
    server = os.getenv('POSTGRES_SERVER', 'localhost')
    port = os.getenv('POSTGRES_PORT', '5433')
    user = os.getenv('POSTGRES_USER', 'postgres')
    password = os.getenv('POSTGRES_PASSWORD', 'localdev123')
    db = os.getenv('POSTGRES_DB', 'clarion_postgres_local')
    return f"postgresql://{user}:{password}@{server}:{port}/{db}"


def get_table_ddl(engine, table_name):
    """Get the CREATE TABLE statement for a table."""
    with engine.connect() as conn:
        result = conn.execute(text(f"""
            SELECT
                'CREATE TABLE ' || quote_ident('{table_name}') || ' (' ||
                string_agg(
                    quote_ident(column_name) || ' ' ||
                    CASE
                        WHEN data_type = 'character varying' THEN 'VARCHAR(' || character_maximum_length || ')'
                        WHEN data_type = 'character' THEN 'CHAR(' || character_maximum_length || ')'
                        WHEN data_type = 'numeric' THEN 'NUMERIC(' || COALESCE(numeric_precision::text, '') || ',' || COALESCE(numeric_scale::text, '') || ')'
                        ELSE UPPER(data_type)
                    END ||
                    CASE WHEN is_nullable = 'NO' THEN ' NOT NULL' ELSE '' END ||
                    CASE WHEN column_default IS NOT NULL THEN ' DEFAULT ' || column_default ELSE '' END,
                    ', '
                ) || ');'
            FROM information_schema.columns
            WHERE table_name = '{table_name}'
            AND table_schema = 'public'
            GROUP BY table_name;
        """))
        row = result.fetchone()
        return row[0] if row else None


def copy_table_structure_and_data(app_engine, marketing_engine, table_name, dry_run=False):
    """Copy a table's structure and data from app DB to marketing DB."""
    print(f"\n  📋 Copying {table_name}...")

    app_inspector = inspect(app_engine)
    marketing_inspector = inspect(marketing_engine)

    # Check if table exists in marketing DB
    marketing_tables = marketing_inspector.get_table_names()
    if table_name in marketing_tables:
        print(f"    ⚠️  Table {table_name} already exists in marketing DB")
        return False

    # Get columns from app DB
    columns = app_inspector.get_columns(table_name)
    if not columns:
        print(f"    ❌ Table {table_name} not found in app DB")
        return False

    # Count rows in source
    with app_engine.connect() as conn:
        result = conn.execute(text(f"SELECT COUNT(*) FROM {table_name}"))
        row_count = result.scalar()

    print(f"    📊 {row_count} rows to copy")

    if dry_run:
        print(f"    [DRY RUN] Would copy table structure and {row_count} rows")
        return True

    # Use pg_dump/pg_restore for reliable table copying
    # For now, we'll use a simpler approach with CREATE TABLE AS
    with marketing_engine.begin() as conn:
        # Create the table using dblink (requires dblink extension)
        # Or we can use a Python-based approach
        pass

    return True


def migrate_overlapping_table(app_engine, marketing_engine, table_name, master_db, dry_run=False):
    """Migrate an overlapping table, using data from the master database."""
    print(f"\n  🔄 Migrating {table_name} (master: {master_db})...")

    if master_db == 'marketing':
        print(f"    ✅ Marketing DB is master - no migration needed")
        return True

    # Master is app DB - need to replace marketing DB's data
    with app_engine.connect() as app_conn:
        result = app_conn.execute(text(f"SELECT COUNT(*) FROM {table_name}"))
        app_count = result.scalar()

    with marketing_engine.connect() as mkt_conn:
        result = mkt_conn.execute(text(f"SELECT COUNT(*) FROM {table_name}"))
        mkt_count = result.scalar()

    print(f"    📊 App DB: {app_count} rows, Marketing DB: {mkt_count} rows")

    if dry_run:
        print(f"    [DRY RUN] Would replace marketing data with app data")
        return True

    # The actual migration would:
    # 1. Truncate marketing table
    # 2. Copy data from app table
    # This is complex due to foreign key constraints

    return True


def main():
    parser = argparse.ArgumentParser(description='Consolidate databases')
    parser.add_argument('--dry-run', action='store_true', help='Show what would be done without making changes')
    parser.add_argument('--step', choices=['analyze', 'copy-tables', 'migrate-data', 'enable-rls', 'all'],
                       default='analyze', help='Which step to run')
    args = parser.parse_args()

    print("=" * 70)
    print("📦 Phase 6: Database Consolidation")
    print("=" * 70)

    if args.dry_run:
        print("\n⚠️  DRY RUN MODE - No changes will be made\n")

    # Safety check - only run on local database
    server = os.getenv('POSTGRES_SERVER', '')
    if 'localhost' not in server and '127.0.0.1' not in server:
        print("❌ ERROR: This script should only run against localhost!")
        print(f"   Current POSTGRES_SERVER: {server}")
        sys.exit(1)

    # Connect to databases
    app_uri = get_app_db_uri()
    marketing_uri = get_marketing_db_uri()

    print(f"\n📍 App DB: {app_uri.split('@')[1]}")
    print(f"📍 Marketing DB: {marketing_uri.split('@')[1]}")

    app_engine = create_engine(app_uri)
    marketing_engine = create_engine(marketing_uri)

    app_inspector = inspect(app_engine)
    marketing_inspector = inspect(marketing_engine)

    app_tables = set(app_inspector.get_table_names())
    marketing_tables = set(marketing_inspector.get_table_names())

    print(f"\n📊 App DB tables: {len(app_tables)}")
    print(f"📊 Marketing DB tables: {len(marketing_tables)}")

    # Analyze
    overlapping = app_tables & marketing_tables - set(SKIP_TABLES)
    app_only = app_tables - marketing_tables - set(SKIP_TABLES)
    marketing_only = marketing_tables - app_tables - set(SKIP_TABLES)

    print(f"\n📋 Analysis:")
    print(f"   - Tables in both DBs: {len(overlapping)}")
    print(f"   - App-only tables: {len(app_only)}")
    print(f"   - Marketing-only tables: {len(marketing_only)}")

    if args.step == 'analyze' or args.step == 'all':
        print("\n" + "=" * 70)
        print("Step 1: Analyze Tables")
        print("=" * 70)

        print("\n📋 Tables to COPY from App DB (app-only):")
        for table in sorted(app_only):
            with app_engine.connect() as conn:
                result = conn.execute(text(f"SELECT COUNT(*) FROM {table}"))
                count = result.scalar()
            print(f"   - {table}: {count} rows")

        print("\n📋 Overlapping tables (need merge strategy):")
        for table in sorted(overlapping):
            with app_engine.connect() as conn:
                result = conn.execute(text(f"SELECT COUNT(*) FROM {table}"))
                app_count = result.scalar()
            with marketing_engine.connect() as conn:
                result = conn.execute(text(f"SELECT COUNT(*) FROM {table}"))
                mkt_count = result.scalar()
            master = OVERLAPPING_TABLES.get(table, 'unknown')
            print(f"   - {table}: App={app_count}, Marketing={mkt_count} (master: {master})")

        print("\n📋 Marketing-only tables (no action needed):")
        for table in sorted(marketing_only):
            with marketing_engine.connect() as conn:
                result = conn.execute(text(f"SELECT COUNT(*) FROM {table}"))
                count = result.scalar()
            print(f"   - {table}: {count} rows")

    if args.step == 'all':
        print("\n" + "=" * 70)
        print("⚠️  Full migration not yet implemented")
        print("=" * 70)
        print("""
Next steps to implement:
1. Create app-only tables in marketing DB (using pg_dump --schema-only)
2. Copy data using INSERT INTO ... SELECT via dblink or pg_dump/pg_restore
3. For overlapping tables where app is master:
   - Disable foreign keys
   - Truncate marketing table
   - Copy data from app
   - Re-enable foreign keys
4. Enable RLS on newly added tables
5. Update alembic_version to reflect merged state

This is a complex operation that should be done carefully with proper testing.
        """)

    print("\n✅ Analysis complete")
    print("\nTo proceed with actual migration, the script needs to be extended with:")
    print("  1. Table DDL copying via pg_dump")
    print("  2. Data migration via COPY or INSERT")
    print("  3. Foreign key constraint handling")
    print("  4. RLS policy creation for new tables")


if __name__ == "__main__":
    main()
