"""Add Lead Prospector tables

Revision ID: 008_add_prospector
Revises: 007_add_messaging_tables
Create Date: 2025-12-10

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision = '008_add_prospector'
down_revision = '007_add_messaging_tables'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create prospector_searches table
    op.create_table(
        'prospector_searches',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('search_name', sa.String(255), nullable=True),
        sa.Column('location', sa.String(500), nullable=False),
        sa.Column('latitude', sa.Float(), nullable=True),
        sa.Column('longitude', sa.Float(), nullable=True),
        sa.Column('radius_meters', sa.Integer(), default=10000),
        sa.Column('business_type', sa.String(255), nullable=False),
        sa.Column('keyword', sa.String(255), nullable=True),
        sa.Column('total_found', sa.Integer(), default=0),
        sa.Column('no_website_count', sa.Integer(), default=0),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_prospector_searches_id', 'prospector_searches', ['id'])
    op.create_index('ix_prospector_searches_user_id', 'prospector_searches', ['user_id'])
    op.create_index('ix_prospector_search_user_created', 'prospector_searches', ['user_id', 'created_at'])

    # Create prospects table
    op.create_table(
        'prospects',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('search_id', sa.Integer(), nullable=False),
        sa.Column('place_id', sa.String(255), nullable=False),
        sa.Column('name', sa.String(500), nullable=False),
        sa.Column('formatted_address', sa.String(1000), nullable=True),
        sa.Column('phone', sa.String(50), nullable=True),
        sa.Column('website', sa.String(1000), nullable=True),
        sa.Column('has_website', sa.Boolean(), default=False),
        sa.Column('latitude', sa.Float(), nullable=True),
        sa.Column('longitude', sa.Float(), nullable=True),
        sa.Column('business_status', sa.String(50), nullable=True),
        sa.Column('rating', sa.Float(), nullable=True),
        sa.Column('user_ratings_total', sa.Integer(), nullable=True),
        sa.Column('types', JSONB(), nullable=True),
        sa.Column('lead_status', sa.String(50), default='new'),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('contacted_at', sa.DateTime(), nullable=True),
        sa.Column('converted_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['search_id'], ['prospector_searches.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('search_id', 'place_id', name='uq_search_place')
    )
    op.create_index('ix_prospects_id', 'prospects', ['id'])
    op.create_index('ix_prospects_search_id', 'prospects', ['search_id'])
    op.create_index('ix_prospect_place_id', 'prospects', ['place_id'])
    op.create_index('ix_prospect_search_has_website', 'prospects', ['search_id', 'has_website'])
    op.create_index('ix_prospect_lead_status', 'prospects', ['lead_status', 'created_at'])
    op.create_index('ix_prospects_has_website', 'prospects', ['has_website'])
    op.create_index('ix_prospects_created_at', 'prospects', ['created_at'])


def downgrade() -> None:
    op.drop_table('prospects')
    op.drop_table('prospector_searches')
