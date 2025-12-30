-- Facility Service Rates Migration
-- Stores the services a facility offers with their daily rates for cost estimation

-- Create facility_services table to store service offerings with rates
CREATE TABLE IF NOT EXISTS facility_services (
    id VARCHAR(36) PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,  -- Each user/facility has their own rates

    -- Service identification
    service_code VARCHAR(10) NOT NULL,  -- Service type code (BJ, AI, MH, etc.)
    service_name VARCHAR(100) NOT NULL,  -- Human readable name
    service_category VARCHAR(50) NOT NULL,  -- residential, detox, php, iop, outpatient

    -- Rates
    daily_rate DECIMAL(10, 2) NOT NULL,  -- Daily rate in dollars

    -- Typical stay info (for estimation)
    typical_stay_days INTEGER,  -- Average length of stay
    min_stay_days INTEGER,  -- Minimum recommended stay
    max_stay_days INTEGER,  -- Maximum typical stay

    -- Settings
    is_active BOOLEAN DEFAULT TRUE,  -- Is this service currently offered?
    requires_prior_auth BOOLEAN DEFAULT TRUE,  -- Does this typically require prior auth?

    -- Metadata
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),

    UNIQUE(user_id, service_code)
);

CREATE INDEX IF NOT EXISTS ix_facility_services_user_id ON facility_services(user_id);
CREATE INDEX IF NOT EXISTS ix_facility_services_category ON facility_services(service_category);

-- Insert default services for behavioral health facilities (will be copied per user)
-- These are just templates - actual rates must be configured by facility

COMMENT ON TABLE facility_services IS 'Facility service offerings with rates for cost estimation';
COMMENT ON COLUMN facility_services.service_code IS 'EDI service type code (BJ=Residential SA, AI=Detox, etc.)';
COMMENT ON COLUMN facility_services.daily_rate IS 'Daily rate charged by facility for this service';
COMMENT ON COLUMN facility_services.typical_stay_days IS 'Typical/average length of stay for this level of care';
