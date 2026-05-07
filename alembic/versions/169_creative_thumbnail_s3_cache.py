"""Add permanent S3 cache for creative thumbnails.

The Meta-CDN URL we get from the creative endpoint (`MetaAdsCreative.thumbnail_url`)
is signed and expires (typically days to weeks). The S3 mirror persists
indefinitely. This migration adds the columns the Pipeline needs to track
the mirror job, mirroring the pattern used on `meta_ads_images` and
`meta_ads_videos`.

Naming differs slightly from the image/video tables — those have a single
`s3_path` because the row IS the asset. A creative row, on the other hand,
has multiple potential mirrored assets (thumbnail today; could grow to
include preview frames later), so we prefix with `thumbnail_` to keep room.

Migration is idempotent: skips column / index creation if already present
(useful when the Pipeline-side migration may run first and / or when the
clarion_postgres DB has been touched by CPTS / Pipeline alembic graphs).

Revision ID: 169_creative_thumbnail_s3_cache
Revises: 168_stage_transition_custom_fields
"""

from alembic import op
import sqlalchemy as sa


revision = '169_creative_thumbnail_s3_cache'
down_revision = '168_stage_transition_custom_fields'
branch_labels = None
depends_on = None


TABLE = 'meta_ads_creatives'
INDEX = 'idx_meta_ads_creatives_thumb_status'


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_cols = {c['name'] for c in inspector.get_columns(TABLE)}
    existing_indexes = {ix['name'] for ix in inspector.get_indexes(TABLE)}

    if 'thumbnail_s3_path' not in existing_cols:
        op.add_column(
            TABLE,
            sa.Column('thumbnail_s3_path', sa.String(500), nullable=True),
        )

    if 'thumbnail_download_status' not in existing_cols:
        op.add_column(
            TABLE,
            sa.Column(
                'thumbnail_download_status',
                sa.String(20),
                nullable=False,
                server_default='pending',
            ),
        )

    if INDEX not in existing_indexes:
        op.create_index(
            INDEX,
            TABLE,
            ['thumbnail_download_status'],
        )


def downgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_cols = {c['name'] for c in inspector.get_columns(TABLE)}
    existing_indexes = {ix['name'] for ix in inspector.get_indexes(TABLE)}

    if INDEX in existing_indexes:
        op.drop_index(INDEX, table_name=TABLE)
    if 'thumbnail_download_status' in existing_cols:
        op.drop_column(TABLE, 'thumbnail_download_status')
    if 'thumbnail_s3_path' in existing_cols:
        op.drop_column(TABLE, 'thumbnail_s3_path')
