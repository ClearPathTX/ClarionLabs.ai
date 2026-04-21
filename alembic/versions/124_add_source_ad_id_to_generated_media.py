"""Add source_ad_id to generated_media for creative lineage tracking.

Revision ID: 124_source_ad_id
Revises: 123_crm_notif_prefs
Create Date: 2026-04-20
"""

from alembic import op
import sqlalchemy as sa

revision = '124_source_ad_id'
down_revision = '123_crm_notif_prefs'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add source_ad_id column (nullable, no FK — Meta ads may be archived)
    op.add_column(
        'generated_media',
        sa.Column('source_ad_id', sa.String(50), nullable=True),
    )
    op.create_index(
        'ix_generated_media_source_ad_id',
        'generated_media',
        ['source_ad_id'],
    )


def downgrade() -> None:
    op.drop_index('ix_generated_media_source_ad_id', table_name='generated_media')
    op.drop_column('generated_media', 'source_ad_id')
