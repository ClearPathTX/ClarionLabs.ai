-- Migration 012: Add facility_service_codes to users table
-- Allows facilities to configure which services they offer for B.E.N. eligibility checks

-- Add service codes array field
ALTER TABLE users ADD COLUMN IF NOT EXISTS facility_service_codes TEXT[];

-- Add comment for documentation
COMMENT ON COLUMN users.facility_service_codes IS 'Array of service type codes the facility offers (e.g., BJ=Residential SA, AI=Detox, MH=Mental Health)';
