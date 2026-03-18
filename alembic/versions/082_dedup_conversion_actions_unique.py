"""Dedup conversion_actions and add unique constraint.

Revision ID: 082_dedup_conversion_actions_unique
Revises: 081_create_google_ads_campaigns
Create Date: 2026-03-17
"""
from alembic import op

revision = '082_dedup_conversion_actions_unique'
down_revision = '081_create_google_ads_campaigns'
branch_labels = None
depends_on = None


def upgrade():
    # Step 1: Delete duplicates, keeping the row with the highest id
    op.execute("""
        DELETE FROM conversion_actions
        WHERE id NOT IN (
            SELECT MAX(id)
            FROM conversion_actions
            GROUP BY customer_id, organization_id, conversion_action_id, date
        )
    """)

    # Step 2: Drop whichever constraint name exists (migration history used both)
    op.execute("ALTER TABLE conversion_actions DROP CONSTRAINT IF EXISTS uq_conversion_actions")
    op.execute("ALTER TABLE conversion_actions DROP CONSTRAINT IF EXISTS uq_conversion_action")

    # Step 3: Create the correct constraint
    op.execute("""
        ALTER TABLE conversion_actions
        ADD CONSTRAINT uq_conversion_action
        UNIQUE (customer_id, organization_id, conversion_action_id, date)
    """)


def downgrade():
    op.execute("ALTER TABLE conversion_actions DROP CONSTRAINT IF EXISTS uq_conversion_action")
