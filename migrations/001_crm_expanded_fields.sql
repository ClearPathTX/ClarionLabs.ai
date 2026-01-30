-- ============================================================================
-- CRM Enhancement: Expanded Fields Migration
-- Database: clarion_postgres
-- Created: 2026-01-26
-- Description: Adds contact info, tracking, soft-delete, and scoring fields
-- ============================================================================

-- Contact Information Fields
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS contact_name VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS contact_phone VARCHAR(50);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS contact_email VARCHAR(255);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS contact_address TEXT;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS contact_city VARCHAR(100);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS contact_state VARCHAR(50);
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS contact_zip VARCHAR(20);

-- Assignment & Follow-up Tracking
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS assigned_to_user_id INTEGER;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS next_follow_up_at TIMESTAMP;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS follow_up_notes TEXT;

-- Custom Fields (JSONB for flexibility)
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS custom_fields JSONB DEFAULT '{}';

-- Manual Entry Tracking
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS is_manual_entry BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS created_by_user_id INTEGER;

-- Soft Delete Support
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS is_deleted BOOLEAN DEFAULT FALSE;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS deleted_by_user_id INTEGER;

-- Lead Scoring
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS lead_score INTEGER DEFAULT 0;
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS score_breakdown JSONB DEFAULT '{}';

-- Updated timestamp
ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP DEFAULT NOW();

-- ============================================================================
-- Indexes for Performance
-- ============================================================================

CREATE INDEX IF NOT EXISTS ix_crm_enhancement_assigned_to ON crm_enhancement(assigned_to_user_id);
CREATE INDEX IF NOT EXISTS ix_crm_enhancement_is_deleted ON crm_enhancement(is_deleted);
CREATE INDEX IF NOT EXISTS ix_crm_enhancement_lead_score ON crm_enhancement(lead_score DESC);
CREATE INDEX IF NOT EXISTS ix_crm_enhancement_next_follow_up ON crm_enhancement(next_follow_up_at);
CREATE INDEX IF NOT EXISTS ix_crm_enhancement_contact_phone ON crm_enhancement(contact_phone);
CREATE INDEX IF NOT EXISTS ix_crm_enhancement_contact_email ON crm_enhancement(contact_email);
CREATE INDEX IF NOT EXISTS ix_crm_enhancement_is_manual ON crm_enhancement(is_manual_entry);

-- Composite index for common query patterns (active leads by status)
CREATE INDEX IF NOT EXISTS ix_crm_enhancement_active_status ON crm_enhancement(is_deleted, status)
    WHERE is_deleted = FALSE;

-- ============================================================================
-- Also update power_dialer_leads table with similar fields
-- ============================================================================

ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS is_deleted BOOLEAN DEFAULT FALSE;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS deleted_by_user_id INTEGER;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS lead_score INTEGER DEFAULT 0;
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS score_breakdown JSONB DEFAULT '{}';
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS custom_fields JSONB DEFAULT '{}';
ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP DEFAULT NOW();

CREATE INDEX IF NOT EXISTS ix_power_dialer_leads_is_deleted ON power_dialer_leads(is_deleted);
CREATE INDEX IF NOT EXISTS ix_power_dialer_leads_lead_score ON power_dialer_leads(lead_score DESC);

-- ============================================================================
-- End of Migration
-- ============================================================================
