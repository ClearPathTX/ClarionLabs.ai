-- Migration 009: Add additional benefit fields from Stedi API
-- These fields capture place of service, entity details, and quantity qualifier name

-- Add place of service fields (from eligibilityAdditionalInformation)
ALTER TABLE ben_benefits ADD COLUMN IF NOT EXISTS place_of_service VARCHAR(100);
ALTER TABLE ben_benefits ADD COLUMN IF NOT EXISTS place_of_service_code VARCHAR(10);

-- Add enhanced entity fields
ALTER TABLE ben_benefits ADD COLUMN IF NOT EXISTS entity_address JSONB;
ALTER TABLE ben_benefits ADD COLUMN IF NOT EXISTS entity_fax VARCHAR(50);
ALTER TABLE ben_benefits ADD COLUMN IF NOT EXISTS entity_contact_name VARCHAR(255);
ALTER TABLE ben_benefits ADD COLUMN IF NOT EXISTS entity_npi VARCHAR(20);
ALTER TABLE ben_benefits ADD COLUMN IF NOT EXISTS entity_taxonomy VARCHAR(20);

-- Add quantity qualifier name (human readable)
ALTER TABLE ben_benefits ADD COLUMN IF NOT EXISTS benefit_quantity_qualifier_name VARCHAR(100);

-- Add index for place of service queries
CREATE INDEX IF NOT EXISTS ix_ben_benefit_pos_code ON ben_benefits(place_of_service_code);

COMMENT ON COLUMN ben_benefits.place_of_service IS 'Place of service name (e.g., Inpatient Hospital, Outpatient, etc.)';
COMMENT ON COLUMN ben_benefits.place_of_service_code IS 'CMS Place of Service code (e.g., 21=Inpatient, 22=Outpatient)';
COMMENT ON COLUMN ben_benefits.entity_address IS 'Full address of related entity (JSON: address1, city, state, postalCode)';
COMMENT ON COLUMN ben_benefits.entity_fax IS 'Fax number for related entity (often authorization dept)';
COMMENT ON COLUMN ben_benefits.entity_contact_name IS 'Contact department name (e.g., AUTHORIZATION DEPARTMENT)';
COMMENT ON COLUMN ben_benefits.entity_npi IS 'NPI of related entity (PCP, specialist, etc.)';
COMMENT ON COLUMN ben_benefits.entity_taxonomy IS 'Provider taxonomy code (e.g., 207R00000X for Internal Medicine)';
COMMENT ON COLUMN ben_benefits.benefit_quantity_qualifier_name IS 'Human readable quantity type (e.g., Days, Visits, Hours)';
