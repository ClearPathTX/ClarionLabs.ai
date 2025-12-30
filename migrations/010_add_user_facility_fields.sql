-- Migration 010: Add facility/provider fields to users table
-- These fields allow each user to configure their facility's NPI and info for insurance eligibility checks

-- Add facility info fields to users table
ALTER TABLE users ADD COLUMN IF NOT EXISTS facility_name VARCHAR(255);
ALTER TABLE users ADD COLUMN IF NOT EXISTS facility_npi VARCHAR(10);
ALTER TABLE users ADD COLUMN IF NOT EXISTS facility_taxonomy VARCHAR(20);
ALTER TABLE users ADD COLUMN IF NOT EXISTS facility_address VARCHAR(500);
ALTER TABLE users ADD COLUMN IF NOT EXISTS facility_phone VARCHAR(20);
ALTER TABLE users ADD COLUMN IF NOT EXISTS facility_tax_id VARCHAR(20);

-- Add comments for documentation
COMMENT ON COLUMN users.facility_name IS 'Legal business name of the facility';
COMMENT ON COLUMN users.facility_npi IS '10-digit National Provider Identifier';
COMMENT ON COLUMN users.facility_taxonomy IS 'Provider taxonomy code (e.g., 261QR0405X for Residential Substance Abuse)';
COMMENT ON COLUMN users.facility_address IS 'Full facility address';
COMMENT ON COLUMN users.facility_phone IS 'Facility contact phone number';
COMMENT ON COLUMN users.facility_tax_id IS 'Tax ID / EIN (optional)';
