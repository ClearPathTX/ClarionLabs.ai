"""Add SaaS user columns to users table

Revision ID: 050_add_saas_user_columns
Revises: 049_add_ga4_accounts_table
Create Date: 2026-02-18

Adds columns needed by CPTS SaaS auth and user management:
- internal_user flag
- subscription tracking (tier, status, trial dates)
- password reset tokens
- refresh token hash
- account lockout fields
Also sets internal_user=true and default_organization_id for
existing ClearPath internal users.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import text

revision = '050_add_saas_user_columns'
down_revision = '049_add_ga4_accounts_table'
branch_labels = None
depends_on = None

# Columns to add: (name, type, nullable, server_default)
COLUMNS = [
    ('timezone', sa.String(50), False, "'America/New_York'"),
    ('facility_name', sa.String(200), True, None),
    ('facility_npi', sa.String(20), True, None),
    ('facility_taxonomy', sa.String(20), True, None),
    ('facility_address', sa.Text(), True, None),
    ('facility_phone', sa.String(20), True, None),
    ('facility_tax_id', sa.String(20), True, None),
    ('facility_service_codes', sa.Text(), True, None),
    ('internal_user', sa.Boolean(), False, 'false'),
    ('subscription_tier', sa.String(50), False, "'free'"),
    ('subscription_status', sa.String(20), False, "'trialing'"),
    ('trial_ends_at', sa.DateTime(timezone=True), True, None),
    ('subscription_started_at', sa.DateTime(timezone=True), True, None),
    ('password_reset_token', sa.String(255), True, None),
    ('password_reset_expires', sa.DateTime(timezone=True), True, None),
    ('refresh_token_hash', sa.String(64), True, None),
    ('failed_login_attempts', sa.Integer(), False, '0'),
    ('last_failed_login_at', sa.DateTime(timezone=True), True, None),
    ('account_locked_until', sa.DateTime(timezone=True), True, None),
]


def upgrade() -> None:
    conn = op.get_bind()

    # Get existing columns
    result = conn.execute(text(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'users'"
    ))
    existing = {row[0] for row in result}

    # Add missing columns
    for col_name, col_type, nullable, default in COLUMNS:
        if col_name not in existing:
            op.add_column('users', sa.Column(
                col_name, col_type, nullable=nullable,
                server_default=default
            ))

    # Data migration: mark all internal users
    conn.execute(text(
        "UPDATE users SET internal_user = true "
        "WHERE user_type = 'internal' AND internal_user = false"
    ))

    # Set default_organization_id for ClearPath internal users (only if column + table exist)
    col_check = conn.execute(text(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'users' AND column_name = 'default_organization_id'"
    ))
    tbl_check = conn.execute(text(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_name = 'organization_members'"
    ))
    if col_check.fetchone() and tbl_check.fetchone():
        conn.execute(text(
            "UPDATE users SET default_organization_id = '00000000-0000-4000-a000-000000000001' "
            "WHERE user_type = 'internal' AND default_organization_id IS NULL "
            "AND id IN ("
            "  SELECT user_id FROM organization_members "
            "  WHERE organization_id = '00000000-0000-4000-a000-000000000001' "
            "  AND status = 'active'"
            ")"
        ))

    # Set subscription fields for existing SaaS users
    conn.execute(text(
        "UPDATE users SET subscription_tier = 'free', "
        "subscription_status = 'active' "
        "WHERE user_type = 'saas' AND subscription_status = 'trialing'"
    ))


def downgrade() -> None:
    for col_name, _, _, _ in reversed(COLUMNS):
        op.drop_column('users', col_name)
