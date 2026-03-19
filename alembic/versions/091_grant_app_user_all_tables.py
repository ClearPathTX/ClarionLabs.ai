"""Grant app_user permissions on all tables after PII encryption changes.

PII migrations 085-090 altered columns and added indexes on multiple tables.
After DDL changes, the app_user role (used by RLS) can lose permissions.
This migration does a blanket GRANT + ALTER DEFAULT PRIVILEGES so that
app_user has SELECT/INSERT/UPDATE/DELETE on every table, including any
created in the future.

Revision ID: 091_grant_app_user_all_tables
Revises: 090_add_cpts_pii_hash_indexes
Create Date: 2026-03-19
"""

from alembic import op
import sqlalchemy as sa

revision = '091_grant_app_user_all_tables'
down_revision = '090_add_cpts_pii_hash_indexes'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    conn.execute(sa.text(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_user"
    ))
    conn.execute(sa.text(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_user"
    ))


def downgrade():
    # Revoking blanket permissions is destructive and would break the app.
    # This is a no-op downgrade — permissions are left in place.
    pass
