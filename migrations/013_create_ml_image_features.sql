-- Migration: Create ML Image Features table for visual pattern analysis
-- This stores extracted visual features from ad images for ML analysis

CREATE TABLE IF NOT EXISTS ml_image_features (
    id SERIAL PRIMARY KEY,
    account_id VARCHAR(50) NOT NULL,
    image_hash VARCHAR(100) NOT NULL,

    -- Color analysis
    dominant_colors JSONB,           -- [{"hex": "#1a5f7a", "name": "teal", "percentage": 0.4}]
    color_temperature VARCHAR(20),   -- warm/cool/neutral
    contrast_level VARCHAR(20),      -- low/medium/high
    brightness VARCHAR(20),          -- dark/medium/bright

    -- People/faces
    has_people BOOLEAN DEFAULT FALSE,
    people_count INT DEFAULT 0,
    has_faces BOOLEAN DEFAULT FALSE,
    face_count INT DEFAULT 0,
    emotions JSONB,                  -- ["happy", "hopeful", "confident"]
    demographics JSONB,              -- {"age_range": "30-45", "gender": "mixed"}

    -- Text overlay analysis
    has_text_overlay BOOLEAN DEFAULT FALSE,
    text_amount VARCHAR(20),         -- none/minimal/moderate/heavy
    text_readability VARCHAR(20),    -- poor/fair/good/excellent
    text_content TEXT,               -- Extracted text from image

    -- Content/objects
    main_subject VARCHAR(100),       -- "person", "nature", "building", "abstract"
    objects_detected JSONB,          -- ["phone", "sunset", "family", "beach"]
    scene_type VARCHAR(50),          -- indoor/outdoor/abstract/mixed

    -- Style analysis
    image_style VARCHAR(50),         -- photo/illustration/graphic/mixed
    image_quality VARCHAR(20),       -- low/medium/high/professional
    mood VARCHAR(50),                -- professional/casual/urgent/warm/hopeful/clinical
    visual_complexity VARCHAR(20),   -- simple/moderate/complex

    -- Composition
    layout_type VARCHAR(50),         -- centered/rule-of-thirds/asymmetric/full-bleed
    focal_point VARCHAR(50),         -- center/left/right/top/bottom
    whitespace_amount VARCHAR(20),   -- minimal/moderate/abundant

    -- Brand elements
    has_logo BOOLEAN DEFAULT FALSE,
    logo_position VARCHAR(50),       -- top-left/top-right/bottom-left/bottom-right/center
    brand_colors_present BOOLEAN DEFAULT FALSE,

    -- Raw analysis from Claude
    raw_analysis JSONB,              -- Full JSON response from Claude Vision
    analysis_model VARCHAR(50),      -- Which model was used
    analysis_confidence FLOAT,       -- Confidence score 0-1

    -- Performance metrics (copied for easy correlation)
    avg_cpl FLOAT,
    avg_ctr FLOAT,
    total_spend FLOAT,
    total_impressions INT,
    total_clicks INT,
    total_leads INT,
    ads_using_image INT,

    -- Timestamps
    analyzed_at TIMESTAMP DEFAULT NOW(),
    performance_updated_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),

    UNIQUE(account_id, image_hash)
);

-- Indexes for efficient querying
CREATE INDEX idx_ml_image_features_account ON ml_image_features(account_id);
CREATE INDEX idx_ml_image_features_mood ON ml_image_features(mood);
CREATE INDEX idx_ml_image_features_style ON ml_image_features(image_style);
CREATE INDEX idx_ml_image_features_has_faces ON ml_image_features(has_faces);
CREATE INDEX idx_ml_image_features_cpl ON ml_image_features(avg_cpl) WHERE avg_cpl IS NOT NULL;

-- Store discovered patterns per account
CREATE TABLE IF NOT EXISTS ml_visual_patterns (
    id SERIAL PRIMARY KEY,
    account_id VARCHAR(50) NOT NULL,

    pattern_type VARCHAR(50) NOT NULL,  -- 'color', 'face', 'mood', 'style', 'text', 'composition'
    pattern_name VARCHAR(100) NOT NULL, -- e.g., "blue_tones", "has_faces", "minimal_text"

    -- Pattern statistics
    top_performer_percentage FLOAT,     -- % of top performers with this pattern
    bottom_performer_percentage FLOAT,  -- % of bottom performers with this pattern
    lift_percentage FLOAT,              -- How much better top performers are

    -- Performance correlation
    avg_cpl_with_pattern FLOAT,
    avg_cpl_without_pattern FLOAT,
    avg_ctr_with_pattern FLOAT,
    avg_ctr_without_pattern FLOAT,

    sample_size INT,                    -- Number of images analyzed
    confidence_score FLOAT,             -- Statistical confidence 0-1

    insight_text TEXT,                  -- Human-readable insight
    recommendation TEXT,                -- What to do about it

    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),

    UNIQUE(account_id, pattern_type, pattern_name)
);

CREATE INDEX idx_ml_visual_patterns_account ON ml_visual_patterns(account_id);
CREATE INDEX idx_ml_visual_patterns_lift ON ml_visual_patterns(lift_percentage DESC);

-- Comments
COMMENT ON TABLE ml_image_features IS 'Stores visual features extracted from ad images using Claude Vision for ML analysis';
COMMENT ON TABLE ml_visual_patterns IS 'Stores discovered visual patterns that correlate with ad performance';
