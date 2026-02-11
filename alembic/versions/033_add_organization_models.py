"""Add Organization models for multi-tenant architecture

Revision ID: 033_add_organization_models
Revises: 032_consolidate_databases
Create Date: 2026-02-09

Creates the multi-tenant Organization hierarchy:
- organizations: Core tenant entity
- organization_members: User-to-org membership with roles
- organization_google_ads_accounts: Google Ads connections per org
- organization_meta_ads_accounts: Meta Ads connections per org
- audit_log: HIPAA compliance audit trail
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.dialects.postgresql import JSONB

revision = '033_add_organization_models'
down_revision = '032_consolidate_databases'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    # -- organizations --
    if 'organizations' not in existing_tables:
        op.create_table(
            'organizations',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('name', sa.String(255), nullable=False),
            sa.Column('slug', sa.String(100), unique=True, nullable=False),
            sa.Column('legal_name', sa.String(255), nullable=True),
            sa.Column('tax_id', sa.String(20), nullable=True),
            sa.Column('industry', sa.String(50), nullable=True),
            sa.Column('npi', sa.String(10), nullable=True),
            sa.Column('taxonomy_code', sa.String(20), nullable=True),
            sa.Column('address', JSONB, nullable=True),
            sa.Column('phone', sa.String(20), nullable=True),
            sa.Column('settings', JSONB, server_default='{}'),
            sa.Column('status', sa.String(20), server_default='active', nullable=False),
            sa.Column('created_at', sa.DateTime, server_default=sa.func.now()),
            sa.Column('updated_at', sa.DateTime, server_default=sa.func.now()),
        )
        op.create_index('ix_organizations_slug', 'organizations', ['slug'])
        op.create_index('ix_organization_status', 'organizations', ['status'])
        op.create_index('ix_organization_industry', 'organizations', ['industry'])

    # -- organization_members --
    if 'organization_members' not in existing_tables:
        op.create_table(
            'organization_members',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
            sa.Column('user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
            sa.Column('role', sa.String(50), nullable=False, server_default='member'),
            sa.Column('permissions', JSONB, server_default='{}'),
            sa.Column('status', sa.String(20), server_default='active', nullable=False),
            sa.Column('created_at', sa.DateTime, server_default=sa.func.now()),
            sa.UniqueConstraint('organization_id', 'user_id', name='uq_org_member_org_user'),
        )
        op.create_index('ix_org_member_org', 'organization_members', ['organization_id'])
        op.create_index('ix_org_member_user', 'organization_members', ['user_id'])

    # -- organization_google_ads_accounts --
    if 'organization_google_ads_accounts' not in existing_tables:
        op.create_table(
            'organization_google_ads_accounts',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
            sa.Column('customer_id', sa.BigInteger, nullable=False),
            sa.Column('customer_name', sa.String(255), nullable=True),
            sa.Column('refresh_token', sa.Text, nullable=True),
            sa.Column('access_token', sa.Text, nullable=True),
            sa.Column('connected_at', sa.DateTime, server_default=sa.func.now()),
            sa.Column('last_sync', sa.DateTime, nullable=True),
            sa.Column('is_active', sa.Boolean, server_default='true'),
            sa.UniqueConstraint('organization_id', 'customer_id', name='uq_org_gads_org_customer'),
        )
        op.create_index('ix_org_gads_org', 'organization_google_ads_accounts', ['organization_id'])

    # -- organization_meta_ads_accounts --
    if 'organization_meta_ads_accounts' not in existing_tables:
        op.create_table(
            'organization_meta_ads_accounts',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
            sa.Column('account_id', sa.String(50), nullable=False),
            sa.Column('account_name', sa.String(255), nullable=True),
            sa.Column('access_token', sa.Text, nullable=True),
            sa.Column('connected_at', sa.DateTime, server_default=sa.func.now()),
            sa.Column('last_sync', sa.DateTime, nullable=True),
            sa.Column('is_active', sa.Boolean, server_default='true'),
            sa.UniqueConstraint('organization_id', 'account_id', name='uq_org_meta_org_account'),
        )
        op.create_index('ix_org_meta_org', 'organization_meta_ads_accounts', ['organization_id'])

    # -- audit_log --
    if 'audit_log' not in existing_tables:
        op.create_table(
            'audit_log',
            sa.Column('id', sa.BigInteger, primary_key=True, autoincrement=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=True),
            sa.Column('user_id', sa.Integer, sa.ForeignKey('users.id'), nullable=True),
            sa.Column('action', sa.String(50), nullable=False),
            sa.Column('resource_type', sa.String(100), nullable=False),
            sa.Column('resource_id', sa.String(100), nullable=True),
            sa.Column('ip_address', sa.String(45), nullable=True),
            sa.Column('changes', JSONB, nullable=True),
            sa.Column('created_at', sa.DateTime, server_default=sa.func.now(), nullable=False),
        )
        op.create_index('ix_audit_log_org_created', 'audit_log', ['organization_id', 'created_at'])
        op.create_index('ix_audit_log_user_created', 'audit_log', ['user_id', 'created_at'])
        op.create_index('ix_audit_log_action', 'audit_log', ['action', 'resource_type'])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    # Drop in reverse dependency order
    for table in ['audit_log', 'organization_meta_ads_accounts',
                   'organization_google_ads_accounts', 'organization_members',
                   'organizations']:
        if table in existing_tables:
            op.drop_table(table)
