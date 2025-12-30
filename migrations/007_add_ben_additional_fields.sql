-- =============================================================================
-- B.E.N. Additional Fields Migration
-- Migration: 007_add_ben_additional_fields.sql
-- Database: clearpath_app_db
-- =============================================================================
-- Adds additional fields from Stedi 271 response that were not captured before
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Add subscriber/dependent info from response
-- -----------------------------------------------------------------------------
ALTER TABLE ben_eligibility_checks
    ADD COLUMN IF NOT EXISTS subscriber_name VARCHAR(255),
    ADD COLUMN IF NOT EXISTS subscriber_member_id VARCHAR(100),
    ADD COLUMN IF NOT EXISTS subscriber_group_number VARCHAR(100),
    ADD COLUMN IF NOT EXISTS subscriber_address JSONB,
    ADD COLUMN IF NOT EXISTS subscriber_dob_from_response DATE,
    ADD COLUMN IF NOT EXISTS subscriber_gender_from_response VARCHAR(10);

-- -----------------------------------------------------------------------------
-- Add dependent info (if patient is dependent)
-- -----------------------------------------------------------------------------
ALTER TABLE ben_eligibility_checks
    ADD COLUMN IF NOT EXISTS dependent_name VARCHAR(255),
    ADD COLUMN IF NOT EXISTS dependent_relationship VARCHAR(50),
    ADD COLUMN IF NOT EXISTS dependent_dob_from_response DATE;

-- -----------------------------------------------------------------------------
-- Add payer info from response
-- -----------------------------------------------------------------------------
ALTER TABLE ben_eligibility_checks
    ADD COLUMN IF NOT EXISTS payer_name_from_response VARCHAR(255),
    ADD COLUMN IF NOT EXISTS payer_id_from_response VARCHAR(100),
    ADD COLUMN IF NOT EXISTS payer_contact_info JSONB;

-- -----------------------------------------------------------------------------
-- Add additional plan details
-- -----------------------------------------------------------------------------
ALTER TABLE ben_eligibility_checks
    ADD COLUMN IF NOT EXISTS plan_number VARCHAR(100),
    ADD COLUMN IF NOT EXISTS group_number_from_response VARCHAR(100),
    ADD COLUMN IF NOT EXISTS group_name VARCHAR(255),
    ADD COLUMN IF NOT EXISTS plan_description TEXT,
    ADD COLUMN IF NOT EXISTS plan_network_id VARCHAR(100),
    ADD COLUMN IF NOT EXISTS plan_network_description VARCHAR(255),
    ADD COLUMN IF NOT EXISTS eligibility_begin_date DATE,
    ADD COLUMN IF NOT EXISTS eligibility_end_date DATE;

-- -----------------------------------------------------------------------------
-- Add out-of-network deductibles and OOP max
-- -----------------------------------------------------------------------------
ALTER TABLE ben_eligibility_checks
    ADD COLUMN IF NOT EXISTS ind_deductible_oon_total DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS ind_deductible_oon_met DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS ind_deductible_oon_remaining DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS fam_deductible_oon_total DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS fam_deductible_oon_met DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS fam_deductible_oon_remaining DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS ind_oop_oon_max DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS ind_oop_oon_met DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS ind_oop_oon_remaining DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS fam_oop_oon_max DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS fam_oop_oon_met DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS fam_oop_oon_remaining DECIMAL(10,2);

-- -----------------------------------------------------------------------------
-- Add out-of-network copay/coinsurance
-- -----------------------------------------------------------------------------
ALTER TABLE ben_eligibility_checks
    ADD COLUMN IF NOT EXISTS copay_oon_amount DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS coinsurance_oon_percent INTEGER,
    ADD COLUMN IF NOT EXISTS mh_copay_oon DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS mh_coinsurance_oon_percent INTEGER,
    ADD COLUMN IF NOT EXISTS sa_copay_oon DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS sa_coinsurance_oon_percent INTEGER;

-- -----------------------------------------------------------------------------
-- Add hospital/facility benefits
-- -----------------------------------------------------------------------------
ALTER TABLE ben_eligibility_checks
    ADD COLUMN IF NOT EXISTS hospital_inpatient_copay DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS hospital_inpatient_coinsurance INTEGER,
    ADD COLUMN IF NOT EXISTS hospital_outpatient_copay DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS hospital_outpatient_coinsurance INTEGER,
    ADD COLUMN IF NOT EXISTS urgent_care_copay DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS er_copay DECIMAL(10,2);

-- -----------------------------------------------------------------------------
-- Add pharmacy benefits
-- -----------------------------------------------------------------------------
ALTER TABLE ben_eligibility_checks
    ADD COLUMN IF NOT EXISTS pharmacy_deductible DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS pharmacy_deductible_remaining DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS rx_generic_copay DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS rx_brand_copay DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS rx_specialty_copay DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS rx_mail_order_copay DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS pbm_name VARCHAR(255),
    ADD COLUMN IF NOT EXISTS pbm_phone VARCHAR(50),
    ADD COLUMN IF NOT EXISTS pbm_member_id VARCHAR(100),
    ADD COLUMN IF NOT EXISTS drug_formulary_number VARCHAR(100);

-- -----------------------------------------------------------------------------
-- Add carve-out/behavioral health manager info
-- -----------------------------------------------------------------------------
ALTER TABLE ben_eligibility_checks
    ADD COLUMN IF NOT EXISTS mh_carveout_name VARCHAR(255),
    ADD COLUMN IF NOT EXISTS mh_carveout_phone VARCHAR(50),
    ADD COLUMN IF NOT EXISTS mh_carveout_member_id VARCHAR(100),
    ADD COLUMN IF NOT EXISTS sa_carveout_name VARCHAR(255),
    ADD COLUMN IF NOT EXISTS sa_carveout_phone VARCHAR(50),
    ADD COLUMN IF NOT EXISTS sa_carveout_member_id VARCHAR(100);

-- -----------------------------------------------------------------------------
-- Add lifetime/annual maximums
-- -----------------------------------------------------------------------------
ALTER TABLE ben_eligibility_checks
    ADD COLUMN IF NOT EXISTS lifetime_max DECIMAL(12,2),
    ADD COLUMN IF NOT EXISTS lifetime_remaining DECIMAL(12,2),
    ADD COLUMN IF NOT EXISTS annual_benefit_max DECIMAL(12,2),
    ADD COLUMN IF NOT EXISTS annual_benefit_remaining DECIMAL(12,2);

-- -----------------------------------------------------------------------------
-- Add MH/SA visit/day limits (out of network)
-- -----------------------------------------------------------------------------
ALTER TABLE ben_eligibility_checks
    ADD COLUMN IF NOT EXISTS mh_inpatient_days_oon_allowed INTEGER,
    ADD COLUMN IF NOT EXISTS mh_inpatient_days_oon_remaining INTEGER,
    ADD COLUMN IF NOT EXISTS mh_outpatient_visits_oon_allowed INTEGER,
    ADD COLUMN IF NOT EXISTS mh_outpatient_visits_oon_remaining INTEGER,
    ADD COLUMN IF NOT EXISTS sa_inpatient_days_oon_allowed INTEGER,
    ADD COLUMN IF NOT EXISTS sa_inpatient_days_oon_remaining INTEGER,
    ADD COLUMN IF NOT EXISTS sa_detox_days_oon_allowed INTEGER,
    ADD COLUMN IF NOT EXISTS sa_detox_days_oon_remaining INTEGER;

-- -----------------------------------------------------------------------------
-- Add residential treatment specific fields
-- -----------------------------------------------------------------------------
ALTER TABLE ben_eligibility_checks
    ADD COLUMN IF NOT EXISTS residential_days_allowed INTEGER,
    ADD COLUMN IF NOT EXISTS residential_days_used INTEGER,
    ADD COLUMN IF NOT EXISTS residential_days_remaining INTEGER,
    ADD COLUMN IF NOT EXISTS residential_copay DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS residential_coinsurance INTEGER;

-- -----------------------------------------------------------------------------
-- Add PHP/IOP specific fields
-- -----------------------------------------------------------------------------
ALTER TABLE ben_eligibility_checks
    ADD COLUMN IF NOT EXISTS php_days_allowed INTEGER,
    ADD COLUMN IF NOT EXISTS php_days_remaining INTEGER,
    ADD COLUMN IF NOT EXISTS php_copay DECIMAL(10,2),
    ADD COLUMN IF NOT EXISTS iop_days_allowed INTEGER,
    ADD COLUMN IF NOT EXISTS iop_days_remaining INTEGER,
    ADD COLUMN IF NOT EXISTS iop_copay DECIMAL(10,2);

-- -----------------------------------------------------------------------------
-- Add Medicare/Medicaid specific fields
-- -----------------------------------------------------------------------------
ALTER TABLE ben_eligibility_checks
    ADD COLUMN IF NOT EXISTS medicare_part VARCHAR(10),
    ADD COLUMN IF NOT EXISTS medicare_mbi VARCHAR(20),
    ADD COLUMN IF NOT EXISTS medicaid_recipient_id VARCHAR(50),
    ADD COLUMN IF NOT EXISTS is_medicare BOOLEAN DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS is_medicaid BOOLEAN DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS is_managed_care BOOLEAN DEFAULT FALSE;

-- -----------------------------------------------------------------------------
-- Add coordination of benefits info
-- -----------------------------------------------------------------------------
ALTER TABLE ben_eligibility_checks
    ADD COLUMN IF NOT EXISTS cob_indicator VARCHAR(50),
    ADD COLUMN IF NOT EXISTS other_insurance_info JSONB;

-- -----------------------------------------------------------------------------
-- Update ben_benefits table with additional fields
-- -----------------------------------------------------------------------------
ALTER TABLE ben_benefits
    ADD COLUMN IF NOT EXISTS plan_coverage VARCHAR(255),
    ADD COLUMN IF NOT EXISTS insurance_type_code VARCHAR(10),
    ADD COLUMN IF NOT EXISTS insurance_type VARCHAR(100),
    ADD COLUMN IF NOT EXISTS description TEXT,
    ADD COLUMN IF NOT EXISTS message_text TEXT,
    ADD COLUMN IF NOT EXISTS benefits_date_info JSONB,
    ADD COLUMN IF NOT EXISTS entity_identifier VARCHAR(50),
    ADD COLUMN IF NOT EXISTS entity_name VARCHAR(255),
    ADD COLUMN IF NOT EXISTS entity_member_id VARCHAR(100),
    ADD COLUMN IF NOT EXISTS entity_phone VARCHAR(50),
    ADD COLUMN IF NOT EXISTS entity_url VARCHAR(500);

-- -----------------------------------------------------------------------------
-- Add index for new fields that might be searched
-- -----------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_ben_checks_medicare ON ben_eligibility_checks(is_medicare) WHERE is_medicare = TRUE;
CREATE INDEX IF NOT EXISTS idx_ben_checks_medicaid ON ben_eligibility_checks(is_medicaid) WHERE is_medicaid = TRUE;
CREATE INDEX IF NOT EXISTS idx_ben_checks_group ON ben_eligibility_checks(group_number_from_response);

-- -----------------------------------------------------------------------------
-- Comments
-- -----------------------------------------------------------------------------
COMMENT ON COLUMN ben_eligibility_checks.subscriber_address IS 'JSON with line1, line2, city, state, zip from 271 response';
COMMENT ON COLUMN ben_eligibility_checks.payer_contact_info IS 'JSON with phone, fax, email, url from payer entity';
COMMENT ON COLUMN ben_eligibility_checks.mh_carveout_name IS 'Behavioral health carve-out company managing MH benefits';
COMMENT ON COLUMN ben_eligibility_checks.pbm_name IS 'Pharmacy Benefit Manager handling Rx benefits';
COMMENT ON COLUMN ben_eligibility_checks.other_insurance_info IS 'JSON with coordination of benefits details';
