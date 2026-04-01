"""Add organization_lead_source_mappings and report_saved_views tables

Lead source mappings: maps SF lead_source picklist values to standard groups
(google_ads, meta_ads, other) or custom groups per org.

Report saved views: stores filter configurations per user/org/report type
for the synth report tabs.

Revision ID: 102_add_lead_source_mappings_and_saved_views
Revises: 101_add_stage_mappings_and_sf_completed
Create Date: 2026-03-27
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '102_add_lead_source_mappings_and_saved_views'
down_revision = '101_add_stage_mappings_and_sf_completed'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Get existing tables for idempotency checks
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    # --- organization_lead_source_mappings ---
    if "organization_lead_source_mappings" not in existing_tables:
        op.create_table(
            "organization_lead_source_mappings",
            sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("source_field_id", sa.Integer, sa.ForeignKey("organization_salesforce_fields.id", ondelete="CASCADE"), nullable=False),
            sa.Column("source_value", sa.String(255), nullable=False),
            sa.Column("group_name", sa.String(100), nullable=False),
            sa.Column("group_label", sa.String(255), nullable=False),
            sa.Column("is_default_group", sa.Boolean, default=False),
            sa.Column("display_order", sa.Integer, default=0),
            sa.Column("is_active", sa.Boolean, default=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        )
        op.create_unique_constraint(
            "uq_org_lead_source_mapping",
            "organization_lead_source_mappings",
            ["organization_id", "source_field_id", "source_value"],
        )
        op.create_index(
            "ix_org_lead_source_mappings_group",
            "organization_lead_source_mappings",
            ["organization_id", "group_name"],
        )
        op.create_index(
            "ix_org_lead_source_mappings_field",
            "organization_lead_source_mappings",
            ["source_field_id"],
        )

    # --- report_saved_views ---
    if "report_saved_views" not in existing_tables:
        op.create_table(
            "report_saved_views",
            sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("report_type", sa.String(50), nullable=False),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("filters", JSONB, nullable=False, server_default="{}"),
            sa.Column("is_default", sa.Boolean, default=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        )
        op.create_index(
            "ix_report_saved_views_user",
            "report_saved_views",
            ["organization_id", "user_id", "report_type"],
        )


def downgrade() -> None:
    op.drop_table("report_saved_views")
    op.drop_table("organization_lead_source_mappings")
