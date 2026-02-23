"""Add sf_status_override column to power_dialer_leads

Revision ID: 053_add_sf_status_override_to_dialer_leads
Revises: 052_add_oauth_connection_id_to_accounts
Create Date: 2026-02-20

Stores the raw Salesforce lead status value synced via webhook.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "053_add_sf_status_override_to_dialer_leads"
down_revision = "052_add_oauth_connection_id_to_accounts"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = inspect(conn)

    existing_tables = inspector.get_table_names()
    if "power_dialer_leads" not in existing_tables:
        return

    existing_cols = [c["name"] for c in inspector.get_columns("power_dialer_leads")]
    if "sf_status_override" not in existing_cols:
        op.add_column(
            "power_dialer_leads",
            sa.Column("sf_status_override", sa.String(100), nullable=True),
        )


def downgrade():
    op.drop_column("power_dialer_leads", "sf_status_override")
