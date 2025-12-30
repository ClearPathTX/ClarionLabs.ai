-- =============================================================================
-- META (FACEBOOK/INSTAGRAM) ADS TABLES
-- Migration: 005_create_meta_ads_tables.sql
-- Database: clarion_postgres
-- =============================================================================

-- -----------------------------------------------------------------------------
-- meta_campaigns - Campaign data from Meta Ads
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS meta_campaigns (
    id SERIAL PRIMARY KEY,
    campaign_id VARCHAR(50) UNIQUE NOT NULL,
    ad_account_id VARCHAR(50) NOT NULL,
    campaign_name VARCHAR(500) NOT NULL,
    objective VARCHAR(100),
    status VARCHAR(50) NOT NULL,
    daily_budget FLOAT,
    lifetime_budget FLOAT,
    bid_strategy VARCHAR(100),
    created_time TIMESTAMP,
    start_time TIMESTAMP,
    stop_time TIMESTAMP,
    updated_time TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS ix_meta_campaigns_campaign_id ON meta_campaigns(campaign_id);
CREATE INDEX IF NOT EXISTS ix_meta_campaigns_ad_account_id ON meta_campaigns(ad_account_id);
CREATE INDEX IF NOT EXISTS ix_meta_campaigns_status ON meta_campaigns(status);
CREATE INDEX IF NOT EXISTS ix_meta_campaigns_objective ON meta_campaigns(objective);
CREATE INDEX IF NOT EXISTS ix_meta_campaigns_created_at ON meta_campaigns(created_at);

-- -----------------------------------------------------------------------------
-- meta_ads - Individual ads with creative/visual information
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS meta_ads (
    id SERIAL PRIMARY KEY,
    ad_id VARCHAR(50) UNIQUE NOT NULL,
    campaign_id VARCHAR(50) NOT NULL REFERENCES meta_campaigns(campaign_id),
    ad_account_id VARCHAR(50) NOT NULL,
    adset_id VARCHAR(50),
    adset_name VARCHAR(500),
    ad_name VARCHAR(500) NOT NULL,
    status VARCHAR(50) NOT NULL,

    -- Creative information
    creative_id VARCHAR(50),
    headline TEXT,
    body TEXT,
    call_to_action_type VARCHAR(100),
    link_url VARCHAR(2048),
    landing_page_url VARCHAR(2048),

    -- Media - S3 URLs for stored visuals
    media_type VARCHAR(50),
    thumbnail_url VARCHAR(2048),
    preview_url VARCHAR(2048),
    video_url VARCHAR(2048),

    -- Meta quality metrics
    quality_ranking VARCHAR(50),
    engagement_rate_ranking VARCHAR(50),
    conversion_rate_ranking VARCHAR(50),

    created_time TIMESTAMP,
    updated_time TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS ix_meta_ads_ad_id ON meta_ads(ad_id);
CREATE INDEX IF NOT EXISTS ix_meta_ads_campaign_id ON meta_ads(campaign_id);
CREATE INDEX IF NOT EXISTS ix_meta_ads_ad_account_id ON meta_ads(ad_account_id);
CREATE INDEX IF NOT EXISTS ix_meta_ads_adset_id ON meta_ads(adset_id);
CREATE INDEX IF NOT EXISTS ix_meta_ads_status ON meta_ads(status);
CREATE INDEX IF NOT EXISTS ix_meta_ads_media_type ON meta_ads(media_type);
CREATE INDEX IF NOT EXISTS ix_meta_ads_cta ON meta_ads(call_to_action_type);
CREATE INDEX IF NOT EXISTS ix_meta_ads_created_at ON meta_ads(created_at);

-- -----------------------------------------------------------------------------
-- meta_ad_insights - Daily performance metrics
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS meta_ad_insights (
    id SERIAL PRIMARY KEY,
    ad_id VARCHAR(50) REFERENCES meta_ads(ad_id),
    campaign_id VARCHAR(50) NOT NULL REFERENCES meta_campaigns(campaign_id),
    ad_account_id VARCHAR(50) NOT NULL,
    adset_id VARCHAR(50),
    date DATE NOT NULL,

    -- Spend & reach metrics
    spend FLOAT DEFAULT 0,
    impressions INTEGER DEFAULT 0,
    reach INTEGER DEFAULT 0,
    frequency FLOAT DEFAULT 0,

    -- Engagement metrics
    clicks INTEGER DEFAULT 0,
    unique_clicks INTEGER DEFAULT 0,
    ctr FLOAT DEFAULT 0,
    cpc FLOAT DEFAULT 0,
    cpm FLOAT DEFAULT 0,

    -- Conversion metrics
    conversions INTEGER DEFAULT 0,
    leads INTEGER DEFAULT 0,
    landing_page_views INTEGER DEFAULT 0,
    cost_per_lead FLOAT DEFAULT 0,
    cost_per_conversion FLOAT DEFAULT 0,
    conversion_rate FLOAT DEFAULT 0,

    -- Video metrics
    video_views INTEGER DEFAULT 0,
    video_p25_watched INTEGER DEFAULT 0,
    video_p50_watched INTEGER DEFAULT 0,
    video_p75_watched INTEGER DEFAULT 0,
    video_p100_watched INTEGER DEFAULT 0,
    video_avg_time_watched FLOAT DEFAULT 0,

    -- Social metrics
    post_reactions INTEGER DEFAULT 0,
    post_comments INTEGER DEFAULT 0,
    post_shares INTEGER DEFAULT 0,
    post_saves INTEGER DEFAULT 0,

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_meta_insight_ad_date UNIQUE (ad_id, date)
);

CREATE INDEX IF NOT EXISTS ix_meta_ad_insights_ad_id ON meta_ad_insights(ad_id);
CREATE INDEX IF NOT EXISTS ix_meta_ad_insights_campaign_id ON meta_ad_insights(campaign_id);
CREATE INDEX IF NOT EXISTS ix_meta_ad_insights_ad_account_id ON meta_ad_insights(ad_account_id);
CREATE INDEX IF NOT EXISTS ix_meta_ad_insights_date ON meta_ad_insights(date);
CREATE INDEX IF NOT EXISTS ix_meta_ad_insights_campaign_date ON meta_ad_insights(campaign_id, date);

-- -----------------------------------------------------------------------------
-- meta_demographics - Demographic performance breakdown
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS meta_demographics (
    id SERIAL PRIMARY KEY,
    ad_account_id VARCHAR(50) NOT NULL,
    campaign_id VARCHAR(50),
    adset_id VARCHAR(50),
    ad_id VARCHAR(50),
    date DATE NOT NULL,

    -- Demographic dimensions
    age VARCHAR(20),
    gender VARCHAR(20),
    region VARCHAR(100),
    country VARCHAR(10),
    placement VARCHAR(100),
    device_platform VARCHAR(50),

    -- Metrics
    spend FLOAT DEFAULT 0,
    impressions INTEGER DEFAULT 0,
    reach INTEGER DEFAULT 0,
    clicks INTEGER DEFAULT 0,
    conversions INTEGER DEFAULT 0,
    leads INTEGER DEFAULT 0,
    ctr FLOAT DEFAULT 0,
    cpc FLOAT DEFAULT 0,
    cost_per_lead FLOAT DEFAULT 0,

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS ix_meta_demographics_ad_account_id ON meta_demographics(ad_account_id);
CREATE INDEX IF NOT EXISTS ix_meta_demographics_campaign_id ON meta_demographics(campaign_id);
CREATE INDEX IF NOT EXISTS ix_meta_demographics_date ON meta_demographics(date);
CREATE INDEX IF NOT EXISTS ix_meta_demographics_age ON meta_demographics(age);
CREATE INDEX IF NOT EXISTS ix_meta_demographics_gender ON meta_demographics(gender);
CREATE INDEX IF NOT EXISTS ix_meta_demographics_region ON meta_demographics(region);
CREATE INDEX IF NOT EXISTS ix_meta_demographics_age_gender ON meta_demographics(age, gender);

-- -----------------------------------------------------------------------------
-- meta_leads - Lead form submissions from Meta Ads
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS meta_leads (
    id SERIAL PRIMARY KEY,
    lead_id VARCHAR(50) UNIQUE NOT NULL,
    ad_account_id VARCHAR(50) NOT NULL,
    campaign_id VARCHAR(50),
    adset_id VARCHAR(50),
    ad_id VARCHAR(50),
    form_id VARCHAR(50),

    -- Lead information
    full_name VARCHAR(255),
    first_name VARCHAR(100),
    last_name VARCHAR(100),
    email VARCHAR(255),
    phone VARCHAR(50),
    city VARCHAR(100),
    state VARCHAR(100),
    zip_code VARCHAR(20),
    country VARCHAR(50),

    -- Custom form fields stored as JSON
    custom_fields JSONB,

    -- Platform info
    platform VARCHAR(50),
    device VARCHAR(50),

    -- Status tracking
    status VARCHAR(50) DEFAULT 'new',
    vob_verified BOOLEAN DEFAULT FALSE,
    admitted BOOLEAN DEFAULT FALSE,
    notes TEXT,

    -- Timestamps
    created_time TIMESTAMP NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS ix_meta_leads_lead_id ON meta_leads(lead_id);
CREATE INDEX IF NOT EXISTS ix_meta_leads_ad_account_id ON meta_leads(ad_account_id);
CREATE INDEX IF NOT EXISTS ix_meta_leads_campaign_id ON meta_leads(campaign_id);
CREATE INDEX IF NOT EXISTS ix_meta_leads_ad_id ON meta_leads(ad_id);
CREATE INDEX IF NOT EXISTS ix_meta_leads_email ON meta_leads(email);
CREATE INDEX IF NOT EXISTS ix_meta_leads_status ON meta_leads(status);
CREATE INDEX IF NOT EXISTS ix_meta_leads_created_time ON meta_leads(created_time);
CREATE INDEX IF NOT EXISTS ix_meta_leads_vob_verified ON meta_leads(vob_verified);

-- -----------------------------------------------------------------------------
-- Grant permissions (if needed)
-- -----------------------------------------------------------------------------
-- GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO postgres;
-- GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO postgres;

-- =============================================================================
-- END OF MIGRATION
-- =============================================================================
