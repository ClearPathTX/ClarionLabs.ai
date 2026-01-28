-- ============================================================================
-- Power Dialer Leads: CRM Enhancement Fields Migration
-- Database: clarion_postgres
-- Created: 2026-01-26
-- Description: Adds CRM-like editable fields to power_dialer_leads for Meta leads
-- ============================================================================

-- Contact Information (Patient's contact or caller's contact)
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS contact_name VARCHAR(255);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS contact_phone VARCHAR(50);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS contact_email VARCHAR(255);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS contact_address TEXT;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS contact_city VARCHAR(100);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS contact_state VARCHAR(50);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS contact_zip VARCHAR(20);

-- Patient Information
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS patient_name VARCHAR(255);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS patient_dob DATE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS patient_gender VARCHAR(50);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS patient_age INTEGER;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS caller_is_patient BOOLEAN DEFAULT FALSE;

-- Emergency Contacts
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS ec1_name VARCHAR(255);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS ec1_phone VARCHAR(50);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS ec1_email VARCHAR(255);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS ec1_relationship VARCHAR(100);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS ec2_name VARCHAR(255);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS ec2_phone VARCHAR(50);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS ec2_email VARCHAR(255);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS ec2_relationship VARCHAR(100);

-- Insurance Information
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS insurance_name VARCHAR(255);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS policy_number VARCHAR(100);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS group_id VARCHAR(100);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS primary_subscriber VARCHAR(100);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS subscriber_dob DATE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS verify_tx_link VARCHAR(500);

-- VOB Per-Facility Checkboxes
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS live_vob_maple_moon BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS live_vob_momentous BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS live_vob_quest2recovery BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS live_vob_spark_to_recovery BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS live_vob_simonds BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS live_vob_quest_bh BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS live_vob_forward_recovery BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS live_vob_new_beginnings BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS live_vob_bright_mission BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS live_vob_golden_road BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS live_vob_nectar BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS live_vob_pathways BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS live_vob_wellness_haven BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS live_vob_flagler BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS live_vob_prism BOOLEAN DEFAULT FALSE;

-- VOB Status
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS vob_verified BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS vob_status VARCHAR(50);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS assessment_status VARCHAR(50);

-- B.E.N. Integration Fields
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS ben_patient_id VARCHAR(36);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS ben_eligibility_check_id VARCHAR(36);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS ben_payer_name VARCHAR(255);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS ben_plan_name VARCHAR(255);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS ben_coverage_status VARCHAR(50);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS ben_is_active BOOLEAN;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS ben_deductible_remaining NUMERIC(12, 2);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS ben_oop_remaining NUMERIC(12, 2);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS ben_copay_amount NUMERIC(12, 2);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS ben_coinsurance_percent NUMERIC(5, 2);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS ben_prior_auth_required BOOLEAN;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS vob_checked_at TIMESTAMP;

-- Financials
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS rate FLOAT;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS deductible NUMERIC(12, 2);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS deductible_met NUMERIC(12, 2);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS deductible_remaining NUMERIC(12, 2);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS coinsurance_percent NUMERIC(5, 2);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS copay NUMERIC(12, 2);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS out_of_pocket_max NUMERIC(12, 2);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS oop_met NUMERIC(12, 2);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS oop_remaining NUMERIC(12, 2);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS funds_collected NUMERIC(12, 2);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS financial_notes TEXT;

-- Admit Alert
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS admitted BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS projected_admit_datetime TIMESTAMP;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS projected_discharge_plan VARCHAR(100);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS special_notes TEXT;

-- Admit Alert Per-Facility Checkboxes
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS admit_alert_maple_moon BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS admit_alert_momentous BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS admit_alert_quest2recovery BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS admit_alert_spark_to_recovery BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS admit_alert_simonds BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS admit_alert_quest_bh BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS admit_alert_forward_recovery BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS admit_alert_new_beginnings BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS admit_alert_nectar BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS admit_alert_pathways BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS admit_alert_wellness_haven BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS admit_alert_flagler BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS admit_alert_prism BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS admit_alert_golden_road BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS admit_alert_west_hollywood BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS admit_alert_mindfree BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS admit_alert_bright_mission BOOLEAN DEFAULT FALSE;

-- Notes and Disposition
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS notes TEXT;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS call_note TEXT;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS disposition VARCHAR(100);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS hotlist_note TEXT;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS is_hotlist BOOLEAN DEFAULT FALSE;

-- Status tracking
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS status VARCHAR(100);
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS lead_source VARCHAR(100);

-- ============================================================================
-- Indexes for Performance
-- ============================================================================

CREATE INDEX IF NOT EXISTS ix_power_dialer_vob_verified ON power_dialer_leads(vob_verified);
CREATE INDEX IF NOT EXISTS ix_power_dialer_admitted ON power_dialer_leads(admitted);
CREATE INDEX IF NOT EXISTS ix_power_dialer_ben_patient ON power_dialer_leads(ben_patient_id);

-- ============================================================================
-- End of Migration
-- ============================================================================
