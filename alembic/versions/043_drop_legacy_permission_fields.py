"""Drop legacy allowed_campaign_ids and allowed_customer_ids from users table

Revision ID: 043_drop_legacy_permission_fields
Revises: 042_enable_rls
Create Date: 2026-02-11

These JSONB columns were the pre-multi-tenant permission model, filtering
which campaigns/customers a user could access. They have been fully replaced
by the Organization + OrganizationMember + TenantContext + RLS system.

All authorization is now handled at the organization level:
- OrganizationMember links users to organizations
- TenantContext resolves org from user membership per request
- RLS enforces organization_id filtering at the database level
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = '043_drop_legacy_permission_fields'
down_revision = '042_enable_rls'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_columns = [col['name'] for col in inspector.get_columns('users')]

    if 'allowed_campaign_ids' in existing_columns:
        op.drop_column('users', 'allowed_campaign_ids')

    if 'allowed_customer_ids' in existing_columns:
        op.drop_column('users', 'allowed_customer_ids')


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_columns = [col['name'] for col in inspector.get_columns('users')]

    if 'allowed_campaign_ids' not in existing_columns:
        op.add_column('users', sa.Column(
            'allowed_campaign_ids',
            sa.dialects.postgresql.JSONB(),
            nullable=True,
            server_default=sa.text("'[]'::jsonb")
        ))

    if 'allowed_customer_ids' not in existing_columns:
        op.add_column('users', sa.Column(
            'allowed_customer_ids',
            sa.dialects.postgresql.JSONB(),
            nullable=True,
            server_default=sa.text("'[]'::jsonb")
        ))
