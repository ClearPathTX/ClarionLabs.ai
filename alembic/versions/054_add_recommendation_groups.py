"""Add recommendation group tracking columns

Revision ID: 054_add_recommendation_groups
Revises: 053_add_sf_status_override_to_dialer_leads
Create Date: 2026-02-20

Adds recommendation_group_id to recommendation_feedback for grouping
recommendations from the same Claude response.
Adds is_combination and group_pattern to ml_change_learnings for
tracking combination pattern outcomes.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "054_add_recommendation_groups"
down_revision = "053_add_sf_status_override_to_dialer_leads"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = inspect(conn)

    # --- recommendation_feedback ---
    if 'recommendation_feedback' in inspector.get_table_names():
        existing_cols = {c['name'] for c in inspector.get_columns('recommendation_feedback')}
        if 'recommendation_group_id' not in existing_cols:
            op.add_column('recommendation_feedback',
                sa.Column('recommendation_group_id', sa.String(36), nullable=True))
            op.create_index('ix_rec_feedback_group_id', 'recommendation_feedback',
                ['recommendation_group_id'])

    # --- ml_change_learnings ---
    if 'ml_change_learnings' in inspector.get_table_names():
        existing_cols = {c['name'] for c in inspector.get_columns('ml_change_learnings')}
        if 'is_combination' not in existing_cols:
            op.add_column('ml_change_learnings',
                sa.Column('is_combination', sa.Boolean, server_default='false'))
        if 'group_pattern' not in existing_cols:
            op.add_column('ml_change_learnings',
                sa.Column('group_pattern', sa.String(255), nullable=True))


def downgrade():
    conn = op.get_bind()
    inspector = inspect(conn)

    if 'recommendation_feedback' in inspector.get_table_names():
        existing_cols = {c['name'] for c in inspector.get_columns('recommendation_feedback')}
        if 'recommendation_group_id' in existing_cols:
            op.drop_index('ix_rec_feedback_group_id', table_name='recommendation_feedback')
            op.drop_column('recommendation_feedback', 'recommendation_group_id')

    if 'ml_change_learnings' in inspector.get_table_names():
        existing_cols = {c['name'] for c in inspector.get_columns('ml_change_learnings')}
        if 'group_pattern' in existing_cols:
            op.drop_column('ml_change_learnings', 'group_pattern')
        if 'is_combination' in existing_cols:
            op.drop_column('ml_change_learnings', 'is_combination')
