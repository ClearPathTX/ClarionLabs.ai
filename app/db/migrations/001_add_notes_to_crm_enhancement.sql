-- Migration: Add notes column to crm_enhancement table
-- Database: clarion_postgres (marketing database)
-- Date: 2026-01-22

-- Add the notes column (TEXT type for unlimited length notes)
ALTER TABLE crm_enhancement
ADD COLUMN IF NOT EXISTS notes TEXT;

-- Add a comment to document the column
COMMENT ON COLUMN crm_enhancement.notes IS 'Free-form notes for lead tracking and follow-up';
