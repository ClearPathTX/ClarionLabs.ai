"""Add secondary insurance columns to crm_enhancement

Revision ID: 123_secondary_insurance
Revises: 122_crm_list_views
Create Date: 2026-04-17
"""
from alembic import op
import sqlalchemy as sa

revision = "123_secondary_insurance"
down_revision = "122_crm_list_views"
branch_labels = None
depends_on = None


def upgrade():
    # Secondary insurance fields — mirrors primary insurance columns
    columns = [
        sa.Column("sec_insurance_provider", sa.String(255), nullable=True),
        sa.Column("sec_subscriber_name", sa.String(255), nullable=True),
        sa.Column("sec_member_id", sa.String(100), nullable=True),
        sa.Column("sec_group_number", sa.String(100), nullable=True),
        sa.Column("sec_subscriber_employer", sa.String(255), nullable=True),
        sa.Column("sec_subscriber_dob", sa.String(20), nullable=True),
        sa.Column("sec_plan_type", sa.String(100), nullable=True),
        sa.Column("sec_provider_phone", sa.String(50), nullable=True),
    ]

    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing = [c["name"] for c in inspector.get_columns("crm_enhancement")]

    for col in columns:
        if col.name not in existing:
            op.add_column("crm_enhancement", col)


def downgrade():
    for col_name in [
        "sec_insurance_provider", "sec_subscriber_name", "sec_member_id",
        "sec_group_number", "sec_subscriber_employer", "sec_subscriber_dob",
        "sec_plan_type", "sec_provider_phone",
    ]:
        op.drop_column("crm_enhancement", col_name)
