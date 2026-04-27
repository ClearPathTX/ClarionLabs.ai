"""Add placement and primary_text columns to generated_media.

Revision ID: 134_placement_primary_text
Revises: 133_reclassify_dialer_outcomes
Create Date: 2026-04-23
"""

from alembic import op
import sqlalchemy as sa

revision = "134_placement_primary_text"
down_revision = "133_reclassify_dialer_outcomes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Check existing columns to make migration idempotent
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing = [c["name"] for c in inspector.get_columns("generated_media")]

    if "placement" not in existing:
        op.add_column("generated_media", sa.Column("placement", sa.String(50), nullable=True))

    if "primary_text" not in existing:
        op.add_column("generated_media", sa.Column("primary_text", sa.Text(), nullable=True))

    # Add composite index for filtering by placement within an org
    existing_indexes = [idx["name"] for idx in inspector.get_indexes("generated_media")]
    if "ix_generated_media_org_placement" not in existing_indexes:
        op.create_index(
            "ix_generated_media_org_placement",
            "generated_media",
            ["organization_id", "placement", "created_at"],
        )


def downgrade() -> None:
    op.drop_index("ix_generated_media_org_placement", table_name="generated_media")
    op.drop_column("generated_media", "primary_text")
    op.drop_column("generated_media", "placement")
