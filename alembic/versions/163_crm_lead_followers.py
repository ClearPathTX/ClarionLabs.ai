"""Create crm_lead_followers table for follow/subscribe feature.

Users can follow leads to receive notifications when the lead is updated.

Revision ID: 163_crm_lead_followers
Revises: 162_crm_travel_hfa_fields
"""

from alembic import op
import sqlalchemy as sa

revision = "163_crm_lead_followers"
down_revision = "162_crm_travel_hfa_fields"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing_tables = insp.get_table_names()

    if "crm_lead_followers" not in existing_tables:
        op.create_table(
            "crm_lead_followers",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False),
            sa.Column("lead_id", sa.Integer(), sa.ForeignKey("crm_enhancement.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        )
        op.create_unique_constraint("uq_crm_follower_lead_user", "crm_lead_followers", ["lead_id", "user_id"])
        op.create_index("ix_crm_followers_lead", "crm_lead_followers", ["lead_id"])
        op.create_index("ix_crm_followers_user", "crm_lead_followers", ["user_id"])
        op.create_index("ix_crm_followers_org", "crm_lead_followers", ["organization_id"])


def downgrade():
    op.drop_table("crm_lead_followers")
