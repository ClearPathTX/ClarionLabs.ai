"""Add LLM token usage tracking table

Revision ID: 026_add_llm_token_usage
Revises: 024_add_lead_messages_table
Create Date: 2026-02-03

This migration adds token usage tracking for Anthropic API calls:
- llm_token_usage: Tracks input/output tokens, costs, and context
- Composite indexes for efficient analytics queries
- Links to users, conversations, and messages for attribution
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision = '026_add_llm_token_usage'
down_revision = '024_add_lead_messages_table'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = inspector.get_table_names()

    if 'llm_token_usage' in existing_tables:
        return

    # =========================================================================
    # Table: llm_token_usage - Track Anthropic API Token Usage
    # =========================================================================
    op.create_table(
        'llm_token_usage',
        # Primary key - BigInteger for high-volume tracking
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True, index=True),

        # User/Conversation linkage (all optional - not all calls have conversation context)
        sa.Column('user_id', sa.Integer(),
                  sa.ForeignKey('users.id', ondelete='CASCADE'),
                  nullable=True, index=True),
        sa.Column('conversation_id', sa.Integer(),
                  sa.ForeignKey('conversations.id', ondelete='CASCADE'),
                  nullable=True, index=True),
        sa.Column('message_id', sa.Integer(),
                  sa.ForeignKey('messages.id', ondelete='CASCADE'),
                  nullable=True, index=True),

        # API call details
        sa.Column('endpoint', sa.String(255), nullable=False, index=True),
        sa.Column('model', sa.String(100), nullable=False),
        sa.Column('call_type', sa.String(20), nullable=False),  # 'streaming' or 'non_streaming'

        # Token usage (from Anthropic response.usage)
        sa.Column('input_tokens', sa.Integer(), nullable=False),
        sa.Column('output_tokens', sa.Integer(), nullable=False),
        sa.Column('total_tokens', sa.Integer(), nullable=False),

        # Cost calculation (stored in CENTS to avoid floating-point errors)
        sa.Column('input_cost_cents', sa.Integer(), nullable=False),
        sa.Column('output_cost_cents', sa.Integer(), nullable=False),
        sa.Column('total_cost_cents', sa.Integer(), nullable=False),

        # Pricing snapshot (cents per million tokens - for historical accuracy)
        sa.Column('input_price_per_mtok_cents', sa.Integer(), nullable=False),
        sa.Column('output_price_per_mtok_cents', sa.Integer(), nullable=False),

        # Request metadata
        sa.Column('request_type', sa.String(50), nullable=True),
        sa.Column('extra_data', JSONB, nullable=True),

        # Performance
        sa.Column('response_time_ms', sa.Integer(), nullable=True),

        # Error tracking
        sa.Column('error', sa.Boolean(), default=False),
        sa.Column('error_message', sa.Text(), nullable=True),

        # Timestamp
        sa.Column('created_at', sa.DateTime(timezone=True), default=sa.func.now(), nullable=False, index=True),
    )

    # =========================================================================
    # Composite Indexes for Analytics Queries
    # =========================================================================

    # User-level analytics (tokens/cost per user over time)
    op.create_index(
        'ix_llm_token_usage_user_created',
        'llm_token_usage',
        ['user_id', 'created_at']
    )

    # Endpoint analytics (which features use most tokens)
    op.create_index(
        'ix_llm_token_usage_endpoint_created',
        'llm_token_usage',
        ['endpoint', 'created_at']
    )

    # Model analytics (cost comparison across Claude models)
    op.create_index(
        'ix_llm_token_usage_model_created',
        'llm_token_usage',
        ['model', 'created_at']
    )

    # Conversation-level analytics (cost per conversation)
    op.create_index(
        'ix_llm_token_usage_conversation',
        'llm_token_usage',
        ['conversation_id', 'created_at']
    )

    # Request type analytics (meta vs google insights, creative analysis, etc.)
    op.create_index(
        'ix_llm_token_usage_request_type',
        'llm_token_usage',
        ['request_type', 'created_at']
    )


def downgrade() -> None:
    # Drop indexes first
    op.drop_index('ix_llm_token_usage_request_type', table_name='llm_token_usage')
    op.drop_index('ix_llm_token_usage_conversation', table_name='llm_token_usage')
    op.drop_index('ix_llm_token_usage_model_created', table_name='llm_token_usage')
    op.drop_index('ix_llm_token_usage_endpoint_created', table_name='llm_token_usage')
    op.drop_index('ix_llm_token_usage_user_created', table_name='llm_token_usage')

    # Drop table
    op.drop_table('llm_token_usage')
