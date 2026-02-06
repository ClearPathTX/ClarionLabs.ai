-- ============================================================================
-- CRM Phase 2: Full Salesforce Parity Migration
-- Database: clarion_postgres
-- Created: 2026-01-26
-- Description: Adds all fields to match Salesforce CPTS Lead record type
-- ============================================================================

-- ============================================================================
-- SECTION: Patient Information (Extended)
-- ============================================================================
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS caller_is_patient BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS patient_gender VARCHAR(50);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS patient_dob DATE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS patient_age INTEGER;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS patient_email_opt_in BOOLEAN DEFAULT FALSE;

-- ============================================================================
-- SECTION: Emergency Contacts
-- ============================================================================
-- Emergency Contact 1
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS ec1_name VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS ec1_phone VARCHAR(50);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS ec1_email VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS ec1_relationship VARCHAR(100);

-- Emergency Contact 2
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS ec2_name VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS ec2_phone VARCHAR(50);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS ec2_email VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS ec2_relationship VARCHAR(100);

-- ============================================================================
-- SECTION: Insurance Information
-- ============================================================================
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS verify_tx_link VARCHAR(500);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS insurance_name VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS insurance_picklist VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS policy_number VARCHAR(100);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS group_id VARCHAR(100);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS primary_subscriber VARCHAR(100);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS subscriber_dob DATE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS subscriber_employer VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS subscriber_ssn_encrypted VARCHAR(255);

-- ============================================================================
-- SECTION: VOB (Verification of Benefits) - Per Facility Checkboxes
-- ============================================================================
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS live_vob_maple_moon BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS live_vob_momentous BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS live_vob_quest2recovery BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS live_vob_spark_to_recovery BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS live_vob_simonds BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS live_vob_quest_bh BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS live_vob_forward_recovery BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS live_vob_new_beginnings BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS live_vob_bright_mission BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS live_vob_golden_road BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS live_vob_nectar BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS live_vob_pathways BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS live_vob_wellness_haven BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS live_vob_flagler BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS live_vob_prism BOOLEAN DEFAULT FALSE;

-- VOB Status
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS assessment_status VARCHAR(50);

-- ============================================================================
-- SECTION: Financials
-- ============================================================================
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS deductible DECIMAL(12, 2);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS deductible_met DECIMAL(12, 2);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS deductible_remaining DECIMAL(12, 2);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS coinsurance_percent DECIMAL(5, 2);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS copay DECIMAL(12, 2);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS out_of_pocket_max DECIMAL(12, 2);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS oop_met DECIMAL(12, 2);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS oop_remaining DECIMAL(12, 2);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS funds_collected DECIMAL(12, 2);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS financial_notes TEXT;

-- ============================================================================
-- SECTION: Travel Information
-- ============================================================================
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS travel_type VARCHAR(50); -- Pick-Up, Drop-Off
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS airport_location VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS departure_datetime TIMESTAMP;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS arrival_datetime TIMESTAMP;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS airline_flight VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS flight_route VARCHAR(500);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS appearance_description TEXT;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS travel_notes TEXT;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS flight_cost DECIMAL(12, 2);

-- Flight Details
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS airline_name VARCHAR(100);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS flight_number VARCHAR(50);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS flight_confirmation VARCHAR(100);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS arrival_city_state VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS departure_city_state VARCHAR(255);

-- ============================================================================
-- SECTION: Admit Alert
-- ============================================================================
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS first_name_last_initial VARCHAR(100);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS projected_admit_datetime TIMESTAMP;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS projected_discharge_plan VARCHAR(100);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS discussed_treatment_plan VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS how_pt_remaining_insured VARCHAR(100);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS needs_fmla_cobra VARCHAR(50);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS special_notes TEXT;

-- Clinical Info
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS substance_usage VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS prior_treatment TEXT;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS medical_issues TEXT;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS psych_issues TEXT;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS current_medications TEXT;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS current_legal_issues TEXT;

-- Admit Alert Checkboxes (Per Facility)
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS admit_alert_maple_moon BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS admit_alert_momentous BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS admit_alert_quest2recovery BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS admit_alert_spark_to_recovery BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS admit_alert_simonds BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS admit_alert_quest_bh BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS admit_alert_forward_recovery BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS admit_alert_new_beginnings BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS admit_alert_nectar BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS admit_alert_pathways BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS admit_alert_wellness_haven BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS admit_alert_flagler BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS admit_alert_prism BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS admit_alert_golden_road BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS admit_alert_west_hollywood BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS admit_alert_mindfree BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS admit_alert_bright_mission BOOLEAN DEFAULT FALSE;

-- ============================================================================
-- SECTION: Business Development
-- ============================================================================
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS reason_for_refer_out TEXT;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS referred_to VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS facility_buckets VARCHAR(500);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS did_pt_admit BOOLEAN;

-- ============================================================================
-- SECTION: Marketing Data / UTM Tracking
-- ============================================================================
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS marketing_phone VARCHAR(50);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS conversion_time TIMESTAMP;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS utm_source VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS utm_medium VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS utm_campaign VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS campid VARCHAR(100);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS adgid VARCHAR(100);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS utm_term VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS utm_content VARCHAR(255);

-- Click IDs
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS gbraid VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS wbraid VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS facebook_lead_id VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS facebook_click_id VARCHAR(255);

-- Call Tracking
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS missed_call BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS last_missed_call_datetime TIMESTAMP;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS landing_url_ctm TEXT;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS meta_chat_url TEXT;

-- ============================================================================
-- SECTION: Additional Information
-- ============================================================================
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS ctm_call_id VARCHAR(100);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS patient_name VARCHAR(255);

-- ============================================================================
-- SECTION: System Information
-- ============================================================================
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS company VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS lead_record_type VARCHAR(100);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS ad_campaign_name VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS ad_group_assignment VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS last_modified_by_user_id INTEGER;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS last_modified_at TIMESTAMP;

-- ============================================================================
-- Indexes for Performance
-- ============================================================================
CREATE INDEX IF NOT EXISTS ix_crm_enhancement_insurance ON crm_enhancement(insurance_name);
CREATE INDEX IF NOT EXISTS ix_crm_enhancement_vob_status ON crm_enhancement(vob_status);
CREATE INDEX IF NOT EXISTS ix_crm_enhancement_projected_admit ON crm_enhancement(projected_admit_datetime);
CREATE INDEX IF NOT EXISTS ix_crm_enhancement_substance ON crm_enhancement(substance_usage);
CREATE INDEX IF NOT EXISTS ix_crm_enhancement_utm_source ON crm_enhancement(utm_source);
CREATE INDEX IF NOT EXISTS ix_crm_enhancement_utm_campaign ON crm_enhancement(utm_campaign);
CREATE INDEX IF NOT EXISTS ix_crm_enhancement_fb_lead_id ON crm_enhancement(facebook_lead_id);

-- ============================================================================
-- End of Migration
-- ============================================================================
