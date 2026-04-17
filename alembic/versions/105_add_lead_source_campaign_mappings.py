"""Add lead source → campaign mapping table

Revision ID: 105_add_lead_source_campaign_mappings
Revises: 104_add_stage_transitions
Create Date: 2026-04-09

Maps individual SF lead_source values to specific Google Ads or Meta Ads
campaign IDs, enabling spend/performance attribution in the synth report.
"""
from alembic import op
import sqlalchemy as sa

# revision identifiers
revision = "105_add_lead_source_campaign_mappings"
down_revision = "104_add_stage_transitions"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    existing_tables = set(sa.inspect(conn).get_table_names())

    if "organization_lead_source_campaign_mappings" not in existing_tables:
        op.create_table(
            "organization_lead_source_campaign_mappings",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("source_value", sa.String(255), nullable=False),
            sa.Column("platform", sa.String(50), nullable=False),
            sa.Column("campaign_id", sa.String(100), nullable=False),
            sa.Column("campaign_name", sa.String(500), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.UniqueConstraint("organization_id", "source_value", name="uq_org_lead_source_campaign_mapping"),
            sa.Index("ix_org_ls_campaign_mappings_org", "organization_id"),
        )

        # Enable RLS (same pattern as other org-scoped tables)
        is_pg = conn.dialect.name == "postgresql"
        if is_pg:
            op.execute("ALTER TABLE organization_lead_source_campaign_mappings ENABLE ROW LEVEL SECURITY")
            op.execute("""
                CREATE POLICY org_isolation_lead_source_campaign_mappings
                ON organization_lead_source_campaign_mappings
                USING (organization_id = current_setting('app.current_org_id', true))
            """)


def downgrade():
    conn = op.get_bind()
    is_pg = conn.dialect.name == "postgresql"
    if is_pg:
        op.execute("DROP POLICY IF EXISTS org_isolation_lead_source_campaign_mappings ON organization_lead_source_campaign_mappings")
    op.drop_table("organization_lead_source_campaign_mappings")
