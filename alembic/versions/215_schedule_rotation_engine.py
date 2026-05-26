"""Schedule rotation engine — constraint profiles, rep attributes, rotations.

Revision ID: 215_schedule_rotation_engine
Revises: 213_ben_provider_affiliation_status

Adds the rotation engine on top of the existing schedule module:

  schedule_constraint_profiles  — per-org defaults for headcount targets,
                                  priority days, and hard/soft rules.
  schedule_rep_attributes       — per-org per-user attributes used by the
                                  validator and auto-fill: tier, director
                                  flag, preferred shift, rotation group.
  schedule_rotations            — a named N-week pattern (period_weeks=2 for
                                  the standard 2-week rotation). Has a draft
                                  / active / archived lifecycle.
  schedule_rotation_slots       — one row per (rotation, week_index, weekday,
                                  user) — the pattern itself.

Also adds nullable `rotation_id` to schedule_shifts so we can trace
materialized shifts back to their source rotation (mirrors the existing
`template_id` pattern).

Idempotent: CREATE TABLE IF NOT EXISTS + ADD COLUMN IF NOT EXISTS so CPTS
Backend can safely replay.
"""

from alembic import op


revision = "215_schedule_rotation_engine"
down_revision = "213_ben_provider_affiliation_status"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- schedule_constraint_profiles -------------------------------------
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS schedule_constraint_profiles (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL
                REFERENCES organizations(id) ON DELETE CASCADE,
            name VARCHAR(120) NOT NULL,
            is_default BOOLEAN NOT NULL DEFAULT FALSE,
            target_headcount JSONB NOT NULL DEFAULT '{}'::jsonb,
            priority_tiers JSONB NOT NULL DEFAULT '{}'::jsonb,
            require_2_consecutive_off BOOLEAN NOT NULL DEFAULT TRUE,
            forbid_e_to_m_turnaround BOOLEAN NOT NULL DEFAULT TRUE,
            require_director_daily BOOLEAN NOT NULL DEFAULT TRUE,
            forbid_directors_off_same_day BOOLEAN NOT NULL DEFAULT TRUE,
            max_shifts_per_week INTEGER NOT NULL DEFAULT 5,
            shift_hours INTEGER NOT NULL DEFAULT 8,
            tier1_anchor_days JSONB NOT NULL DEFAULT '[]'::jsonb,
            pair_new_hires_with_tier1 BOOLEAN NOT NULL DEFAULT TRUE,
            allowed_off_patterns JSONB NOT NULL DEFAULT '[]'::jsonb,
            created_at TIMESTAMP NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMP NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_constraint_profiles_org "
        "ON schedule_constraint_profiles(organization_id)"
    )
    # Exactly one default profile per org. Partial unique index.
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_constraint_profile_org_default
        ON schedule_constraint_profiles(organization_id)
        WHERE is_default = TRUE
        """
    )

    # --- schedule_rep_attributes ------------------------------------------
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS schedule_rep_attributes (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL
                REFERENCES organizations(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL
                REFERENCES users(id) ON DELETE CASCADE,
            tier VARCHAR(20) NOT NULL DEFAULT 'regular',
            is_director BOOLEAN NOT NULL DEFAULT FALSE,
            preferred_shift VARCHAR(10) NOT NULL DEFAULT 'either',
            eligible_shifts JSONB NOT NULL DEFAULT '["M","E"]'::jsonb,
            rotation_group VARCHAR(10) NOT NULL DEFAULT 'auto',
            notes TEXT,
            created_at TIMESTAMP NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMP NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_rep_attr_org_user UNIQUE (organization_id, user_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_rep_attr_org "
        "ON schedule_rep_attributes(organization_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_rep_attr_org_director "
        "ON schedule_rep_attributes(organization_id) WHERE is_director = TRUE"
    )

    # --- schedule_rotations -----------------------------------------------
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS schedule_rotations (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL
                REFERENCES organizations(id) ON DELETE CASCADE,
            name VARCHAR(120) NOT NULL,
            description TEXT,
            status VARCHAR(20) NOT NULL DEFAULT 'draft',
            period_weeks INTEGER NOT NULL DEFAULT 2,
            effective_start DATE NOT NULL,
            end_date DATE,
            constraint_profile_id VARCHAR(36)
                REFERENCES schedule_constraint_profiles(id) ON DELETE SET NULL,
            constraint_overrides JSONB NOT NULL DEFAULT '{}'::jsonb,
            morning_start TIME NOT NULL DEFAULT '09:00',
            morning_end TIME NOT NULL DEFAULT '17:00',
            evening_start TIME NOT NULL DEFAULT '13:00',
            evening_end TIME NOT NULL DEFAULT '21:00',
            timezone VARCHAR(64) NOT NULL DEFAULT 'America/New_York',
            pick_mode VARCHAR(20) NOT NULL DEFAULT 'assigned',
            created_by_user_id INTEGER
                REFERENCES users(id) ON DELETE SET NULL,
            activated_at TIMESTAMP,
            created_at TIMESTAMP NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMP NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_rotations_org_status "
        "ON schedule_rotations(organization_id, status)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_rotations_active "
        "ON schedule_rotations(organization_id, effective_start) "
        "WHERE status = 'active'"
    )

    # --- schedule_rotation_slots ------------------------------------------
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS schedule_rotation_slots (
            id VARCHAR(36) PRIMARY KEY,
            rotation_id VARCHAR(36) NOT NULL
                REFERENCES schedule_rotations(id) ON DELETE CASCADE,
            week_index INTEGER NOT NULL,
            weekday INTEGER NOT NULL,
            user_id INTEGER
                REFERENCES users(id) ON DELETE CASCADE,
            shift_type VARCHAR(10) NOT NULL,
            created_at TIMESTAMP NOT NULL DEFAULT NOW(),
            CONSTRAINT ck_rotation_slot_weekday CHECK (weekday BETWEEN 0 AND 6),
            CONSTRAINT ck_rotation_slot_week_index CHECK (week_index >= 0),
            CONSTRAINT ck_rotation_slot_shift_type
                CHECK (shift_type IN ('M', 'E', 'OFF'))
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_rotation_slots_rotation "
        "ON schedule_rotation_slots(rotation_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_rotation_slots_user "
        "ON schedule_rotation_slots(user_id)"
    )
    # One row per (rotation, week_index, weekday, user_id). Allow multiple
    # OFF rows for the same (rotation, week, weekday) so different reps
    # can all be OFF that day.
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_rotation_slot_user_day
        ON schedule_rotation_slots(rotation_id, week_index, weekday, user_id)
        WHERE user_id IS NOT NULL
        """
    )

    # --- schedule_shifts.rotation_id (link generated shifts back) ---------
    op.execute(
        "ALTER TABLE schedule_shifts "
        "ADD COLUMN IF NOT EXISTS rotation_id VARCHAR(36) "
        "REFERENCES schedule_rotations(id) ON DELETE SET NULL"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_schedule_shifts_rotation_id "
        "ON schedule_shifts(rotation_id)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_schedule_shifts_rotation_id")
    op.execute("ALTER TABLE schedule_shifts DROP COLUMN IF EXISTS rotation_id")
    op.execute("DROP TABLE IF EXISTS schedule_rotation_slots")
    op.execute("DROP INDEX IF EXISTS ix_rotations_active")
    op.execute("DROP INDEX IF EXISTS ix_rotations_org_status")
    op.execute("DROP TABLE IF EXISTS schedule_rotations")
    op.execute("DROP INDEX IF EXISTS ix_rep_attr_org_director")
    op.execute("DROP INDEX IF EXISTS ix_rep_attr_org")
    op.execute("DROP TABLE IF EXISTS schedule_rep_attributes")
    op.execute("DROP INDEX IF EXISTS uq_constraint_profile_org_default")
    op.execute("DROP INDEX IF EXISTS ix_constraint_profiles_org")
    op.execute("DROP TABLE IF EXISTS schedule_constraint_profiles")
