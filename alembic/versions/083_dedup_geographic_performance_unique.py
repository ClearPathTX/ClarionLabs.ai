"""Dedup geographic_performance and add unique constraint.

Revision ID: 083_dedup_geographic_performance_unique
Revises: 082_dedup_conversion_actions_unique
Create Date: 2026-03-17
"""
from alembic import op

revision = '083_dedup_geographic_performance_unique'
down_revision = '082_dedup_conversion_actions_unique'
branch_labels = None
depends_on = None


def upgrade():
    # Step 1: Delete duplicates, keeping the row with the highest id
    op.execute("""
        DELETE FROM geographic_performance
        WHERE id NOT IN (
            SELECT MAX(id)
            FROM geographic_performance
            GROUP BY customer_id, organization_id, geographic_view_country_criterion_id, campaign_id, date
        )
    """)

    # Step 2: Drop and recreate
    op.execute("ALTER TABLE geographic_performance DROP CONSTRAINT IF EXISTS uq_geo_customer_date")

    op.execute("""
        ALTER TABLE geographic_performance
        ADD CONSTRAINT uq_geo_customer_date
        UNIQUE (customer_id, organization_id, geographic_view_country_criterion_id, campaign_id, date)
    """)


def downgrade():
    op.execute("ALTER TABLE geographic_performance DROP CONSTRAINT IF EXISTS uq_geo_customer_date")
