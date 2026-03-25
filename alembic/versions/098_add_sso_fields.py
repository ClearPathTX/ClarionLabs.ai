"""Add SSO/SAML fields to users and organizations.

Adds SSO identity columns to users table and sso_config JSONB to
organizations table for enterprise Single Sign-On support.

Revision ID: 098_add_sso_fields
Revises: 097_revert_power_dialer_facility_jsonb
Create Date: 2026-03-25
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '098_add_sso_fields'
down_revision = '097_revert_power_dialer_facility_jsonb'
branch_labels = None
depends_on = None


def _col_exists(conn, table, column):
    result = conn.execute(sa.text(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = :t AND column_name = :c"
    ), {"t": table, "c": column})
    return result.fetchone() is not None


def _index_exists(conn, index_name):
    result = conn.execute(sa.text(
        "SELECT 1 FROM pg_indexes WHERE indexname = :idx"
    ), {"idx": index_name})
    return result.fetchone() is not None


def upgrade() -> None:
    conn = op.get_bind()

    if conn.dialect.name != "postgresql":
        return

    # --- Users table: SSO identity columns ---
    if not _col_exists(conn, 'users', 'sso_provider'):
        op.add_column('users', sa.Column('sso_provider', sa.String(50), nullable=True))
        op.create_index('ix_users_sso_provider', 'users', ['sso_provider'])

    if not _col_exists(conn, 'users', 'sso_subject_id'):
        op.add_column('users', sa.Column('sso_subject_id', sa.String(255), nullable=True))

    if not _col_exists(conn, 'users', 'sso_linked_at'):
        op.add_column('users', sa.Column('sso_linked_at', sa.DateTime, nullable=True))

    # Partial unique index: prevent duplicate SSO identities
    if not _index_exists(conn, 'ix_user_sso_identity'):
        op.execute(sa.text(
            "CREATE UNIQUE INDEX ix_user_sso_identity "
            "ON users (sso_provider, sso_subject_id) "
            "WHERE sso_provider IS NOT NULL AND sso_subject_id IS NOT NULL"
        ))

    # --- Organizations table: SSO config JSONB ---
    if not _col_exists(conn, 'organizations', 'sso_config'):
        op.add_column('organizations', sa.Column(
            'sso_config',
            JSONB,
            nullable=True,
        ))

    # Grant app_user access to new columns (RLS)
    op.execute(sa.text("GRANT SELECT, INSERT, UPDATE ON users TO app_user"))
    op.execute(sa.text("GRANT SELECT, INSERT, UPDATE ON organizations TO app_user"))


def downgrade() -> None:
    conn = op.get_bind()

    if conn.dialect.name != "postgresql":
        return

    if _index_exists(conn, 'ix_user_sso_identity'):
        op.drop_index('ix_user_sso_identity', table_name='users')

    if _index_exists(conn, 'ix_users_sso_provider'):
        op.drop_index('ix_users_sso_provider', table_name='users')

    if _col_exists(conn, 'users', 'sso_linked_at'):
        op.drop_column('users', 'sso_linked_at')
    if _col_exists(conn, 'users', 'sso_subject_id'):
        op.drop_column('users', 'sso_subject_id')
    if _col_exists(conn, 'users', 'sso_provider'):
        op.drop_column('users', 'sso_provider')

    if _col_exists(conn, 'organizations', 'sso_config'):
        op.drop_column('organizations', 'sso_config')