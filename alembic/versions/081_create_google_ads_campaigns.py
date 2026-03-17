"""Create google_ads_campaigns table for storing campaign metadata.

Revision ID: 081_create_google_ads_campaigns
Revises: 080_add_manual_actions_organization_id
Create Date: 2026-03-16
"""
from alembic import op
import sqlalchemy as sa

revision = '081_create_google_ads_campaigns'
down_revision = '080_add_manual_actions_organization_id'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    if 'google_ads_campaigns' not in existing_tables:
        op.create_table(
            'google_ads_campaigns',
            sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column('organization_id', sa.String(36), nullable=False),
            sa.Column('customer_id', sa.BigInteger(), nullable=False),
            sa.Column('campaign_id', sa.BigInteger(), nullable=False),
            sa.Column('campaign_name', sa.String(500), nullable=True),
            sa.Column('campaign_status', sa.String(50), nullable=True),
            sa.Column('serving_status', sa.String(50), nullable=True),
            sa.Column('advertising_channel_type', sa.String(100), nullable=True),
            sa.Column('bidding_strategy_type', sa.String(100), nullable=True),
            sa.Column('campaign_budget_amount_micros', sa.BigInteger(), nullable=True),
            sa.Column('campaign_budget_type', sa.String(50), nullable=True),
            sa.Column('start_date', sa.String(20), nullable=True),
            sa.Column('end_date', sa.String(20), nullable=True),
            sa.Column('campaign_resource_name', sa.String(500), nullable=True),
            sa.Column('target_roas', sa.Float(), nullable=True),
            sa.Column('optimization_score', sa.Float(), nullable=True),
            sa.Column('tracking_url_template', sa.Text(), nullable=True),
            sa.Column('final_url_suffix', sa.Text(), nullable=True),
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
            sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name='fk_google_ads_campaigns_org_id'),
            sa.UniqueConstraint('organization_id', 'customer_id', 'campaign_id', name='uq_google_ads_campaigns_org_cust_camp'),
        )

        op.create_index('ix_google_ads_campaigns_organization_id', 'google_ads_campaigns', ['organization_id'])
        op.create_index('ix_google_ads_campaigns_customer_id', 'google_ads_campaigns', ['customer_id'])
        op.create_index('ix_google_ads_campaigns_campaign_id', 'google_ads_campaigns', ['campaign_id'])


def downgrade():
    op.drop_table('google_ads_campaigns')
