"""Merge all heads and add security tables

Revision ID: 031_merge_heads_and_add_security
Revises: 021_add_saas_onboarding_tables, 025_add_email_verification_fields, 026_add_rep_ctm_queue_number, 028_add_salesforce_sync_attempted_at, 030_add_rep_analytics_tracking
Create Date: 2026-02-06

Merges all 5 migration heads into a single chain.
Also adds:
- tokens_invalidated_at column to users table (for JWT revocation on password change)
- revoked_tokens table (for explicit token revocation / logout)
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '031_merge_heads_and_add_security'
down_revision = (
    '021_add_saas_onboarding_tables',
    '025_add_email_verification_fields',
    '026_add_rep_ctm_queue_number',
    '028_add_salesforce_sync_attempted_at',
    '030_add_rep_analytics_tracking',
)
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = inspector.get_table_names()

    # --- Add tokens_invalidated_at to users table ---
    if 'users' in existing_tables:
        existing_columns = [col['name'] for col in inspector.get_columns('users')]
        if 'tokens_invalidated_at' not in existing_columns:
            op.add_column(
                'users',
                sa.Column('tokens_invalidated_at', sa.DateTime, nullable=True)
            )

    # --- Create revoked_tokens table ---
    if 'revoked_tokens' not in existing_tables:
        op.create_table(
            'revoked_tokens',
            sa.Column('id', sa.Integer, primary_key=True, index=True),
            sa.Column('jti', sa.String(36), unique=True, nullable=False),
            sa.Column('user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
            sa.Column('revoked_at', sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column('expires_at', sa.DateTime, nullable=False),
            sa.Column('reason', sa.String(50), nullable=True),
        )
        op.create_index('ix_revoked_token_jti', 'revoked_tokens', ['jti'])
        op.create_index('ix_revoked_token_expires', 'revoked_tokens', ['expires_at'])
        op.create_index('ix_revoked_token_user_id', 'revoked_tokens', ['user_id'])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = inspector.get_table_names()

    # Drop revoked_tokens table
    if 'revoked_tokens' in existing_tables:
        op.drop_index('ix_revoked_token_user_id', table_name='revoked_tokens')
        op.drop_index('ix_revoked_token_expires', table_name='revoked_tokens')
        op.drop_index('ix_revoked_token_jti', table_name='revoked_tokens')
        op.drop_table('revoked_tokens')

    # Remove tokens_invalidated_at from users
    if 'users' in existing_tables:
        existing_columns = [col['name'] for col in inspector.get_columns('users')]
        if 'tokens_invalidated_at' in existing_columns:
            op.drop_column('users', 'tokens_invalidated_at')
