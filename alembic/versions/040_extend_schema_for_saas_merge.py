"""Extend schema for SaaS-to-org merge

Revision ID: 040_extend_schema_for_saas_merge
Revises: 039_cleanup_orphaned_tables
Create Date: 2026-02-11

Adds billing columns to organizations, SaaS fields to users, and
creates organization_oauth_connections + organization_billing_events
tables. This is the schema groundwork for merging the standalone SaaS
platform into the multi-tenant organization structure.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.dialects.postgresql import JSONB, ARRAY


revision = '040_extend_schema_for_saas_merge'
down_revision = '039_cleanup_orphaned_tables'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)

    # =========================================================================
    # 1. Add billing columns to organizations
    # =========================================================================
    org_columns = {c['name'] for c in inspector.get_columns('organizations')}

    if 'stripe_customer_id' not in org_columns:
        op.add_column('organizations', sa.Column('stripe_customer_id', sa.String(255), nullable=True))
        op.create_index('ix_org_stripe_customer', 'organizations', ['stripe_customer_id'], unique=True)

    if 'stripe_subscription_id' not in org_columns:
        op.add_column('organizations', sa.Column('stripe_subscription_id', sa.String(255), nullable=True))
        op.create_index('ix_org_stripe_subscription', 'organizations', ['stripe_subscription_id'], unique=True)

    if 'subscription_tier' not in org_columns:
        op.add_column('organizations', sa.Column('subscription_tier', sa.String(50), server_default='internal', nullable=False))

    if 'subscription_status' not in org_columns:
        # Use a different name to avoid clash with existing 'status' column
        op.add_column('organizations', sa.Column('subscription_status', sa.String(50), server_default='active', nullable=False))

    if 'trial_ends_at' not in org_columns:
        op.add_column('organizations', sa.Column('trial_ends_at', sa.DateTime(), nullable=True))

    if 'subscription_current_period_end' not in org_columns:
        op.add_column('organizations', sa.Column('subscription_current_period_end', sa.DateTime(), nullable=True))

    if 'subscription_cancel_at_period_end' not in org_columns:
        op.add_column('organizations', sa.Column('subscription_cancel_at_period_end', sa.Boolean(), server_default='false'))

    # =========================================================================
    # 2. Add SaaS fields to users
    # =========================================================================
    user_columns = {c['name'] for c in inspector.get_columns('users')}

    if 'user_type' not in user_columns:
        op.add_column('users', sa.Column('user_type', sa.String(20), server_default='internal', nullable=False))
        op.create_index('ix_user_type', 'users', ['user_type'])

    if 'company_name' not in user_columns:
        op.add_column('users', sa.Column('company_name', sa.String(255), nullable=True))

    if 'first_name' not in user_columns:
        op.add_column('users', sa.Column('first_name', sa.String(100), nullable=True))

    if 'last_name' not in user_columns:
        op.add_column('users', sa.Column('last_name', sa.String(100), nullable=True))

    if 'is_email_verified' not in user_columns:
        op.add_column('users', sa.Column('is_email_verified', sa.Boolean(), server_default='true'))

    if 'email_verification_token' not in user_columns:
        op.add_column('users', sa.Column('email_verification_token', sa.String(64), nullable=True))
        op.create_index('ix_user_email_verification_token', 'users', ['email_verification_token'])

    if 'email_verification_token_expires' not in user_columns:
        op.add_column('users', sa.Column('email_verification_token_expires', sa.DateTime(), nullable=True))

    if 'legacy_saas_user_id' not in user_columns:
        op.add_column('users', sa.Column('legacy_saas_user_id', sa.String(36), nullable=True))
        op.create_index('ix_user_legacy_saas_id', 'users', ['legacy_saas_user_id'], unique=True)

    # =========================================================================
    # 3. Create organization_oauth_connections table
    # =========================================================================
    existing_tables = inspector.get_table_names()

    if 'organization_oauth_connections' not in existing_tables:
        op.create_table(
            'organization_oauth_connections',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
            sa.Column('connected_by_user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=True),
            sa.Column('service', sa.String(50), nullable=False),
            sa.Column('access_token_encrypted', sa.Text(), nullable=True),
            sa.Column('refresh_token_encrypted', sa.Text(), nullable=True),
            sa.Column('token_expires_at', sa.DateTime(), nullable=True),
            sa.Column('account_id', sa.String(255), nullable=True),
            sa.Column('account_name', sa.String(255), nullable=True),
            sa.Column('scopes', ARRAY(sa.String), nullable=True),
            sa.Column('is_connected', sa.Boolean(), server_default='false'),
            sa.Column('is_healthy', sa.Boolean(), server_default='false'),
            sa.Column('last_refresh_at', sa.DateTime(), nullable=True),
            sa.Column('last_health_check', sa.DateTime(), nullable=True),
            sa.Column('error_message', sa.Text(), nullable=True),
            sa.Column('connected_at', sa.DateTime(), nullable=True),
            sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()')),
            sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()')),
            sa.UniqueConstraint('organization_id', 'service', 'account_id', name='uix_org_oauth_service_account'),
        )
        op.create_index('ix_org_oauth_org_id', 'organization_oauth_connections', ['organization_id'])
        op.create_index('ix_org_oauth_service', 'organization_oauth_connections', ['service'])
        op.create_index('ix_org_oauth_health', 'organization_oauth_connections', ['is_connected', 'is_healthy'])

    # =========================================================================
    # 4. Create organization_billing_events table
    # =========================================================================
    if 'organization_billing_events' not in existing_tables:
        op.create_table(
            'organization_billing_events',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
            sa.Column('stripe_event_id', sa.String(255), nullable=False, unique=True),
            sa.Column('event_type', sa.String(100), nullable=False),
            sa.Column('amount_cents', sa.Integer(), nullable=True),
            sa.Column('currency', sa.String(3), nullable=True),
            sa.Column('status', sa.String(50), nullable=True),
            sa.Column('event_metadata', JSONB(), nullable=True),
            sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()')),
        )
        op.create_index('ix_org_billing_org_id', 'organization_billing_events', ['organization_id'])
        op.create_index('ix_org_billing_event_type', 'organization_billing_events', ['event_type'])
        op.create_index('ix_org_billing_org_created', 'organization_billing_events', ['organization_id', 'created_at'])


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = inspector.get_table_names()

    # Drop new tables
    if 'organization_billing_events' in existing_tables:
        op.drop_table('organization_billing_events')

    if 'organization_oauth_connections' in existing_tables:
        op.drop_table('organization_oauth_connections')

    # Remove user SaaS columns
    user_columns = {c['name'] for c in inspector.get_columns('users')}
    for col in ['legacy_saas_user_id', 'email_verification_token_expires', 'email_verification_token',
                'is_email_verified', 'last_name', 'first_name', 'company_name', 'user_type']:
        if col in user_columns:
            op.drop_column('users', col)

    # Remove organization billing columns
    org_columns = {c['name'] for c in inspector.get_columns('organizations')}
    for col in ['subscription_cancel_at_period_end', 'subscription_current_period_end', 'trial_ends_at',
                'subscription_status', 'subscription_tier', 'stripe_subscription_id', 'stripe_customer_id']:
        if col in org_columns:
            op.drop_column('organizations', col)
