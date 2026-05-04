"""Add Phase 4 Track A thread-memory columns to messages.

Revision ID: 159_phase4_track_a_thread_memory
Revises: 158_phase1_message_trust_metadata

Phase 4 ("Memory & Context") Track A adds three nullable columns to the
messages table so the analyst can persist:

  - embedding              vector(1536, OpenAI text-embedding-3-small)
                           One per Q-A pair (embedded as
                           [user_message + "\\n\\n" + assistant_summary])
                           so semantic search across project threads works
                           without per-message vectors. Backed by an HNSW
                           index for fast cosine-similarity recall.
  - summary                ~1-sentence Haiku-generated distillation of the
                           assistant turn. Used as the "fallback" content
                           when the conversation token-budget assembler
                           replaces older messages with their summary.
  - summary_generated_at   Timestamp the summary was produced. NULL until
                           the thread_memory_tasks worker fires.

All three columns are nullable so the migration is risk-free for existing
rows. CPTS Backend shares this database, so the migration uses raw
``ADD COLUMN IF NOT EXISTS`` SQL plus an idempotent
``CREATE INDEX CONCURRENTLY IF NOT EXISTS`` for the HNSW index. Concurrent
index creation runs OUTSIDE a transaction, so the migration uses
``op.execute`` with autocommit semantics.

The HNSW parameters (m=16, ef_construction=64) match those used by the
existing call_note_embedding HNSW index in migration
``028_add_hnsw_index_for_embeddings`` so the two stay calibrated together.
"""
from alembic import op


revision = '159_phase4_track_a_thread_memory'
down_revision = '158_phase1_message_trust_metadata'
branch_labels = None
depends_on = None


def upgrade():
    # Idempotent column additions — safe under CPTS replay scenarios.
    # These run inside the implicit transaction Alembic opens.
    op.execute(
        "ALTER TABLE messages "
        "ADD COLUMN IF NOT EXISTS embedding vector(1536)"
    )
    op.execute(
        "ALTER TABLE messages "
        "ADD COLUMN IF NOT EXISTS summary TEXT"
    )
    op.execute(
        "ALTER TABLE messages "
        "ADD COLUMN IF NOT EXISTS summary_generated_at TIMESTAMPTZ"
    )

    # HNSW index for fast cosine similarity search on the message
    # embeddings. CONCURRENTLY can't run inside a transaction, so we
    # commit out first (same pattern as migration 046). The partial
    # WHERE clause keeps the index sparse — only rows with embeddings
    # are tracked, which matters because most legacy rows will sit with
    # NULL until the backfill worker walks them.
    #
    # `m=16, ef_construction=64` matches the call_note_embedding HNSW
    # config (migration 028) so cosine recall behavior stays consistent
    # across the two embedding sources Clarion can search.
    op.execute("COMMIT")
    op.execute(
        "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_messages_embedding_hnsw "
        "ON messages USING hnsw (embedding vector_cosine_ops) "
        "WITH (m = 16, ef_construction = 64) "
        "WHERE embedding IS NOT NULL"
    )


def downgrade():
    # Index drop must also be non-transactional to match the upgrade path
    # for symmetry. We don't strictly need CONCURRENTLY here but it keeps
    # the production drop non-blocking.
    op.execute("COMMIT")
    op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_messages_embedding_hnsw")
    op.execute("ALTER TABLE messages DROP COLUMN IF EXISTS summary_generated_at")
    op.execute("ALTER TABLE messages DROP COLUMN IF EXISTS summary")
    op.execute("ALTER TABLE messages DROP COLUMN IF EXISTS embedding")
