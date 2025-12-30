"""Add ml_change_learnings table for storing extracted change patterns

Revision ID: 013_add_ml_change_learnings_table
Revises: 012_add_recommendation_linkage_columns
Create Date: 2025-12-19

This migration creates the ml_change_learnings table to store patterns
extracted from successful Google Ads changes. These learnings are used to:
1. Identify which recommendation types work best
2. Calculate success rates by change pattern
3. Inform model retraining and feature weighting
4. Track confidence in learned patterns
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


# revision identifiers, used by Alembic.
revision = '013_add_ml_change_learnings_table'
down_revision = '012_add_recommendation_linkage_columns'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create ml_change_learnings table
    op.create_table(
        'ml_change_learnings',
        sa.Column('id', sa.Integer(), nullable=False, primary_key=True),

        # Pattern identification
        sa.Column('pattern', sa.String(255), nullable=False, unique=True),
        sa.Column('recommendation_type', sa.String(100), nullable=True),
        sa.Column('resource_type', sa.String(100), nullable=True),
        sa.Column('operation', sa.String(50), nullable=True),

        # Success metrics
        sa.Column('success_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('avg_impact_score', sa.Float(), nullable=False, server_default='0.0'),
        sa.Column('max_impact_score', sa.Float(), nullable=True),
        sa.Column('min_impact_score', sa.Float(), nullable=True),

        # Success rate (percentage)
        sa.Column('success_rate', sa.Float(), nullable=False, server_default='0.0'),

        # Confidence in this learning (0-100)
        # Higher = more samples, more confident
        sa.Column('confidence', sa.Integer(), nullable=False, server_default='0'),

        # Full learning data including changed fields and sample changes
        sa.Column('learning_data', JSONB(), nullable=True),

        # Timestamps
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('NOW()')),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.text('NOW()')),

        # Optional: last used for model training
        sa.Column('last_trained_at', sa.DateTime(), nullable=True),
    )

    # Create indexes for efficient querying
    op.create_index('ix_ml_change_learnings_pattern', 'ml_change_learnings', ['pattern'], unique=True)
    op.create_index('ix_ml_change_learnings_recommendation_type', 'ml_change_learnings', ['recommendation_type'])
    op.create_index('ix_ml_change_learnings_confidence', 'ml_change_learnings', ['confidence'], postgresql_where=sa.column('confidence') >= 60)
    op.create_index('ix_ml_change_learnings_avg_impact', 'ml_change_learnings', ['avg_impact_score'], postgresql_where=sa.column('success_count') >= 5)
    op.create_index('ix_ml_change_learnings_updated', 'ml_change_learnings', ['updated_at'], postgresql_where=sa.text("updated_at > NOW() - INTERVAL '7 days'"))

    # Add comment
    op.execute("""
        COMMENT ON TABLE ml_change_learnings IS 'Stores learned patterns from successful Google Ads changes. Used by Stage 2 of ML feedback loop to extract insights and by Stage 3 to retrain models.';
        COMMENT ON COLUMN ml_change_learnings.pattern IS 'Unique pattern key: recommendation_type_resource_type_operation';
        COMMENT ON COLUMN ml_change_learnings.confidence IS 'Confidence score 0-100. Higher = more samples and more confident in the pattern';
        COMMENT ON COLUMN ml_change_learnings.learning_data IS 'Full learning data including changed fields, sample changes, and contextual info';
    """)


def downgrade() -> None:
    # Drop indexes
    op.drop_index('ix_ml_change_learnings_updated', table_name='ml_change_learnings')
    op.drop_index('ix_ml_change_learnings_avg_impact', table_name='ml_change_learnings')
    op.drop_index('ix_ml_change_learnings_confidence', table_name='ml_change_learnings')
    op.drop_index('ix_ml_change_learnings_recommendation_type', table_name='ml_change_learnings')
    op.drop_index('ix_ml_change_learnings_pattern', table_name='ml_change_learnings')

    # Drop table
    op.drop_table('ml_change_learnings')
