"""Add organization_ga4_accounts table

Revision ID: 049_add_ga4_accounts_table
Revises: 048_add_data_sync_jobs
Create Date: 2026-02-18

Creates the organization_ga4_accounts table for tracking GA4 property
connections per organization, mirroring the pattern used by
organization_google_ads_accounts and organization_meta_ads_accounts.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import text


revision = '049_add_ga4_accounts_table'
down_revision = '048_add_data_sync_jobs'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()

    existing_tables = {row[0] for row in conn.execute(text(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
    ))}

    if 'organization_ga4_accounts' not in existing_tables:
        op.create_table(
            'organization_ga4_accounts',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('organization_id', sa.String(36),
                       sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                       nullable=False),
            sa.Column('property_id', sa.String(50), nullable=False),
            sa.Column('property_name', sa.String(255), nullable=True),
            sa.Column('account_id', sa.String(50), nullable=True),
            sa.Column('account_name', sa.String(255), nullable=True),
            sa.Column('connected_at', sa.DateTime, server_default=sa.func.now()),
            sa.Column('is_active', sa.Boolean, server_default='true'),

            # Sync tracking (same pattern as google_ads_accounts / meta_ads_accounts)
            sa.Column('sync_enabled', sa.Boolean, server_default='true'),
            sa.Column('last_sync_at', sa.DateTime, nullable=True),
            sa.Column('last_sync_status', sa.String(50), nullable=True),
            sa.Column('last_sync_error', sa.Text, nullable=True),
            sa.Column('historical_sync_status', sa.String(50), server_default="'pending'"),
            sa.Column('historical_sync_completed_at', sa.DateTime, nullable=True),
            sa.Column('consecutive_failures', sa.Integer, server_default='0'),
        )

        op.create_index('ix_ga4_accounts_org', 'organization_ga4_accounts',
                         ['organization_id'])
        op.create_unique_constraint('uq_org_ga4_org_property',
                                     'organization_ga4_accounts',
                                     ['organization_id', 'property_id'])


def downgrade() -> None:
    op.drop_constraint('uq_org_ga4_org_property', 'organization_ga4_accounts')
    op.drop_index('ix_ga4_accounts_org', table_name='organization_ga4_accounts')
    op.drop_table('organization_ga4_accounts')
