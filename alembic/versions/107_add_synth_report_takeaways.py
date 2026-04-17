"""Add synth_report_takeaways table for AI-generated insights

Revision ID: 107_add_synth_report_takeaways
Revises: 106_campaign_mapping_many_to_many
Create Date: 2026-04-10
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "107_add_synth_report_takeaways"
down_revision = "106_campaign_mapping_many_to_many"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    existing_tables = set(sa.inspect(conn).get_table_names())

    if "synth_report_takeaways" not in existing_tables:
        op.create_table(
            "synth_report_takeaways",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("generated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
            sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
            sa.Column("report_type", sa.String(50), nullable=False, server_default="combined"),
            sa.Column("insights", JSONB, nullable=True),
            sa.Column("recommended_actions", JSONB, nullable=True),
            sa.Column("model_used", sa.String(100), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Index("ix_synth_takeaways_org_date", "organization_id", "generated_at"),
        )

        is_pg = conn.dialect.name == "postgresql"
        if is_pg:
            op.execute("ALTER TABLE synth_report_takeaways ENABLE ROW LEVEL SECURITY")
            op.execute("""
                CREATE POLICY org_isolation_synth_report_takeaways
                ON synth_report_takeaways
                USING (organization_id = current_setting('app.current_org_id', true))
            """)


def downgrade():
    conn = op.get_bind()
    is_pg = conn.dialect.name == "postgresql"
    if is_pg:
        op.execute("DROP POLICY IF EXISTS org_isolation_synth_report_takeaways ON synth_report_takeaways")
    op.drop_table("synth_report_takeaways")
