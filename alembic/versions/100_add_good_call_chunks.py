"""add good_call_chunks table for RAG live coaching

Revision ID: 100_add_good_call_chunks
Revises: 099_add_ctm_agent_id_to_users
Create Date: 2026-03-26
"""
from alembic import op
import sqlalchemy as sa

revision = "100_add_good_call_chunks"
down_revision = "099_add_ctm_agent_id_to_users"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    existing = sa.inspect(conn).get_table_names()
    if "good_call_chunks" in existing:
        return

    # Ensure pgvector extension is available
    conn.execute(sa.text("CREATE EXTENSION IF NOT EXISTS vector"))

    op.create_table(
        "good_call_chunks",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("ctm_call_id", sa.String(50), nullable=False),
        sa.Column("call_date", sa.String(50), nullable=True),
        sa.Column("agent_name", sa.String(100), nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("outcome", sa.String(200), nullable=True),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("total_chunks", sa.Integer(), nullable=False),
        sa.Column("call_stage", sa.String(50), nullable=True),
        sa.Column("chunk_text", sa.Text(), nullable=False),
        sa.Column("embedding", sa.Text(), nullable=True),  # stored as vector via pgvector
        sa.Column("embedded_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    # Use pgvector native column type via raw SQL (alembic doesn't know about vector)
    conn.execute(sa.text("ALTER TABLE good_call_chunks ALTER COLUMN embedding TYPE vector(1536) USING NULL::vector(1536)"))

    op.create_index("ix_good_call_chunks_call_id", "good_call_chunks", ["ctm_call_id"])
    op.create_index("ix_good_call_chunks_outcome", "good_call_chunks", ["outcome"])
    op.create_index("ix_good_call_chunks_stage", "good_call_chunks", ["call_stage"])

    # HNSW index for fast cosine similarity search
    conn.execute(sa.text(
        "CREATE INDEX ix_good_call_chunks_embedding_hnsw "
        "ON good_call_chunks USING hnsw (embedding vector_cosine_ops)"
    ))


def downgrade():
    op.drop_table("good_call_chunks")
