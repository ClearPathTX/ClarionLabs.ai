"""Seed ClearPath organization and backfill organization_id

Revision ID: 036_backfill_org_ids
Revises: 035_add_org_id
Create Date: 2026-02-10

Seeds the initial ClearPath Solutions organization, creates memberships
for all existing users, links Google Ads and Meta Ads accounts, and
backfills organization_id on all tenant-scoped tables.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text
from datetime import datetime


# revision identifiers, used by Alembic.
revision = '036_backfill_org_ids'
down_revision = '035_add_org_id'
branch_labels = None
depends_on = None

# Fixed UUID for ClearPath Solutions org (deterministic for idempotency)
CLEARPATH_ORG_ID = '00000000-0000-4000-a000-000000000001'

# Tables to backfill (same list as migration 035)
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

# Large tables that need batched updates to avoid long locks
LARGE_TABLES = {
    'campaign_performance',
    'keyword_performance',
    'search_term_performance',
    'user_activities',
    'ads_performance',
    'ad_group_performance',
    'search_term_keyword_recommendations',
    'search_term_negative_recommendations',
}

BATCH_SIZE = 10000


def upgrade() -> None:
    """Seed org, create memberships, link accounts, backfill all tables."""
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = inspector.get_table_names()

    # Disable statement timeout for large backfill operations
    conn.execute(text("SET statement_timeout = 0"))

    now = datetime.utcnow().isoformat()

    # ---------------------------------------------------------------
    # 1. Seed ClearPath Solutions organization (idempotent)
    # ---------------------------------------------------------------
    existing_org = conn.execute(
        text("SELECT id FROM organizations WHERE id = :org_id"),
        {"org_id": CLEARPATH_ORG_ID}
    ).fetchone()

    if not existing_org:
        conn.execute(text("""
            INSERT INTO organizations (id, name, slug, legal_name, industry, status, created_at, updated_at)
            VALUES (:id, :name, :slug, :legal_name, :industry, :status, :now, :now)
        """), {
            "id": CLEARPATH_ORG_ID,
            "name": "ClearPath Solutions",
            "slug": "clearpath-solutions",
            "legal_name": "ClearPath Solutions LLC",
            "industry": "platform_provider",
            "status": "active",
            "now": now,
        })

    # ---------------------------------------------------------------
    # 2. Create OrganizationMember for all existing users (idempotent)
    # ---------------------------------------------------------------
    if 'organization_members' in existing_tables:
        conn.execute(text("""
            INSERT INTO organization_members (id, organization_id, user_id, role, status, created_at)
            SELECT
                gen_random_uuid()::text,
                :org_id,
                u.id,
                CASE WHEN u.role IN ('clearpath_employee', 'admin') THEN 'admin' ELSE 'member' END,
                'active',
                :now
            FROM users u
            WHERE NOT EXISTS (
                SELECT 1 FROM organization_members om
                WHERE om.organization_id = :org_id AND om.user_id = u.id
            )
        """), {"org_id": CLEARPATH_ORG_ID, "now": now})

    # ---------------------------------------------------------------
    # 3. Link Google Ads accounts (from distinct customer_ids)
    # ---------------------------------------------------------------
    if 'organization_google_ads_accounts' in existing_tables and 'campaign_performance' in existing_tables:
        conn.execute(text("""
            INSERT INTO organization_google_ads_accounts (id, organization_id, customer_id, connected_at, is_active)
            SELECT
                gen_random_uuid()::text,
                :org_id,
                DISTINCT_IDS.customer_id,
                :now,
                true
            FROM (
                SELECT DISTINCT customer_id FROM campaign_performance WHERE customer_id IS NOT NULL
            ) DISTINCT_IDS
            WHERE NOT EXISTS (
                SELECT 1 FROM organization_google_ads_accounts oga
                WHERE oga.organization_id = :org_id AND oga.customer_id = DISTINCT_IDS.customer_id
            )
        """), {"org_id": CLEARPATH_ORG_ID, "now": now})

    # ---------------------------------------------------------------
    # 4. Link Meta Ads accounts (from distinct account_ids)
    # ---------------------------------------------------------------
    if 'organization_meta_ads_accounts' in existing_tables and 'meta_ads_accounts' in existing_tables:
        conn.execute(text("""
            INSERT INTO organization_meta_ads_accounts (id, organization_id, account_id, connected_at, is_active)
            SELECT
                gen_random_uuid()::text,
                :org_id,
                DISTINCT_IDS.account_id,
                :now,
                true
            FROM (
                SELECT DISTINCT account_id FROM meta_ads_accounts WHERE account_id IS NOT NULL
            ) DISTINCT_IDS
            WHERE NOT EXISTS (
                SELECT 1 FROM organization_meta_ads_accounts oma
                WHERE oma.organization_id = :org_id AND oma.account_id = DISTINCT_IDS.account_id
            )
        """), {"org_id": CLEARPATH_ORG_ID, "now": now})

    # ---------------------------------------------------------------
    # 5. Backfill organization_id on all tenant-scoped tables
    # ---------------------------------------------------------------
    for table_name in TABLES:
        if table_name not in existing_tables:
            continue

        existing_columns = [c['name'] for c in inspector.get_columns(table_name)]
        if 'organization_id' not in existing_columns:
            continue

        if table_name in LARGE_TABLES:
            # Batched update for large tables
            while True:
                result = conn.execute(text(f"""
                    UPDATE {table_name}
                    SET organization_id = :org_id
                    WHERE organization_id IS NULL
                    AND ctid = ANY(
                        ARRAY(
                            SELECT ctid FROM {table_name}
                            WHERE organization_id IS NULL
                            LIMIT :batch_size
                        )
                    )
                """), {"org_id": CLEARPATH_ORG_ID, "batch_size": BATCH_SIZE})
                if result.rowcount == 0:
                    break
        else:
            # Direct update for small tables
            conn.execute(text(f"""
                UPDATE {table_name}
                SET organization_id = :org_id
                WHERE organization_id IS NULL
            """), {"org_id": CLEARPATH_ORG_ID})


def downgrade() -> None:
    """Set all organization_id back to NULL (reversible)."""
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = inspector.get_table_names()

    conn.execute(text("SET statement_timeout = 0"))

    for table_name in TABLES:
        if table_name not in existing_tables:
            continue
        existing_columns = [c['name'] for c in inspector.get_columns(table_name)]
        if 'organization_id' not in existing_columns:
            continue
        conn.execute(text(f"""
            UPDATE {table_name} SET organization_id = NULL
            WHERE organization_id = :org_id
        """), {"org_id": CLEARPATH_ORG_ID})

    # Remove org members and org
    conn.execute(text("DELETE FROM organization_members WHERE organization_id = :org_id"), {"org_id": CLEARPATH_ORG_ID})
    conn.execute(text("DELETE FROM organization_google_ads_accounts WHERE organization_id = :org_id"), {"org_id": CLEARPATH_ORG_ID})
    conn.execute(text("DELETE FROM organization_meta_ads_accounts WHERE organization_id = :org_id"), {"org_id": CLEARPATH_ORG_ID})
    conn.execute(text("DELETE FROM organizations WHERE id = :org_id"), {"org_id": CLEARPATH_ORG_ID})
