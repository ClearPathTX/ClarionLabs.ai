"""Create user_preferences table for per-user, sync-across-devices settings.

Backs the GET/PATCH /preferences endpoints introduced in Phase 2 of the
settings refactor. One row per user; columns cover wired Phase-2 prefs
(locale, reduced_motion, default_date_range, auto_refresh, export_format)
plus schema-only Phase-3 fields (digest_frequency, quiet_hours,
muted_notification_types) that the Notifications work will consume.

Revision ID: 137_create_user_preferences
Revises: 136_uep_updated_at
Create Date: 2026-04-23
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '137_create_user_preferences'
down_revision = '136_uep_updated_at'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)

    if "user_preferences" in inspector.get_table_names():
        return

    op.create_table(
        "user_preferences",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(),
                  sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("organization_id", sa.String(length=36),
                  sa.ForeignKey("organizations.id"),
                  nullable=False,
                  server_default="00000000-0000-4000-a000-000000000001"),
        sa.Column("locale", sa.String(length=10), nullable=False,
                  server_default="en-US"),
        sa.Column("reduced_motion", sa.Boolean(), nullable=False,
                  server_default=sa.text("false")),
        sa.Column("default_date_range", sa.String(length=10), nullable=False,
                  server_default="30"),
        sa.Column("auto_refresh", sa.Boolean(), nullable=False,
                  server_default=sa.text("false")),
        sa.Column("export_format", sa.String(length=10), nullable=False,
                  server_default="csv"),
        sa.Column("digest_frequency", sa.String(length=10), nullable=False,
                  server_default="weekly"),
        sa.Column("quiet_hours", JSONB(), nullable=True),
        sa.Column("muted_notification_types", JSONB(), nullable=False,
                  server_default="[]"),
        sa.Column("created_at", sa.DateTime(), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(), nullable=False,
                  server_default=sa.text("now()")),
    )
    # Unique on user_id makes get-or-create race-safe and matches the
    # one-row-per-user invariant.
    op.create_index("ix_user_preferences_user_id", "user_preferences",
                    ["user_id"], unique=True)
    op.create_index("ix_user_preferences_organization_id", "user_preferences",
                    ["organization_id"])


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if "user_preferences" not in inspector.get_table_names():
        return
    op.drop_index("ix_user_preferences_organization_id",
                  table_name="user_preferences")
    op.drop_index("ix_user_preferences_user_id",
                  table_name="user_preferences")
    op.drop_table("user_preferences")
