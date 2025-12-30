-- Migration 011: Add provider NPI tracking to eligibility checks
-- Tracks which facility NPI was used in the eligibility request for accurate network determination

-- Add provider info fields to eligibility checks
ALTER TABLE ben_eligibility_checks ADD COLUMN IF NOT EXISTS provider_npi_used VARCHAR(10);
ALTER TABLE ben_eligibility_checks ADD COLUMN IF NOT EXISTS provider_name_used VARCHAR(255);
ALTER TABLE ben_eligibility_checks ADD COLUMN IF NOT EXISTS provider_taxonomy_used VARCHAR(20);

-- Add comments for documentation
COMMENT ON COLUMN ben_eligibility_checks.provider_npi_used IS 'Facility NPI sent in the 270 eligibility request';
COMMENT ON COLUMN ben_eligibility_checks.provider_name_used IS 'Facility name sent in the 270 eligibility request';
COMMENT ON COLUMN ben_eligibility_checks.provider_taxonomy_used IS 'Provider taxonomy code sent in the 270 eligibility request';
