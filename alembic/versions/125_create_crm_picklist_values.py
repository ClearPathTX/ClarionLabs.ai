"""Create crm_picklist_values table for org-configurable CRM dropdowns.

Revision ID: 125_crm_picklist_values
Revises: 124_source_ad_id
Create Date: 2026-04-20
"""

from alembic import op
import sqlalchemy as sa

revision = '125_crm_picklist_values'
down_revision = '124_source_ad_id'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Idempotent: skip if table already exists
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    if "crm_picklist_values" not in existing_tables:
        op.create_table(
            "crm_picklist_values",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False),
            sa.Column("picklist_name", sa.String(50), nullable=False),
            sa.Column("value", sa.String(100), nullable=False),
            sa.Column("label", sa.String(255), nullable=False),
            sa.Column("display_order", sa.Integer, default=0, nullable=False),
            sa.Column("color", sa.String(100), nullable=True),
            sa.Column("is_default", sa.Boolean, default=False, nullable=False),
            sa.Column("is_active", sa.Boolean, default=True, nullable=False),
            sa.Column("is_system", sa.Boolean, default=False, nullable=False),
            sa.Column("metadata_json", sa.JSON, nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.text("now()")),
            sa.Column("updated_at", sa.DateTime, nullable=True),
        )

        op.create_unique_constraint(
            "uq_picklist_org_name_value",
            "crm_picklist_values",
            ["organization_id", "picklist_name", "value"],
        )
        op.create_index(
            "ix_picklist_org_name",
            "crm_picklist_values",
            ["organization_id", "picklist_name"],
        )
        op.create_index(
            "ix_picklist_org_name_active",
            "crm_picklist_values",
            ["organization_id", "picklist_name", "is_active"],
        )


def downgrade() -> None:
    op.drop_table("crm_picklist_values")
