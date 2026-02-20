"""Add full_name trigram index for lead search

Revision ID: 055_add_full_name_search_index
Revises: 054_add_recommendation_groups
Create Date: 2026-02-20

Enables efficient ILIKE '%term%' substring search on full_name
using PostgreSQL pg_trgm extension with a GIN index.

Uses CREATE INDEX CONCURRENTLY to avoid table locks in production.
Must run outside a transaction (autocommit mode).
"""
from alembic import op

revision = "055_add_full_name_search_index"
down_revision = "054_add_recommendation_groups"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # CONCURRENTLY requires non-transactional mode
    op.execute("COMMIT")

    # Enable pg_trgm extension (idempotent)
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    # GIN trigram index on full_name for ILIKE substring search
    op.execute(
        "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_power_dialer_lead_full_name_trgm "
        "ON power_dialer_leads USING gin (full_name gin_trgm_ops)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_power_dialer_lead_full_name_trgm")
