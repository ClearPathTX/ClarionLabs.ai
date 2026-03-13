"""Add pgvector extension and embedding columns for RAG support

Revision ID: 027_add_pgvector_embeddings
Revises: 026_add_llm_token_usage
Create Date: 2026-02-05 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = '027_add_pgvector_embeddings'
down_revision = '026_add_llm_token_usage'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = inspector.get_table_names()

    # Enable pgvector extension
    op.execute('CREATE EXTENSION IF NOT EXISTS vector')

    # Only add columns if crm_enhancement table exists (it may be in marketing DB)
    if 'crm_enhancement' not in existing_tables:
        return

    existing_columns = {col['name'] for col in inspector.get_columns('crm_enhancement')}

    if 'call_note_embedding' not in existing_columns:
        op.add_column('crm_enhancement', sa.Column(
            'call_note_embedding',
            postgresql.JSON(),
            nullable=True
        ))
    if 'embedding_generated_at' not in existing_columns:
        op.add_column('crm_enhancement', sa.Column(
            'embedding_generated_at',
            sa.DateTime(),
            nullable=True
        ))
    if 'embedding_model' not in existing_columns:
        op.add_column('crm_enhancement', sa.Column(
            'embedding_model',
            sa.String(length=50),
            nullable=True,
            server_default='text-embedding-3-small'
        ))

    # Create indexes (use IF NOT EXISTS via raw SQL to be safe)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_crm_embedding_generated
        ON crm_enhancement USING btree (embedding_generated_at)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_crm_lead_created_at
        ON crm_enhancement USING btree (lead_created_at)
    """)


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
