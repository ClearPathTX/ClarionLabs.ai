"""Add ctm_agent_id override column to users table.

Allows reps whose CTM account email differs from their Clarion login to bypass
the email→CTM agent_id lookup in Live Call Coach. When set, this value is used
directly and the CTM Users API call is skipped entirely on WS connect.

Revision ID: 099_add_ctm_agent_id_to_users
Revises: 098_add_user_deletion_fields
Create Date: 2026-03-25
"""

from alembic import op
import sqlalchemy as sa

revision = "099_add_ctm_agent_id_to_users"
down_revision = "098_add_user_deletion_fields"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    existing = [row[0] for row in conn.execute(sa.text(
        "SELECT column_name FROM information_schema.columns WHERE table_name='users'"
    ))]
    if "ctm_agent_id" not in existing:
        op.add_column("users", sa.Column("ctm_agent_id", sa.String(64), nullable=True))


def downgrade():
    op.drop_column("users", "ctm_agent_id")
