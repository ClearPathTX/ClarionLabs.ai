"""Add full-text search vector + GIN index to messages.

Revision ID: 157_add_message_search_index
Revises: 156_add_crm_import_jobs
Create Date: 2026-05-03

Adds a `search_vector` tsvector column to messages plus a trigger that keeps
it in sync with `content`, backfills existing rows, and creates a GIN index
for fast full-text search.

Postgres-only. The column is nullable and has no default so SQLite-based
unit tests are unaffected.
"""

from alembic import op
import sqlalchemy as sa

revision = '157_add_message_search_index'
down_revision = '156_add_crm_import_jobs'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)

    # 1. Add tsvector column (idempotent via inspector)
    existing_msg_columns = {col["name"] for col in inspector.get_columns("messages")}
    if "search_vector" not in existing_msg_columns:
        op.execute("ALTER TABLE messages ADD COLUMN IF NOT EXISTS search_vector tsvector")

    # 2. Create / replace the trigger function
    op.execute(
        """
        CREATE OR REPLACE FUNCTION messages_search_vector_update()
        RETURNS trigger AS $$
        BEGIN
            NEW.search_vector := to_tsvector('english', coalesce(NEW.content, ''));
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    # 3. Drop and recreate trigger so re-runs stay clean
    op.execute("DROP TRIGGER IF EXISTS messages_search_vector_trigger ON messages")
    op.execute(
        """
        CREATE TRIGGER messages_search_vector_trigger
        BEFORE INSERT OR UPDATE OF content ON messages
        FOR EACH ROW EXECUTE FUNCTION messages_search_vector_update()
        """
    )

    # 4. Backfill existing rows where the vector is still NULL
    op.execute(
        """
        UPDATE messages
           SET search_vector = to_tsvector('english', coalesce(content, ''))
         WHERE search_vector IS NULL
        """
    )

    # 5. GIN index for fast @@ matches
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_message_search_vector "
        "ON messages USING gin(search_vector)"
    )


def downgrade() -> None:
    # Drop in reverse order, all guarded for idempotency.
    op.execute("DROP INDEX IF EXISTS ix_message_search_vector")
    op.execute("DROP TRIGGER IF EXISTS messages_search_vector_trigger ON messages")
    op.execute("DROP FUNCTION IF EXISTS messages_search_vector_update()")

    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_msg_columns = {col["name"] for col in inspector.get_columns("messages")}
    if "search_vector" in existing_msg_columns:
        op.execute("ALTER TABLE messages DROP COLUMN IF EXISTS search_vector")
