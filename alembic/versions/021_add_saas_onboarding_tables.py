"""Add SaaS onboarding tables

Revision ID: 021_add_saas_onboarding_tables
Revises: 020_add_activity_monitoring
Create Date: 2026-01-19

This migration creates the SaaS platform tables in clearpath_app_db:
- saas_users: SaaS customer accounts (separate from internal users)
- saas_oauth_connections: OAuth tokens for external service integrations
- saas_refresh_tokens: JWT refresh tokens for session management

Supports:
- Multi-tenant SaaS marketing platform
- OAuth integrations (Google Ads, GA4, Salesforce, CTM)
- 30-minute access tokens with refresh token mechanism
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY

# revision identifiers, used by Alembic.
revision = '021_add_saas_onboarding_tables'
down_revision = '020_add_activity_monitoring'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # =========================================================================
    # Table 1: saas_users - SaaS Customer Accounts
    # =========================================================================
    op.create_table(
        'saas_users',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('email', sa.String(255), unique=True, nullable=False, index=True),
        sa.Column('hashed_password', sa.String(255), nullable=False),
        sa.Column('first_name', sa.String(100), nullable=True),
        sa.Column('last_name', sa.String(100), nullable=True),
        sa.Column('company_name', sa.String(255), nullable=False),

        # Subscription
        sa.Column('subscription_tier', sa.String(50), default='free', nullable=False),
        sa.Column('subscription_status', sa.String(50), default='trialing', nullable=False),
        sa.Column('trial_ends_at', sa.DateTime, nullable=True),

        # Account status
        sa.Column('is_active', sa.Boolean, default=True, index=True),
        sa.Column('is_email_verified', sa.Boolean, default=False),

        # Timestamps
        sa.Column('created_at', sa.DateTime, default=sa.func.now(), index=True),
        sa.Column('updated_at', sa.DateTime, default=sa.func.now(), onupdate=sa.func.now()),
        sa.Column('last_login', sa.DateTime, nullable=True),
    )

    # Composite indexes for saas_users
    op.create_index(
        'ix_saas_user_email_active',
        'saas_users',
        ['email', 'is_active']
    )
    op.create_index(
        'ix_saas_user_subscription',
        'saas_users',
        ['subscription_tier', 'subscription_status']
    )

    # =========================================================================
    # Table 2: saas_oauth_connections - OAuth Token Storage
    # =========================================================================
    op.create_table(
        'saas_oauth_connections',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('saas_users.id', ondelete='CASCADE'), nullable=False, index=True),

        # Service identification
        sa.Column('service', sa.String(50), nullable=False),  # google_ads, ga4, salesforce, ctm

        # OAuth tokens (encrypted)
        sa.Column('access_token_encrypted', sa.Text, nullable=True),
        sa.Column('refresh_token_encrypted', sa.Text, nullable=True),
        sa.Column('token_expires_at', sa.DateTime, nullable=True),

        # Service-specific data
        sa.Column('account_id', sa.String(255), nullable=True),
        sa.Column('account_name', sa.String(255), nullable=True),
        sa.Column('scopes', ARRAY(sa.String), nullable=True),

        # Connection health
        sa.Column('is_connected', sa.Boolean, default=False),
        sa.Column('is_healthy', sa.Boolean, default=False),
        sa.Column('last_refresh_at', sa.DateTime, nullable=True),
        sa.Column('last_health_check', sa.DateTime, nullable=True),
        sa.Column('error_message', sa.Text, nullable=True),

        # Timestamps
        sa.Column('connected_at', sa.DateTime, nullable=True),
        sa.Column('created_at', sa.DateTime, default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime, default=sa.func.now(), onupdate=sa.func.now()),
    )

    # Unique constraint: one connection per service per user
    op.create_unique_constraint(
        'uix_saas_oauth_user_service',
        'saas_oauth_connections',
        ['user_id', 'service']
    )

    # Indexes for saas_oauth_connections
    op.create_index(
        'ix_saas_oauth_service',
        'saas_oauth_connections',
        ['service']
    )
    op.create_index(
        'ix_saas_oauth_health',
        'saas_oauth_connections',
        ['is_connected', 'is_healthy']
    )

    # =========================================================================
    # Table 3: saas_refresh_tokens - JWT Refresh Tokens
    # =========================================================================
    op.create_table(
        'saas_refresh_tokens',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('saas_users.id', ondelete='CASCADE'), nullable=False, index=True),

        # Token (stored as SHA256 hash)
        sa.Column('token_hash', sa.String(64), nullable=False, unique=True, index=True),
        sa.Column('expires_at', sa.DateTime, nullable=False),

        # Revocation
        sa.Column('revoked', sa.Boolean, default=False, index=True),
        sa.Column('revoked_at', sa.DateTime, nullable=True),

        # Session metadata
        sa.Column('user_agent', sa.String(500), nullable=True),
        sa.Column('ip_address', sa.String(50), nullable=True),

        # Timestamp
        sa.Column('created_at', sa.DateTime, default=sa.func.now()),
    )

    # Composite index for finding valid tokens
    op.create_index(
        'ix_saas_refresh_token_user_valid',
        'saas_refresh_tokens',
        ['user_id', 'revoked', 'expires_at']
    )


def downgrade() -> None:
    # Drop tables in reverse order (respecting foreign keys)
    op.drop_table('saas_refresh_tokens')
    op.drop_table('saas_oauth_connections')
    op.drop_table('saas_users')
