"""Add composite indexes for analytics query performance

Revision ID: 046_add_analytics_composite_indexes
Revises: 045_merge_043_and_044
Create Date: 2026-02-16

Adds composite indexes to speed up the heaviest query paths:
- Analytics dashboard KPI trends (crm_enhancement: org + date, org + campaign + date)
- Call analytics (call_level_data: org + campaign + datetime, org + state)
- Google Ads time series (google_ads_data: org + date, org + campaign + date)
- BEN dashboard (ben_eligibility_checks: org + created_at)

Uses CREATE INDEX CONCURRENTLY to avoid table locks in production.
Must run outside a transaction (autocommit mode).
"""
from alembic import op

revision = '046_add_analytics_composite_indexes'
down_revision = '045_merge_043_and_044'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # CONCURRENTLY requires non-transactional mode
    op.execute("COMMIT")

    # =========================================================================
    # crm_enhancement — analytics KPI dashboard (heaviest read path)
    # =========================================================================

    # Covers: KPI trend queries filtering on org_id + lead_created_at date range
    # Used 42+ times per /analytics/kpis request (N+1 loop, being refactored)
    op.execute("""
        CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_crm_org_lead_created
        ON crm_enhancement (organization_id, lead_created_at DESC)
    """)

    # Covers: campaign-filtered KPI queries (org_id + campaign_id + date range)
    op.execute("""
        CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_crm_org_campaign_lead_created
        ON crm_enhancement (organization_id, campaign_id, lead_created_at DESC)
    """)

    # =========================================================================
    # call_level_data — CRM call analytics
    # =========================================================================

    # Covers: call duration by campaign, call analytics JOINs
    op.execute("""
        CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_call_org_campaign_datetime
        ON call_level_data (organization_id, campaign_id, call_datetime DESC)
    """)

    # Covers: geographic GROUP BY queries (state-level aggregations)
    op.execute("""
        CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_call_org_state
        ON call_level_data (organization_id, state)
    """)

    # =========================================================================
    # google_ads_data — time series analytics
    # =========================================================================

    # Covers: daily cost/ROAS/click trends without campaign filter
    op.execute("""
        CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_gads_org_date
        ON google_ads_data (organization_id, date DESC)
    """)

    # Covers: campaign-filtered daily trends
    op.execute("""
        CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_gads_org_campaign_date
        ON google_ads_data (organization_id, campaign_id, date DESC)
    """)

    # =========================================================================
    # ben_eligibility_checks — BEN dashboard
    # =========================================================================

    # Covers: dashboard date-range queries
    op.execute("""
        CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_ben_check_org_created
        ON ben_eligibility_checks (organization_id, created_at DESC)
    """)


def downgrade() -> None:
    op.execute("COMMIT")

    op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_crm_org_lead_created")
    op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_crm_org_campaign_lead_created")
    op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_call_org_campaign_datetime")
    op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_call_org_state")
    op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_gads_org_date")
    op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_gads_org_campaign_date")
    op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_ben_check_org_created")
