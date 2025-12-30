"""Add search term recommendation tables

Revision ID: 006_add_search_term_recommendations
Revises: 005_add_cost_category
Create Date: 2025-12-08 11:45:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '006_add_search_term_recommendations'
down_revision = '005_add_cost_category'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create search term recommendation tables"""

    # Create search_term_keyword_recommendations table
    op.create_table(
        'search_term_keyword_recommendations',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('campaign_id', sa.Integer(), nullable=False),
        sa.Column('campaign_name', sa.String(255), nullable=False),
        sa.Column('search_term', sa.String(500), nullable=False),
        sa.Column('opportunity_score', sa.Float(), nullable=False),
        sa.Column('confidence', sa.Float(), nullable=False),
        sa.Column('conversions', sa.Integer(), server_default='0'),
        sa.Column('cost', sa.Float(), server_default='0.0'),
        sa.Column('ctr', sa.Float(), server_default='0.0'),
        sa.Column('cpa', sa.Float(), server_default='0.0'),
        sa.Column('volume', sa.Integer(), server_default='0'),
        sa.Column('recommended_match_type', sa.String(50), nullable=True),
        sa.Column('estimated_monthly_impact', sa.Float(), server_default='0.0'),
        sa.Column('status', sa.String(50), server_default='pending'),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('implemented_date', sa.DateTime(), nullable=True),
        sa.Column('measured_date', sa.DateTime(), nullable=True),
        sa.Column('actual_impact', sa.Float(), nullable=True),
        sa.Column('user_notes', sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )

    # Create indexes for search_term_keyword_recommendations
    op.create_index('ix_search_keyword_campaign_date', 'search_term_keyword_recommendations',
                    ['campaign_id', 'created_at'])
    op.create_index('ix_search_keyword_term', 'search_term_keyword_recommendations',
                    ['search_term'])
    op.create_index('ix_search_keyword_status', 'search_term_keyword_recommendations',
                    ['status'])
    op.create_index('ix_search_term_keyword_recommendations_campaign_id',
                    'search_term_keyword_recommendations', ['campaign_id'])
    op.create_index('ix_search_term_keyword_recommendations_search_term',
                    'search_term_keyword_recommendations', ['search_term'])

    # Create search_term_negative_recommendations table
    op.create_table(
        'search_term_negative_recommendations',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('campaign_id', sa.Integer(), nullable=False),
        sa.Column('campaign_name', sa.String(255), nullable=False),
        sa.Column('search_term', sa.String(500), nullable=False),
        sa.Column('risk_score', sa.Float(), nullable=False),
        sa.Column('confidence', sa.Float(), nullable=False),
        sa.Column('clicks', sa.Integer(), server_default='0'),
        sa.Column('cost', sa.Float(), server_default='0.0'),
        sa.Column('conversions', sa.Integer(), server_default='0'),
        sa.Column('reason', sa.String(100), nullable=True),
        sa.Column('recommended_match_type', sa.String(50), nullable=True),
        sa.Column('estimated_monthly_savings', sa.Float(), server_default='0.0'),
        sa.Column('status', sa.String(50), server_default='pending'),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('implemented_date', sa.DateTime(), nullable=True),
        sa.Column('measured_date', sa.DateTime(), nullable=True),
        sa.Column('actual_savings', sa.Float(), nullable=True),
        sa.Column('user_notes', sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )

    # Create indexes for search_term_negative_recommendations
    op.create_index('ix_search_negative_campaign_date', 'search_term_negative_recommendations',
                    ['campaign_id', 'created_at'])
    op.create_index('ix_search_negative_term', 'search_term_negative_recommendations',
                    ['search_term'])
    op.create_index('ix_search_negative_status', 'search_term_negative_recommendations',
                    ['status'])
    op.create_index('ix_search_term_negative_recommendations_campaign_id',
                    'search_term_negative_recommendations', ['campaign_id'])
    op.create_index('ix_search_term_negative_recommendations_search_term',
                    'search_term_negative_recommendations', ['search_term'])


def downgrade() -> None:
    """Drop search term recommendation tables"""

    # Drop indexes
    op.drop_index('ix_search_term_negative_recommendations_search_term',
                  'search_term_negative_recommendations')
    op.drop_index('ix_search_term_negative_recommendations_campaign_id',
                  'search_term_negative_recommendations')
    op.drop_index('ix_search_negative_status', 'search_term_negative_recommendations')
    op.drop_index('ix_search_negative_term', 'search_term_negative_recommendations')
    op.drop_index('ix_search_negative_campaign_date', 'search_term_negative_recommendations')

    op.drop_index('ix_search_term_keyword_recommendations_search_term',
                  'search_term_keyword_recommendations')
    op.drop_index('ix_search_term_keyword_recommendations_campaign_id',
                  'search_term_keyword_recommendations')
    op.drop_index('ix_search_keyword_status', 'search_term_keyword_recommendations')
    op.drop_index('ix_search_keyword_term', 'search_term_keyword_recommendations')
    op.drop_index('ix_search_keyword_campaign_date', 'search_term_keyword_recommendations')

    # Drop tables
    op.drop_table('search_term_negative_recommendations')
    op.drop_table('search_term_keyword_recommendations')
