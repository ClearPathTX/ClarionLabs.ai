"""Add campaign_id to conversion_actions for per-campaign conversion tracking.

Revision ID: 085_add_campaign_id_to_conversion_actions
Revises: 084_dedup_audience_performance_unique
Create Date: 2026-03-17
"""
from alembic import op
import sqlalchemy as sa

revision = '085_add_campaign_id_to_conversion_actions'
down_revision = '084_dedup_audience_performance_unique'
branch_labels = None
depends_on = None


def _column_exists(connection, table, column):
    result = connection.execute(sa.text(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_name = :table AND column_name = :column"
    ), {"table": table, "column": column})
    return result.fetchone() is not None


def _index_exists(connection, index_name):
    result = connection.execute(sa.text(
        "SELECT 1 FROM pg_indexes WHERE indexname = :name"
    ), {"name": index_name})
    return result.fetchone() is not None


def upgrade():
    conn = op.get_bind()

    # Step 1: Add campaign_id column (nullable — existing rows don't have it)
    if not _column_exists(conn, 'conversion_actions', 'campaign_id'):
        op.add_column(
            'conversion_actions',
            sa.Column('campaign_id', sa.BigInteger(), nullable=True, index=False)
        )

    # Step 2: Add index on campaign_id
    if not _index_exists(conn, 'idx_conversion_actions_campaign_id'):
        op.create_index(
            'idx_conversion_actions_campaign_id',
            'conversion_actions',
            ['campaign_id']
        )

    # Step 3: Add composite index for common query pattern
    if not _index_exists(conn, 'idx_conversion_actions_campaign_date'):
        op.create_index(
            'idx_conversion_actions_campaign_date',
            'conversion_actions',
            ['campaign_id', 'date']
        )

    # Step 4: Drop old unique constraint and create new one that includes campaign_id
    op.execute(
        "ALTER TABLE conversion_actions "
        "DROP CONSTRAINT IF EXISTS uq_conversion_action"
    )
    op.execute(
        "ALTER TABLE conversion_actions "
        "ADD CONSTRAINT uq_conversion_action "
        "UNIQUE (customer_id, organization_id, campaign_id, conversion_action_id, date)"
    )


def downgrade():
    op.execute(
        "ALTER TABLE conversion_actions "
        "DROP CONSTRAINT IF EXISTS uq_conversion_action"
    )
    op.drop_index('idx_conversion_actions_campaign_date', 'conversion_actions')
    op.drop_index('idx_conversion_actions_campaign_id', 'conversion_actions')
    op.drop_column('conversion_actions', 'campaign_id')

    # Restore old unique constraint
    op.execute(
        "ALTER TABLE conversion_actions "
        "ADD CONSTRAINT uq_conversion_action "
        "UNIQUE (customer_id, organization_id, conversion_action_id, date)"
    )
