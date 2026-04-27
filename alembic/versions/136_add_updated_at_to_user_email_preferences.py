"""Add updated_at to user_email_preferences (schema drift fix).

The SQLAlchemy model has declared this column since the initial commit
(2025-12-30) but no migration ever added it to the database. The column
was dormant until the GDPR export endpoint started selecting it via
SELECT *, which crashed with UndefinedColumn on every call. Surfaced by
the new "Export my data" button in the user settings page.

Revision ID: 136_uep_updated_at
Revises: 135_add_organization_user_groups
Create Date: 2026-04-23
"""

from alembic import op
import sqlalchemy as sa

revision = '136_uep_updated_at'
down_revision = '135_add_organization_user_groups'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)

    if "user_email_preferences" not in inspector.get_table_names():
        return

    existing_columns = {col["name"] for col in inspector.get_columns("user_email_preferences")}
    if "updated_at" in existing_columns:
        return

    # Backfill to created_at so existing rows have a sensible value, then
    # drop the server_default so the ORM controls subsequent writes via
    # default=datetime.utcnow / onupdate=datetime.utcnow on the model.
    op.add_column(
        "user_email_preferences",
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=True,
        ),
    )
    op.execute(
        "UPDATE user_email_preferences SET updated_at = created_at WHERE updated_at IS NULL"
    )
    op.alter_column("user_email_preferences", "updated_at", server_default=None)


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if "user_email_preferences" not in inspector.get_table_names():
        return
    existing_columns = {col["name"] for col in inspector.get_columns("user_email_preferences")}
    if "updated_at" not in existing_columns:
        return
    op.drop_column("user_email_preferences", "updated_at")
