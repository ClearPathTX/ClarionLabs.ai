"""Add Stripe billing fields to saas_users

Revision ID: 022_add_stripe_billing_fields
Revises: 021_add_saas_onboarding_tables
Create Date: 2026-01-19

Adds Stripe-related columns to saas_users and creates billing_events table.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSON

revision = '022_add_stripe_billing_fields'
down_revision = '020_add_facilities_tables'  # Updated: skip 021 (local dev only)
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add Stripe columns to saas_users
    op.add_column('saas_users', sa.Column('stripe_customer_id', sa.String(255), nullable=True))
    op.add_column('saas_users', sa.Column('stripe_subscription_id', sa.String(255), nullable=True))
    op.add_column('saas_users', sa.Column('subscription_current_period_end', sa.DateTime, nullable=True))
    op.add_column('saas_users', sa.Column('subscription_cancel_at_period_end', sa.Boolean, server_default='false', nullable=False))

    # Create unique indexes on stripe IDs
    op.create_index('ix_saas_users_stripe_customer_id', 'saas_users', ['stripe_customer_id'], unique=True)
    op.create_index('ix_saas_users_stripe_subscription_id', 'saas_users', ['stripe_subscription_id'], unique=True)

    # Create billing_events table for audit trail
    op.create_table(
        'saas_billing_events',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('saas_users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('stripe_event_id', sa.String(255), nullable=False, unique=True),
        sa.Column('event_type', sa.String(100), nullable=False),
        sa.Column('amount_cents', sa.Integer, nullable=True),
        sa.Column('currency', sa.String(3), nullable=True),
        sa.Column('status', sa.String(50), nullable=True),
        sa.Column('metadata', JSON, nullable=True),
        sa.Column('created_at', sa.DateTime, server_default=sa.func.now()),
    )

    op.create_index('ix_saas_billing_events_user_id', 'saas_billing_events', ['user_id'])
    op.create_index('ix_saas_billing_events_event_type', 'saas_billing_events', ['event_type'])
    op.create_index('ix_saas_billing_events_created_at', 'saas_billing_events', ['created_at'])


def downgrade() -> None:
    op.drop_table('saas_billing_events')
    op.drop_index('ix_saas_users_stripe_subscription_id', 'saas_users')
    op.drop_index('ix_saas_users_stripe_customer_id', 'saas_users')
    op.drop_column('saas_users', 'subscription_cancel_at_period_end')
    op.drop_column('saas_users', 'subscription_current_period_end')
    op.drop_column('saas_users', 'stripe_subscription_id')
    op.drop_column('saas_users', 'stripe_customer_id')
