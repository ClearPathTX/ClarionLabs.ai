"""Add crm_lead_id to organization_meta_leads for CRM prospect linking.

Revision ID: 165_meta_lead_crm_link
Revises: 164_chat_room_lead_id
"""

from alembic import op
import sqlalchemy as sa

revision = "165_meta_lead_crm_link"
down_revision = "164_chat_room_lead_id"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "organization_meta_leads" not in insp.get_table_names():
        return

    existing = {c["name"] for c in insp.get_columns("organization_meta_leads")}

    if "crm_lead_id" not in existing:
        op.add_column(
            "organization_meta_leads",
            sa.Column("crm_lead_id", sa.Integer(), nullable=True),
        )
        op.create_index(
            "ix_org_meta_leads_crm_lead_id",
            "organization_meta_leads",
            ["crm_lead_id"],
        )


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "organization_meta_leads" not in insp.get_table_names():
        return

    existing = {c["name"] for c in insp.get_columns("organization_meta_leads")}

    if "crm_lead_id" in existing:
        op.drop_index("ix_org_meta_leads_crm_lead_id", table_name="organization_meta_leads")
        op.drop_column("organization_meta_leads", "crm_lead_id")
