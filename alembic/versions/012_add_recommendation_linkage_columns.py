"""Add recommendation linkage and matching columns to change_events

Revision ID: 012_add_recommendation_linkage_columns
Revises: 011_add_website_builder_tables
Create Date: 2025-12-19

This migration adds columns to the change_events table to support linking
recommendations to actual Google Ads changes with confidence scoring and
user confirmation tracking.

New columns:
- match_confidence: INT (0-100) - Confidence score of the match
- match_method: VARCHAR - How the match was made (automatic_perfect, automatic_ambiguous, user_confirmed, needs_review)
- user_confirmed: BOOLEAN - Whether user explicitly confirmed this match
- potential_match_ids: JSONB - Array of IDs of potential matches for ambiguous cases
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


# revision identifiers, used by Alembic.
revision = '012_add_recommendation_linkage_columns'
down_revision = '011_add_website_builder_tables'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add match confidence score (0-100)
    op.add_column('google_ads_change_events', sa.Column('match_confidence', sa.Integer(), nullable=True))

    # Add match method: how the match was established
    op.add_column('google_ads_change_events', sa.Column(
        'match_method',
        sa.String(50),
        nullable=True,
        comment='Match method: automatic_perfect, automatic_ambiguous, user_confirmed, needs_review'
    ))

    # Track whether user confirmed an ambiguous match
    op.add_column('google_ads_change_events', sa.Column('user_confirmed', sa.Boolean(), server_default='false'))

    # Store potential match IDs for ambiguous cases (JSON array of candidate change_event IDs)
    op.add_column('google_ads_change_events', sa.Column('potential_match_ids', JSONB(), nullable=True))

    # Create indexes for matching queries
    op.create_index('ix_change_events_match_confidence', 'google_ads_change_events', ['match_confidence'])
    op.create_index('ix_change_events_match_method', 'google_ads_change_events', ['match_method'])
    op.create_index('ix_change_events_user_confirmed', 'google_ads_change_events', ['user_confirmed'])

    # Composite index for finding recommendations that need user review
    op.create_index(
        'ix_change_events_needs_review',
        'google_ads_change_events',
        ['match_method', 'recommendation_feedback_id'],
        postgresql_where=sa.and_(
            sa.column('match_method').in_(['automatic_ambiguous', 'needs_review']),
            sa.column('recommendation_feedback_id').isnot(None)
        )
    )


def downgrade() -> None:
    # Drop composite index
    op.drop_index('ix_change_events_needs_review', table_name='google_ads_change_events')

    # Drop simple indexes
    op.drop_index('ix_change_events_user_confirmed', table_name='google_ads_change_events')
    op.drop_index('ix_change_events_match_method', table_name='google_ads_change_events')
    op.drop_index('ix_change_events_match_confidence', table_name='google_ads_change_events')

    # Drop columns
    op.drop_column('google_ads_change_events', 'potential_match_ids')
    op.drop_column('google_ads_change_events', 'user_confirmed')
    op.drop_column('google_ads_change_events', 'match_method')
    op.drop_column('google_ads_change_events', 'match_confidence')
