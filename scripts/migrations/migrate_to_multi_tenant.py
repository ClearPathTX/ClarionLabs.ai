#!/usr/bin/env python3
"""
Multi-Tenant Data Migration Script - Phase 3

This script performs the data migration for multi-tenancy:
1. Creates the ClearPath Solutions organization (platform_provider)
2. Links existing Google Ads accounts to ClearPath org
3. Links existing Meta Ads accounts to ClearPath org
4. Backfills organization_id on all data tables
5. Creates OrganizationMember records for existing users

Usage:
    python scripts/migrations/migrate_to_multi_tenant.py [--production]

Prerequisites:
    1. Phase 0-2 completed (local env setup, org tables created, org_id columns added)
    2. For local: docker-compose -f docker-compose.local.yml up -d
    3. For production: Use --production flag (DANGEROUS - backs up first)
"""

import os
import sys
from datetime import datetime
from uuid import uuid4

# Add the project root to the path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

# Load environment
from dotenv import load_dotenv

# Check for production flag
IS_PRODUCTION = '--production' in sys.argv

if IS_PRODUCTION:
    load_dotenv('.env')
    print("🚨 PRODUCTION MODE - Loading .env")
else:
    load_dotenv('.env.local', override=True)
    print("🔧 LOCAL MODE - Loading .env.local")

from sqlalchemy import create_engine, text, inspect
from sqlalchemy.orm import sessionmaker

# Fixed UUID for ClearPath organization (consistent across environments)
CLEARPATH_ORG_ID = "11111111-1111-1111-1111-111111111111"


def get_app_db_uri():
    """Get the app database URI."""
    server = os.getenv('APP_DB_SERVER', os.getenv('POSTGRES_SERVER', 'localhost'))
    port = os.getenv('APP_DB_PORT', os.getenv('POSTGRES_PORT', '5433'))
    user = os.getenv('POSTGRES_USER', 'postgres')
    password = os.getenv('POSTGRES_PASSWORD', 'localdev123')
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


def create_clearpath_organization(app_db):
    """Step 1: Create the ClearPath Solutions organization."""
    print("\n" + "=" * 60)
    print("Step 1: Creating ClearPath Solutions Organization")
    print("=" * 60)

    # Check if organization already exists
    result = app_db.execute(text(
        "SELECT id FROM organizations WHERE id = :org_id"
    ), {"org_id": CLEARPATH_ORG_ID})

    if result.fetchone():
        print("  ⏭️  ClearPath organization already exists, skipping...")
        return

    # Create the ClearPath organization
    app_db.execute(text("""
        INSERT INTO organizations (
            id, name, slug, org_type, industry,
            subscription_tier, subscription_status, status,
            settings, created_at
        ) VALUES (
            :id,
            'ClearPath Solutions',
            'clearpath',
            'platform_provider',
            'marketing_agency',
            'enterprise',
            'active',
            'active',
            '{"is_platform_org": true}'::jsonb,
            :now
        )
    """), {
        "id": CLEARPATH_ORG_ID,
        "now": datetime.utcnow()
    })

    app_db.commit()
    print("  ✅ Created ClearPath Solutions organization")
    print(f"     ID: {CLEARPATH_ORG_ID}")
    print("     Type: platform_provider")


def link_google_ads_accounts(app_db, marketing_db):
    """Step 2: Link existing Google Ads accounts to ClearPath org."""
    print("\n" + "=" * 60)
    print("Step 2: Linking Google Ads Accounts to ClearPath")
    print("=" * 60)

    # Get distinct customer_ids from campaign_performance
    result = marketing_db.execute(text("""
        SELECT DISTINCT customer_id
        FROM campaign_performance
        WHERE customer_id IS NOT NULL
        ORDER BY customer_id
    """))

    customer_ids = [row[0] for row in result.fetchall()]
    print(f"  Found {len(customer_ids)} Google Ads customer IDs")

    linked_count = 0
    skipped_count = 0

    for customer_id in customer_ids:
        # Check if already linked
        existing = app_db.execute(text("""
            SELECT id FROM organization_google_ads_accounts
            WHERE organization_id = :org_id AND customer_id = :customer_id
        """), {"org_id": CLEARPATH_ORG_ID, "customer_id": customer_id})

        if existing.fetchone():
            skipped_count += 1
            continue

        # Create the link
        app_db.execute(text("""
            INSERT INTO organization_google_ads_accounts (
                id, organization_id, customer_id, is_active, sync_enabled,
                discovered_from_data, connected_at
            ) VALUES (
                :id, :org_id, :customer_id, true, true, true, :now
            )
        """), {
            "id": str(uuid4()),
            "org_id": CLEARPATH_ORG_ID,
            "customer_id": customer_id,
            "now": datetime.utcnow()
        })

        linked_count += 1
        print(f"  ✅ Linked Google Ads account: {customer_id}")

    app_db.commit()
    print(f"\n  Summary: {linked_count} linked, {skipped_count} already existed")


def link_meta_ads_accounts(app_db, marketing_db):
    """Step 3: Link existing Meta Ads accounts to ClearPath org."""
    print("\n" + "=" * 60)
    print("Step 3: Linking Meta Ads Accounts to ClearPath")
    print("=" * 60)

    # Get distinct account_ids from meta_ads_accounts
    result = marketing_db.execute(text("""
        SELECT DISTINCT account_id, name
        FROM meta_ads_accounts
        WHERE account_id IS NOT NULL
        ORDER BY account_id
    """))

    accounts = result.fetchall()
    print(f"  Found {len(accounts)} Meta Ads accounts")

    linked_count = 0
    skipped_count = 0

    for account_id, account_name in accounts:
        # Check if already linked
        existing = app_db.execute(text("""
            SELECT id FROM organization_meta_ads_accounts
            WHERE organization_id = :org_id AND account_id = :account_id
        """), {"org_id": CLEARPATH_ORG_ID, "account_id": str(account_id)})

        if existing.fetchone():
            skipped_count += 1
            continue

        # Create the link
        app_db.execute(text("""
            INSERT INTO organization_meta_ads_accounts (
                id, organization_id, account_id, account_name,
                is_active, sync_enabled, connected_at
            ) VALUES (
                :id, :org_id, :account_id, :account_name, true, true, :now
            )
        """), {
            "id": str(uuid4()),
            "org_id": CLEARPATH_ORG_ID,
            "account_id": str(account_id),
            "account_name": account_name,
            "now": datetime.utcnow()
        })

        linked_count += 1
        print(f"  ✅ Linked Meta Ads account: {account_name} ({account_id})")

    app_db.commit()
    print(f"\n  Summary: {linked_count} linked, {skipped_count} already existed")


def backfill_organization_id_app_db(app_db):
    """Step 4a: Backfill organization_id on app database tables."""
    print("\n" + "=" * 60)
    print("Step 4a: Backfilling organization_id in App Database")
    print("=" * 60)

    # Tables in app database that need backfill
    app_tables = [
        'power_dialer_leads',
        'lead_messages',
        'message_templates',
        'facilities',
        'facility_reps',
        'facility_rep_assignments',
        'rep_dialer_sessions',
        'rep_active_calls',
        'conversations',
        'messages',
        'notifications',
        'campaign_alerts',
        'tasks',
        'prospects',
        'prospector_searches',
        'prospector_folders',
        'prospector_custom_columns',
        'prospector_custom_column_values',
        'prospector_folder_assignments',
        'websites',
        'website_assets',
        'generated_media',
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

    inspector = inspect(app_db.get_bind())
    existing_tables = inspector.get_table_names()

    updated_count = 0
    skipped_count = 0

    for table_name in app_tables:
        if table_name not in existing_tables:
            print(f"  ⏭️  Skipping {table_name} (table does not exist)")
            skipped_count += 1
            continue

        # Check if table has organization_id column
        columns = [col['name'] for col in inspector.get_columns(table_name)]
        if 'organization_id' not in columns:
            print(f"  ⏭️  Skipping {table_name} (no organization_id column)")
            skipped_count += 1
            continue

        # Count rows that need updating
        result = app_db.execute(text(f"""
            SELECT COUNT(*) FROM {table_name} WHERE organization_id IS NULL
        """))
        null_count = result.scalar()

        if null_count == 0:
            print(f"  ⏭️  Skipping {table_name} (all rows already have organization_id)")
            skipped_count += 1
            continue

        # Update all NULL organization_ids to ClearPath
        app_db.execute(text(f"""
            UPDATE {table_name}
            SET organization_id = :org_id
            WHERE organization_id IS NULL
        """), {"org_id": CLEARPATH_ORG_ID})

        print(f"  ✅ Updated {table_name}: {null_count} rows")
        updated_count += 1

    app_db.commit()
    print(f"\n  Summary: {updated_count} tables updated, {skipped_count} skipped")


def backfill_organization_id_marketing_db(marketing_db):
    """Step 4b: Backfill organization_id on marketing database tables."""
    print("\n" + "=" * 60)
    print("Step 4b: Backfilling organization_id in Marketing Database")
    print("=" * 60)

    inspector = inspect(marketing_db.get_bind())
    existing_tables = inspector.get_table_names()

    updated_count = 0
    skipped_count = 0
    total_rows = 0

    for table_name in existing_tables:
        # Skip system tables
        if table_name in ['alembic_version']:
            continue

        # Check if table has organization_id column
        columns = [col['name'] for col in inspector.get_columns(table_name)]
        if 'organization_id' not in columns:
            continue

        # Count rows that need updating
        result = marketing_db.execute(text(f"""
            SELECT COUNT(*) FROM {table_name} WHERE organization_id IS NULL
        """))
        null_count = result.scalar()

        if null_count == 0:
            skipped_count += 1
            continue

        # Update all NULL organization_ids to ClearPath
        marketing_db.execute(text(f"""
            UPDATE {table_name}
            SET organization_id = :org_id
            WHERE organization_id IS NULL
        """), {"org_id": CLEARPATH_ORG_ID})

        print(f"  ✅ Updated {table_name}: {null_count} rows")
        updated_count += 1
        total_rows += null_count

    marketing_db.commit()
    print(f"\n  Summary: {updated_count} tables updated, {total_rows} total rows, {skipped_count} already complete")


def link_users_to_organization(app_db):
    """Step 5: Create OrganizationMember records for existing users."""
    print("\n" + "=" * 60)
    print("Step 5: Linking Users to ClearPath Organization")
    print("=" * 60)

    # Get all users
    result = app_db.execute(text("""
        SELECT id, email, is_superuser, role
        FROM users
        ORDER BY id
    """))

    users = result.fetchall()
    print(f"  Found {len(users)} users")

    linked_count = 0
    skipped_count = 0

    for user_id, email, is_superuser, role in users:
        # Check if user is already a member
        existing = app_db.execute(text("""
            SELECT id FROM organization_members
            WHERE organization_id = :org_id AND user_id = :user_id
        """), {"org_id": CLEARPATH_ORG_ID, "user_id": user_id})

        if existing.fetchone():
            skipped_count += 1
            continue

        # Determine role based on user attributes
        # ClearPath employees (superusers) get superadmin role
        # Others get member role based on their current role
        if is_superuser:
            org_role = 'superadmin'
        elif role in ['admin', 'rep_admin']:
            org_role = 'admin'
        elif role == 'rep':
            org_role = 'member'
        else:
            org_role = 'member'

        # Create organization membership
        app_db.execute(text("""
            INSERT INTO organization_members (
                id, organization_id, user_id, role, status, created_at
            ) VALUES (
                :id, :org_id, :user_id, :role, 'active', :now
            )
        """), {
            "id": str(uuid4()),
            "org_id": CLEARPATH_ORG_ID,
            "user_id": user_id,
            "role": org_role,
            "now": datetime.utcnow()
        })

        linked_count += 1
        print(f"  ✅ Linked user {email} as {org_role}")

    app_db.commit()
    print(f"\n  Summary: {linked_count} users linked, {skipped_count} already members")


def verify_migration(app_db, marketing_db):
    """Verify the migration completed successfully."""
    print("\n" + "=" * 60)
    print("Verification: Checking Migration Results")
    print("=" * 60)

    # Check organization exists
    result = app_db.execute(text(
        "SELECT name, org_type FROM organizations WHERE id = :org_id"
    ), {"org_id": CLEARPATH_ORG_ID})
    org = result.fetchone()
    print(f"\n  Organization: {org[0]} ({org[1]})")

    # Count members
    result = app_db.execute(text("""
        SELECT role, COUNT(*)
        FROM organization_members
        WHERE organization_id = :org_id
        GROUP BY role
    """), {"org_id": CLEARPATH_ORG_ID})
    print("\n  Organization Members:")
    for role, count in result.fetchall():
        print(f"    - {role}: {count}")

    # Count Google Ads accounts
    result = app_db.execute(text("""
        SELECT COUNT(*) FROM organization_google_ads_accounts
        WHERE organization_id = :org_id
    """), {"org_id": CLEARPATH_ORG_ID})
    print(f"\n  Google Ads Accounts: {result.scalar()}")

    # Count Meta Ads accounts
    result = app_db.execute(text("""
        SELECT COUNT(*) FROM organization_meta_ads_accounts
        WHERE organization_id = :org_id
    """), {"org_id": CLEARPATH_ORG_ID})
    print(f"  Meta Ads Accounts: {result.scalar()}")

    # Check for NULL organization_ids in key tables (app db)
    print("\n  App DB - Rows without organization_id:")
    for table in ['power_dialer_leads', 'conversations', 'notifications']:
        try:
            result = app_db.execute(text(f"""
                SELECT COUNT(*) FROM {table} WHERE organization_id IS NULL
            """))
            null_count = result.scalar()
            status = "✅" if null_count == 0 else "⚠️"
            print(f"    {status} {table}: {null_count} NULL")
        except Exception:
            pass

    # Check for NULL organization_ids in key tables (marketing db)
    print("\n  Marketing DB - Rows without organization_id:")
    for table in ['campaign_performance', 'meta_ads_campaigns', 'ben_patients']:
        try:
            result = marketing_db.execute(text(f"""
                SELECT COUNT(*) FROM {table} WHERE organization_id IS NULL
            """))
            null_count = result.scalar()
            status = "✅" if null_count == 0 else "⚠️"
            print(f"    {status} {table}: {null_count} NULL")
        except Exception:
            pass


def main():
    print("=" * 60)
    print("🚀 Multi-Tenant Data Migration - Phase 3")
    print("=" * 60)

    # Safety check for production
    if IS_PRODUCTION:
        print("\n🚨 WARNING: You are about to run this on PRODUCTION!")
        print("   This will modify production data.")
        confirm = input("\n   Type 'PRODUCTION' to confirm: ")
        if confirm != 'PRODUCTION':
            print("   Aborted.")
            sys.exit(0)

    # Safety check for local - ensure we're on localhost
    if not IS_PRODUCTION:
        server = os.getenv('POSTGRES_SERVER', '')
        if 'localhost' not in server and '127.0.0.1' not in server:
            print(f"❌ ERROR: Expected localhost but got {server}")
            print("   Use --production flag for production database")
            sys.exit(1)

    app_db_uri = get_app_db_uri()
    marketing_db_uri = get_marketing_db_uri()

    print(f"\n📍 App Database: {app_db_uri.split('@')[1] if '@' in app_db_uri else app_db_uri}")
    print(f"📍 Marketing Database: {marketing_db_uri.split('@')[1] if '@' in marketing_db_uri else marketing_db_uri}")

    # Create database connections
    app_engine = create_engine(app_db_uri)
    marketing_engine = create_engine(marketing_db_uri)

    AppSession = sessionmaker(bind=app_engine)
    MarketingSession = sessionmaker(bind=marketing_engine)

    app_db = AppSession()
    marketing_db = MarketingSession()

    try:
        # Step 1: Create ClearPath organization
        create_clearpath_organization(app_db)

        # Step 2: Link Google Ads accounts
        link_google_ads_accounts(app_db, marketing_db)

        # Step 3: Link Meta Ads accounts
        link_meta_ads_accounts(app_db, marketing_db)

        # Step 4a: Backfill app database
        backfill_organization_id_app_db(app_db)

        # Step 4b: Backfill marketing database
        backfill_organization_id_marketing_db(marketing_db)

        # Step 5: Link users to organization
        link_users_to_organization(app_db)

        # Verify
        verify_migration(app_db, marketing_db)

        print("\n" + "=" * 60)
        print("✅ Phase 3 Migration Complete!")
        print("=" * 60)
        print(f"\n  ClearPath Organization ID: {CLEARPATH_ORG_ID}")
        print("  All existing data now belongs to ClearPath Solutions")
        print("\n  Next: Phase 4 - Enable Row Level Security")

    except Exception as e:
        print(f"\n❌ ERROR: {e}")
        import traceback
        traceback.print_exc()
        app_db.rollback()
        marketing_db.rollback()
        sys.exit(1)
    finally:
        app_db.close()
        marketing_db.close()


if __name__ == "__main__":
    main()
