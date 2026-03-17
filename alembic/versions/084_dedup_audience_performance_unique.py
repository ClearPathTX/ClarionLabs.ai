"""Dedup audience_performance and add unique constraint.

Revision ID: 084_dedup_audience_performance_unique
Revises: 083_dedup_geographic_performance_unique
Create Date: 2026-03-17
"""
from alembic import op

revision = '084_dedup_audience_performance_unique'
down_revision = '083_dedup_geographic_performance_unique'
branch_labels = None
depends_on = None


def upgrade():
    # Step 1: Delete duplicates, keeping the row with the highest id
    op.execute("""
        DELETE FROM audience_performance
        WHERE id NOT IN (
            SELECT MAX(id)
            FROM audience_performance
            GROUP BY customer_id, organization_id, user_list_id, ad_group_id, date
        )
    """)

    # Step 2: Drop and recreate
    op.execute("ALTER TABLE audience_performance DROP CONSTRAINT IF EXISTS uq_audience_customer_date")

    op.execute("""
        ALTER TABLE audience_performance
        ADD CONSTRAINT uq_audience_customer_date
        UNIQUE (customer_id, organization_id, user_list_id, ad_group_id, date)
    """)


def downgrade():
    op.execute("ALTER TABLE audience_performance DROP CONSTRAINT IF EXISTS uq_audience_customer_date")
