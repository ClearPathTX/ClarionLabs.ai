-- =============================================================================
-- ADD IMAGE_HASH TO META_ADS_ADS TABLE
-- Migration: 008_add_image_hash_to_meta_ads.sql
-- Database: clarion_postgres
-- =============================================================================

-- Add image_hash column to store the hash for S3 image lookup
ALTER TABLE meta_ads_ads ADD COLUMN IF NOT EXISTS image_hash VARCHAR(64);

-- Add video_id column for video ads
ALTER TABLE meta_ads_ads ADD COLUMN IF NOT EXISTS video_id VARCHAR(50);

-- Add media_type column
ALTER TABLE meta_ads_ads ADD COLUMN IF NOT EXISTS media_type VARCHAR(20);

-- Create indexes
CREATE INDEX IF NOT EXISTS ix_meta_ads_ads_image_hash ON meta_ads_ads(image_hash);
CREATE INDEX IF NOT EXISTS ix_meta_ads_ads_video_id ON meta_ads_ads(video_id);

-- =============================================================================
-- END OF MIGRATION
-- =============================================================================
