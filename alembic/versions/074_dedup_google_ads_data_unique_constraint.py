"""Remove duplicate rows in google_ads_data and add unique constraint on
(campaign_id, ad_group_id, date) to prevent future sync duplicates.

Background: A sync issue on 2026-01-09 caused 12 duplicate
(campaign_id, ad_group_id, date) combinations across 5 campaigns, causing
clicks/impressions/cost to be double-counted for any query including that date.

Revision ID: 074_dedup_google_ads_data_unique_constraint
Revises: 073_add_match_method_attribution_channel
Create Date: 2026-03-09
"""
from alembic import op
import sqlalchemy as sa

# revision identifiers
revision = '074_dedup_google_ads_data_unique_constraint'
down_revision = '073_add_match_method_attribution_channel'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)

    # ----------------------------------------------------------------
    # Step 1: Remove duplicate rows, keeping the lowest id per group.
    # Idempotent: if no duplicates exist, the DELETE is a no-op.
    # ----------------------------------------------------------------
    conn.execute(sa.text("""
        DELETE FROM google_ads_data
        WHERE id NOT IN (
            SELECT MIN(id)
            FROM google_ads_data
            GROUP BY campaign_id, ad_group_id, date
        )
    """))

    # ----------------------------------------------------------------
    # Step 2: Add unique constraint (only if not already present).
    # ----------------------------------------------------------------
    existing_constraints = {
        c['name']
        for c in inspector.get_unique_constraints('google_ads_data')
    }
    existing_indexes = {
        idx['name']
        for idx in inspector.get_indexes('google_ads_data')
    }

    constraint_name = 'uq_google_ads_data_campaign_adgroup_date'
    if (constraint_name not in existing_constraints
            and constraint_name not in existing_indexes):
        op.create_unique_constraint(
            constraint_name,
            'google_ads_data',
            ['campaign_id', 'ad_group_id', 'date'],
        )


def downgrade() -> None:
    op.drop_constraint(
        'uq_google_ads_data_campaign_adgroup_date',
        'google_ads_data',
        type_='unique',
    )
