"""Create base tables for local development

Revision ID: 000_create_base_tables
Revises:
Create Date: 2025-01-29

This migration creates the foundational tables needed before other migrations.
For production, these tables already exist. For local dev, we create them fresh.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, ARRAY, UUID


# revision identifiers, used by Alembic.
revision = '000_create_base_tables'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """
    Create base tables for the application.
    These tables exist in production but need to be created for local dev.
    """
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    # Create conversations table if it doesn't exist
    if 'conversations' not in existing_tables:
        op.create_table(
            'conversations',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('user_id', sa.String(100), nullable=True),  # Will be converted to FK in migration 001
            sa.Column('title', sa.String(500), nullable=True),
            sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
            sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
            sa.Column('is_archived', sa.Boolean(), server_default='false', nullable=True),
            sa.PrimaryKeyConstraint('id')
        )
        op.create_index('ix_conversations_id', 'conversations', ['id'])
        op.create_index('ix_conversations_user_id', 'conversations', ['user_id'])
        op.create_index('ix_conversations_created_at', 'conversations', ['created_at'])

    # Create messages table if it doesn't exist
    if 'messages' not in existing_tables:
        op.create_table(
            'messages',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('conversation_id', sa.Integer(), nullable=False),
            sa.Column('role', sa.String(50), nullable=False),  # 'user' or 'assistant'
            sa.Column('content', sa.Text(), nullable=False),
            sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
            sa.Column('metadata', JSONB(), nullable=True),
            sa.PrimaryKeyConstraint('id'),
            sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], ondelete='CASCADE')
        )
        op.create_index('ix_messages_id', 'messages', ['id'])
        op.create_index('ix_messages_conversation_id', 'messages', ['conversation_id'])

    # Create crm_enhancement table if it doesn't exist
    if 'crm_enhancement' not in existing_tables:
        op.create_table(
            'crm_enhancement',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('lead_id', sa.String(), nullable=True),
            sa.Column('gclid', sa.String(), nullable=True),
            sa.Column('campaign_id', sa.BigInteger(), nullable=True),
            sa.Column('campaign_name', sa.String(), nullable=True),
            sa.Column('ad_group_id', sa.BigInteger(), nullable=True),
            sa.Column('ad_group_name', sa.String(), nullable=True),
            sa.Column('status', sa.String(), nullable=True),
            sa.Column('lead_created_at', sa.DateTime(), nullable=True),
            sa.Column('vob_verified', sa.Boolean(), nullable=True),
            sa.Column('admitted', sa.Boolean(), nullable=True),
            sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
            sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
            sa.Column('rate', sa.Float(), nullable=True),
            sa.Column('vob_status', sa.String(), nullable=True),
            sa.Column('lead_source', sa.String(), nullable=True),
            sa.Column('notes', sa.Text(), nullable=True),
            sa.Column('name', sa.String(255), nullable=True),
            sa.Column('phone', sa.String(50), nullable=True),
            sa.Column('contact_name', sa.String(255), nullable=True),
            sa.Column('contact_phone', sa.String(50), nullable=True),
            sa.Column('contact_email', sa.String(255), nullable=True),
            sa.Column('contact_address', sa.Text(), nullable=True),
            sa.Column('contact_city', sa.String(100), nullable=True),
            sa.Column('contact_state', sa.String(50), nullable=True),
            sa.Column('contact_zip', sa.String(20), nullable=True),
            sa.PrimaryKeyConstraint('id')
        )
        op.create_index('ix_crm_enhancement_id', 'crm_enhancement', ['id'])
        op.create_index('ix_crm_enhancement_lead_id', 'crm_enhancement', ['lead_id'])
        op.create_index('ix_crm_enhancement_gclid', 'crm_enhancement', ['gclid'])
        op.create_index('ix_crm_enhancement_campaign_id', 'crm_enhancement', ['campaign_id'])
        op.create_index('ix_crm_enhancement_status', 'crm_enhancement', ['status'])

    print("Base tables created for local development")


def downgrade() -> None:
    """Drop base tables"""
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    if 'messages' in existing_tables:
        op.drop_table('messages')
    if 'conversations' in existing_tables:
        op.drop_table('conversations')
    if 'crm_enhancement' in existing_tables:
        op.drop_table('crm_enhancement')

    print("Base tables dropped")
