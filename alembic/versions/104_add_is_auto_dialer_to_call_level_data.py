"""Add is_auto_dialer flag to call_level_data

Revision ID: 104_add_is_auto_dialer
Revises: 103_add_ctm_source_keyword
Create Date: 2026-04-02

Adds is_auto_dialer boolean so CTM dashboard can exclude dialer-generated records
and show only real marketing calls when scoped to a SaaS org.
"""
from alembic import op
import sqlalchemy as sa

revision = "104_add_is_auto_dialer"
down_revision = "103_add_ctm_source_keyword"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "call_level_data",
        sa.Column("is_auto_dialer", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.create_index("ix_call_is_auto_dialer", "call_level_data", ["organization_id", "is_auto_dialer"])


def downgrade():
    op.drop_index("ix_call_is_auto_dialer", table_name="call_level_data")
    op.drop_column("call_level_data", "is_auto_dialer")
