"""Create organization tables for multi-tenant architecture

Revision ID: 025_create_organization_tables
Revises: 024_add_lead_messages_table
Create Date: 2026-01-26

This migration creates the core multi-tenant infrastructure:
- organizations: Tenant root entity
- organization_members: Links users to organizations with roles
- organization_google_ads_accounts: Google Ads connections per org
- organization_meta_ads_accounts: Meta Ads connections per org
- audit_log: HIPAA-compliant access logging

These tables form the foundation for:
- Multi-tenant data isolation via Row Level Security (RLS)
- Organization-based access control
- SaaS customer onboarding
- HIPAA compliance audit trail
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB, INET

# revision identifiers, used by Alembic.
revision = '025_create_organization_tables'
# Merge point: This revision depends on both branches from 019
down_revision = ('024_add_lead_messages_table', '020_add_facilities_tables')
branch_labels = None
depends_on = None


def upgrade() -> None:
    # =========================================================================
    # Table 1: organizations - Core Tenant Entity
    # =========================================================================
    op.create_table(
        'organizations',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('slug', sa.String(100), unique=True, nullable=False, index=True),

        # Organization type
        sa.Column('org_type', sa.String(20), nullable=False, default='client'),

        # Business details
        sa.Column('legal_name', sa.String(255), nullable=True),
        sa.Column('tax_id', sa.String(20), nullable=True),

        # Industry classification (for Phase 3 learnings)
        sa.Column('industry', sa.String(50), nullable=True),

        # Healthcare provider info (for B.E.N.)
        sa.Column('npi', sa.String(10), nullable=True),
        sa.Column('taxonomy_code', sa.String(20), nullable=True),
        sa.Column('address', JSONB, nullable=True),
        sa.Column('phone', sa.String(20), nullable=True),

        # Subscription management
        sa.Column('subscription_tier', sa.String(50), nullable=False, default='free'),
        sa.Column('subscription_status', sa.String(20), nullable=False, default='trialing'),
        sa.Column('trial_ends_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('subscription_started_at', sa.DateTime(timezone=True), nullable=True),

        # Data sync tracking
        sa.Column('last_data_sync', sa.DateTime(timezone=True), nullable=True),
        sa.Column('total_api_calls', sa.Integer, default=0),

        # Settings & Status
        sa.Column('settings', JSONB, default=dict),
        sa.Column('status', sa.String(20), nullable=False, default='active'),

        # Timestamps
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), index=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), onupdate=sa.func.now()),
    )

    # Indexes for organizations
    op.create_index('ix_organization_org_type', 'organizations', ['org_type'])
    op.create_index('ix_organization_status', 'organizations', ['status'])
    op.create_index('ix_organization_type_status', 'organizations', ['org_type', 'status'])
    op.create_index('ix_organization_industry', 'organizations', ['industry'])

    # =========================================================================
    # Table 2: organization_members - User-to-Organization Membership
    # =========================================================================
    op.create_table(
        'organization_members',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('organization_id', UUID(as_uuid=True), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),

        # Role within organization
        sa.Column('role', sa.String(50), nullable=False, default='member'),

        # Custom permissions (JSON for flexibility)
        sa.Column('permissions', JSONB, default=dict),

        # Status
        sa.Column('status', sa.String(20), nullable=False, default='active'),

        # Timestamps
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column('invited_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('accepted_at', sa.DateTime(timezone=True), nullable=True),
    )

    # Unique constraint: one membership per user per org
    op.create_unique_constraint(
        'uq_org_member_org_user',
        'organization_members',
        ['organization_id', 'user_id']
    )

    # Indexes for organization_members
    op.create_index('ix_org_member_org_id', 'organization_members', ['organization_id'])
    op.create_index('ix_org_member_user_id', 'organization_members', ['user_id'])
    op.create_index('ix_org_member_role', 'organization_members', ['role'])
    op.create_index('ix_org_member_user_status', 'organization_members', ['user_id', 'status'])
    op.create_index('ix_org_member_org_role', 'organization_members', ['organization_id', 'role'])

    # =========================================================================
    # Table 3: organization_google_ads_accounts - Google Ads Connections
    # =========================================================================
    op.create_table(
        'organization_google_ads_accounts',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('organization_id', UUID(as_uuid=True), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),

        # Google Ads identifiers
        sa.Column('customer_id', sa.BigInteger, nullable=False),
        sa.Column('customer_name', sa.String(255), nullable=True),
        sa.Column('currency_code', sa.String(10), nullable=True),
        sa.Column('time_zone', sa.String(50), nullable=True),
        sa.Column('is_manager_account', sa.Boolean, default=False),

        # OAuth tokens
        sa.Column('refresh_token', sa.Text, nullable=True),
        sa.Column('access_token', sa.Text, nullable=True),
        sa.Column('token_expires_at', sa.DateTime(timezone=True), nullable=True),

        # Discovery metadata
        sa.Column('discovered_via_api', sa.Boolean, default=False),
        sa.Column('discovered_from_data', sa.Boolean, default=False),

        # Sync settings
        sa.Column('is_active', sa.Boolean, default=True),
        sa.Column('sync_enabled', sa.Boolean, default=True),
        sa.Column('last_sync', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_sync_status', sa.String(50), nullable=True),
        sa.Column('last_sync_error', sa.Text, nullable=True),

        # Timestamps
        sa.Column('connected_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), onupdate=sa.func.now()),
    )

    # Unique constraint: one connection per customer_id per org
    op.create_unique_constraint(
        'uq_org_google_ads_account',
        'organization_google_ads_accounts',
        ['organization_id', 'customer_id']
    )

    # Indexes for organization_google_ads_accounts
    op.create_index('ix_org_google_ads_org_id', 'organization_google_ads_accounts', ['organization_id'])
    op.create_index('ix_org_google_ads_customer_id', 'organization_google_ads_accounts', ['customer_id'])
    op.create_index('ix_org_google_ads_active', 'organization_google_ads_accounts', ['organization_id', 'is_active'])
    op.create_index('ix_org_google_ads_sync', 'organization_google_ads_accounts', ['organization_id', 'sync_enabled'])

    # =========================================================================
    # Table 4: organization_meta_ads_accounts - Meta Ads Connections
    # =========================================================================
    op.create_table(
        'organization_meta_ads_accounts',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('organization_id', UUID(as_uuid=True), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),

        # Meta Ads identifiers
        sa.Column('account_id', sa.String(50), nullable=False),
        sa.Column('account_name', sa.String(255), nullable=True),
        sa.Column('business_id', sa.String(50), nullable=True),
        sa.Column('currency', sa.String(10), nullable=True),
        sa.Column('timezone_name', sa.String(50), nullable=True),

        # OAuth token
        sa.Column('access_token', sa.Text, nullable=True),
        sa.Column('token_expires_at', sa.DateTime(timezone=True), nullable=True),

        # Sync settings
        sa.Column('is_active', sa.Boolean, default=True),
        sa.Column('sync_enabled', sa.Boolean, default=True),
        sa.Column('last_sync', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_sync_status', sa.String(50), nullable=True),
        sa.Column('last_sync_error', sa.Text, nullable=True),

        # Timestamps
        sa.Column('connected_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), onupdate=sa.func.now()),
    )

    # Unique constraint: one connection per account_id per org
    op.create_unique_constraint(
        'uq_org_meta_ads_account',
        'organization_meta_ads_accounts',
        ['organization_id', 'account_id']
    )

    # Indexes for organization_meta_ads_accounts
    op.create_index('ix_org_meta_ads_org_id', 'organization_meta_ads_accounts', ['organization_id'])
    op.create_index('ix_org_meta_ads_account_id', 'organization_meta_ads_accounts', ['account_id'])
    op.create_index('ix_org_meta_ads_active', 'organization_meta_ads_accounts', ['organization_id', 'is_active'])
    op.create_index('ix_org_meta_ads_sync', 'organization_meta_ads_accounts', ['organization_id', 'sync_enabled'])

    # =========================================================================
    # Table 5: audit_log - HIPAA-Compliant Access Logging
    # =========================================================================
    op.create_table(
        'audit_log',
        sa.Column('id', sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column('organization_id', UUID(as_uuid=True), sa.ForeignKey('organizations.id'), nullable=True),
        sa.Column('user_id', sa.Integer, sa.ForeignKey('users.id'), nullable=True),

        # Action details
        sa.Column('action', sa.String(50), nullable=False),
        sa.Column('resource_type', sa.String(100), nullable=False),
        sa.Column('resource_id', sa.String(100), nullable=True),

        # Request context
        sa.Column('ip_address', INET, nullable=True),
        sa.Column('user_agent', sa.Text, nullable=True),
        sa.Column('request_path', sa.String(500), nullable=True),
        sa.Column('request_method', sa.String(10), nullable=True),

        # Change tracking
        sa.Column('old_values', JSONB, nullable=True),
        sa.Column('new_values', JSONB, nullable=True),

        # Additional context
        sa.Column('details', JSONB, nullable=True),

        # Timestamp (immutable)
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # Indexes for audit_log (optimized for compliance queries)
    op.create_index('ix_audit_log_org_id', 'audit_log', ['organization_id'])
    op.create_index('ix_audit_log_user_id', 'audit_log', ['user_id'])
    op.create_index('ix_audit_log_action', 'audit_log', ['action'])
    op.create_index('ix_audit_log_resource_type', 'audit_log', ['resource_type'])
    op.create_index('ix_audit_log_created_at', 'audit_log', ['created_at'])
    op.create_index('ix_audit_log_org_created', 'audit_log', ['organization_id', 'created_at'])
    op.create_index('ix_audit_log_user_created', 'audit_log', ['user_id', 'created_at'])
    op.create_index('ix_audit_log_action_resource', 'audit_log', ['action', 'resource_type'])
    op.create_index('ix_audit_log_resource_type_id', 'audit_log', ['resource_type', 'resource_id'])


def downgrade() -> None:
    # Drop tables in reverse order (respecting foreign keys)
    op.drop_table('audit_log')
    op.drop_table('organization_meta_ads_accounts')
    op.drop_table('organization_google_ads_accounts')
    op.drop_table('organization_members')
    op.drop_table('organizations')
