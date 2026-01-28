-- Migration 004: CRM <-> B.E.N. Integration Fields
-- Adds fields to sync VOB status from B.E.N. to CRM leads
-- Run against: clarion_postgres (marketing_db)

-- Add B.E.N. integration fields to crm_enhancement table
ALTER TABLE crm_enhancement
    ADD COLUMN IF NOT EXISTS vob_checked_at TIMESTAMP,
    ADD COLUMN IF NOT EXISTS ben_patient_id VARCHAR(36),
    ADD COLUMN IF NOT EXISTS ben_eligibility_check_id VARCHAR(36),
    ADD COLUMN IF NOT EXISTS ben_payer_name VARCHAR(255),
    ADD COLUMN IF NOT EXISTS ben_plan_name VARCHAR(255),
    ADD COLUMN IF NOT EXISTS ben_coverage_status VARCHAR(50),
    ADD COLUMN IF NOT EXISTS ben_is_active BOOLEAN,
    ADD COLUMN IF NOT EXISTS ben_deductible_remaining NUMERIC(12, 2),
    ADD COLUMN IF NOT EXISTS ben_oop_remaining NUMERIC(12, 2),
    ADD COLUMN IF NOT EXISTS ben_copay_amount NUMERIC(12, 2),
    ADD COLUMN IF NOT EXISTS ben_coinsurance_percent NUMERIC(5, 2),
    ADD COLUMN IF NOT EXISTS ben_prior_auth_required BOOLEAN,
    ADD COLUMN IF NOT EXISTS ben_last_sync_at TIMESTAMP DEFAULT NOW();

-- Create index for faster lookups
CREATE INDEX IF NOT EXISTS ix_crm_enhancement_ben_patient_id
    ON crm_enhancement(ben_patient_id);

CREATE INDEX IF NOT EXISTS ix_crm_enhancement_ben_check_id
    ON crm_enhancement(ben_eligibility_check_id);

-- Add comment
COMMENT ON COLUMN crm_enhancement.ben_patient_id IS 'UUID of linked B.E.N. patient record';
COMMENT ON COLUMN crm_enhancement.ben_eligibility_check_id IS 'UUID of most recent B.E.N. eligibility check';
COMMENT ON COLUMN crm_enhancement.vob_checked_at IS 'Timestamp of last VOB verification via B.E.N.';
COMMENT ON COLUMN crm_enhancement.ben_last_sync_at IS 'Last time B.E.N. data was synced to this CRM record';

-- Verification
SELECT column_name, data_type
FROM information_schema.columns
WHERE table_name = 'crm_enhancement'
AND column_name LIKE 'ben_%' OR column_name = 'vob_checked_at'
ORDER BY column_name;
