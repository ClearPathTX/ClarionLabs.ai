-- =============================================================================
-- AI Outbound Calling System Database Schema
-- Migration: 018_create_outbound_calling_tables.sql
-- Database: clearpath_app_db
--
-- HIPAA Compliant: Call data stored locally, Vapi configured with hipaaEnabled
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Table: outbound_facilities
-- Treatment facilities with their own AI assistants and transfer numbers
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS outbound_facilities (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Facility info
    name VARCHAR(255) NOT NULL,                   -- "Forward Recovery"
    location VARCHAR(255),                        -- "Miami, FL"

    -- Transfer settings
    transfer_phone VARCHAR(20) NOT NULL,          -- Admissions line for this facility
    transfer_hours_start TIME DEFAULT '10:00',    -- Transfer hours start
    transfer_hours_end TIME DEFAULT '20:00',      -- Transfer hours end (8 PM)
    transfer_timezone VARCHAR(50) DEFAULT 'America/New_York',

    -- Vapi assistant for this facility
    vapi_assistant_id VARCHAR(255),               -- Custom AI script per facility

    -- Status
    is_active BOOLEAN DEFAULT TRUE,

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_facilities_active ON outbound_facilities(is_active);

-- -----------------------------------------------------------------------------
-- Table: outbound_phone_numbers
-- National phone number pool for local presence (matched to lead's area code)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS outbound_phone_numbers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Vapi phone number info
    vapi_phone_number_id VARCHAR(255) NOT NULL,   -- Vapi's ID for this number
    phone_number VARCHAR(20) NOT NULL,            -- +1 (305) 100-0001

    -- Location info for matching
    area_code VARCHAR(10) NOT NULL,               -- "305"
    state VARCHAR(2),                             -- "FL"
    city VARCHAR(100),                            -- "Miami"

    -- Usage tracking
    calls_today INTEGER DEFAULT 0,
    calls_total INTEGER DEFAULT 0,
    last_used_at TIMESTAMP,
    last_reset_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    -- Limits
    max_calls_per_day INTEGER DEFAULT 200,        -- Avoid spam flagging

    -- Status
    is_active BOOLEAN DEFAULT TRUE,
    flagged_as_spam BOOLEAN DEFAULT FALSE,
    flagged_at TIMESTAMP,

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_phone_numbers_area_code ON outbound_phone_numbers(area_code, is_active);
CREATE INDEX idx_phone_numbers_state ON outbound_phone_numbers(state, is_active);
CREATE INDEX idx_phone_numbers_usage ON outbound_phone_numbers(calls_today, is_active);

-- -----------------------------------------------------------------------------
-- Table: vapi_assistants
-- AI assistant configurations (managed via API, stored locally for HIPAA)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS vapi_assistants (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Vapi reference
    vapi_assistant_id VARCHAR(255) UNIQUE,        -- ID from Vapi

    -- Basic info
    name VARCHAR(255) NOT NULL,                   -- "Clear Path Intake Agent"
    facility_id UUID REFERENCES outbound_facilities(id) ON DELETE SET NULL,

    -- Script Configuration
    system_prompt TEXT NOT NULL,                  -- Full AI instructions
    first_message TEXT NOT NULL,                  -- Opening line

    -- Voice Settings
    voice_provider VARCHAR(50) DEFAULT '11labs',  -- "11labs", "playht", "openai"
    voice_id VARCHAR(100) DEFAULT 'jennifer',     -- Voice ID from provider

    -- Call Settings
    recording_enabled BOOLEAN DEFAULT TRUE,       -- We store recordings locally (HIPAA)
    transcription_enabled BOOLEAN DEFAULT TRUE,   -- We store transcripts locally (HIPAA)
    max_duration_seconds INTEGER DEFAULT 600,     -- 10 min max

    -- HIPAA Settings
    hipaa_enabled BOOLEAN DEFAULT TRUE,           -- Enable HIPAA mode on Vapi

    -- Transfer Settings
    transfer_phone VARCHAR(20),                   -- Default transfer number
    transfer_message TEXT DEFAULT 'I''m transferring you to our admissions team now. Please hold.',

    -- Qualification Schema (JSON)
    qualification_questions JSONB,                -- Questions to ask
    qualification_criteria JSONB,                 -- What makes a lead qualified

    -- Analysis schema for structured data extraction
    analysis_schema JSONB,

    -- Status
    is_active BOOLEAN DEFAULT TRUE,

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_assistants_facility ON vapi_assistants(facility_id);
CREATE INDEX idx_assistants_active ON vapi_assistants(is_active);

-- -----------------------------------------------------------------------------
-- Table: outbound_call_configs
-- Configuration for Google Sheet polling and call settings
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS outbound_call_configs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Config scope
    google_sheet_id VARCHAR(255) UNIQUE,          -- NULL = global config
    google_sheet_name VARCHAR(255) DEFAULT 'Sheet1',
    name VARCHAR(255) NOT NULL,                   -- Config name

    -- Facility assignment
    facility_id UUID REFERENCES outbound_facilities(id) ON DELETE SET NULL,

    -- Vapi settings
    vapi_assistant_id UUID REFERENCES vapi_assistants(id) ON DELETE SET NULL,

    -- Retry settings
    max_attempts INTEGER DEFAULT 7,
    retry_intervals INTEGER[] DEFAULT ARRAY[0, 15, 45, 60, 120, 240, 480], -- Minutes

    -- Calling hours
    calling_hours_start TIME DEFAULT '10:00',
    calling_hours_end TIME DEFAULT '20:00',       -- 8 PM
    calling_timezone VARCHAR(50) DEFAULT 'America/New_York',

    -- Throttling settings
    max_concurrent_calls INTEGER DEFAULT 10,
    calls_per_minute INTEGER DEFAULT 15,
    stagger_seconds INTEGER DEFAULT 20,
    batch_size INTEGER DEFAULT 100,

    -- Polling settings
    poll_interval_minutes INTEGER DEFAULT 3,

    -- Sheet column mapping (JSON)
    column_mapping JSONB DEFAULT '{
        "phone_column": "Phone",
        "name_column": "Name",
        "email_column": "Email",
        "status_column": "Status",
        "attempts_column": "Attempts",
        "last_call_column": "Last Call",
        "next_call_column": "Next Call",
        "outcome_column": "Outcome",
        "notes_column": "Notes",
        "campaign_column": "Campaign",
        "facility_column": "Facility"
    }'::jsonb,

    -- Active/inactive
    is_active BOOLEAN DEFAULT TRUE,

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_configs_sheet ON outbound_call_configs(google_sheet_id);
CREATE INDEX idx_configs_active ON outbound_call_configs(is_active);

-- -----------------------------------------------------------------------------
-- Table: outbound_calls
-- Main table tracking outbound call campaigns for leads
-- HIPAA: Stores PHI locally (not on Vapi servers)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS outbound_calls (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Lead source info (from Google Sheet)
    google_sheet_id VARCHAR(255) NOT NULL,
    sheet_row_number INTEGER NOT NULL,
    lead_source VARCHAR(100) DEFAULT 'google_sheet',

    -- Lead contact info (PHI - stored locally for HIPAA)
    lead_phone VARCHAR(20) NOT NULL,
    lead_name VARCHAR(255),
    lead_email VARCHAR(255),

    -- Lead metadata from sheet
    lead_metadata JSONB,
    campaign_name VARCHAR(255),
    ad_name VARCHAR(255),

    -- Facility assignment
    facility_id UUID REFERENCES outbound_facilities(id) ON DELETE SET NULL,

    -- Call status
    status VARCHAR(50) NOT NULL DEFAULT 'pending',
    -- pending, queued, calling, completed, transferred, no_answer, voicemail,
    -- failed, max_attempts, do_not_call, callback_scheduled

    attempt_count INTEGER DEFAULT 0,
    max_attempts INTEGER DEFAULT 7,

    -- Scheduling
    next_call_at TIMESTAMP,
    last_call_at TIMESTAMP,

    -- Phone number used
    outbound_phone_id UUID REFERENCES outbound_phone_numbers(id),

    -- Vapi tracking
    vapi_call_id VARCHAR(255),
    vapi_assistant_id VARCHAR(255),

    -- Outcome (PHI - stored locally for HIPAA)
    qualified BOOLEAN,
    qualification_reason TEXT,
    disposition VARCHAR(50),                      -- qualified, not_qualified, callback, wrong_number, etc.

    -- Transfer info
    transferred BOOLEAN DEFAULT FALSE,
    transfer_phone VARCHAR(20),
    transfer_timestamp TIMESTAMP,
    transfer_status VARCHAR(50),                  -- success, failed, declined

    -- Call content (PHI - stored locally for HIPAA)
    call_summary TEXT,
    call_transcript TEXT,
    call_recording_url TEXT,                      -- Stored in our S3, not Vapi
    call_duration_seconds INTEGER,

    -- Analysis results (from Vapi webhook)
    analysis_results JSONB,

    -- User assignment (optional)
    assigned_to INTEGER REFERENCES users(id) ON DELETE SET NULL,

    -- Priority (for callbacks)
    priority VARCHAR(20) DEFAULT 'normal',        -- high, normal, low

    -- Timestamps
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_calls_status ON outbound_calls(status);
CREATE INDEX idx_calls_next ON outbound_calls(next_call_at) WHERE status IN ('pending', 'no_answer', 'callback_scheduled');
CREATE INDEX idx_calls_phone ON outbound_calls(lead_phone);
CREATE INDEX idx_calls_sheet ON outbound_calls(google_sheet_id, sheet_row_number);
CREATE INDEX idx_calls_facility ON outbound_calls(facility_id);
CREATE INDEX idx_calls_priority ON outbound_calls(priority, status, next_call_at);
CREATE INDEX idx_calls_created ON outbound_calls(created_at);

-- -----------------------------------------------------------------------------
-- Table: outbound_call_attempts
-- Individual call attempt records (HIPAA compliant - local storage)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS outbound_call_attempts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    call_id UUID NOT NULL REFERENCES outbound_calls(id) ON DELETE CASCADE,

    -- Attempt info
    attempt_number INTEGER NOT NULL,

    -- Phone number used
    outbound_phone_id UUID REFERENCES outbound_phone_numbers(id),
    phone_number_used VARCHAR(20),

    -- Vapi tracking
    vapi_call_id VARCHAR(255),
    vapi_assistant_id VARCHAR(255),

    -- Call timing
    initiated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    answered_at TIMESTAMP,
    ended_at TIMESTAMP,
    duration_seconds INTEGER,

    -- Outcome
    status VARCHAR(50) NOT NULL,
    -- initiated, ringing, answered, completed, no_answer, busy, failed, voicemail, transferred

    disposition VARCHAR(50),
    -- qualified, not_qualified, callback_requested, wrong_number, do_not_call,
    -- not_interested, voicemail_left, hung_up, transfer_success, transfer_failed

    -- Call content (PHI - stored locally for HIPAA)
    transcript TEXT,
    summary TEXT,
    recording_url TEXT,                           -- Stored in our S3

    -- Transfer info
    transferred BOOLEAN DEFAULT FALSE,
    transfer_phone VARCHAR(20),
    transfer_status VARCHAR(50),

    -- Analysis results
    analysis_results JSONB,

    -- Error tracking
    error_code VARCHAR(50),
    error_message TEXT,

    -- Raw Vapi webhook payload (for debugging)
    vapi_webhook_payload JSONB,

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_attempts_call ON outbound_call_attempts(call_id);
CREATE INDEX idx_attempts_vapi ON outbound_call_attempts(vapi_call_id);
CREATE INDEX idx_attempts_status ON outbound_call_attempts(status);
CREATE INDEX idx_attempts_initiated ON outbound_call_attempts(initiated_at);

-- -----------------------------------------------------------------------------
-- Table: outbound_callbacks
-- High priority callback queue (qualified leads when no agent available)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS outbound_callbacks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    call_id UUID REFERENCES outbound_calls(id) ON DELETE CASCADE,

    -- Lead info
    lead_phone VARCHAR(20) NOT NULL,
    lead_name VARCHAR(255),

    -- Facility
    facility_id UUID REFERENCES outbound_facilities(id) ON DELETE SET NULL,

    -- Priority and scheduling
    priority VARCHAR(20) DEFAULT 'high',          -- high, normal, low
    callback_requested_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    callback_scheduled_for TIMESTAMP NOT NULL,
    callback_completed_at TIMESTAMP,

    -- Status
    status VARCHAR(50) DEFAULT 'pending',         -- pending, in_progress, completed, failed, cancelled
    attempts INTEGER DEFAULT 0,
    max_attempts INTEGER DEFAULT 3,

    -- Reason for callback
    reason VARCHAR(255),                          -- "No agent available", "Customer requested", etc.
    notes TEXT,

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_callbacks_status ON outbound_callbacks(status, callback_scheduled_for);
CREATE INDEX idx_callbacks_priority ON outbound_callbacks(priority, status);
CREATE INDEX idx_callbacks_facility ON outbound_callbacks(facility_id);

-- -----------------------------------------------------------------------------
-- Table: outbound_daily_stats
-- Daily statistics for monitoring and reporting
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS outbound_daily_stats (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Date and scope
    stat_date DATE NOT NULL,
    facility_id UUID REFERENCES outbound_facilities(id) ON DELETE CASCADE,

    -- Call volume
    total_calls INTEGER DEFAULT 0,
    calls_answered INTEGER DEFAULT 0,
    calls_no_answer INTEGER DEFAULT 0,
    calls_voicemail INTEGER DEFAULT 0,
    calls_failed INTEGER DEFAULT 0,

    -- Outcomes
    leads_qualified INTEGER DEFAULT 0,
    leads_transferred INTEGER DEFAULT 0,
    leads_callback_scheduled INTEGER DEFAULT 0,

    -- Timing
    total_duration_seconds INTEGER DEFAULT 0,
    avg_duration_seconds INTEGER DEFAULT 0,

    -- Conversion rates
    answer_rate DECIMAL(5,2),                     -- % of calls answered
    qualification_rate DECIMAL(5,2),              -- % of answered that qualified
    transfer_rate DECIMAL(5,2),                   -- % of qualified that transferred

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    UNIQUE(stat_date, facility_id)
);

CREATE INDEX idx_daily_stats_date ON outbound_daily_stats(stat_date);
CREATE INDEX idx_daily_stats_facility ON outbound_daily_stats(facility_id, stat_date);

-- -----------------------------------------------------------------------------
-- Function: Reset daily call counts at midnight
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION reset_daily_phone_counts()
RETURNS void AS $$
BEGIN
    UPDATE outbound_phone_numbers
    SET calls_today = 0,
        last_reset_at = CURRENT_TIMESTAMP
    WHERE last_reset_at < CURRENT_DATE;
END;
$$ LANGUAGE plpgsql;

-- -----------------------------------------------------------------------------
-- Function: Update timestamps on row update
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Create triggers for updated_at
CREATE TRIGGER update_facilities_updated_at BEFORE UPDATE ON outbound_facilities
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_phone_numbers_updated_at BEFORE UPDATE ON outbound_phone_numbers
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_assistants_updated_at BEFORE UPDATE ON vapi_assistants
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_configs_updated_at BEFORE UPDATE ON outbound_call_configs
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_calls_updated_at BEFORE UPDATE ON outbound_calls
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_callbacks_updated_at BEFORE UPDATE ON outbound_callbacks
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_daily_stats_updated_at BEFORE UPDATE ON outbound_daily_stats
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- =============================================================================
-- HIPAA COMPLIANCE NOTES:
--
-- 1. All PHI (Protected Health Information) is stored in this database,
--    NOT on Vapi servers. Vapi is configured with hipaaEnabled: true
--
-- 2. PHI fields include:
--    - lead_phone, lead_name, lead_email
--    - call_transcript, call_summary, call_recording_url
--    - Any data in lead_metadata or analysis_results
--
-- 3. Call recordings should be stored in HIPAA-compliant S3 bucket
--    with encryption at rest and in transit
--
-- 4. Access to this database should be restricted and audited
--
-- 5. Ensure BAA is signed with:
--    - Vapi (security@vapi.ai)
--    - AWS (for RDS and S3)
--    - Any LLM provider used (OpenAI, Azure, etc.)
-- =============================================================================
