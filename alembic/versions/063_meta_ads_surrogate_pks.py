"""Replace natural PKs with surrogate BIGSERIAL PKs on meta_ads entity tables

Adds surrogate `id BIGSERIAL PRIMARY KEY` to campaigns, ad_sets, ads, and
creatives. Drops inter-table FKs (campaign→ad_set→ad, creative→ad,
ad→insights) that referenced the old natural PKs. Adds composite unique
constraints (organization_id, natural_id) for upsert safety. Replaces
single-tenant unique constraints on insights tables with org-scoped ones.

Revision ID: 063_meta_ads_surrogate_pks
Revises: 062_add_sf_multi_tenant
Create Date: 2026-02-27
"""

from alembic import op
import sqlalchemy as sa

revision = '063_meta_ads_surrogate_pks'
down_revision = '062_add_sf_multi_tenant'
branch_labels = None
depends_on = None


def _constraint_exists(conn, constraint_name):
    result = conn.execute(sa.text(
        "SELECT 1 FROM information_schema.table_constraints "
        "WHERE constraint_name = :name"
    ), {"name": constraint_name})
    return result.fetchone() is not None


def _column_exists(conn, table_name, column_name):
    result = conn.execute(sa.text(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_name = :table AND column_name = :col"
    ), {"table": table_name, "col": column_name})
    return result.fetchone() is not None


def upgrade() -> None:
    conn = op.get_bind()

    # ---------------------------------------------------------------
    # 1. meta_ads_campaigns — drop dependent FKs, replace PK
    # ---------------------------------------------------------------
    if _constraint_exists(conn, 'meta_ads_ad_sets_campaign_id_fkey'):
        op.drop_constraint('meta_ads_ad_sets_campaign_id_fkey', 'meta_ads_ad_sets', type_='foreignkey')

    if _constraint_exists(conn, 'meta_ads_ads_campaign_id_fkey'):
        op.drop_constraint('meta_ads_ads_campaign_id_fkey', 'meta_ads_ads', type_='foreignkey')

    if _constraint_exists(conn, 'meta_ads_campaigns_pkey'):
        op.drop_constraint('meta_ads_campaigns_pkey', 'meta_ads_campaigns', type_='primary')

    if not _column_exists(conn, 'meta_ads_campaigns', 'id'):
        op.add_column('meta_ads_campaigns', sa.Column('id', sa.BigInteger(), sa.Identity(), nullable=False))
        op.create_primary_key('meta_ads_campaigns_pkey', 'meta_ads_campaigns', ['id'])

    if not _constraint_exists(conn, 'uq_meta_ads_campaigns_org_campaign'):
        op.create_unique_constraint('uq_meta_ads_campaigns_org_campaign', 'meta_ads_campaigns',
                                    ['organization_id', 'campaign_id'])

    # ---------------------------------------------------------------
    # 2. meta_ads_ad_sets — drop dependent FK, replace PK
    # ---------------------------------------------------------------
    if _constraint_exists(conn, 'meta_ads_ads_adset_id_fkey'):
        op.drop_constraint('meta_ads_ads_adset_id_fkey', 'meta_ads_ads', type_='foreignkey')

    if _constraint_exists(conn, 'meta_ads_ad_sets_pkey'):
        op.drop_constraint('meta_ads_ad_sets_pkey', 'meta_ads_ad_sets', type_='primary')

    if not _column_exists(conn, 'meta_ads_ad_sets', 'id'):
        op.add_column('meta_ads_ad_sets', sa.Column('id', sa.BigInteger(), sa.Identity(), nullable=False))
        op.create_primary_key('meta_ads_ad_sets_pkey', 'meta_ads_ad_sets', ['id'])

    if not _constraint_exists(conn, 'uq_meta_ads_ad_sets_org_adset'):
        op.create_unique_constraint('uq_meta_ads_ad_sets_org_adset', 'meta_ads_ad_sets',
                                    ['organization_id', 'adset_id'])

    # ---------------------------------------------------------------
    # 3. meta_ads_creatives — drop dependent FK, replace PK
    # ---------------------------------------------------------------
    if _constraint_exists(conn, 'meta_ads_ads_creative_id_fkey'):
        op.drop_constraint('meta_ads_ads_creative_id_fkey', 'meta_ads_ads', type_='foreignkey')

    if _constraint_exists(conn, 'meta_ads_creatives_pkey'):
        op.drop_constraint('meta_ads_creatives_pkey', 'meta_ads_creatives', type_='primary')

    if not _column_exists(conn, 'meta_ads_creatives', 'id'):
        op.add_column('meta_ads_creatives', sa.Column('id', sa.BigInteger(), sa.Identity(), nullable=False))
        op.create_primary_key('meta_ads_creatives_pkey', 'meta_ads_creatives', ['id'])

    if not _constraint_exists(conn, 'uq_meta_ads_creatives_org_creative'):
        op.create_unique_constraint('uq_meta_ads_creatives_org_creative', 'meta_ads_creatives',
                                    ['organization_id', 'creative_id'])

    # ---------------------------------------------------------------
    # 4. meta_ads_ads — drop dependent FKs from insights, replace PK
    # ---------------------------------------------------------------
    if _constraint_exists(conn, 'meta_ads_insights_daily_ad_id_fkey'):
        op.drop_constraint('meta_ads_insights_daily_ad_id_fkey', 'meta_ads_insights_daily', type_='foreignkey')

    if _constraint_exists(conn, 'meta_ads_insights_demographics_ad_id_fkey'):
        op.drop_constraint('meta_ads_insights_demographics_ad_id_fkey', 'meta_ads_insights_demographics', type_='foreignkey')

    if _constraint_exists(conn, 'meta_ads_ads_pkey'):
        op.drop_constraint('meta_ads_ads_pkey', 'meta_ads_ads', type_='primary')

    if not _column_exists(conn, 'meta_ads_ads', 'id'):
        op.add_column('meta_ads_ads', sa.Column('id', sa.BigInteger(), sa.Identity(), nullable=False))
        op.create_primary_key('meta_ads_ads_pkey', 'meta_ads_ads', ['id'])

    if not _constraint_exists(conn, 'uq_meta_ads_ads_org_ad'):
        op.create_unique_constraint('uq_meta_ads_ads_org_ad', 'meta_ads_ads',
                                    ['organization_id', 'ad_id'])

    # ---------------------------------------------------------------
    # 5. meta_ads_insights_daily — replace unique constraint
    # ---------------------------------------------------------------
    if _constraint_exists(conn, 'uq_meta_ads_insights_ad_date'):
        op.drop_constraint('uq_meta_ads_insights_ad_date', 'meta_ads_insights_daily', type_='unique')

    if not _constraint_exists(conn, 'uq_meta_ads_insights_org_ad_date'):
        op.create_unique_constraint('uq_meta_ads_insights_org_ad_date', 'meta_ads_insights_daily',
                                    ['organization_id', 'ad_id', 'date'])

    # ---------------------------------------------------------------
    # 6. meta_ads_insights_demographics — replace unique constraint
    # ---------------------------------------------------------------
    if _constraint_exists(conn, 'uq_meta_ads_demo_ad_date_age_gender'):
        op.drop_constraint('uq_meta_ads_demo_ad_date_age_gender', 'meta_ads_insights_demographics', type_='unique')

    if not _constraint_exists(conn, 'uq_meta_ads_demo_org_ad_date_age_gender'):
        op.create_unique_constraint('uq_meta_ads_demo_org_ad_date_age_gender', 'meta_ads_insights_demographics',
                                    ['organization_id', 'ad_id', 'date', 'age', 'gender'])


def downgrade() -> None:
    conn = op.get_bind()

    # 6. Restore demographics unique constraint
    if _constraint_exists(conn, 'uq_meta_ads_demo_org_ad_date_age_gender'):
        op.drop_constraint('uq_meta_ads_demo_org_ad_date_age_gender', 'meta_ads_insights_demographics', type_='unique')
    if not _constraint_exists(conn, 'uq_meta_ads_demo_ad_date_age_gender'):
        op.create_unique_constraint('uq_meta_ads_demo_ad_date_age_gender', 'meta_ads_insights_demographics',
                                    ['ad_id', 'date', 'age', 'gender'])

    # 5. Restore insights_daily unique constraint
    if _constraint_exists(conn, 'uq_meta_ads_insights_org_ad_date'):
        op.drop_constraint('uq_meta_ads_insights_org_ad_date', 'meta_ads_insights_daily', type_='unique')
    if not _constraint_exists(conn, 'uq_meta_ads_insights_ad_date'):
        op.create_unique_constraint('uq_meta_ads_insights_ad_date', 'meta_ads_insights_daily',
                                    ['ad_id', 'date'])

    # 4. Restore meta_ads_ads — drop surrogate PK, restore natural PK
    if _constraint_exists(conn, 'uq_meta_ads_ads_org_ad'):
        op.drop_constraint('uq_meta_ads_ads_org_ad', 'meta_ads_ads', type_='unique')
    op.drop_constraint('meta_ads_ads_pkey', 'meta_ads_ads', type_='primary')
    op.drop_column('meta_ads_ads', 'id')
    op.create_primary_key('meta_ads_ads_pkey', 'meta_ads_ads', ['ad_id'])

    # Restore FKs from insights → ads
    op.create_foreign_key('meta_ads_insights_daily_ad_id_fkey', 'meta_ads_insights_daily',
                          'meta_ads_ads', ['ad_id'], ['ad_id'])
    op.create_foreign_key('meta_ads_insights_demographics_ad_id_fkey', 'meta_ads_insights_demographics',
                          'meta_ads_ads', ['ad_id'], ['ad_id'])

    # 3. Restore meta_ads_creatives
    if _constraint_exists(conn, 'uq_meta_ads_creatives_org_creative'):
        op.drop_constraint('uq_meta_ads_creatives_org_creative', 'meta_ads_creatives', type_='unique')
    op.drop_constraint('meta_ads_creatives_pkey', 'meta_ads_creatives', type_='primary')
    op.drop_column('meta_ads_creatives', 'id')
    op.create_primary_key('meta_ads_creatives_pkey', 'meta_ads_creatives', ['creative_id'])

    # Restore FK from ads → creatives
    op.create_foreign_key('meta_ads_ads_creative_id_fkey', 'meta_ads_ads',
                          'meta_ads_creatives', ['creative_id'], ['creative_id'])

    # 2. Restore meta_ads_ad_sets
    if _constraint_exists(conn, 'uq_meta_ads_ad_sets_org_adset'):
        op.drop_constraint('uq_meta_ads_ad_sets_org_adset', 'meta_ads_ad_sets', type_='unique')
    op.drop_constraint('meta_ads_ad_sets_pkey', 'meta_ads_ad_sets', type_='primary')
    op.drop_column('meta_ads_ad_sets', 'id')
    op.create_primary_key('meta_ads_ad_sets_pkey', 'meta_ads_ad_sets', ['adset_id'])

    # Restore FK from ads → ad_sets
    op.create_foreign_key('meta_ads_ads_adset_id_fkey', 'meta_ads_ads',
                          'meta_ads_ad_sets', ['adset_id'], ['adset_id'])

    # 1. Restore meta_ads_campaigns
    if _constraint_exists(conn, 'uq_meta_ads_campaigns_org_campaign'):
        op.drop_constraint('uq_meta_ads_campaigns_org_campaign', 'meta_ads_campaigns', type_='unique')
    op.drop_constraint('meta_ads_campaigns_pkey', 'meta_ads_campaigns', type_='primary')
    op.drop_column('meta_ads_campaigns', 'id')
    op.create_primary_key('meta_ads_campaigns_pkey', 'meta_ads_campaigns', ['campaign_id'])

    # Restore FKs from ad_sets/ads → campaigns
    op.create_foreign_key('meta_ads_ad_sets_campaign_id_fkey', 'meta_ads_ad_sets',
                          'meta_ads_campaigns', ['campaign_id'], ['campaign_id'])
    op.create_foreign_key('meta_ads_ads_campaign_id_fkey', 'meta_ads_ads',
                          'meta_ads_campaigns', ['campaign_id'], ['campaign_id'])
