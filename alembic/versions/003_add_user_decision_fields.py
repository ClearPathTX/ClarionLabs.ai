"""Add user_decision fields to recommendation_feedback

Revision ID: 003_add_user_decision
Revises:
Create Date: 2024-11-21

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '003_add_user_decision'
down_revision = '27ae386b28ac'
branch_labels = None
depends_on = None


def upgrade():
    # Add user_decision tracking columns
    op.add_column('recommendation_feedback',
        sa.Column('user_decision', sa.Text(), nullable=True))
    op.add_column('recommendation_feedback',
        sa.Column('decision_date', sa.DateTime(), nullable=True))
    op.add_column('recommendation_feedback',
        sa.Column('decision_outcome', sa.String(20), nullable=True))


def downgrade():
    op.drop_column('recommendation_feedback', 'decision_outcome')
    op.drop_column('recommendation_feedback', 'decision_date')
    op.drop_column('recommendation_feedback', 'user_decision')
