"""Add window column to synth_report_takeaways for 30d / 7d coexistence.

Today every takeaway row is a 30-day analysis. The new Pulse page wants
both 30-day (strategic / multi-week) AND 7-day (this-week / actionable)
takeaways so users can switch horizons. Each window gets its own row so
the two horizons coexist for the same (org, report_type).

Schema change:
  - synth_report_takeaways.window VARCHAR(8) NOT NULL DEFAULT '30d'
      Values: '30d' | '7d'. Existing rows backfilled to '30d' (which
      matches what they all are today). New ix_synth_takeaways_org_window
      index covers the new lookup pattern.

Forward-only. Idempotent on rerun.

Revision ID: 143_synth_takeaway_window
Revises: 142_command_center_snapshots
Create Date: 2026-04-29
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text


revision = '143_synth_takeaway_window'
down_revision = '142_command_center_snapshots'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)

    if 'synth_report_takeaways' not in set(inspector.get_table_names()):
        # Table missing — nothing to alter. Will be created by a future migration if needed.
        return

    cols = {c['name'] for c in inspector.get_columns('synth_report_takeaways')}

    if 'window' not in cols:
        # Add NOT NULL with a server default so existing rows backfill to '30d'.
        op.add_column(
            'synth_report_takeaways',
            sa.Column(
                'window',
                sa.String(8),
                nullable=False,
                server_default='30d',
            ),
        )
        # Backfill is implicit via the server_default. Leave the default in
        # place so future inserts that omit the column still get '30d'; the
        # task always passes an explicit value.

    existing_indexes = {idx['name'] for idx in inspector.get_indexes('synth_report_takeaways')}
    if 'ix_synth_takeaways_org_type_window' not in existing_indexes:
        # Lookup pattern is (org, report_type, window) ORDER BY generated_at DESC.
        # The existing ix_synth_takeaways_org_date covers (org, date) which is
        # close but not great for the new query. Add a window-aware index.
        # `window` must be double-quoted in raw SQL — it's a reserved
        # keyword in CREATE INDEX context (window-function clause).
        conn.execute(text("""
            CREATE INDEX ix_synth_takeaways_org_type_window
              ON synth_report_takeaways (organization_id, report_type, "window", generated_at DESC)
        """))


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)

    if 'synth_report_takeaways' not in set(inspector.get_table_names()):
        return

    existing_indexes = {idx['name'] for idx in inspector.get_indexes('synth_report_takeaways')}
    if 'ix_synth_takeaways_org_type_window' in existing_indexes:
        conn.execute(text('DROP INDEX IF EXISTS ix_synth_takeaways_org_type_window'))

    cols = {c['name'] for c in inspector.get_columns('synth_report_takeaways')}
    if 'window' in cols:
        op.drop_column('synth_report_takeaways', 'window')
