"""Add Phase 4 Track B project_memory table.

Revision ID: 183_phase4_track_b_project_memory
Revises: 182_phase4_track_a_thread_memory

Phase 4 Track B introduces a per-project rolling memory row that the
nightly ``refresh_project_memory`` worker maintains:

  - ``rolling_summary``       Sonnet 4.6-distilled summary of the project's
                              recent activity (last-N message summaries +
                              embeddings rolled into one paragraph).
  - ``recurring_topics``      JSONB array of {topic, last_seen,
                              mention_count, thread_ids} entries surfaced
                              by ``find_semantic_clusters`` over the
                              project's ``messages.embedding`` rows.
  - ``last_summarized_at``    Timestamp of the last successful refresh —
                              the worker uses this to skip projects that
                              haven't seen activity since the previous
                              tick (idempotency guard).
  - ``last_summarized_message_id``
                              The ``messages.id`` watermark from the most
                              recent refresh. Combined with
                              ``last_summarized_at`` it makes the per-
                              project worker idempotent: re-running it on
                              an unchanged project is a no-op.

One row per project (UNIQUE(project_id)). ON DELETE CASCADE from projects
so a deleted project takes its memory row with it. The
``last_summarized_message_id`` FK uses ON DELETE SET NULL so deleted
messages don't break the watermark.

The migration is idempotent (``CREATE TABLE IF NOT EXISTS``,
``CREATE INDEX IF NOT EXISTS``) so CPTS replay scenarios are safe.
"""
from alembic import op


revision = '183_phase4_track_b_project_memory'
down_revision = '182_phase4_track_a_thread_memory'
branch_labels = None
depends_on = None


def upgrade():
    # Idempotent CREATE TABLE — safe under CPTS replay scenarios.
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS project_memory (
            id BIGSERIAL PRIMARY KEY,
            project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            organization_id VARCHAR(36) NOT NULL,
            rolling_summary TEXT,
            recurring_topics JSONB DEFAULT '[]'::jsonb,
            last_summarized_at TIMESTAMPTZ,
            last_summarized_message_id INTEGER REFERENCES messages(id) ON DELETE SET NULL,
            created_at TIMESTAMPTZ DEFAULT now(),
            updated_at TIMESTAMPTZ DEFAULT now(),
            UNIQUE(project_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_project_memory_project ON project_memory(project_id)"
    )


def downgrade():
    op.execute("DROP INDEX IF EXISTS ix_project_memory_project")
    op.execute("DROP TABLE IF EXISTS project_memory")
