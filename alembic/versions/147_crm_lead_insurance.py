"""Add crm_lead_insurance table for lead insurance sub-records.

Revision ID: 147_crm_lead_insurance
Revises: 146_crm_workflow_rules
"""

from alembic import op
import sqlalchemy as sa

revision = "147_crm_lead_insurance"
down_revision = "146_crm_workflow_rules"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    existing = [r[0] for r in conn.execute(sa.text(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
    ))]
    if "crm_lead_insurance" in existing:
        return

    op.create_table(
        "crm_lead_insurance",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False, index=True),
        sa.Column("lead_id", sa.Integer, nullable=False, index=True),
        sa.Column("rank", sa.Integer, nullable=False, server_default="1"),
        sa.Column("insurance_provider", sa.String(255)),
        sa.Column("policy_number", sa.String(100)),
        sa.Column("group_number", sa.String(100)),
        sa.Column("subscriber_name", sa.String(255)),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime, server_default=sa.func.now(), onupdate=sa.func.now()),
    )


def downgrade():
    op.drop_table("crm_lead_insurance")
