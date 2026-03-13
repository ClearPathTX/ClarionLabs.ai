"""Change meta_ads_images and meta_ads_videos to composite PKs with
organization_id, and update FKs on meta_ads_creatives accordingly.

- meta_ads_images PK: (image_hash) → (organization_id, image_hash)
- meta_ads_videos PK: (video_id) → (organization_id, video_id)
- meta_ads_creatives FK image_hash → composite (organization_id, image_hash)
- meta_ads_creatives FK video_id → composite (organization_id, video_id)

Revision ID: 076_meta_ads_composite_pks
Revises: 075_drop_google_ads_data_table
Create Date: 2026-03-10
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import text

# revision identifiers
revision = '076_meta_ads_composite_pks'
down_revision = '075_drop_google_ads_data_table'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()

    # ── Step 1: Drop existing single-column FKs on meta_ads_creatives ──
    conn.execute(text(
        "ALTER TABLE meta_ads_creatives "
        "DROP CONSTRAINT IF EXISTS meta_ads_creatives_image_hash_fkey"
    ))
    conn.execute(text(
        "ALTER TABLE meta_ads_creatives "
        "DROP CONSTRAINT IF EXISTS meta_ads_creatives_video_id_fkey"
    ))

    # ── Step 2: Change meta_ads_images PK to (organization_id, image_hash) ──
    conn.execute(text(
        "ALTER TABLE meta_ads_images DROP CONSTRAINT IF EXISTS meta_ads_images_pkey"
    ))
    conn.execute(text(
        "ALTER TABLE meta_ads_images "
        "ADD CONSTRAINT meta_ads_images_pkey PRIMARY KEY (organization_id, image_hash)"
    ))

    # ── Step 3: Change meta_ads_videos PK to (organization_id, video_id) ──
    conn.execute(text(
        "ALTER TABLE meta_ads_videos DROP CONSTRAINT IF EXISTS meta_ads_videos_pkey"
    ))
    conn.execute(text(
        "ALTER TABLE meta_ads_videos "
        "ADD CONSTRAINT meta_ads_videos_pkey PRIMARY KEY (organization_id, video_id)"
    ))

    # ── Step 4: Clean up orphan references in meta_ads_creatives ──
    conn.execute(text(
        "UPDATE meta_ads_creatives c SET image_hash = NULL "
        "WHERE c.image_hash IS NOT NULL "
        "AND NOT EXISTS ("
        "  SELECT 1 FROM meta_ads_images i "
        "  WHERE i.organization_id = c.organization_id AND i.image_hash = c.image_hash"
        ")"
    ))
    conn.execute(text(
        "UPDATE meta_ads_creatives c SET video_id = NULL "
        "WHERE c.video_id IS NOT NULL "
        "AND NOT EXISTS ("
        "  SELECT 1 FROM meta_ads_videos v "
        "  WHERE v.organization_id = c.organization_id AND v.video_id = c.video_id"
        ")"
    ))

    # ── Step 5: Re-add FKs on meta_ads_creatives as composite ──
    conn.execute(text(
        "ALTER TABLE meta_ads_creatives "
        "ADD CONSTRAINT meta_ads_creatives_image_hash_fkey "
        "FOREIGN KEY (organization_id, image_hash) REFERENCES meta_ads_images (organization_id, image_hash)"
    ))
    conn.execute(text(
        "ALTER TABLE meta_ads_creatives "
        "ADD CONSTRAINT meta_ads_creatives_video_id_fkey "
        "FOREIGN KEY (organization_id, video_id) REFERENCES meta_ads_videos (organization_id, video_id)"
    ))


def downgrade() -> None:
    conn = op.get_bind()

    # Drop composite FKs
    conn.execute(text(
        "ALTER TABLE meta_ads_creatives "
        "DROP CONSTRAINT IF EXISTS meta_ads_creatives_image_hash_fkey"
    ))
    conn.execute(text(
        "ALTER TABLE meta_ads_creatives "
        "DROP CONSTRAINT IF EXISTS meta_ads_creatives_video_id_fkey"
    ))

    # Revert meta_ads_videos PK
    conn.execute(text(
        "ALTER TABLE meta_ads_videos DROP CONSTRAINT IF EXISTS meta_ads_videos_pkey"
    ))
    conn.execute(text(
        "ALTER TABLE meta_ads_videos "
        "ADD CONSTRAINT meta_ads_videos_pkey PRIMARY KEY (video_id)"
    ))

    # Revert meta_ads_images PK
    conn.execute(text(
        "ALTER TABLE meta_ads_images DROP CONSTRAINT IF EXISTS meta_ads_images_pkey"
    ))
    conn.execute(text(
        "ALTER TABLE meta_ads_images "
        "ADD CONSTRAINT meta_ads_images_pkey PRIMARY KEY (image_hash)"
    ))

    # Re-add single-column FKs
    conn.execute(text(
        "ALTER TABLE meta_ads_creatives "
        "ADD CONSTRAINT meta_ads_creatives_image_hash_fkey "
        "FOREIGN KEY (image_hash) REFERENCES meta_ads_images (image_hash)"
    ))
    conn.execute(text(
        "ALTER TABLE meta_ads_creatives "
        "ADD CONSTRAINT meta_ads_creatives_video_id_fkey "
        "FOREIGN KEY (video_id) REFERENCES meta_ads_videos (video_id)"
    ))
