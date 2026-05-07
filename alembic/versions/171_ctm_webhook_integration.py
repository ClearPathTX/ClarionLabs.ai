"""Add CTM webhook integration tables (config, tracking numbers, routing rules).

Revision ID: 171_ctm_webhook_integration
Revises: 170_organization_grace_period

Originally numbered 166 and chained off `165_meta_lead_crm_link`, but that
collided with `166_adset_budget_columns` (also chained off 165) which led
the main chain through 167-170. Renumbered + re-pointed to slot after the
main chain so `alembic upgrade head` resolves to a single head. Tables
added here are independent of the grace-period column added in 170, so
the order swap is purely structural.
"""

from alembic import op
import sqlalchemy as sa

revision = "171_ctm_webhook_integration"
down_revision = "170_organization_grace_period"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    # ── ctm_webhook_config ──────────────────────────────────────────────
    if "ctm_webhook_config" not in existing_tables:
        op.create_table(
            "ctm_webhook_config",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False, unique=True),
            sa.Column("ctm_account_id", sa.String(64), nullable=False),
            sa.Column("signing_secret_encrypted", sa.Text(), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("last_webhook_at", sa.DateTime(), nullable=True),
            sa.Column("last_webhook_status", sa.String(32), nullable=True),
            sa.Column("last_error_message", sa.Text(), nullable=True),
            sa.Column("webhooks_received_today", sa.Integer(), nullable=False, server_default=sa.text("0")),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_ctm_webhook_config_org", "ctm_webhook_config", ["organization_id"])
        op.create_index("ix_ctm_webhook_config_account", "ctm_webhook_config", ["ctm_account_id"])

    # ── ctm_tracking_number_mapping ─────────────────────────────────────
    if "ctm_tracking_number_mapping" not in existing_tables:
        op.create_table(
            "ctm_tracking_number_mapping",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False),
            sa.Column("ctm_tracking_number_id", sa.String(64), nullable=False),
            sa.Column("phone_number", sa.String(20), nullable=False),
            sa.Column("source_label", sa.String(128), nullable=False),
            sa.Column("campaign_label", sa.String(128), nullable=True),
            sa.Column("facility_id", sa.String(36), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("organization_id", "ctm_tracking_number_id", name="uq_ctm_tracking_org_number"),
        )
        op.create_index("ix_ctm_tracking_org", "ctm_tracking_number_mapping", ["organization_id"])

    # ── ctm_lead_routing_rule ───────────────────────────────────────────
    if "ctm_lead_routing_rule" not in existing_tables:
        op.create_table(
            "ctm_lead_routing_rule",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False),
            sa.Column("priority", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(128), nullable=False),
            sa.Column("match_type", sa.String(32), nullable=False),
            sa.Column("match_value", sa.String(255), nullable=True),
            sa.Column("assignment_type", sa.String(32), nullable=False),
            sa.Column("assignment_target", sa.String(128), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_ctm_routing_org", "ctm_lead_routing_rule", ["organization_id"])


def downgrade() -> None:
    op.drop_table("ctm_lead_routing_rule")
    op.drop_table("ctm_tracking_number_mapping")
    op.drop_table("ctm_webhook_config")
