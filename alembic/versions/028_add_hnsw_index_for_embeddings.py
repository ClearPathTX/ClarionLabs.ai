"""Add HNSW index for fast vector similarity search on call note embeddings."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision = '028_add_hnsw_index'
down_revision = '027_add_pgvector_embeddings'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """
    Upgrade: Add HNSW index for fast cosine similarity search.
    Also fixes column type from JSON to vector(1536) if needed.
    """
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = inspector.get_table_names()

    # crm_enhancement may be in a different database - skip if not present
    if 'crm_enhancement' not in existing_tables:
        return

    # First, check if column type needs fixing
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'crm_enhancement'
                AND column_name = 'call_note_embedding'
            ) THEN
                IF EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_name = 'crm_enhancement'
                    AND column_name = 'call_note_embedding'
                    AND data_type IN ('json', 'jsonb')
                ) THEN
                    ALTER TABLE crm_enhancement
                    ALTER COLUMN call_note_embedding
                    TYPE vector(1536)
                    USING call_note_embedding::text::vector;

                    RAISE NOTICE 'Column type fixed: JSON to Vector(1536)';
                END IF;
            END IF;
        END $$;
    """)

    op.execute("""
        CREATE INDEX IF NOT EXISTS call_note_embedding_hnsw_idx
        ON crm_enhancement
        USING hnsw (call_note_embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64);
    """)

    op.execute("""
        COMMENT ON INDEX call_note_embedding_hnsw_idx IS
        'HNSW index for fast cosine similarity search on call note embeddings.
         Provides ~1-2ms query time vs ~5-30s without index for 18000+ notes.';
    """)


def downgrade() -> None:
    """Downgrade: Remove HNSW index."""
    op.execute('DROP INDEX IF EXISTS call_note_embedding_hnsw_idx')
