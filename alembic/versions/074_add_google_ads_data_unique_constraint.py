"""Add unique constraint on google_ads_data (campaign_id, ad_group_id, date)
to prevent duplicate rows from sync worker double-inserts.

Revision ID: 074_add_google_ads_data_unique_constraint
Revises: 073_add_match_method_attribution_channel
Create Date: 2026-03-09
"""
from alembic import op
import sqlalchemy as sa

# revision identifiers
revision = '074_add_google_ads_data_unique_constraint'
down_revision = '073_add_match_method_attribution_channel'
branch_labels = None
depends_on = None

CONSTRAINT_NAME = 'uq_google_ads_data_campaign_adgroup_date'


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_constraints = {c['name'] for c in inspector.get_unique_constraints('google_ads_data')}

    if CONSTRAINT_NAME not in existing_constraints:
        # Remove exact duplicates first, keeping the row with the lowest id
        conn.execute(sa.text("""
            DELETE FROM google_ads_data
            WHERE id NOT IN (
                SELECT MIN(id)
                FROM google_ads_data
                GROUP BY campaign_id, ad_group_id, date
            )
        """))

        op.create_unique_constraint(
            CONSTRAINT_NAME,
            'google_ads_data',
            ['campaign_id', 'ad_group_id', 'date']
        )


def downgrade() -> None:
    op.drop_constraint(CONSTRAINT_NAME, 'google_ads_data', type_='unique')
