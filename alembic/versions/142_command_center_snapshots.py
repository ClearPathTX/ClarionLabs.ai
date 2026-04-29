"""Add command_center_snapshots — Postgres mirror of state-of-business cache.

Today the State-of-Business endpoint reads from Redis. On a Redis miss it
recomputes synchronously, which can take 200–500ms of SQL aggregates and
shows up as a blank dashboard for the user.

This table holds the latest computed payload per org so that the endpoint
can fall back to a fast SELECT instead of a live recompute. The Celery
refresh task UPSERTs into this table every 15 minutes alongside its Redis
write — Redis stays the hot cache, Postgres stays the warm fallback.

Schema:
  - organization_id  PK
  - payload          JSONB — the full state-of-business response
                     (chips + connections + module_metrics + computed_at)
  - updated_at       TIMESTAMPTZ — when the worker last wrote

Tenant-scoped, RLS enabled with the same `tenant_isolation` policy used by
all other org-scoped tables (see 042_enable_row_level_security.py).

Forward-only. Idempotent on rerun.

Revision ID: 142_command_center_snapshots
Revises: 141_module_briefs
Create Date: 2026-04-29
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text
from sqlalchemy.dialects import postgresql


revision = '142_command_center_snapshots'
down_revision = '141_module_briefs'
branch_labels = None
depends_on = None


RLS_TABLES = ['command_center_snapshots']


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())

    if 'command_center_snapshots' not in existing_tables:
        op.create_table(
            'command_center_snapshots',
            sa.Column(
                'organization_id',
                sa.String(36),
                sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                primary_key=True,
            ),
            sa.Column(
                'payload',
                postgresql.JSONB(astext_type=sa.Text()),
                nullable=False,
            ),
            sa.Column(
                'updated_at',
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.text('now()'),
            ),
        )
        op.create_index(
            'ix_command_center_snapshots_updated',
            'command_center_snapshots',
            ['updated_at'],
        )

    # RLS — same pattern as migration 139.
    existing_policies = set()
    rows = conn.execute(text(
        "SELECT tablename, policyname FROM pg_policies WHERE schemaname = 'public'"
    )).fetchall()
    for r in rows:
        existing_policies.add((r[0], r[1]))

    for table_name in RLS_TABLES:
        if table_name not in set(inspect(conn).get_table_names()):
            continue

        conn.execute(text(f'GRANT SELECT, INSERT, UPDATE, DELETE ON "{table_name}" TO app_user'))
        conn.execute(text(f'ALTER TABLE "{table_name}" ENABLE ROW LEVEL SECURITY'))

        if (table_name, 'tenant_isolation') not in existing_policies:
            conn.execute(text(f"""
                CREATE POLICY tenant_isolation ON "{table_name}"
                    USING (organization_id = current_setting('app.current_org_id', true))
                    WITH CHECK (organization_id = current_setting('app.current_org_id', true))
            """))


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())

    existing_policies = set()
    rows = conn.execute(text(
        "SELECT tablename, policyname FROM pg_policies WHERE schemaname = 'public'"
    )).fetchall()
    for r in rows:
        existing_policies.add((r[0], r[1]))

    for table_name in RLS_TABLES:
        if table_name not in existing_tables:
            continue
        if (table_name, 'tenant_isolation') in existing_policies:
            conn.execute(text(f'DROP POLICY tenant_isolation ON "{table_name}"'))
        conn.execute(text(f'ALTER TABLE "{table_name}" DISABLE ROW LEVEL SECURITY'))

    if 'command_center_snapshots' in existing_tables:
        op.drop_index('ix_command_center_snapshots_updated', table_name='command_center_snapshots')
        op.drop_table('command_center_snapshots')
