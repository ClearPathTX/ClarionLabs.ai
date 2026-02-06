-- ============================================================================
-- CRM Enhancement: Salesforce-like Fields Migration
-- Database: clarion_postgres
-- Created: 2026-01-26
-- Description: Adds fields to match Salesforce lead form structure
-- ============================================================================

-- Closer/Lead Owner (separate from assigned_to which is for follow-up)
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS closer_user_id INTEGER;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS lead_owner_user_id INTEGER;

-- Call & Chat tracking
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS call_note TEXT;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS chat_id VARCHAR(100);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS last_activity_at TIMESTAMP;

-- Lead Status Flag (visual indicator - red/yellow/green)
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS lead_status_flag VARCHAR(20) DEFAULT 'none';

-- Disposition (outcome of contact attempt)
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS disposition VARCHAR(100);

-- Facility assignment
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS facility_id INTEGER;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS facility_name VARCHAR(255);

-- Referral tracking
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS referred_by VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS referral_source VARCHAR(100);

-- Hotlist (priority/flagged leads)
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS hotlist_note TEXT;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS is_hotlist BOOLEAN DEFAULT FALSE;

-- Alumni follow-up stage
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS alumni_followup_stage VARCHAR(50);

-- Form tracking
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS is_form BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS form_name VARCHAR(255);

-- Email opt-in
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS email_opt_in BOOLEAN DEFAULT FALSE;

-- ============================================================================
-- Indexes for Performance
-- ============================================================================

CREATE INDEX IF NOT EXISTS ix_crm_enhancement_closer ON crm_enhancement(closer_user_id);
CREATE INDEX IF NOT EXISTS ix_crm_enhancement_lead_owner ON crm_enhancement(lead_owner_user_id);
CREATE INDEX IF NOT EXISTS ix_crm_enhancement_facility ON crm_enhancement(facility_id);
CREATE INDEX IF NOT EXISTS ix_crm_enhancement_disposition ON crm_enhancement(disposition);
CREATE INDEX IF NOT EXISTS ix_crm_enhancement_is_hotlist ON crm_enhancement(is_hotlist) WHERE is_hotlist = TRUE;
CREATE INDEX IF NOT EXISTS ix_crm_enhancement_last_activity ON crm_enhancement(last_activity_at DESC);

-- ============================================================================
-- End of Migration
-- ============================================================================
