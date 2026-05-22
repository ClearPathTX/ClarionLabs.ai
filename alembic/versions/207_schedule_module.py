"""Schedule module — tables + RBAC capability seed.

Revision ID: 207_schedule_module
Revises: 206_organization_email_settings

Creates five new org-scoped tables for the Schedule module:
  - schedule_templates        — recurring patterns (RRULE)
  - schedule_template_slots   — per-template slot blueprint
  - schedule_shifts           — materialized dated instances
  - schedule_slots            — claimable/assigned positions within a shift
  - schedule_event_logs       — audit trail

Also re-seeds the RBAC capability catalog so the two new keys
(`schedule.view`, `schedule.admin`) are inserted into the global
`capabilities` table.

Idempotent: every CREATE uses IF NOT EXISTS; capability seed uses
ON CONFLICT DO NOTHING. Safe to replay (CPTS shares this DB and
can replay revisions).
"""

from alembic import op


revision = "207_schedule_module"
down_revision = "206_organization_email_settings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- schedule_templates ---------------------------------------------
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS schedule_templates (
            id                  VARCHAR(36)  PRIMARY KEY,
            organization_id     VARCHAR(36)  NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            name                VARCHAR(120) NOT NULL,
            description         TEXT,
            pick_mode           VARCHAR(20)  NOT NULL DEFAULT 'open_claim',
            recurrence_rule     TEXT         NOT NULL,
            start_date          DATE         NOT NULL,
            end_date            DATE,
            start_time          TIME         NOT NULL,
            end_time            TIME         NOT NULL,
            timezone            VARCHAR(64)  NOT NULL DEFAULT 'America/New_York',
            status              VARCHAR(20)  NOT NULL DEFAULT 'active',
            created_by_user_id  INTEGER      REFERENCES users(id) ON DELETE SET NULL,
            created_at          TIMESTAMP    NOT NULL DEFAULT (now() at time zone 'utc'),
            updated_at          TIMESTAMP    NOT NULL DEFAULT (now() at time zone 'utc')
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_schedule_templates_org "
        "ON schedule_templates (organization_id)"
    )

    # --- schedule_template_slots ----------------------------------------
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS schedule_template_slots (
            id           VARCHAR(36)  PRIMARY KEY,
            template_id  VARCHAR(36)  NOT NULL REFERENCES schedule_templates(id) ON DELETE CASCADE,
            task_name    VARCHAR(120) NOT NULL,
            count        INTEGER      NOT NULL DEFAULT 1,
            notes        TEXT
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_schedule_template_slots_template "
        "ON schedule_template_slots (template_id)"
    )

    # --- schedule_shifts ------------------------------------------------
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS schedule_shifts (
            id                  VARCHAR(36)  PRIMARY KEY,
            organization_id     VARCHAR(36)  NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            template_id         VARCHAR(36)  REFERENCES schedule_templates(id) ON DELETE SET NULL,
            name                VARCHAR(120) NOT NULL,
            description         TEXT,
            shift_date          DATE         NOT NULL,
            start_time          TIME         NOT NULL,
            end_time            TIME         NOT NULL,
            timezone            VARCHAR(64)  NOT NULL DEFAULT 'America/New_York',
            pick_mode           VARCHAR(20)  NOT NULL DEFAULT 'open_claim',
            status              VARCHAR(20)  NOT NULL DEFAULT 'draft',
            created_by_user_id  INTEGER      REFERENCES users(id) ON DELETE SET NULL,
            published_at        TIMESTAMP,
            created_at          TIMESTAMP    NOT NULL DEFAULT (now() at time zone 'utc'),
            updated_at          TIMESTAMP    NOT NULL DEFAULT (now() at time zone 'utc')
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_schedule_shifts_org "
        "ON schedule_shifts (organization_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_schedule_shifts_template "
        "ON schedule_shifts (template_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_schedule_shifts_org_date "
        "ON schedule_shifts (organization_id, shift_date)"
    )
    # Prevent duplicate expansion of the same template/date.
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_schedule_shift_template_instance
        ON schedule_shifts (organization_id, template_id, shift_date)
        WHERE template_id IS NOT NULL
        """
    )

    # --- schedule_slots -------------------------------------------------
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS schedule_slots (
            id                   VARCHAR(36)  PRIMARY KEY,
            organization_id      VARCHAR(36)  NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            shift_id             VARCHAR(36)  NOT NULL REFERENCES schedule_shifts(id) ON DELETE CASCADE,
            task_name            VARCHAR(120) NOT NULL,
            assigned_user_id     INTEGER      REFERENCES users(id) ON DELETE SET NULL,
            status               VARCHAR(20)  NOT NULL DEFAULT 'open',
            claimed_at           TIMESTAMP,
            assigned_at          TIMESTAMP,
            assigned_by_user_id  INTEGER      REFERENCES users(id) ON DELETE SET NULL,
            notes                TEXT,
            created_at           TIMESTAMP    NOT NULL DEFAULT (now() at time zone 'utc'),
            updated_at           TIMESTAMP    NOT NULL DEFAULT (now() at time zone 'utc')
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_schedule_slots_org "
        "ON schedule_slots (organization_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_schedule_slots_shift "
        "ON schedule_slots (shift_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_schedule_slots_assignee "
        "ON schedule_slots (assigned_user_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_schedule_slots_assignee_status "
        "ON schedule_slots (assigned_user_id, status)"
    )

    # --- schedule_event_logs --------------------------------------------
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS schedule_event_logs (
            id               VARCHAR(36) PRIMARY KEY,
            organization_id  VARCHAR(36) NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            template_id      VARCHAR(36) REFERENCES schedule_templates(id) ON DELETE SET NULL,
            shift_id         VARCHAR(36) REFERENCES schedule_shifts(id) ON DELETE SET NULL,
            slot_id          VARCHAR(36) REFERENCES schedule_slots(id) ON DELETE SET NULL,
            actor_user_id    INTEGER     REFERENCES users(id) ON DELETE SET NULL,
            action           VARCHAR(40) NOT NULL,
            payload          JSONB,
            created_at       TIMESTAMP   NOT NULL DEFAULT (now() at time zone 'utc')
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_schedule_event_logs_org "
        "ON schedule_event_logs (organization_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_schedule_event_logs_created "
        "ON schedule_event_logs (created_at)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_schedule_event_logs_org_created "
        "ON schedule_event_logs (organization_id, created_at)"
    )

    # --- RBAC capability seed -------------------------------------------
    # Re-seed the global capability catalog so `schedule.view` and
    # `schedule.admin` rows appear. INSERT ... ON CONFLICT DO NOTHING.
    from app.core.capability_catalog import seed_capabilities
    seed_capabilities(op.get_bind())


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS schedule_event_logs")
    op.execute("DROP TABLE IF EXISTS schedule_slots")
    op.execute("DROP TABLE IF EXISTS schedule_shifts")
    op.execute("DROP TABLE IF EXISTS schedule_template_slots")
    op.execute("DROP TABLE IF EXISTS schedule_templates")
    # Capability rows are left in place — they're harmless without backing
    # routes, and removing them could orphan per-org RoleCapability rows.
