"""Add email verification fields to saas_users

Revision ID: 025_add_email_verification_fields
Revises: 024_add_lead_messages_table
Create Date: 2026-02-02

Adds email verification token fields to SaaSUser model for
implementing email verification flow.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '025_add_email_verification_fields'
down_revision = '024_add_lead_messages_table'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)

    # Check if saas_users table exists
    existing_tables = inspector.get_table_names()
    if 'saas_users' not in existing_tables:
        return

    # Check existing columns
    existing_columns = [col['name'] for col in inspector.get_columns('saas_users')]

    # Add email_verification_token column
    if 'email_verification_token' not in existing_columns:
        op.add_column(
            'saas_users',
            sa.Column('email_verification_token', sa.String(64), nullable=True)
        )
        # Add index for faster lookups
        op.create_index(
            'ix_saas_users_email_verification_token',
            'saas_users',
            ['email_verification_token']
        )

    # Add email_verification_token_expires column
    if 'email_verification_token_expires' not in existing_columns:
        op.add_column(
            'saas_users',
            sa.Column('email_verification_token_expires', sa.DateTime, nullable=True)
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)

    existing_tables = inspector.get_table_names()
    if 'saas_users' not in existing_tables:
        return

    existing_columns = [col['name'] for col in inspector.get_columns('saas_users')]

    # Remove index first
    try:
        op.drop_index('ix_saas_users_email_verification_token', table_name='saas_users')
    except Exception:
        pass  # Index may not exist

    # Remove columns
    if 'email_verification_token_expires' in existing_columns:
        op.drop_column('saas_users', 'email_verification_token_expires')

    if 'email_verification_token' in existing_columns:
        op.drop_column('saas_users', 'email_verification_token')
