-- B.E.N. Team Features Migration
-- Adds: assigned_to, priority, tags, notes table, status workflow

-- Add team assignment fields to eligibility checks
ALTER TABLE ben_eligibility_checks
ADD COLUMN IF NOT EXISTS assigned_to VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL,
ADD COLUMN IF NOT EXISTS priority VARCHAR(20) DEFAULT 'normal',
ADD COLUMN IF NOT EXISTS tags TEXT[] DEFAULT '{}',
ADD COLUMN IF NOT EXISTS internal_notes TEXT,
ADD COLUMN IF NOT EXISTS workflow_status VARCHAR(30) DEFAULT 'new',
ADD COLUMN IF NOT EXISTS due_date DATE,
ADD COLUMN IF NOT EXISTS last_activity_at TIMESTAMP DEFAULT NOW();

-- Create index for team queries
CREATE INDEX IF NOT EXISTS ix_ben_check_assigned_to ON ben_eligibility_checks(assigned_to);
CREATE INDEX IF NOT EXISTS ix_ben_check_priority ON ben_eligibility_checks(priority);
CREATE INDEX IF NOT EXISTS ix_ben_check_workflow_status ON ben_eligibility_checks(workflow_status);
CREATE INDEX IF NOT EXISTS ix_ben_check_due_date ON ben_eligibility_checks(due_date);

-- Create notes table for threaded discussions on checks
CREATE TABLE IF NOT EXISTS ben_check_notes (
    id VARCHAR(36) PRIMARY KEY,
    check_id VARCHAR(36) NOT NULL REFERENCES ben_eligibility_checks(id) ON DELETE CASCADE,
    user_id VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL,
    content TEXT NOT NULL,
    note_type VARCHAR(20) DEFAULT 'comment', -- comment, system, alert, resolution
    is_pinned BOOLEAN DEFAULT FALSE,
    parent_note_id VARCHAR(36) REFERENCES ben_check_notes(id) ON DELETE CASCADE,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_ben_check_notes_check_id ON ben_check_notes(check_id);
CREATE INDEX IF NOT EXISTS ix_ben_check_notes_user_id ON ben_check_notes(user_id);
CREATE INDEX IF NOT EXISTS ix_ben_check_notes_created_at ON ben_check_notes(created_at);

-- Add fields to patient table for team assignment
ALTER TABLE ben_patients
ADD COLUMN IF NOT EXISTS assigned_to VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL,
ADD COLUMN IF NOT EXISTS case_manager VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL,
ADD COLUMN IF NOT EXISTS tags TEXT[] DEFAULT '{}',
ADD COLUMN IF NOT EXISTS priority VARCHAR(20) DEFAULT 'normal';

CREATE INDEX IF NOT EXISTS ix_ben_patient_assigned_to ON ben_patients(assigned_to);
CREATE INDEX IF NOT EXISTS ix_ben_patient_case_manager ON ben_patients(case_manager);

-- Comments
COMMENT ON COLUMN ben_eligibility_checks.assigned_to IS 'User assigned to handle this verification';
COMMENT ON COLUMN ben_eligibility_checks.priority IS 'Priority level: urgent, high, normal, low';
COMMENT ON COLUMN ben_eligibility_checks.tags IS 'Array of tags for categorization';
COMMENT ON COLUMN ben_eligibility_checks.workflow_status IS 'Workflow status: new, in_review, pending_auth, approved, denied, completed';
COMMENT ON COLUMN ben_eligibility_checks.due_date IS 'Due date for follow-up or completion';
COMMENT ON COLUMN ben_eligibility_checks.internal_notes IS 'Quick internal notes field';
COMMENT ON TABLE ben_check_notes IS 'Threaded notes/comments on eligibility checks';
