-- =============================================================================
-- B.E.N. (Benefits Eligibility Navigator) Database Schema
-- Migration: 006_create_ben_tables.sql
-- Database: clearpath_app_db
-- =============================================================================
-- Hybrid approach: Raw JSON storage + summary fields + normalized benefits
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Table: ben_payers
-- Reference table of supported insurance payers from Stedi
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ben_payers (
    id VARCHAR(50) PRIMARY KEY,                    -- Stedi payer ID (e.g., "AETNA", "BCBS")
    name VARCHAR(255) NOT NULL,                    -- Display name (e.g., "Aetna")
    alternate_names TEXT[],                        -- Other names this payer goes by
    eligibility_supported BOOLEAN DEFAULT TRUE,    -- Supports 270/271 eligibility checks
    claims_supported BOOLEAN DEFAULT FALSE,        -- Supports claims submission
    enrollment_required BOOLEAN DEFAULT FALSE,     -- Requires enrollment before use
    notes TEXT,                                    -- Any payer-specific notes
    logo_url VARCHAR(500),                         -- Payer logo URL (optional)
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- -----------------------------------------------------------------------------
-- Table: ben_patients
-- Patient demographics for eligibility checks (optionally linked to CRM leads)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ben_patients (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    lead_id UUID,                                  -- FK to CRM leads (optional link)

    -- Demographics (required for eligibility check)
    first_name VARCHAR(100) NOT NULL,
    last_name VARCHAR(100) NOT NULL,
    date_of_birth DATE NOT NULL,
    gender VARCHAR(10),                            -- M, F, U

    -- Optional identifiers
    ssn_last_four VARCHAR(4),                      -- Last 4 of SSN (for payer matching)

    -- Contact info
    phone VARCHAR(20),
    email VARCHAR(255),

    -- Address
    address_line1 VARCHAR(255),
    address_line2 VARCHAR(255),
    city VARCHAR(100),
    state VARCHAR(2),                              -- State code (e.g., "FL")
    zip_code VARCHAR(10),

    -- Metadata
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    created_by UUID                                -- User who created the record
);

CREATE INDEX idx_ben_patients_lead_id ON ben_patients(lead_id);
CREATE INDEX idx_ben_patients_name ON ben_patients(last_name, first_name);
CREATE INDEX idx_ben_patients_dob ON ben_patients(date_of_birth);

-- -----------------------------------------------------------------------------
-- Table: ben_insurance_policies
-- Insurance policy/card information (a patient can have multiple policies)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ben_insurance_policies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    patient_id UUID NOT NULL REFERENCES ben_patients(id) ON DELETE CASCADE,

    -- Payer info
    payer_id VARCHAR(50) REFERENCES ben_payers(id), -- Stedi payer ID
    payer_name VARCHAR(255) NOT NULL,               -- Insurance company name

    -- Card info (as written on insurance card)
    member_id VARCHAR(100) NOT NULL,                -- Member/subscriber ID
    group_number VARCHAR(100),                      -- Group number
    plan_name VARCHAR(255),                         -- Plan name
    plan_type VARCHAR(50),                          -- PPO, HMO, EPO, POS, etc.

    -- Subscriber info (if patient is dependent)
    subscriber_relationship VARCHAR(20) DEFAULT 'self',  -- self, spouse, child, other
    subscriber_first_name VARCHAR(100),
    subscriber_last_name VARCHAR(100),
    subscriber_dob DATE,

    -- Policy dates
    policy_start_date DATE,
    policy_end_date DATE,

    -- Priority
    is_primary BOOLEAN DEFAULT TRUE,               -- Primary vs secondary insurance

    -- Metadata
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_ben_policies_patient ON ben_insurance_policies(patient_id);
CREATE INDEX idx_ben_policies_payer ON ben_insurance_policies(payer_id);
CREATE INDEX idx_ben_policies_member ON ben_insurance_policies(member_id);

-- -----------------------------------------------------------------------------
-- Table: ben_eligibility_checks
-- Each VOB request/response pair with summary fields for fast UI access
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ben_eligibility_checks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    patient_id UUID NOT NULL REFERENCES ben_patients(id) ON DELETE CASCADE,
    policy_id UUID NOT NULL REFERENCES ben_insurance_policies(id) ON DELETE CASCADE,

    -- Request info
    requested_by UUID,                              -- User who ran the check
    service_type_codes TEXT[],                      -- STCs requested (e.g., ["MH", "AI", "30"])
    date_of_service DATE,                           -- Proposed treatment date

    -- Stedi tracking
    stedi_eligibility_search_id VARCHAR(255),       -- Stedi's eligibility search ID
    stedi_trace_id VARCHAR(255),                    -- Stedi's trace ID

    -- Raw request/response (never lose data)
    request_payload JSONB,                          -- Raw 270 request JSON
    response_payload JSONB,                         -- Raw 271 response JSON

    -- Status
    status VARCHAR(20) NOT NULL DEFAULT 'pending',  -- pending, success, error, timeout
    error_code VARCHAR(20),                         -- Error code if failed
    error_message TEXT,                             -- Error details if failed

    -- =========================================================================
    -- SUMMARY FIELDS (computed on save for fast UI access)
    -- =========================================================================

    -- Coverage status
    is_active BOOLEAN,                              -- Is coverage currently active?
    coverage_status VARCHAR(50),                    -- Active, Inactive, Unknown
    plan_name VARCHAR(255),                         -- Plan name from response
    plan_type VARCHAR(50),                          -- PPO, HMO, etc.
    plan_begin_date DATE,
    plan_end_date DATE,

    -- Individual deductible (in-network)
    ind_deductible_total DECIMAL(10,2),
    ind_deductible_met DECIMAL(10,2),
    ind_deductible_remaining DECIMAL(10,2),

    -- Family deductible (in-network)
    fam_deductible_total DECIMAL(10,2),
    fam_deductible_met DECIMAL(10,2),
    fam_deductible_remaining DECIMAL(10,2),

    -- Individual out-of-pocket max (in-network)
    ind_oop_max DECIMAL(10,2),
    ind_oop_met DECIMAL(10,2),
    ind_oop_remaining DECIMAL(10,2),

    -- Family out-of-pocket max (in-network)
    fam_oop_max DECIMAL(10,2),
    fam_oop_met DECIMAL(10,2),
    fam_oop_remaining DECIMAL(10,2),

    -- Copay/coinsurance (general)
    copay_amount DECIMAL(10,2),
    coinsurance_percent INTEGER,                    -- e.g., 20 for 20%

    -- Mental Health specific (if returned)
    mh_copay DECIMAL(10,2),
    mh_coinsurance_percent INTEGER,
    mh_inpatient_days_allowed INTEGER,
    mh_inpatient_days_used INTEGER,
    mh_inpatient_days_remaining INTEGER,
    mh_outpatient_visits_allowed INTEGER,
    mh_outpatient_visits_used INTEGER,
    mh_outpatient_visits_remaining INTEGER,

    -- Substance Abuse specific (if returned)
    sa_copay DECIMAL(10,2),
    sa_coinsurance_percent INTEGER,
    sa_inpatient_days_allowed INTEGER,
    sa_inpatient_days_used INTEGER,
    sa_inpatient_days_remaining INTEGER,
    sa_detox_days_allowed INTEGER,
    sa_detox_days_used INTEGER,
    sa_detox_days_remaining INTEGER,

    -- Authorization
    prior_auth_required BOOLEAN,
    prior_auth_phone VARCHAR(20),
    referral_required BOOLEAN,

    -- Pre-computed UI-friendly summary (for quick display)
    summary_json JSONB,                             -- Structured summary for frontend

    -- Payer notes/messages
    payer_notes TEXT,

    -- Timestamps
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    response_received_at TIMESTAMP
);

CREATE INDEX idx_ben_checks_patient ON ben_eligibility_checks(patient_id);
CREATE INDEX idx_ben_checks_policy ON ben_eligibility_checks(policy_id);
CREATE INDEX idx_ben_checks_status ON ben_eligibility_checks(status);
CREATE INDEX idx_ben_checks_created ON ben_eligibility_checks(created_at DESC);
CREATE INDEX idx_ben_checks_stedi_id ON ben_eligibility_checks(stedi_eligibility_search_id);

-- -----------------------------------------------------------------------------
-- Table: ben_benefits
-- Normalized storage of benefitsInformation array entries (for drill-down)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ben_benefits (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    check_id UUID NOT NULL REFERENCES ben_eligibility_checks(id) ON DELETE CASCADE,

    -- Benefit identification
    code VARCHAR(10),                               -- Benefit type code (C=Deductible, A=Co-Insurance, B=Co-Payment, etc.)
    name VARCHAR(100),                              -- Human-readable name

    -- Service type
    service_type_codes TEXT[],                      -- Array of STCs this applies to (e.g., ["MH", "30"])
    service_types TEXT[],                           -- Human-readable service types

    -- Coverage level
    coverage_level_code VARCHAR(10),                -- IND, FAM, EMP, etc.
    coverage_level VARCHAR(50),                     -- Individual, Family, Employee, etc.

    -- Network status
    in_plan_network_indicator VARCHAR(5),           -- Y, N, U, W
    is_in_network BOOLEAN,                          -- Computed from indicator

    -- Benefit values
    benefit_amount DECIMAL(10,2),                   -- Dollar amount (copay, deductible, etc.)
    benefit_percent DECIMAL(5,2),                   -- Percentage (coinsurance)
    benefit_quantity INTEGER,                       -- Quantity (days, visits)
    benefit_quantity_qualifier VARCHAR(10),         -- DY=Days, VS=Visits, etc.

    -- Time period
    time_qualifier_code VARCHAR(10),                -- 23=Calendar Year, 32=Lifetime, etc.
    time_qualifier VARCHAR(50),                     -- Human-readable time period

    -- Authorization
    auth_or_cert_indicator VARCHAR(5),              -- Y, N, U (prior auth required?)

    -- Additional info from response
    additional_info TEXT[],                         -- Array of additional text messages

    -- Related entities (provider contacts, etc.)
    related_entities JSONB,                         -- JSON array of related entities

    -- Raw benefit entry (for debugging)
    raw_benefit JSONB,

    -- Metadata
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_ben_benefits_check ON ben_benefits(check_id);
CREATE INDEX idx_ben_benefits_code ON ben_benefits(code);
CREATE INDEX idx_ben_benefits_service_types ON ben_benefits USING GIN(service_type_codes);
CREATE INDEX idx_ben_benefits_network ON ben_benefits(is_in_network);

-- -----------------------------------------------------------------------------
-- Table: ben_check_history
-- Audit log of all eligibility check activity
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ben_check_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    check_id UUID NOT NULL REFERENCES ben_eligibility_checks(id) ON DELETE CASCADE,
    action VARCHAR(50) NOT NULL,                    -- created, retried, viewed, exported, etc.
    performed_by UUID,                              -- User who performed the action
    details JSONB,                                  -- Additional action details
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_ben_history_check ON ben_check_history(check_id);
CREATE INDEX idx_ben_history_action ON ben_check_history(action);

-- -----------------------------------------------------------------------------
-- Insert common payers (can be expanded)
-- -----------------------------------------------------------------------------
INSERT INTO ben_payers (id, name, eligibility_supported) VALUES
    ('AETNA', 'Aetna', TRUE),
    ('ANTHEM', 'Anthem Blue Cross Blue Shield', TRUE),
    ('BCBS', 'Blue Cross Blue Shield', TRUE),
    ('CIGNA', 'Cigna', TRUE),
    ('HUMANA', 'Humana', TRUE),
    ('KAISER', 'Kaiser Permanente', TRUE),
    ('MEDICAID', 'Medicaid', TRUE),
    ('MEDICARE', 'Medicare', TRUE),
    ('OPTUM', 'Optum / UnitedHealthcare', TRUE),
    ('TRICARE', 'TRICARE', TRUE),
    ('UHC', 'UnitedHealthcare', TRUE),
    ('MAGELLAN', 'Magellan Health', TRUE),
    ('BEACON', 'Beacon Health Options', TRUE),
    ('COMPSYCH', 'ComPsych', TRUE),
    ('VALUEOPTIONS', 'ValueOptions', TRUE)
ON CONFLICT (id) DO NOTHING;

-- -----------------------------------------------------------------------------
-- Comments
-- -----------------------------------------------------------------------------
COMMENT ON TABLE ben_payers IS 'Reference table of supported insurance payers for B.E.N.';
COMMENT ON TABLE ben_patients IS 'Patient demographics for insurance eligibility verification';
COMMENT ON TABLE ben_insurance_policies IS 'Insurance policy/card information for patients';
COMMENT ON TABLE ben_eligibility_checks IS 'VOB requests and responses with summary fields for fast UI';
COMMENT ON TABLE ben_benefits IS 'Normalized benefit line items from eligibility responses';
COMMENT ON TABLE ben_check_history IS 'Audit log of eligibility check activity';

COMMENT ON COLUMN ben_eligibility_checks.response_payload IS 'Raw 271 response JSON - never delete, used for debugging and re-parsing';
COMMENT ON COLUMN ben_eligibility_checks.summary_json IS 'Pre-computed UI-friendly summary for fast frontend rendering';
COMMENT ON COLUMN ben_benefits.raw_benefit IS 'Original benefit entry from response for debugging';
