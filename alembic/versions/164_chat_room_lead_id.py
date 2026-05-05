"""Add lead_id to chat_rooms for lead-scoped Internal Messenger.

Revision ID: 164_chat_room_lead_id
Revises: 163_crm_lead_followers
"""

from alembic import op
import sqlalchemy as sa

revision = "164_chat_room_lead_id"
down_revision = "163_crm_lead_followers"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing = {c["name"] for c in insp.get_columns("chat_rooms")}

    if "lead_id" not in existing:
        op.add_column("chat_rooms", sa.Column(
            "lead_id", sa.Integer(),
            sa.ForeignKey("crm_enhancement.id", ondelete="CASCADE"),
            nullable=True,
        ))
        op.create_index("ix_chat_rooms_lead_id", "chat_rooms", ["lead_id"])


def downgrade():
    op.drop_index("ix_chat_rooms_lead_id", table_name="chat_rooms")
    op.drop_column("chat_rooms", "lead_id")
