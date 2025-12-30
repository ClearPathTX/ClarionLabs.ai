"""Add ML learning columns to existing change_events table

Revision ID: 009_add_change_events
Revises: 008_add_prospector_tables
Create Date: 2025-12-12

This migration adds ML learning columns to the existing change_events table.
These columns enable:
1. Correlating changes with performance outcomes
2. Learning what types of changes work best
3. Making Claude smarter by showing historical patterns
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


# revision identifiers, used by Alembic.
revision = '009_add_change_events'
down_revision = '008_add_prospector'
branch_labels = None
depends_on = None


def upgrade():
    # Add new ML learning columns to existing change_events table

    # Related entities for easier querying
    op.add_column('change_events', sa.Column('campaign_id', sa.BigInteger(), nullable=True))
    op.add_column('change_events', sa.Column('campaign_name', sa.String(255), nullable=True))
    op.add_column('change_events', sa.Column('ad_group_id', sa.BigInteger(), nullable=True))
    op.add_column('change_events', sa.Column('ad_group_name', sa.String(255), nullable=True))

    # For linking to recommendations that triggered this change
    op.add_column('change_events', sa.Column('recommendation_feedback_id', sa.Integer(), nullable=True))

    # Outcome tracking (populated later by background job)
    op.add_column('change_events', sa.Column('performance_before', JSONB(), nullable=True))
    op.add_column('change_events', sa.Column('performance_after', JSONB(), nullable=True))
    op.add_column('change_events', sa.Column('impact_measured', sa.Boolean(), server_default='false'))
    op.add_column('change_events', sa.Column('impact_score', sa.Float(), nullable=True))

    # Updated timestamp
    op.add_column('change_events', sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()')))

    # Add foreign key constraint
    op.create_foreign_key(
        'fk_change_events_recommendation_feedback',
        'change_events',
        'recommendation_feedback',
        ['recommendation_feedback_id'],
        ['id'],
        ondelete='SET NULL'
    )

    # Create indexes for new columns
    op.create_index('ix_change_events_campaign_id', 'change_events', ['campaign_id'])
    op.create_index('ix_change_events_ad_group_id', 'change_events', ['ad_group_id'])
    op.create_index('ix_change_events_recommendation_feedback_id', 'change_events', ['recommendation_feedback_id'])
    op.create_index('ix_change_events_impact_measured', 'change_events', ['impact_measured'])

    # Composite indexes for ML queries
    op.create_index('ix_change_events_campaign_date', 'change_events', ['campaign_id', 'change_date_time'])
    op.create_index('ix_change_events_impact_measured_date', 'change_events', ['impact_measured', 'change_date_time'])


def downgrade():
    # Drop indexes
    op.drop_index('ix_change_events_impact_measured_date', table_name='change_events')
    op.drop_index('ix_change_events_campaign_date', table_name='change_events')
    op.drop_index('ix_change_events_impact_measured', table_name='change_events')
    op.drop_index('ix_change_events_recommendation_feedback_id', table_name='change_events')
    op.drop_index('ix_change_events_ad_group_id', table_name='change_events')
    op.drop_index('ix_change_events_campaign_id', table_name='change_events')

    # Drop foreign key
    op.drop_constraint('fk_change_events_recommendation_feedback', 'change_events', type_='foreignkey')

    # Drop columns
    op.drop_column('change_events', 'updated_at')
    op.drop_column('change_events', 'impact_score')
    op.drop_column('change_events', 'impact_measured')
    op.drop_column('change_events', 'performance_after')
    op.drop_column('change_events', 'performance_before')
    op.drop_column('change_events', 'recommendation_feedback_id')
    op.drop_column('change_events', 'ad_group_name')
    op.drop_column('change_events', 'ad_group_id')
    op.drop_column('change_events', 'campaign_name')
    op.drop_column('change_events', 'campaign_id')
