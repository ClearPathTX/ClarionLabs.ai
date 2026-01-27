"""Enable Row Level Security for multi-tenant isolation

Revision ID: 027_enable_row_level_security
Revises: 026_add_organization_id_to_tables
Create Date: 2026-01-26

This migration enables PostgreSQL Row Level Security (RLS) on all tenant-scoped tables.
RLS provides database-enforced tenant isolation - queries automatically filter by organization_id.

How it works:
1. Application sets session variables: app.current_org_id and app.is_platform_superadmin
2. RLS policies check these variables to filter rows
3. Platform superadmins can see all data (bypass RLS)
4. Regular users only see their organization's data

Note: This migration only enables RLS on the APP database tables.
Marketing database RLS will be enabled after database consolidation (Phase 6).
"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '027_enable_row_level_security'
down_revision = '026_add_organization_id_to_tables'
branch_labels = None
depends_on = None


# Tables in app database that should have RLS enabled
# These are tables with organization_id that contain tenant-specific data
RLS_TABLES = [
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

# Tables that should NOT have RLS (system tables, user identity, etc.)
# - users: linked via organization_members, not directly tenant-scoped
# - organizations: is the tenant entity itself
# - organization_members: used for membership lookups
# - organization_google_ads_accounts: linked to org, but accessed by org context
# - organization_meta_ads_accounts: linked to org, but accessed by org context
# - audit_log: needs special handling (viewable by org, but created for all)
# - alembic_version: system table


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = inspector.get_table_names()

    print("\n" + "=" * 60)
    print("Enabling Row Level Security")
    print("=" * 60)

    # Step 1: Create helper function for checking org access
    print("\n📦 Step 1: Creating helper functions...")

    op.execute("""
        CREATE OR REPLACE FUNCTION current_org_id()
        RETURNS UUID AS $$
        BEGIN
            RETURN NULLIF(current_setting('app.current_org_id', true), '')::UUID;
        EXCEPTION
            WHEN OTHERS THEN
                RETURN NULL;
        END;
        $$ LANGUAGE plpgsql STABLE;
    """)
    print("  ✅ Created current_org_id() function")

    op.execute("""
        CREATE OR REPLACE FUNCTION is_platform_superadmin()
        RETURNS BOOLEAN AS $$
        BEGIN
            RETURN COALESCE(
                NULLIF(current_setting('app.is_platform_superadmin', true), '')::BOOLEAN,
                false
            );
        EXCEPTION
            WHEN OTHERS THEN
                RETURN false;
        END;
        $$ LANGUAGE plpgsql STABLE;
    """)
    print("  ✅ Created is_platform_superadmin() function")

    # Step 2: Enable RLS on tables and create policies
    print("\n📦 Step 2: Enabling RLS on tables...")

    enabled_count = 0
    skipped_count = 0

    for table_name in RLS_TABLES:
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

        # Enable RLS on the table
        op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY")

        # Create the tenant isolation policy
        # This policy allows:
        # 1. Access if organization_id matches the current session's org
        # 2. Access if the current user is a platform superadmin
        # 3. Access if no org context is set (for system/admin operations)
        policy_name = f"tenant_isolation_{table_name}"

        op.execute(f"""
            CREATE POLICY {policy_name} ON {table_name}
                FOR ALL
                USING (
                    organization_id = current_org_id()
                    OR is_platform_superadmin() = true
                    OR current_org_id() IS NULL
                )
                WITH CHECK (
                    organization_id = current_org_id()
                    OR is_platform_superadmin() = true
                    OR current_org_id() IS NULL
                )
        """)

        print(f"  ✅ Enabled RLS on {table_name}")
        enabled_count += 1

    # Step 3: Create policy for audit_log (special case - insert only, read by org)
    if 'audit_log' in existing_tables:
        print("\n📦 Step 3: Setting up audit_log RLS...")

        op.execute("ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY")

        # Allow insert from anyone (for logging), but read only own org's logs
        op.execute("""
            CREATE POLICY audit_log_insert ON audit_log
                FOR INSERT
                WITH CHECK (true)
        """)

        op.execute("""
            CREATE POLICY audit_log_select ON audit_log
                FOR SELECT
                USING (
                    organization_id = current_org_id()
                    OR is_platform_superadmin() = true
                    OR current_org_id() IS NULL
                )
        """)
        print("  ✅ Enabled RLS on audit_log (insert: all, select: org-filtered)")

    print(f"\n✅ RLS enabled on {enabled_count} tables, {skipped_count} skipped")
    print("\n⚠️  Note: RLS is enabled but postgres superuser bypasses it.")
    print("   Application should use a non-superuser role for tenant isolation.")


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = inspector.get_table_names()

    print("\n🔄 Disabling Row Level Security...")

    # Drop policies and disable RLS on all tables
    for table_name in RLS_TABLES:
        if table_name not in existing_tables:
            continue

        policy_name = f"tenant_isolation_{table_name}"
        try:
            op.execute(f"DROP POLICY IF EXISTS {policy_name} ON {table_name}")
            op.execute(f"ALTER TABLE {table_name} DISABLE ROW LEVEL SECURITY")
            print(f"  ✅ Disabled RLS on {table_name}")
        except Exception as e:
            print(f"  ⚠️  Error disabling RLS on {table_name}: {e}")

    # Handle audit_log
    if 'audit_log' in existing_tables:
        try:
            op.execute("DROP POLICY IF EXISTS audit_log_insert ON audit_log")
            op.execute("DROP POLICY IF EXISTS audit_log_select ON audit_log")
            op.execute("ALTER TABLE audit_log DISABLE ROW LEVEL SECURITY")
            print("  ✅ Disabled RLS on audit_log")
        except Exception:
            pass

    # Drop helper functions
    op.execute("DROP FUNCTION IF EXISTS current_org_id()")
    op.execute("DROP FUNCTION IF EXISTS is_platform_superadmin()")
    print("  ✅ Dropped helper functions")

    print("\n✅ RLS disabled")
