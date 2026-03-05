"""Drop meta_ads_accounts table — replaced by organization_meta_ads_accounts

The meta_ads_accounts table is being removed as part of the Meta Ads Pipeline
multi-tenant refactor. All account data now lives in organization_meta_ads_accounts.
The account_id columns on data tables (campaigns, ad_sets, ads, etc.) remain
for filtering/grouping — only FK constraints and the parent table are removed.

Revision ID: 069_drop_meta_ads_accounts
Revises: 068_add_invitations_and_usage_tables
Create Date: 2026-03-05
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import text, inspect

# revision identifiers
revision = '069_drop_meta_ads_accounts'
down_revision = '068_add_invitations_and_usage_tables'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()

    # Step 1: Drop FK constraints from data tables referencing meta_ads_accounts
    fk_tables = [
        'meta_ads_campaigns',
        'meta_ads_ad_sets',
        'meta_ads_ads',
        'meta_ads_creatives',
        'meta_ads_images',
        'meta_ads_videos',
    ]
    for table in fk_tables:
        conn.execute(text(
            f"ALTER TABLE IF EXISTS {table} "
            f"DROP CONSTRAINT IF EXISTS {table}_account_id_fkey"
        ))

    # Step 2: Drop the legacy table
    existing_tables = inspect(conn).get_table_names()
    if 'meta_ads_accounts' in existing_tables:
        op.drop_table('meta_ads_accounts')


def downgrade() -> None:
    # Recreate the table structure (data cannot be recovered)
    op.create_table(
        'meta_ads_accounts',
        sa.Column('account_id', sa.String(50), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),
        sa.Column('name', sa.String(500), nullable=True),
        sa.Column('currency', sa.String(10), nullable=True),
        sa.Column('timezone_name', sa.String(100), nullable=True),
        sa.Column('timezone_offset_hours', sa.Integer, nullable=True),
        sa.Column('account_status', sa.Integer, nullable=True),
        sa.Column('created_at', sa.DateTime),
        sa.Column('updated_at', sa.DateTime),
        sa.Column('last_synced_at', sa.DateTime, nullable=True),
    )
