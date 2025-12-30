-- Migration: Add Body Text Grading Fields to ad_grades
-- Description: Extends ad_grades to include detailed body text analysis scores
-- Created: 2024-12-29

-- ============================================================================
-- Add body text grading columns to ad_grades
-- ============================================================================

-- Headline analysis scores
ALTER TABLE ad_grades ADD COLUMN IF NOT EXISTS headline_score FLOAT;
ALTER TABLE ad_grades ADD COLUMN IF NOT EXISTS headline_length INT;
ALTER TABLE ad_grades ADD COLUMN IF NOT EXISTS headline_structure VARCHAR(50);  -- question, action_start, direct_address, numbers
ALTER TABLE ad_grades ADD COLUMN IF NOT EXISTS headline_patterns JSONB;  -- Pattern categories detected

-- Body text analysis scores
ALTER TABLE ad_grades ADD COLUMN IF NOT EXISTS body_score FLOAT;
ALTER TABLE ad_grades ADD COLUMN IF NOT EXISTS body_length INT;
ALTER TABLE ad_grades ADD COLUMN IF NOT EXISTS body_sentence_count INT;
ALTER TABLE ad_grades ADD COLUMN IF NOT EXISTS body_opening_pattern VARCHAR(50);  -- empathy_hook, question_hook, action_hook, benefit_hook, credibility_hook
ALTER TABLE ad_grades ADD COLUMN IF NOT EXISTS body_has_cta BOOLEAN DEFAULT FALSE;
ALTER TABLE ad_grades ADD COLUMN IF NOT EXISTS body_has_social_proof BOOLEAN DEFAULT FALSE;
ALTER TABLE ad_grades ADD COLUMN IF NOT EXISTS body_patterns JSONB;  -- Pattern categories detected

-- CTA analysis
ALTER TABLE ad_grades ADD COLUMN IF NOT EXISTS cta_type VARCHAR(50);
ALTER TABLE ad_grades ADD COLUMN IF NOT EXISTS cta_score FLOAT;

-- Copy-performance correlation
ALTER TABLE ad_grades ADD COLUMN IF NOT EXISTS headline_vs_optimal FLOAT;  -- How close to optimal length (-100 to +100)
ALTER TABLE ad_grades ADD COLUMN IF NOT EXISTS body_vs_optimal FLOAT;      -- How close to optimal length (-100 to +100)
ALTER TABLE ad_grades ADD COLUMN IF NOT EXISTS copy_formula_match VARCHAR(100);  -- The winning formula detected

-- Text quality metrics
ALTER TABLE ad_grades ADD COLUMN IF NOT EXISTS readability_score FLOAT;  -- 0-100 based on Flesch-Kincaid or similar
ALTER TABLE ad_grades ADD COLUMN IF NOT EXISTS keyword_match_score FLOAT;  -- How many top-performing keywords are used

-- ============================================================================
-- Create indexes for new columns
-- ============================================================================

CREATE INDEX IF NOT EXISTS idx_ad_grades_headline_score ON ad_grades(headline_score DESC) WHERE headline_score IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_ad_grades_body_score ON ad_grades(body_score DESC) WHERE body_score IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_ad_grades_opening_pattern ON ad_grades(body_opening_pattern) WHERE body_opening_pattern IS NOT NULL;

-- ============================================================================
-- Update the grade history view to include copy metrics
-- ============================================================================

CREATE OR REPLACE VIEW ad_grade_history AS
SELECT
    account_id,
    ad_id,
    grade_date,
    overall_grade,
    overall_score,
    visual_score,
    performance_score,
    headline_score,
    body_score,
    message_clarity_score,
    current_ctr,
    current_cpl,
    headline_structure,
    body_opening_pattern
FROM ad_grades
ORDER BY account_id, ad_id, graded_at DESC;

-- ============================================================================
-- Create view for copy performance analysis
-- ============================================================================

CREATE OR REPLACE VIEW ad_copy_analysis AS
SELECT
    account_id,
    ad_id,
    grade_date,
    headline_score,
    headline_length,
    headline_structure,
    headline_vs_optimal,
    body_score,
    body_length,
    body_sentence_count,
    body_opening_pattern,
    body_has_cta,
    body_has_social_proof,
    copy_formula_match,
    readability_score,
    keyword_match_score,
    current_cpl,
    current_ctr,
    overall_score
FROM ad_grades
WHERE headline_score IS NOT NULL OR body_score IS NOT NULL
ORDER BY account_id, graded_at DESC;

-- ============================================================================
-- Comments
-- ============================================================================

COMMENT ON COLUMN ad_grades.headline_score IS 'Score 0-100 for headline effectiveness based on learned patterns';
COMMENT ON COLUMN ad_grades.headline_structure IS 'Detected headline structure: question, action_start, direct_address, numbers';
COMMENT ON COLUMN ad_grades.body_score IS 'Score 0-100 for body text effectiveness based on learned patterns';
COMMENT ON COLUMN ad_grades.body_opening_pattern IS 'Opening pattern: empathy_hook, question_hook, action_hook, benefit_hook, credibility_hook';
COMMENT ON COLUMN ad_grades.body_has_cta IS 'Whether body text ends with a call to action';
COMMENT ON COLUMN ad_grades.body_has_social_proof IS 'Whether body text includes social proof elements';
COMMENT ON COLUMN ad_grades.copy_formula_match IS 'The winning formula this copy follows (e.g., Empathy Hook -> Support -> CTA)';
COMMENT ON COLUMN ad_grades.headline_vs_optimal IS 'Percentage deviation from optimal headline length (-100 too short, +100 too long)';
COMMENT ON COLUMN ad_grades.body_vs_optimal IS 'Percentage deviation from optimal body length';
COMMENT ON VIEW ad_copy_analysis IS 'Analysis view for copy performance with all text metrics';
