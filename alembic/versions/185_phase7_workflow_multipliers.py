"""Add Phase 7 workflow-multiplier tables.

Revision ID: 185_phase7_workflow_multipliers
Revises: 184_phase6_anomaly_detection

Phase 7 (Workflow Multipliers) introduces four primitives that turn the analyst
from a tool the user *visits* into part of the user's workweek:

1. ``templates`` — saved analyses that re-run on demand against fresh data.
   Stores the seed prompt + light parameter substitution + optional system-
   prompt addendum. Replay re-runs the analyst with fresh tools (we never
   freeze responses — data goes stale within hours).

2. ``template_schedules`` — per-template cron firings owned by the user. The
   ``tick_template_schedules`` worker (every minute, via beat) selects rows
   where ``enabled=true AND next_run_at <= now()`` and enqueues per-row
   ``run_template`` execution. Per-user TZ + ``UserPreferences.quiet_hours``
   gating reuses the Phase 6 anomaly worker pattern.

3. ``template_runs`` — durable history of every scheduled or run-now firing.
   Stores the resolved seed question + structured ``result_blocks`` JSONB so
   the run-detail UI can re-render without re-invoking tools, plus a
   ``tool_call_log`` for debugging "the run failed at 8 AM" without rerunning
   the analyst. Linked from a ``Notification`` row with
   ``notification_type='template_run_complete'`` (no schema change to
   notifications — the type column is a free-form String(50)).

4. ``message_notes`` — per-user, durable commentary attached to specific
   assistant messages. Own ``search_vector`` TSVECTOR column with its own GIN
   index (mirror of Phase 3's ``messages_search_vector_trigger`` pattern at
   migration 157). Soft-deleted via ``deleted_at`` so undo is a single
   timestamp clear.

Migration is idempotent (``CREATE TABLE IF NOT EXISTS``,
``CREATE INDEX IF NOT EXISTS``, ``CREATE OR REPLACE FUNCTION``) so CPTS
replay scenarios stay safe. Downgrade reverses everything in FK-correct order.

Revision number: deliberately skips 162 because the user's pipeline-stages
work on ``feature/clarion-design-system`` already owns ``162_add_pipeline_stages``
locally. Skipping avoids a head-conflict at integration-merge time; the two
revisions can land in either order.
"""
from alembic import op


revision = '185_phase7_workflow_multipliers'
down_revision = '184_phase6_anomaly_detection'
branch_labels = None
depends_on = None


def upgrade():
    # ------------------------------------------------------------------
    # templates — the reusable prompt definition
    # ------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS templates (
            id BIGSERIAL PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL,
            owner_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
            name VARCHAR(255) NOT NULL,
            description TEXT,
            seed_message TEXT NOT NULL,
            system_prompt_addendum TEXT,
            -- e.g. {"date_range": "last_7_days"} — see D6 for the whitelist
            default_params JSONB NOT NULL DEFAULT '{}'::jsonb,
            -- nullable list of block kinds the model is told to always emit
            -- (e.g. ["kpi","trend_summary","recommendations"])
            frozen_block_kinds JSONB,
            source_conversation_id INTEGER REFERENCES conversations(id) ON DELETE SET NULL,
            source_message_id INTEGER REFERENCES messages(id) ON DELETE SET NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            archived_at TIMESTAMPTZ
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_templates_owner_active "
        "ON templates (owner_user_id, archived_at) "
        "WHERE archived_at IS NULL"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_templates_project_active "
        "ON templates (project_id, archived_at) "
        "WHERE archived_at IS NULL AND project_id IS NOT NULL"
    )

    # ------------------------------------------------------------------
    # template_schedules — per-template cron firings (per-user TZ-aware)
    # ------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS template_schedules (
            id BIGSERIAL PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL,
            template_id BIGINT NOT NULL REFERENCES templates(id) ON DELETE CASCADE,
            owner_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            -- 'daily' | 'weekly' | 'monthly' | 'custom'
            cadence VARCHAR(20) NOT NULL,
            at_local_time TIME NOT NULL,
            -- weekly only (0=Mon..6=Sun, ISO weekday minus 1 — see worker)
            weekday SMALLINT,
            -- monthly only (1..28; 29-31 collapse to last-day-of-month)
            day_of_month SMALLINT,
            -- custom only — standard 5-field cron expression
            cron_expr TEXT,
            -- ['app'] | ['app','email']; v1 ships app-only, email is stubbed
            delivery_channels JSONB NOT NULL DEFAULT '["app"]'::jsonb,
            enabled BOOLEAN NOT NULL DEFAULT true,
            next_run_at TIMESTAMPTZ NOT NULL,
            last_run_at TIMESTAMPTZ,
            last_run_status VARCHAR(20),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    # Partial index — the tick worker selects WHERE enabled=true AND next_run_at <= now().
    # Partial keeps the index small and the planner happy on the hot path.
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_template_schedules_due "
        "ON template_schedules (next_run_at) "
        "WHERE enabled = true"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_template_schedules_template "
        "ON template_schedules (template_id)"
    )

    # ------------------------------------------------------------------
    # template_runs — durable history of every firing
    # ------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS template_runs (
            id BIGSERIAL PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL,
            template_id BIGINT NOT NULL REFERENCES templates(id) ON DELETE CASCADE,
            owner_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            -- nullable for run-now (no schedule); set for scheduled firings
            schedule_id BIGINT REFERENCES template_schedules(id) ON DELETE SET NULL,
            scheduled_at TIMESTAMPTZ NOT NULL,
            started_at TIMESTAMPTZ,
            finished_at TIMESTAMPTZ,
            -- the post-substitution prompt actually sent to the analyst
            seed_question TEXT NOT NULL,
            -- the structured block array the analyst emitted; null until succeeded
            result_blocks JSONB,
            -- Claude's final prose text; null until succeeded
            result_text TEXT,
            -- list of {tool_name, args, latency_ms} for debugging
            tool_call_log JSONB,
            error_message TEXT,
            -- 'queued' | 'running' | 'succeeded' | 'failed' | 'empty'
            status VARCHAR(20) NOT NULL DEFAULT 'queued',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    # "Recent runs" sidebar: SELECT ... WHERE owner_user_id = ? ORDER BY scheduled_at DESC.
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_template_runs_owner_scheduled "
        "ON template_runs (owner_user_id, scheduled_at DESC)"
    )
    # Monitoring: in-flight runs.
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_template_runs_in_flight "
        "ON template_runs (status, scheduled_at) "
        "WHERE status IN ('queued', 'running')"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_template_runs_template "
        "ON template_runs (template_id, scheduled_at DESC)"
    )

    # ------------------------------------------------------------------
    # message_notes — per-user durable commentary on assistant messages
    # ------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS message_notes (
            id BIGSERIAL PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL,
            message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
            author_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            note_text TEXT NOT NULL,
            search_vector TSVECTOR,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            deleted_at TIMESTAMPTZ
        )
        """
    )
    # FTS trigger function — mirror of messages_search_vector_trigger from
    # migration 157. CREATE OR REPLACE so a re-run is harmless.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION message_notes_search_vector_update()
        RETURNS trigger AS $$
        BEGIN
            NEW.search_vector := to_tsvector('english', COALESCE(NEW.note_text, ''));
            RETURN NEW;
        END
        $$ LANGUAGE plpgsql
        """
    )
    # DROP IF EXISTS + CREATE so a re-run replaces cleanly.
    op.execute("DROP TRIGGER IF EXISTS message_notes_search_vector_trigger ON message_notes")
    op.execute(
        """
        CREATE TRIGGER message_notes_search_vector_trigger
            BEFORE INSERT OR UPDATE OF note_text
            ON message_notes
            FOR EACH ROW EXECUTE FUNCTION message_notes_search_vector_update()
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_message_notes_search "
        "ON message_notes USING GIN (search_vector) "
        "WHERE deleted_at IS NULL"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_message_notes_message_author "
        "ON message_notes (message_id, author_user_id) "
        "WHERE deleted_at IS NULL"
    )
    # The project-memory feed (A1.7) reads recent notes for a user across all
    # their messages. This index supports that "give me my N most recent notes"
    # query without scanning the FTS index.
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_message_notes_author_created "
        "ON message_notes (author_user_id, created_at DESC) "
        "WHERE deleted_at IS NULL"
    )


def downgrade():
    # Reverse FK order: notes -> runs -> schedules -> templates.
    op.execute("DROP INDEX IF EXISTS ix_message_notes_author_created")
    op.execute("DROP INDEX IF EXISTS ix_message_notes_message_author")
    op.execute("DROP INDEX IF EXISTS ix_message_notes_search")
    op.execute("DROP TRIGGER IF EXISTS message_notes_search_vector_trigger ON message_notes")
    op.execute("DROP FUNCTION IF EXISTS message_notes_search_vector_update()")
    op.execute("DROP TABLE IF EXISTS message_notes")

    op.execute("DROP INDEX IF EXISTS ix_template_runs_template")
    op.execute("DROP INDEX IF EXISTS ix_template_runs_in_flight")
    op.execute("DROP INDEX IF EXISTS ix_template_runs_owner_scheduled")
    op.execute("DROP TABLE IF EXISTS template_runs")

    op.execute("DROP INDEX IF EXISTS ix_template_schedules_template")
    op.execute("DROP INDEX IF EXISTS ix_template_schedules_due")
    op.execute("DROP TABLE IF EXISTS template_schedules")

    op.execute("DROP INDEX IF EXISTS ix_templates_project_active")
    op.execute("DROP INDEX IF EXISTS ix_templates_owner_active")
    op.execute("DROP TABLE IF EXISTS templates")
