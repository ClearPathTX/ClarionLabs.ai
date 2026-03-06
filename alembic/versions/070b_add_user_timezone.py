"""Add timezone column to users table

Revision ID: 070_add_user_timezone
Revises: 068_add_invitations_and_usage_tables
Create Date: 2026-03-05
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "070_add_user_timezone"
down_revision = "070_backfill_google_ads_customer_accounts_org_id"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    columns = [c["name"] for c in inspector.get_columns("users")]
    if "timezone" not in columns:
        op.add_column(
            "users",
            sa.Column(
                "timezone",
                sa.String(50),
                nullable=False,
                server_default="America/New_York",
            ),
        )


def downgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    columns = [c["name"] for c in inspector.get_columns("users")]
    if "timezone" in columns:
        op.drop_column("users", "timezone")
