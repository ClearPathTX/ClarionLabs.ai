"""Add search term tracking columns to call_level_data and crm_enhancement

Supports the search term -> admit attribution pipeline by adding columns
to store the actual Google search query that produced each call and lead.

Revision ID: 048_add_search_term_tracking
Revises: 047_merge_046_heads
Create Date: 2026-02-18
"""
from alembic import op
import sqlalchemy as sa

revision = '048_add_search_term_tracking'
down_revision = '047_merge_046_heads'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # call_level_data: search term attribution columns
    op.add_column('call_level_data', sa.Column('search_term', sa.String(), nullable=True))
    op.add_column('call_level_data', sa.Column('referring_url', sa.String(), nullable=True))
    op.add_column('call_level_data', sa.Column('ctm_call_id', sa.String(), nullable=True))
    op.add_column('call_level_data', sa.Column('utm_source', sa.String(), nullable=True))
    op.add_column('call_level_data', sa.Column('utm_medium', sa.String(), nullable=True))
    op.add_column('call_level_data', sa.Column('utm_campaign', sa.String(), nullable=True))

    # crm_enhancement: search term attribution columns
    op.add_column('crm_enhancement', sa.Column('search_term', sa.String(500), nullable=True))
    op.add_column('crm_enhancement', sa.Column('search_term_confidence', sa.String(20), nullable=True))

    # Indexes
    op.create_index('ix_call_level_data_search_term', 'call_level_data', ['search_term'])
    op.create_index('ix_call_level_data_ctm_call_id', 'call_level_data', ['ctm_call_id'])
    op.create_index('ix_crm_enhancement_search_term', 'crm_enhancement', ['search_term'])


def downgrade() -> None:
    op.drop_index('ix_crm_enhancement_search_term', 'crm_enhancement')
    op.drop_index('ix_call_level_data_ctm_call_id', 'call_level_data')
    op.drop_index('ix_call_level_data_search_term', 'call_level_data')
    op.drop_column('crm_enhancement', 'search_term_confidence')
    op.drop_column('crm_enhancement', 'search_term')
    op.drop_column('call_level_data', 'utm_campaign')
    op.drop_column('call_level_data', 'utm_medium')
    op.drop_column('call_level_data', 'utm_source')
    op.drop_column('call_level_data', 'ctm_call_id')
    op.drop_column('call_level_data', 'referring_url')
    op.drop_column('call_level_data', 'search_term')
