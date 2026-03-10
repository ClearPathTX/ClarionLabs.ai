"""Drop the google_ads_data table.

All references have been migrated to ad_group_performance, which is a superset
with richer metrics (44 columns vs 27). CPTS Backend now syncs exclusively to
ad_group_performance. This migration also supersedes 074's unique constraint
since the table no longer exists.

Revision ID: 075_drop_google_ads_data_table
Revises: 074_dedup_google_ads_data_unique_constraint
Create Date: 2026-03-10
"""
from alembic import op

# revision identifiers
revision = '075_drop_google_ads_data_table'
down_revision = '074_dedup_google_ads_data_unique_constraint'
branch_labels = None
depends_on = None


def upgrade():
    # Idempotent: only drop if the table still exists
    op.execute("""
        DROP TABLE IF EXISTS google_ads_data CASCADE
    """)


def downgrade():
    # Re-creating the full table is not practical here — restore from backup
    # if a rollback is ever needed. The table had 27 columns + indexes + RLS.
    pass
