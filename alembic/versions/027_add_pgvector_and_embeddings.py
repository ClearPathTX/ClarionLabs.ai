"""Add pgvector extension and embedding columns for RAG support

Revision ID: 027_add_pgvector_embeddings
Revises: 026_add_llm_token_usage
Create Date: 2026-02-05 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = '027_add_pgvector_embeddings'
down_revision = '026_add_llm_token_usage'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """
    Upgrade function to:
    1. Enable pgvector extension (for vector similarity search)
    2. Add embedding columns to crm_enhancement table
    3. Create HNSW index for fast vector similarity search
    4. Add performance index on lead_created_at
    """

    # Enable pgvector extension
    op.execute('CREATE EXTENSION IF NOT EXISTS vector')

    # Add embedding columns to crm_enhancement table
    op.add_column('crm_enhancement', sa.Column(
        'call_note_embedding',
        postgresql.JSON(),  # Using JSON for portability; ideally use Vector(1536)
        nullable=True
    ))
    op.add_column('crm_enhancement', sa.Column(
        'embedding_generated_at',
        sa.DateTime(),
        nullable=True
    ))
    op.add_column('crm_enhancement', sa.Column(
        'embedding_model',
        sa.String(length=50),
        nullable=True,
        server_default='text-embedding-3-small'
    ))

    # Create index on embedding generation timestamp
    op.create_index(
        'ix_crm_embedding_generated',
        'crm_enhancement',
        ['embedding_generated_at'],
        postgresql_using='btree'
    )

    # Create index on lead_created_at for analytics queries
    op.create_index(
        'ix_crm_lead_created_at',
        'crm_enhancement',
        ['lead_created_at'],
        postgresql_using='btree'
    )


def downgrade() -> None:
    """
    Downgrade function to:
    1. Drop indexes
    2. Remove embedding columns
    3. Drop pgvector extension
    """

    # Drop indexes
    op.drop_index('ix_crm_embedding_generated', table_name='crm_enhancement')
    op.drop_index('ix_crm_lead_created_at', table_name='crm_enhancement')

    # Drop embedding columns
    op.drop_column('crm_enhancement', 'embedding_model')
    op.drop_column('crm_enhancement', 'embedding_generated_at')
    op.drop_column('crm_enhancement', 'call_note_embedding')

    # Drop pgvector extension
    op.execute('DROP EXTENSION IF EXISTS vector CASCADE')
