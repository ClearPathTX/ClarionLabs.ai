"""Add search term learnings table for feedback loop

Revision ID: 014_add_search_term_learnings_table
Revises: 013_add_ml_change_learnings_table
Create Date: 2025-12-22 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '014_add_search_term_learnings_table'
down_revision = '013_add_ml_change_learnings_table'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create search_term_learnings table for Stage 2b of search term feedback loop"""

    # Create search_term_learnings table
    op.create_table(
        'search_term_learnings',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('pattern', sa.String(255), nullable=False, unique=True),
        sa.Column('recommendation_type', sa.String(50), nullable=True),
        sa.Column('search_term_quality', sa.String(50), nullable=True),
        sa.Column('campaign_category', sa.String(100), nullable=True),
        sa.Column('intent_type', sa.String(50), nullable=True),
        sa.Column('success_rate', sa.Float(), server_default='0.0'),
        sa.Column('avg_accuracy', sa.Float(), server_default='0.0'),
        sa.Column('confidence', sa.Integer(), server_default='0'),
        sa.Column('measured_count', sa.Integer(), server_default='0'),
        sa.Column('avg_impact', sa.Float(), server_default='0.0'),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), onupdate=sa.func.now()),
        sa.Column('last_used_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )

    # Create indexes for search_term_learnings
    op.create_index('ix_search_term_learnings_pattern', 'search_term_learnings',
                    ['pattern'], unique=True)
    op.create_index('ix_search_term_learnings_confidence', 'search_term_learnings',
                    ['confidence'], mysql_order='DESC')
    op.create_index('ix_search_term_learnings_accuracy', 'search_term_learnings',
                    ['avg_accuracy'], mysql_order='DESC')
    op.create_index('ix_search_term_learnings_recommendation_type', 'search_term_learnings',
                    ['recommendation_type'])
    op.create_index('ix_search_term_learnings_updated', 'search_term_learnings',
                    ['updated_at'], mysql_order='DESC')


def downgrade() -> None:
    """Drop search_term_learnings table"""

    # Drop indexes
    op.drop_index('ix_search_term_learnings_updated', 'search_term_learnings')
    op.drop_index('ix_search_term_learnings_recommendation_type', 'search_term_learnings')
    op.drop_index('ix_search_term_learnings_accuracy', 'search_term_learnings')
    op.drop_index('ix_search_term_learnings_confidence', 'search_term_learnings')
    op.drop_index('ix_search_term_learnings_pattern', 'search_term_learnings')

    # Drop table
    op.drop_table('search_term_learnings')
