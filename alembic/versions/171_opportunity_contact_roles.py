"""Opportunity contact roles — many-to-many between opportunities and contacts with relationship type.

Revision ID: 171_opportunity_contact_roles
Revises: 170_organization_grace_period

Creates the ``opportunity_contact_roles`` table so that contacts (mom, spouse,
friend, etc.) can be linked to opportunities with an explicit relationship label.
"""

from alembic import op
import sqlalchemy as sa

revision = "171_opportunity_contact_roles"
down_revision = "170_organization_grace_period"
branch_labels = None
depends_on = None


def upgrade():
    # Guard: skip if table already exists (idempotent)
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    if "opportunity_contact_roles" not in existing_tables:
        op.create_table(
            "opportunity_contact_roles",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False, index=True),
            sa.Column("opportunity_id", sa.String(36), nullable=False, index=True),
            sa.Column("contact_id", sa.String(36), sa.ForeignKey("crm_contacts.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("relationship_type", sa.String(50), nullable=False),
            sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("opportunity_id", "contact_id", name="uq_opp_contact_role"),
        )
        op.create_index("ix_opp_contact_roles_org", "opportunity_contact_roles", ["organization_id"])
        op.create_index("ix_opp_contact_roles_opp", "opportunity_contact_roles", ["opportunity_id"])


def downgrade():
    op.drop_index("ix_opp_contact_roles_opp", table_name="opportunity_contact_roles")
    op.drop_index("ix_opp_contact_roles_org", table_name="opportunity_contact_roles")
    op.drop_table("opportunity_contact_roles")
