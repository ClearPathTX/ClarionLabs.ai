"""Enable PostgreSQL Row Level Security for tenant isolation

Revision ID: 042_enable_rls
Revises: 041_migrate_saas_data
Create Date: 2026-02-11

Adds a database-enforced second layer of tenant isolation:
1. Creates 'app_user' role (NOLOGIN — assumed via SET ROLE, not direct login)
2. Grants DML permissions on all tables/sequences
3. Enables RLS and creates tenant_isolation policy on all 81 tenant-scoped tables
4. Policy: organization_id = current_setting('app.current_org_id', true)

The application uses SET ROLE app_user + SET app.current_org_id = '<uuid>'
to activate RLS for tenant-scoped requests. Superuser (postgres) bypasses RLS
for migrations, cross-org workers, and unscoped sessions.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text


revision = '042_enable_rls'
down_revision = '041_migrate_saas_data'
branch_labels = None
depends_on = None

# All tenant-scoped tables (from 038 minus dropped tables + new tables from 040)
RLS_TABLES = [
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
    # --- Feedback/Audit ---
    'recommendation_feedback',
    'audit_log',
    # --- New in 040 (SaaS merge) ---
    'organization_oauth_connections',
    'organization_billing_events',
]


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())

    # --- Step 1: Create app_user role (idempotent) ---
    role_exists = conn.execute(
        text("SELECT 1 FROM pg_roles WHERE rolname = 'app_user'")
    ).scalar()

    if not role_exists:
        conn.execute(text("CREATE ROLE app_user NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE"))

    # Grant permissions on schema and existing objects
    conn.execute(text("GRANT USAGE ON SCHEMA public TO app_user"))
    conn.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_user"))
    conn.execute(text("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_user"))

    # Grant permissions on future objects
    conn.execute(text("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_user"))
    conn.execute(text("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO app_user"))

    # --- Step 2: Enable RLS and create policies ---
    # Get existing policies to avoid duplicates
    existing_policies = set()
    rows = conn.execute(text(
        "SELECT tablename, policyname FROM pg_policies WHERE schemaname = 'public'"
    )).fetchall()
    for row in rows:
        existing_policies.add((row[0], row[1]))

    for table_name in RLS_TABLES:
        if table_name not in existing_tables:
            continue

        # Skip tables that don't have organization_id column
        has_org_id = conn.execute(text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_name = :table AND column_name = 'organization_id'"
        ), {"table": table_name}).scalar()
        if not has_org_id:
            continue

        # Enable RLS (idempotent — re-enabling has no effect)
        conn.execute(text(f'ALTER TABLE "{table_name}" ENABLE ROW LEVEL SECURITY'))

        # Create policy if not exists
        policy_key = (table_name, 'tenant_isolation')
        if policy_key not in existing_policies:
            conn.execute(text(f"""
                CREATE POLICY tenant_isolation ON "{table_name}"
                    USING (organization_id = current_setting('app.current_org_id', true))
                    WITH CHECK (organization_id = current_setting('app.current_org_id', true))
            """))


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())

    # Get existing policies
    existing_policies = set()
    rows = conn.execute(text(
        "SELECT tablename, policyname FROM pg_policies WHERE schemaname = 'public'"
    )).fetchall()
    for row in rows:
        existing_policies.add((row[0], row[1]))

    for table_name in RLS_TABLES:
        if table_name not in existing_tables:
            continue

        policy_key = (table_name, 'tenant_isolation')
        if policy_key in existing_policies:
            conn.execute(text(f'DROP POLICY tenant_isolation ON "{table_name}"'))

        conn.execute(text(f'ALTER TABLE "{table_name}" DISABLE ROW LEVEL SECURITY'))

    # Revoke permissions and drop role
    role_exists = conn.execute(
        text("SELECT 1 FROM pg_roles WHERE rolname = 'app_user'")
    ).scalar()

    if role_exists:
        conn.execute(text("ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM app_user"))
        conn.execute(text("ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE USAGE, SELECT ON SEQUENCES FROM app_user"))
        conn.execute(text("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM app_user"))
        conn.execute(text("REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM app_user"))
        conn.execute(text("REVOKE USAGE ON SCHEMA public FROM app_user"))
        conn.execute(text("DROP ROLE app_user"))
