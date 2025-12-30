"""Add cost_category field to recommendation_feedback table

Revision ID: 005
Revises: 004
Create Date: 2025-11-28 10:30:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '005_add_cost_category'
down_revision = '004_add_manual_actions'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add cost_category column to recommendation_feedback table"""
    op.add_column(
        'recommendation_feedback',
        sa.Column('cost_category', sa.String(50), nullable=True)
    )

    # Add index on cost_category for faster filtering
    op.create_index(
        'ix_recommendation_feedback_cost_category',
        'recommendation_feedback',
        ['cost_category']
    )


def downgrade() -> None:
    """Remove cost_category column from recommendation_feedback table"""
    op.drop_index('ix_recommendation_feedback_cost_category')
    op.drop_column('recommendation_feedback', 'cost_category')
