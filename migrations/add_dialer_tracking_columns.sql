-- Migration: Add Auto Dialer Tracking Columns to power_dialer_leads
-- Date: 2026-01-08
-- Purpose: Add columns for retry scheduling, call tracking, and blocking reasons
-- Database: clarion_postgres

-- ===========================================================================
-- ADD NEW COLUMNS
-- ===========================================================================

-- Retry and attempt tracking
ALTER TABLE power_dialer_leads
ADD COLUMN IF NOT EXISTS attempts INTEGER DEFAULT 0,
ADD COLUMN IF NOT EXISTS max_attempts INTEGER DEFAULT 6,
ADD COLUMN IF NOT EXISTS last_call_at TIMESTAMPTZ,
ADD COLUMN IF NOT EXISTS next_retry_at TIMESTAMPTZ,
ADD COLUMN IF NOT EXISTS last_outcome VARCHAR(50);

-- Blocking/DNC tracking
ALTER TABLE power_dialer_leads
ADD COLUMN IF NOT EXISTS blocked_at TIMESTAMPTZ,
ADD COLUMN IF NOT EXISTS blocked_reason VARCHAR(50);

-- ===========================================================================
-- CREATE INDEXES FOR PERFORMANCE
-- ===========================================================================

-- Index for finding leads ready to retry
CREATE INDEX IF NOT EXISTS idx_power_dialer_next_retry
ON power_dialer_leads (next_retry_at)
WHERE dialer_status = 'new' AND next_retry_at IS NOT NULL;

-- Index for finding leads that need calling
CREATE INDEX IF NOT EXISTS idx_power_dialer_ready_to_call
ON power_dialer_leads (dialer_status, attempts, created_at)
WHERE dialer_status IN ('new', 'queued');

-- Index for blocked leads
CREATE INDEX IF NOT EXISTS idx_power_dialer_blocked
ON power_dialer_leads (blocked_at, blocked_reason)
WHERE blocked_at IS NOT NULL;

-- Index for priority queue (newest first, ready to call)
CREATE INDEX IF NOT EXISTS idx_power_dialer_priority_queue
ON power_dialer_leads (created_at DESC, dialer_status, attempts)
WHERE dialer_status = 'new' AND (next_retry_at IS NULL OR next_retry_at <= NOW());

-- ===========================================================================
-- ADD COMMENTS
-- ===========================================================================

COMMENT ON COLUMN power_dialer_leads.attempts IS 'Number of times this lead has been called';
COMMENT ON COLUMN power_dialer_leads.max_attempts IS 'Maximum number of call attempts before giving up';
COMMENT ON COLUMN power_dialer_leads.last_call_at IS 'Timestamp of most recent call attempt';
COMMENT ON COLUMN power_dialer_leads.next_retry_at IS 'When to retry calling this lead (NULL = call now)';
COMMENT ON COLUMN power_dialer_leads.last_outcome IS 'Outcome of last call: no-answer, busy, voicemail, answered, failed';
COMMENT ON COLUMN power_dialer_leads.blocked_at IS 'When this lead was blocked/added to DNC list';
COMMENT ON COLUMN power_dialer_leads.blocked_reason IS 'Why blocked: contacted, manual, opt-out';

-- ===========================================================================
-- DATA MIGRATION (OPTIONAL - SET DEFAULTS FOR EXISTING ROWS)
-- ===========================================================================

-- Set attempts to 0 for all existing leads with NULL
UPDATE power_dialer_leads
SET attempts = 0
WHERE attempts IS NULL;

-- Set max_attempts to 6 for all existing leads
UPDATE power_dialer_leads
SET max_attempts = 6
WHERE max_attempts IS NULL;

-- For leads marked as 'contacted', set blocked info if missing
UPDATE power_dialer_leads
SET
    blocked_at = updated_at,
    blocked_reason = 'contacted'
WHERE dialer_status = 'contacted'
  AND blocked_at IS NULL;

-- For leads marked as 'do_not_call', set blocked info if missing
UPDATE power_dialer_leads
SET
    blocked_at = updated_at,
    blocked_reason = 'manual'
WHERE dialer_status = 'do_not_call'
  AND blocked_at IS NULL;

-- ===========================================================================
-- VERIFICATION QUERIES
-- ===========================================================================

-- Check column additions
SELECT
    column_name,
    data_type,
    is_nullable,
    column_default
FROM information_schema.columns
WHERE table_name = 'power_dialer_leads'
  AND column_name IN ('attempts', 'max_attempts', 'last_call_at', 'next_retry_at',
                      'last_outcome', 'blocked_at', 'blocked_reason')
ORDER BY ordinal_position;

-- Check indexes
SELECT
    indexname,
    indexdef
FROM pg_indexes
WHERE tablename = 'power_dialer_leads'
  AND indexname LIKE '%retry%' OR indexname LIKE '%blocked%'
ORDER BY indexname;

-- Sample data check
SELECT
    id,
    phone_number,
    dialer_status,
    attempts,
    max_attempts,
    last_call_at,
    next_retry_at,
    last_outcome,
    blocked_at,
    blocked_reason
FROM power_dialer_leads
LIMIT 10;

-- ===========================================================================
-- ROLLBACK SCRIPT (IF NEEDED)
-- ===========================================================================

/*
-- CAUTION: This will remove the new columns and their data
-- Only run if migration needs to be reverted

DROP INDEX IF EXISTS idx_power_dialer_next_retry;
DROP INDEX IF EXISTS idx_power_dialer_ready_to_call;
DROP INDEX IF EXISTS idx_power_dialer_blocked;

ALTER TABLE power_dialer_leads
DROP COLUMN IF EXISTS attempts,
DROP COLUMN IF EXISTS max_attempts,
DROP COLUMN IF EXISTS last_call_at,
DROP COLUMN IF EXISTS next_retry_at,
DROP COLUMN IF EXISTS last_outcome,
DROP COLUMN IF EXISTS blocked_at,
DROP COLUMN IF EXISTS blocked_reason;
*/
