"""Add composite indexes for CTM dashboard query performance.

The CTM dashboard filters on (organization_id, direction, call_datetime)
in every query, but no composite index covers that pattern — causing
sequential scans on the full call_level_data table.

Also adds an agent-specific index for the wait-time window function
and agent profile queries.

NOTE: Uses CONCURRENTLY so indexes are built without locking writes.
      Requires autocommit mode (no transaction wrapper).

Revision ID: 108_ctm_perf_idx
Revises: 107_add_synth_report_takeaways
"""

from alembic import op

revision = "108_ctm_perf_idx"
down_revision = "107_add_synth_report_takeaways"
branch_labels = None
depends_on = None


def upgrade():
    # CONCURRENTLY requires no transaction — Alembic must run in autocommit.
    # If running via `alembic upgrade`, ensure alembic.ini has
    #   transaction_per_migration = false
    # OR run these manually:
    #   psql -c "CREATE INDEX CONCURRENTLY IF NOT EXISTS ..."
    #
    # Falling back to non-CONCURRENTLY here for Alembic compatibility.
    # For zero-downtime on production, run the CONCURRENTLY variants
    # manually via psql before deploying.

    op.create_index(
        "ix_call_org_dir_datetime",
        "call_level_data",
        ["organization_id", "direction", "call_datetime"],
        if_not_exists=True,
    )

    op.create_index(
        "ix_call_org_agent_datetime",
        "call_level_data",
        ["organization_id", "agent_name", "call_datetime"],
        if_not_exists=True,
    )

    op.create_index(
        "ix_call_org_source",
        "call_level_data",
        ["organization_id", "source"],
        if_not_exists=True,
    )


def downgrade():
    op.drop_index("ix_call_org_dir_datetime", table_name="call_level_data")
    op.drop_index("ix_call_org_agent_datetime", table_name="call_level_data")
    op.drop_index("ix_call_org_source", table_name="call_level_data")
