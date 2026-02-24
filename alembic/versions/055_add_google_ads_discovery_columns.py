"""Add discovery metadata columns to organization_google_ads_accounts

Revision ID: 055_add_google_ads_discovery_columns
Revises: 054_add_recommendation_groups
Create Date: 2026-02-24

Adds columns needed by the CPTS saas_user_discovery_service.py:
- Core account metadata from Google Ads API (currency, timezone, flags)
- Discovery tracking (source, timestamps, access info)
- UI display fields (campaigns_count, last_30_days_spend)
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "055_add_google_ads_discovery_columns"
down_revision = "054_add_recommendation_groups"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = inspect(conn)

    if 'organization_google_ads_accounts' not in inspector.get_table_names():
        return

    existing = {c['name'] for c in inspector.get_columns('organization_google_ads_accounts')}

    # -- Core account metadata (from Google Ads API) --
    if 'currency_code' not in existing:
        op.add_column('organization_google_ads_accounts',
            sa.Column('currency_code', sa.String(10), nullable=True))

    if 'time_zone' not in existing:
        op.add_column('organization_google_ads_accounts',
            sa.Column('time_zone', sa.String(100), nullable=True))

    if 'is_manager_account' not in existing:
        op.add_column('organization_google_ads_accounts',
            sa.Column('is_manager_account', sa.Boolean, server_default='false'))

    if 'is_test_account' not in existing:
        op.add_column('organization_google_ads_accounts',
            sa.Column('is_test_account', sa.Boolean, server_default='false'))

    if 'auto_tagging_enabled' not in existing:
        op.add_column('organization_google_ads_accounts',
            sa.Column('auto_tagging_enabled', sa.Boolean, server_default='false'))

    # -- Discovery tracking --
    if 'discovered_via_api' not in existing:
        op.add_column('organization_google_ads_accounts',
            sa.Column('discovered_via_api', sa.Boolean, server_default='false'))

    if 'discovered_from_data' not in existing:
        op.add_column('organization_google_ads_accounts',
            sa.Column('discovered_from_data', sa.Boolean, server_default='false'))

    if 'discovered_from_ga4' not in existing:
        op.add_column('organization_google_ads_accounts',
            sa.Column('discovered_from_ga4', sa.Boolean, server_default='false'))

    if 'discovered_at' not in existing:
        op.add_column('organization_google_ads_accounts',
            sa.Column('discovered_at', sa.DateTime, nullable=True))

    if 'last_verified' not in existing:
        op.add_column('organization_google_ads_accounts',
            sa.Column('last_verified', sa.DateTime, nullable=True))

    if 'has_access' not in existing:
        op.add_column('organization_google_ads_accounts',
            sa.Column('has_access', sa.Boolean, server_default='true'))

    if 'access_level' not in existing:
        op.add_column('organization_google_ads_accounts',
            sa.Column('access_level', sa.String(50), nullable=True))

    # -- UI display fields --
    if 'campaigns_count' not in existing:
        op.add_column('organization_google_ads_accounts',
            sa.Column('campaigns_count', sa.Integer, nullable=True))

    if 'last_30_days_spend' not in existing:
        op.add_column('organization_google_ads_accounts',
            sa.Column('last_30_days_spend', sa.Numeric(12, 2), nullable=True))


def downgrade():
    conn = op.get_bind()
    inspector = inspect(conn)

    if 'organization_google_ads_accounts' not in inspector.get_table_names():
        return

    existing = {c['name'] for c in inspector.get_columns('organization_google_ads_accounts')}

    cols_to_drop = [
        'currency_code', 'time_zone', 'is_manager_account', 'is_test_account',
        'auto_tagging_enabled', 'discovered_via_api', 'discovered_from_data',
        'discovered_from_ga4', 'discovered_at', 'last_verified', 'has_access',
        'access_level', 'campaigns_count', 'last_30_days_spend',
    ]

    for col in cols_to_drop:
        if col in existing:
            op.drop_column('organization_google_ads_accounts', col)
