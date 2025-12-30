-- Migration: Add composite indexes for Meta Ads performance optimization
-- Created: 2025-12-29
-- Purpose: Speed up Meta Ads dashboard queries by adding indexes for common filter patterns

-- =============================================================================
-- COMPOSITE INDEXES FOR meta_ads_insights_daily
-- =============================================================================
-- These indexes optimize the most common query patterns:
-- 1. Filter by account_id + date range
-- 2. Filter by campaign_id + date range
-- 3. Filter by ad_id + date range

-- Index for account-level queries with date filtering
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_meta_ads_insights_daily_account_date
    ON meta_ads_insights_daily(account_id, date DESC);

-- Index for campaign-level queries with date filtering
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_meta_ads_insights_daily_campaign_date
    ON meta_ads_insights_daily(campaign_id, date DESC);

-- Index for ad-level queries with date filtering
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_meta_ads_insights_daily_ad_date
    ON meta_ads_insights_daily(ad_id, date DESC);

-- Index for adset-level queries with date filtering
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_meta_ads_insights_daily_adset_date
    ON meta_ads_insights_daily(adset_id, date DESC);

-- =============================================================================
-- COMPOSITE INDEXES FOR meta_ads_insights_demographics
-- =============================================================================
-- These indexes optimize demographic breakdown queries

-- Index for age/gender demographic queries with date filtering
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_meta_ads_insights_demographics_age_gender_date
    ON meta_ads_insights_demographics(age, gender, date DESC);

-- Index for campaign demographic queries
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_meta_ads_insights_demographics_campaign_date
    ON meta_ads_insights_demographics(campaign_id, date DESC);

-- =============================================================================
-- INDEXES FOR FOREIGN KEY LOOKUPS
-- =============================================================================
-- These improve JOIN performance

-- Improve creative lookups by image_hash
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_meta_ads_creatives_image_hash
    ON meta_ads_creatives(image_hash)
    WHERE image_hash IS NOT NULL;

-- Improve ad lookups by creative_id
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_meta_ads_ads_creative_id
    ON meta_ads_ads(creative_id)
    WHERE creative_id IS NOT NULL;

-- =============================================================================
-- VERIFICATION QUERIES (run these to confirm indexes were created)
-- =============================================================================
-- SELECT indexname, tablename FROM pg_indexes
-- WHERE tablename IN ('meta_ads_insights_daily', 'meta_ads_insights_demographics', 'meta_ads_creatives', 'meta_ads_ads')
-- AND indexname LIKE 'ix_meta%'
-- ORDER BY tablename, indexname;
