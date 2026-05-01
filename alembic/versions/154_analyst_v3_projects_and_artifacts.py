"""Analyst V3: add projects, pinned_artifacts, conversations.project_id.

Revision ID: 154_analyst_v3
Revises: 153_add_user_theme_preference
Create Date: 2026-04-30
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '154_analyst_v3'
down_revision = '153_add_user_theme_preference'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    if "projects" not in existing_tables:
        op.create_table(
            "projects",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column(
                "organization_id",
                sa.String(36),
                sa.ForeignKey("organizations.id"),
                nullable=False,
                server_default='00000000-0000-4000-a000-000000000001',
            ),
            sa.Column(
                "user_id",
                sa.Integer,
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("color", sa.String(20), nullable=True),
            sa.Column("icon", sa.String(50), nullable=True),
            sa.Column("context_instructions", sa.Text, nullable=True),
            sa.Column("is_archived", sa.Boolean, nullable=False, server_default=sa.text("false")),
            sa.Column("sort_order", sa.Integer, nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.text("now()")),
            sa.Column("updated_at", sa.DateTime, nullable=True),
        )
        op.create_index("ix_projects_organization_id", "projects", ["organization_id"])
        op.create_index("ix_projects_user_id", "projects", ["user_id"])
        op.create_index("ix_projects_is_archived", "projects", ["is_archived"])
        op.create_index("ix_projects_created_at", "projects", ["created_at"])
        op.create_index(
            "ix_project_org_user_archived",
            "projects",
            ["organization_id", "user_id", "is_archived"],
        )

    # Add project_id FK to conversations (idempotent)
    existing_conv_columns = {col["name"] for col in inspector.get_columns("conversations")}
    if "project_id" not in existing_conv_columns:
        op.add_column(
            "conversations",
            sa.Column("project_id", sa.Integer, nullable=True),
        )
        op.create_foreign_key(
            "fk_conversations_project_id",
            "conversations",
            "projects",
            ["project_id"],
            ["id"],
            ondelete="SET NULL",
        )
        op.create_index(
            "ix_conversations_project_id",
            "conversations",
            ["project_id"],
        )
        op.create_index(
            "ix_conversation_project_created",
            "conversations",
            ["project_id", "created_at"],
        )

    if "pinned_artifacts" not in existing_tables:
        op.create_table(
            "pinned_artifacts",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column(
                "organization_id",
                sa.String(36),
                sa.ForeignKey("organizations.id"),
                nullable=False,
                server_default='00000000-0000-4000-a000-000000000001',
            ),
            sa.Column(
                "project_id",
                sa.Integer,
                sa.ForeignKey("projects.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "source_message_id",
                sa.Integer,
                sa.ForeignKey("messages.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "source_conversation_id",
                sa.Integer,
                sa.ForeignKey("conversations.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("artifact_type", sa.String(30), nullable=False),
            sa.Column("title", sa.String(255), nullable=False),
            sa.Column("subtitle", sa.String(500), nullable=True),
            sa.Column("payload", JSONB, nullable=False),
            sa.Column("provenance", JSONB, nullable=True),
            sa.Column(
                "pinned_by_user_id",
                sa.Integer,
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.text("now()")),
            sa.Column("updated_at", sa.DateTime, nullable=True),
        )
        op.create_index(
            "ix_pinned_artifacts_organization_id",
            "pinned_artifacts",
            ["organization_id"],
        )
        op.create_index(
            "ix_pinned_artifacts_project_id",
            "pinned_artifacts",
            ["project_id"],
        )
        op.create_index(
            "ix_pinned_artifacts_created_at",
            "pinned_artifacts",
            ["created_at"],
        )
        op.create_index(
            "ix_pinned_artifact_project_type_created",
            "pinned_artifacts",
            ["project_id", "artifact_type", "created_at"],
        )


def downgrade() -> None:
    op.drop_table("pinned_artifacts")

    with op.batch_alter_table("conversations") as batch:
        batch.drop_index("ix_conversation_project_created")
        batch.drop_index("ix_conversations_project_id")
        batch.drop_constraint("fk_conversations_project_id", type_="foreignkey")
        batch.drop_column("project_id")

    op.drop_table("projects")
