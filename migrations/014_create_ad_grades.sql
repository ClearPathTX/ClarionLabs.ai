-- Migration: Create Ad Grades table for daily ad quality grading
-- This stores grades for ads based on visual analysis and performance patterns

CREATE TABLE IF NOT EXISTS ad_grades (
    id SERIAL PRIMARY KEY,
    account_id VARCHAR(50) NOT NULL,
    ad_id VARCHAR(50) NOT NULL,
    image_hash VARCHAR(100),

    -- Overall grade
    overall_grade CHAR(1) NOT NULL,              -- A, B, C, D, F
    overall_score FLOAT NOT NULL,                 -- 0-100 numeric score

    -- Component scores (each 0-100)
    visual_score FLOAT,                           -- Based on image analysis
    performance_score FLOAT,                      -- Based on CTR, CPL, etc.
    message_clarity_score FLOAT,                  -- Text readability, CTA strength
    emotional_appeal_score FLOAT,                 -- Mood, face emotions, warmth
    brand_consistency_score FLOAT,                -- Logo, brand colors

    -- Pattern matches
    positive_patterns JSONB,                      -- Patterns that help performance
    negative_patterns JSONB,                      -- Patterns that hurt performance

    -- Recommendations
    strengths JSONB,                              -- What the ad does well
    weaknesses JSONB,                             -- What could be improved
    recommendations JSONB,                        -- Specific action items

    -- Performance context at time of grading
    current_ctr FLOAT,
    current_cpl FLOAT,
    current_spend FLOAT,
    current_leads INT,
    current_impressions INT,

    -- Comparison to account average
    ctr_vs_avg FLOAT,                             -- Percentage above/below account avg
    cpl_vs_avg FLOAT,                             -- Percentage above/below account avg

    -- Metadata
    grading_model VARCHAR(50),                    -- Which model/version was used
    grade_date DATE DEFAULT CURRENT_DATE,         -- Date of grading (for uniqueness)
    graded_at TIMESTAMP DEFAULT NOW(),
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),

    UNIQUE(account_id, ad_id, grade_date)         -- One grade per ad per day
);

-- Indexes for efficient querying
CREATE INDEX idx_ad_grades_account ON ad_grades(account_id);
CREATE INDEX idx_ad_grades_ad ON ad_grades(ad_id);
CREATE INDEX idx_ad_grades_grade ON ad_grades(overall_grade);
CREATE INDEX idx_ad_grades_score ON ad_grades(overall_score DESC);
CREATE INDEX idx_ad_grades_date ON ad_grades(graded_at DESC);
CREATE INDEX idx_ad_grades_image ON ad_grades(image_hash);

-- Grade history view for tracking improvement over time
CREATE OR REPLACE VIEW ad_grade_history AS
SELECT
    account_id,
    ad_id,
    grade_date,
    overall_grade,
    overall_score,
    visual_score,
    performance_score,
    current_ctr,
    current_cpl
FROM ad_grades
ORDER BY account_id, ad_id, graded_at DESC;

-- Comments
COMMENT ON TABLE ad_grades IS 'Stores daily quality grades for ads based on visual analysis and performance patterns';
COMMENT ON COLUMN ad_grades.overall_grade IS 'Letter grade A-F based on overall_score';
COMMENT ON COLUMN ad_grades.positive_patterns IS 'Visual patterns that correlate with good performance';
COMMENT ON COLUMN ad_grades.negative_patterns IS 'Visual patterns that correlate with poor performance';
