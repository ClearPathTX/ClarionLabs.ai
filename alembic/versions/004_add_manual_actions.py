"""Add manual actions tracking

Revision ID: 004_add_manual_actions
Revises: 003_add_user_decision
Create Date: 2025-11-24

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = '004_add_manual_actions'
down_revision = '003_add_user_decision'
branch_labels = None
depends_on = None

def upgrade():
    # Create manual_actions table - similar to recommendation_feedback but for user-initiated actions
    op.create_table('manual_actions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('campaign_id', sa.BigInteger(), nullable=False),
        sa.Column('campaign_name', sa.String(255), nullable=True),
        sa.Column('action_type', sa.String(100), nullable=False),  # 'keyword_pause', 'bid_adjustment', 'budget_change', etc.
        sa.Column('action_description', sa.Text(), nullable=False),
        sa.Column('action_details', sa.JSON(), nullable=True),  # Store specific details like keywords affected, amounts, etc.
        sa.Column('implementation_date', sa.DateTime(), nullable=False),
        sa.Column('measurement_date', sa.DateTime(), nullable=True),
        sa.Column('feedback_status', sa.String(50), nullable=False, server_default='measuring'),  # 'measuring', 'completed'
        sa.Column('calls_before', sa.Integer(), nullable=True),
        sa.Column('calls_after', sa.Integer(), nullable=True),
        sa.Column('conversions_before', sa.Integer(), nullable=True),
        sa.Column('conversions_after', sa.Integer(), nullable=True),
        sa.Column('cost_before', sa.Float(), nullable=True),
        sa.Column('cost_after', sa.Float(), nullable=True),
        sa.Column('impact_score', sa.Float(), nullable=True),
        sa.Column('success', sa.Boolean(), nullable=True),
        sa.Column('outcome_notes', sa.Text(), nullable=True),
        sa.Column('created_by', sa.String(255), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint('id')
    )

    op.create_index(op.f('ix_manual_actions_campaign_id'), 'manual_actions', ['campaign_id'])
    op.create_index(op.f('ix_manual_actions_implementation_date'), 'manual_actions', ['implementation_date'])
    op.create_index(op.f('ix_manual_actions_feedback_status'), 'manual_actions', ['feedback_status'])

def downgrade():
    op.drop_index(op.f('ix_manual_actions_feedback_status'), table_name='manual_actions')
    op.drop_index(op.f('ix_manual_actions_implementation_date'), table_name='manual_actions')
    op.drop_index(op.f('ix_manual_actions_campaign_id'), table_name='manual_actions')
    op.drop_table('manual_actions')