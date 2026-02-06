"""Add Organization model for multi-tenancy

Revision ID: 025_add_organization_model
Revises: 024_add_lead_messages_table
Create Date: 2026-02-02

This migration adds multi-tenancy support:
- saas_organizations: Company/team entity
- saas_organization_members: User membership with roles
- Updates to saas_users, saas_oauth_connections, saas_billing_events
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSON

# revision identifiers, used by Alembic.
revision = '025_add_organization_model'
# Merge both branches: main chain (024) and facilities branch (020_add_facilities_tables)
down_revision = ('024_add_lead_messages_table', '020_add_facilities_tables')
branch_labels = None
depends_on = None


def upgrade() -> None:
    # =========================================================================
    # Table 1: saas_organizations - Organization/Company Entity
    # =========================================================================
    op.create_table(
        'saas_organizations',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('slug', sa.String(100), unique=True, nullable=False, index=True),

        # Billing (subscription at org level)
        sa.Column('stripe_customer_id', sa.String(255), nullable=True, unique=True, index=True),
        sa.Column('stripe_subscription_id', sa.String(255), nullable=True, unique=True, index=True),
        sa.Column('subscription_tier', sa.String(50), default='free', nullable=False),
        sa.Column('subscription_status', sa.String(50), default='trialing', nullable=False),
        sa.Column('subscription_current_period_end', sa.DateTime, nullable=True),
        sa.Column('subscription_cancel_at_period_end', sa.Boolean, default=False),
        sa.Column('trial_ends_at', sa.DateTime, nullable=True),

        # Settings
        sa.Column('settings', JSON, nullable=True),

        # Status
        sa.Column('is_active', sa.Boolean, default=True, index=True),

        # Timestamps
        sa.Column('created_at', sa.DateTime, default=sa.func.now(), index=True),
        sa.Column('updated_at', sa.DateTime, default=sa.func.now(), onupdate=sa.func.now()),
    )

    op.create_index(
        'ix_saas_org_subscription',
        'saas_organizations',
        ['subscription_tier', 'subscription_status']
    )

    # =========================================================================
    # Table 2: saas_organization_members - User Membership
    # =========================================================================
    op.create_table(
        'saas_organization_members',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36),
                  sa.ForeignKey('saas_organizations.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('user_id', sa.String(36),
                  sa.ForeignKey('saas_users.id', ondelete='CASCADE'),
                  nullable=False, index=True),

        # Role
        sa.Column('role', sa.String(20), default='member', nullable=False),

        # Invitation tracking
        sa.Column('invited_by_id', sa.String(36),
                  sa.ForeignKey('saas_users.id'), nullable=True),
        sa.Column('invited_at', sa.DateTime, nullable=True),
        sa.Column('accepted_at', sa.DateTime, nullable=True),
        sa.Column('is_pending', sa.Boolean, default=False),

        # Timestamps
        sa.Column('created_at', sa.DateTime, default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime, default=sa.func.now(), onupdate=sa.func.now()),
    )

    op.create_unique_constraint(
        'uix_org_member_user',
        'saas_organization_members',
        ['organization_id', 'user_id']
    )

    op.create_index(
        'ix_org_member_role',
        'saas_organization_members',
        ['organization_id', 'role']
    )

    # =========================================================================
    # Alter saas_users: Add organization-related columns
    # =========================================================================
    op.add_column(
        'saas_users',
        sa.Column('default_organization_id', sa.String(36),
                  sa.ForeignKey('saas_organizations.id', ondelete='SET NULL'),
                  nullable=True, index=True)
    )

    # Email verification fields
    op.add_column(
        'saas_users',
        sa.Column('email_verification_token', sa.String(64), nullable=True, index=True)
    )
    op.add_column(
        'saas_users',
        sa.Column('email_verification_sent_at', sa.DateTime, nullable=True)
    )

    # =========================================================================
    # Alter saas_oauth_connections: Add organization support
    # =========================================================================
    op.add_column(
        'saas_oauth_connections',
        sa.Column('organization_id', sa.String(36),
                  sa.ForeignKey('saas_organizations.id', ondelete='CASCADE'),
                  nullable=True, index=True)
    )

    op.add_column(
        'saas_oauth_connections',
        sa.Column('connected_by_user_id', sa.String(36),
                  sa.ForeignKey('saas_users.id'),
                  nullable=True)
    )

    # Make user_id nullable (connections can be org-level)
    op.alter_column(
        'saas_oauth_connections',
        'user_id',
        existing_type=sa.String(36),
        nullable=True
    )

    # Add unique constraint for org-level connections
    op.create_unique_constraint(
        'uix_saas_oauth_org_service',
        'saas_oauth_connections',
        ['organization_id', 'service']
    )

    # =========================================================================
    # Alter saas_billing_events: Add organization support
    # =========================================================================
    op.add_column(
        'saas_billing_events',
        sa.Column('organization_id', sa.String(36),
                  sa.ForeignKey('saas_organizations.id', ondelete='CASCADE'),
                  nullable=True, index=True)
    )

    # Make user_id nullable (billing can be org-level)
    op.alter_column(
        'saas_billing_events',
        'user_id',
        existing_type=sa.String(36),
        nullable=True
    )

    op.create_index(
        'ix_saas_billing_events_org',
        'saas_billing_events',
        ['organization_id', 'created_at']
    )


def downgrade() -> None:
    # Remove billing events organization support
    op.drop_index('ix_saas_billing_events_org', table_name='saas_billing_events')
    op.alter_column(
        'saas_billing_events',
        'user_id',
        existing_type=sa.String(36),
        nullable=False
    )
    op.drop_column('saas_billing_events', 'organization_id')

    # Remove oauth connections organization support
    op.drop_constraint('uix_saas_oauth_org_service', 'saas_oauth_connections', type_='unique')
    op.alter_column(
        'saas_oauth_connections',
        'user_id',
        existing_type=sa.String(36),
        nullable=False
    )
    op.drop_column('saas_oauth_connections', 'connected_by_user_id')
    op.drop_column('saas_oauth_connections', 'organization_id')

    # Remove user columns
    op.drop_column('saas_users', 'email_verification_sent_at')
    op.drop_column('saas_users', 'email_verification_token')
    op.drop_column('saas_users', 'default_organization_id')

    # Drop tables
    op.drop_table('saas_organization_members')
    op.drop_table('saas_organizations')
