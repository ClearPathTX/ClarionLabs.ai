"""Create meta_lead_forms table for per-form CTM forwarding config.

Revision ID: 131_meta_lead_forms
Revises: 130_crm_picklist_values
Create Date: 2026-04-23
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '131_meta_lead_forms'
down_revision = '130_crm_picklist_values'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    if "meta_lead_forms" not in existing_tables:
        op.create_table(
            "meta_lead_forms",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "organization_id",
                sa.String(36),
                sa.ForeignKey("organizations.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "page_id_ref",
                sa.String(36),
                sa.ForeignKey("organization_meta_pages.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("page_id", sa.String(50), nullable=True),
            sa.Column("form_id", sa.String(50), nullable=False),
            sa.Column("form_name", sa.String(500), nullable=True),
            sa.Column("first_seen_at", sa.DateTime, nullable=False, server_default=sa.text("now()")),
            sa.Column("last_seen_at", sa.DateTime, nullable=False, server_default=sa.text("now()")),
            sa.Column("ctm_receiver_url", sa.Text, nullable=True),
            sa.Column("forwarding_enabled", sa.Boolean, nullable=False, server_default=sa.text("false")),
            sa.Column("last_forwarded_at", sa.DateTime, nullable=True),
            sa.Column("last_forward_error", sa.Text, nullable=True),
            sa.Column("last_forward_status_code", sa.Integer, nullable=True),
            sa.Column("forward_error_count", sa.Integer, nullable=False, server_default=sa.text("0")),
            sa.Column("linked_ads", JSONB, nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.text("now()")),
            sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.text("now()")),
        )

        op.create_unique_constraint(
            "uq_meta_lead_form_org_form",
            "meta_lead_forms",
            ["organization_id", "form_id"],
        )
        op.create_index(
            "ix_meta_lead_forms_organization_id",
            "meta_lead_forms",
            ["organization_id"],
        )
        op.create_index(
            "ix_meta_lead_forms_page_id_ref",
            "meta_lead_forms",
            ["page_id_ref"],
        )
        op.create_index(
            "ix_meta_lead_forms_page_id",
            "meta_lead_forms",
            ["page_id"],
        )
        op.create_index(
            "ix_meta_lead_forms_form_id",
            "meta_lead_forms",
            ["form_id"],
        )
        op.create_index(
            "ix_meta_lead_forms_org_enabled",
            "meta_lead_forms",
            ["organization_id", "forwarding_enabled"],
        )


def downgrade() -> None:
    op.drop_table("meta_lead_forms")
