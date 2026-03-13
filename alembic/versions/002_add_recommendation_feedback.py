"""Add recommendation feedback system

Revision ID: 002_recommendation_feedback
Revises: 001_add_user_auth
Create Date: 2025-01-19

This migration adds to clearpath_app_db:
1. recommendation_feedback table for tracking AI recommendations and their outcomes
2. recommendations JSONB column to messages table to link recommendations to conversations
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


# revision identifiers, used by Alembic.
revision = '002_recommendation_feedback'
down_revision = '001_add_user_auth'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """
    Apply migration: Add recommendation_feedback table and update messages table
    """
    # Step 1: Create recommendation_feedback table
    op.create_table(
        'recommendation_feedback',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('conversation_id', sa.Integer(), sa.ForeignKey('conversations.id', ondelete='CASCADE'), nullable=True),
        sa.Column('message_id', sa.Integer(), sa.ForeignKey('messages.id', ondelete='SET NULL'), nullable=True),
        sa.Column('campaign_id', sa.BigInteger(), nullable=False),
        sa.Column('campaign_name', sa.String(255), nullable=True),
        sa.Column('recommendation_type', sa.String(50), nullable=False),  # 'bid_adjustment', 'keyword_pause', 'budget_shift', etc.
        sa.Column('recommendation_text', sa.Text(), nullable=False),
        sa.Column('recommendation_data', JSONB, nullable=True),  # Structured data about the recommendation
        sa.Column('feedback_status', sa.String(20), nullable=False, server_default='pending'),  # 'pending', 'implemented', 'rejected', 'measuring'
        sa.Column('implementation_date', sa.DateTime(), nullable=True),
        sa.Column('implementation_notes', sa.Text(), nullable=True),
        sa.Column('measurement_date', sa.DateTime(), nullable=True),

        # Metrics before implementation (7 days before)
        sa.Column('calls_before', sa.Integer(), nullable=True),
        sa.Column('conversions_before', sa.Double(), nullable=True),
        sa.Column('cost_before', sa.Double(), nullable=True),
        sa.Column('ctr_before', sa.Double(), nullable=True),
        sa.Column('cpc_before', sa.Double(), nullable=True),

        # Metrics after implementation (7 days after)
        sa.Column('calls_after', sa.Integer(), nullable=True),
        sa.Column('conversions_after', sa.Double(), nullable=True),
        sa.Column('cost_after', sa.Double(), nullable=True),
        sa.Column('ctr_after', sa.Double(), nullable=True),
        sa.Column('cpc_after', sa.Double(), nullable=True),

        # Impact analysis
        sa.Column('impact_score', sa.Double(), nullable=True),  # Weighted score of improvement
        sa.Column('success', sa.Boolean(), nullable=True),  # True if recommendation worked
        sa.Column('confidence_score', sa.Double(), nullable=True),  # AI's confidence in the recommendation (0-1)
        sa.Column('user_rating', sa.Integer(), nullable=True),  # User's rating 1-5 stars
        sa.Column('user_feedback', sa.Text(), nullable=True),  # User's comments

        # Timestamps
        sa.Column('created_at', sa.DateTime(), nullable=True, server_default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(), nullable=True, server_default=sa.text('now()')),

        sa.PrimaryKeyConstraint('id')
    )

    # Create indexes for recommendation_feedback table
    op.create_index('ix_rec_feedback_id', 'recommendation_feedback', ['id'], unique=False)
    op.create_index('ix_rec_feedback_user_id', 'recommendation_feedback', ['user_id'], unique=False)
    op.create_index('ix_rec_feedback_campaign_id', 'recommendation_feedback', ['campaign_id'], unique=False)
    op.create_index('ix_rec_feedback_status', 'recommendation_feedback', ['feedback_status'], unique=False)
    op.create_index('ix_rec_feedback_type', 'recommendation_feedback', ['recommendation_type'], unique=False)
    op.create_index('ix_rec_feedback_created', 'recommendation_feedback', ['created_at'], unique=False)
    op.create_index('ix_rec_feedback_implementation', 'recommendation_feedback', ['implementation_date'], unique=False)
    op.create_index('ix_rec_feedback_success', 'recommendation_feedback', ['success'], unique=False)

    # Composite indexes for common queries
    op.create_index('ix_rec_feedback_user_status', 'recommendation_feedback', ['user_id', 'feedback_status'], unique=False)
    op.create_index('ix_rec_feedback_campaign_status', 'recommendation_feedback', ['campaign_id', 'feedback_status'], unique=False)
    op.create_index('ix_rec_feedback_status_impl_date', 'recommendation_feedback', ['feedback_status', 'implementation_date'], unique=False)

    # Step 2: Add recommendations column to messages table
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = inspector.get_table_names()

    if 'messages' in tables:
        # Check if column already exists
        columns = [col['name'] for col in inspector.get_columns('messages')]
        if 'recommendations' not in columns:
            op.add_column('messages', sa.Column('recommendations', JSONB, nullable=True))
            print("✅ Added recommendations column to messages table")
        else:
            print("⚠️  recommendations column already exists in messages table")
    else:
        print("⚠️  messages table doesn't exist yet - will be created by SQLAlchemy")

    print("✅ Migration completed: Recommendation feedback system added to clearpath_app_db")


def downgrade() -> None:
    """
    Rollback migration: Remove recommendation_feedback table and recommendations column
    """
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = inspector.get_table_names()

    # Remove recommendations column from messages table
    if 'messages' in tables:
        columns = [col['name'] for col in inspector.get_columns('messages')]
        if 'recommendations' in columns:
            op.drop_column('messages', 'recommendations')

    # Drop indexes
    op.drop_index('ix_rec_feedback_status_impl_date', table_name='recommendation_feedback')
    op.drop_index('ix_rec_feedback_campaign_status', table_name='recommendation_feedback')
    op.drop_index('ix_rec_feedback_user_status', table_name='recommendation_feedback')
    op.drop_index('ix_rec_feedback_success', table_name='recommendation_feedback')
    op.drop_index('ix_rec_feedback_implementation', table_name='recommendation_feedback')
    op.drop_index('ix_rec_feedback_created', table_name='recommendation_feedback')
    op.drop_index('ix_rec_feedback_type', table_name='recommendation_feedback')
    op.drop_index('ix_rec_feedback_status', table_name='recommendation_feedback')
    op.drop_index('ix_rec_feedback_campaign_id', table_name='recommendation_feedback')
    op.drop_index('ix_rec_feedback_user_id', table_name='recommendation_feedback')
    op.drop_index('ix_rec_feedback_id', table_name='recommendation_feedback')

    # Drop recommendation_feedback table
    op.drop_table('recommendation_feedback')

    print("✅ Migration rolled back: Recommendation feedback system removed from clearpath_app_db")
