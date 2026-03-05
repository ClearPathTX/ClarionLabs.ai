"""Add composite indexes on (organization_id, date) for campaign_performance
and keyword_performance tables to speed up multi-tenant date-range queries.

Revision ID: 070_add_campaign_keyword_perf_indexes
Revises: 069_drop_meta_ads_accounts
Create Date: 2026-03-05
"""
from alembic import op

# revision identifiers
revision = '070_add_campaign_keyword_perf_indexes'
down_revision = '069_drop_meta_ads_accounts'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # CREATE INDEX CONCURRENTLY cannot run inside a transaction.
    # Commit the implicit transaction that Alembic opens so we can
    # use CONCURRENTLY safely.
    op.execute("COMMIT")

    op.execute(
        "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_camp_perf_org_date "
        "ON campaign_performance (organization_id, date)"
    )
    op.execute(
        "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_keyword_perf_org_date "
        "ON keyword_performance (organization_id, date)"
    )


def downgrade() -> None:
    op.execute("COMMIT")

    op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_camp_perf_org_date")
    op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_keyword_perf_org_date")
