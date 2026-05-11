"""Add crm_email_templates table for per-org, per-facility email templates.

Revision ID: 175_crm_email_templates
Revises: 174_vob_6_stage_status_migration

Stores welcome letters, admin alerts, and referral notification templates.
Each org can have facility-specific overrides (facility_name NULL = org default).
"""

from alembic import op
import sqlalchemy as sa

revision = "175_crm_email_templates"
down_revision = "174_vob_6_stage_status_migration"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    if "crm_email_templates" not in existing_tables:
        op.create_table(
            "crm_email_templates",
            sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False, index=True),
            sa.Column("template_type", sa.String(50), nullable=False),  # welcome_letter, admin_alert, refer_out
            sa.Column("facility_name", sa.String(255), nullable=True),  # NULL = org default
            sa.Column("subject", sa.String(500), nullable=False),
            sa.Column("body_html", sa.Text, nullable=False),
            sa.Column("is_active", sa.Boolean, default=True, nullable=False),
            sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, onupdate=sa.func.now()),
        )


def downgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if "crm_email_templates" in inspector.get_table_names():
        op.drop_table("crm_email_templates")
