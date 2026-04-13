"""Create crm_lead_notes table for CRM Activity Timeline and Chatter.

Revision ID: 109_crm_lead_notes
Revises: 108_ctm_perf_idx
"""

revision = "109_crm_lead_notes"
down_revision = "108_ctm_perf_idx"

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


def upgrade():
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = [t for t in inspector.get_table_names()]

    if "crm_lead_notes" not in existing_tables:
        op.create_table(
            "crm_lead_notes",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False, index=True),
            sa.Column("lead_id", sa.Integer, sa.ForeignKey("crm_enhancement.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True),
            sa.Column("content", sa.Text, nullable=False),
            sa.Column("note_type", sa.String(30), nullable=False, server_default="comment"),
            sa.Column("is_pinned", sa.Boolean, server_default="false"),
            sa.Column("parent_note_id", sa.String(36), sa.ForeignKey("crm_lead_notes.id", ondelete="CASCADE"), nullable=True),
            sa.Column("metadata_json", sa.JSON, nullable=True),
            sa.Column("created_at", sa.DateTime, server_default=sa.func.now(), nullable=False, index=True),
            sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
        )
        op.create_index("ix_crm_lead_notes_lead_created", "crm_lead_notes", ["lead_id", "created_at"])
        op.create_index("ix_crm_lead_notes_org_lead", "crm_lead_notes", ["organization_id", "lead_id"])


def downgrade():
    op.drop_index("ix_crm_lead_notes_org_lead", table_name="crm_lead_notes")
    op.drop_index("ix_crm_lead_notes_lead_created", table_name="crm_lead_notes")
    op.drop_table("crm_lead_notes")
