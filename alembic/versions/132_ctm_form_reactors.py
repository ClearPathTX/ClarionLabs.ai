"""Create ctm_form_reactors table + add ctm_form_reactor_id FK on meta_lead_forms.

Revision ID: 132_ctm_form_reactors
Revises: 131_meta_lead_forms
Create Date: 2026-04-23
"""

from alembic import op
import sqlalchemy as sa

revision = '132_ctm_form_reactors'
down_revision = '131_meta_lead_forms'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    if "ctm_form_reactors" not in existing_tables:
        op.create_table(
            "ctm_form_reactors",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "organization_id",
                sa.String(36),
                sa.ForeignKey("organizations.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("ctm_reactor_id", sa.String(255), nullable=False),
            sa.Column("name", sa.String(500), nullable=True),
            sa.Column("tracking_source", sa.String(255), nullable=True),
            sa.Column("receiver_url", sa.Text, nullable=True),
            sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.text("true")),
            sa.Column("first_seen_at", sa.DateTime, nullable=False, server_default=sa.text("now()")),
            sa.Column("last_synced_at", sa.DateTime, nullable=False, server_default=sa.text("now()")),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.text("now()")),
            sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.text("now()")),
        )

        op.create_unique_constraint(
            "uq_ctm_form_reactor_org_id",
            "ctm_form_reactors",
            ["organization_id", "ctm_reactor_id"],
        )
        op.create_index(
            "ix_ctm_form_reactors_organization_id",
            "ctm_form_reactors",
            ["organization_id"],
        )
        op.create_index(
            "ix_ctm_form_reactors_org_active",
            "ctm_form_reactors",
            ["organization_id", "is_active"],
        )

    # Add FK column on meta_lead_forms (idempotent)
    mlf_columns = {c["name"] for c in inspector.get_columns("meta_lead_forms")}
    if "ctm_form_reactor_id" not in mlf_columns:
        op.add_column(
            "meta_lead_forms",
            sa.Column("ctm_form_reactor_id", sa.String(36), nullable=True),
        )
        op.create_foreign_key(
            "fk_meta_lead_forms_ctm_form_reactor",
            "meta_lead_forms",
            "ctm_form_reactors",
            ["ctm_form_reactor_id"],
            ["id"],
            ondelete="SET NULL",
        )
        op.create_index(
            "ix_meta_lead_forms_ctm_form_reactor_id",
            "meta_lead_forms",
            ["ctm_form_reactor_id"],
        )


def downgrade() -> None:
    op.drop_index("ix_meta_lead_forms_ctm_form_reactor_id", table_name="meta_lead_forms")
    op.drop_constraint("fk_meta_lead_forms_ctm_form_reactor", "meta_lead_forms", type_="foreignkey")
    op.drop_column("meta_lead_forms", "ctm_form_reactor_id")
    op.drop_table("ctm_form_reactors")
