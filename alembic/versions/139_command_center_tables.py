"""Add Command Center tables: clarion_briefs, user_session_deltas, clarion_starters.

Three new tables backing the redesigned Command Center hero:

  - clarion_briefs        — overnight LLM-generated finding per org, one row/day.
                            Surfaces in the right-rail "Overnight Brief" panel.
  - user_session_deltas   — pre-computed "since last login" rollups, one row per user.
                            Surfaces in the bottom strip of the hero.
  - clarion_starters      — 3-per-org Clarion Console suggested prompts. Org-scoped
                            (not per-user) so we don't fan out N rows per user when
                            a starter set is the same for everyone in the org.

All three tables are tenant-scoped (organization_id) and get RLS enabled with the
same `tenant_isolation` policy used by the other 81 tenant tables (see migration
042_enable_row_level_security.py).

Forward-only. Idempotent on rerun.

Revision ID: 139_command_center_tables
Revises: 138_ben_plan_matching
Create Date: 2026-04-28
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text
from sqlalchemy.dialects import postgresql


revision = '139_command_center_tables'
down_revision = '138_ben_plan_matching'
branch_labels = None
depends_on = None


# Tables created in this migration that need RLS enabled. Same pattern as 042.
RLS_TABLES = ['clarion_briefs', 'user_session_deltas', 'clarion_starters']


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())

    # ------------------------------------------------------------------
    # clarion_briefs — overnight LLM finding per org
    # ------------------------------------------------------------------
    if 'clarion_briefs' not in existing_tables:
        op.create_table(
            'clarion_briefs',
            sa.Column('id', sa.BigInteger, primary_key=True, autoincrement=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
            sa.Column('generated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
            sa.Column('severity', sa.String(20), nullable=False),
            sa.Column('headline', sa.String(255), nullable=False),
            sa.Column('body', sa.Text, nullable=False),
            sa.Column('seed_question', sa.Text, nullable=False),
            sa.Column('related_module', sa.String(50), nullable=True),
            sa.Column('related_module_path', sa.String(255), nullable=True),
            sa.Column('supporting_data', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
            sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("severity IN ('info','watch','urgent')", name='clarion_briefs_severity_check'),
        )
        op.create_index('ix_clarion_briefs_org_generated', 'clarion_briefs', ['organization_id', sa.text('generated_at DESC')])
        # Composite (org, expires_at) — runtime queries filter by
        # expires_at > now(), but a partial index can't use now() in its
        # predicate (Postgres requires IMMUTABLE functions there). The
        # composite index covers the query just as well.
        op.create_index('ix_clarion_briefs_org_expires', 'clarion_briefs', ['organization_id', 'expires_at'])

    # ------------------------------------------------------------------
    # user_session_deltas — single-row-per-user "since last login" summary
    # ------------------------------------------------------------------
    if 'user_session_deltas' not in existing_tables:
        op.create_table(
            'user_session_deltas',
            sa.Column('user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
            sa.Column('since_timestamp', sa.DateTime(timezone=True), nullable=False),
            sa.Column('computed_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
            sa.Column('deltas', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        )
        op.create_index('ix_user_session_deltas_org', 'user_session_deltas', ['organization_id'])

    # ------------------------------------------------------------------
    # clarion_starters — org-scoped console suggested prompts (3 per org)
    # ------------------------------------------------------------------
    # Org-scoped (not per-user) because the starters are a property of the org's
    # data state, not any particular user's preferences. notifications would
    # require N rows per user per starter; this is one row per starter per org.
    if 'clarion_starters' not in existing_tables:
        op.create_table(
            'clarion_starters',
            sa.Column('id', sa.BigInteger, primary_key=True, autoincrement=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
            sa.Column('label', sa.String(120), nullable=False),
            sa.Column('prompt', sa.Text, nullable=False),
            sa.Column('icon', sa.String(50), nullable=True),
            sa.Column('rank', sa.Integer, nullable=False, server_default='0'),
            sa.Column('generated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
            sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index('ix_clarion_starters_org_rank', 'clarion_starters', ['organization_id', 'rank'])
        # See clarion_briefs note above — partial index with now() is
        # rejected by Postgres. Plain composite is fine for the read path.
        op.create_index('ix_clarion_starters_org_expires', 'clarion_starters', ['organization_id', 'expires_at'])

    # ------------------------------------------------------------------
    # Enable RLS + tenant_isolation policy on all three tables.
    # Mirrors the pattern in 042_enable_row_level_security.py so that the
    # `app_user` role + `app.current_org_id` GUC isolation continues to work.
    # ------------------------------------------------------------------
    existing_policies = set()
    rows = conn.execute(text(
        "SELECT tablename, policyname FROM pg_policies WHERE schemaname = 'public'"
    )).fetchall()
    for r in rows:
        existing_policies.add((r[0], r[1]))

    for table_name in RLS_TABLES:
        # Re-fetch table list after creates above
        if table_name not in set(inspect(conn).get_table_names()):
            continue

        # Grant DML on the new table to app_user (default privileges from 042
        # cover this, but be explicit so a re-run after a partial failure
        # always lands in a known state).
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

    # Drop policy + RLS first, then the tables themselves.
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

    if 'clarion_starters' in existing_tables:
        op.drop_index('ix_clarion_starters_org_expires', table_name='clarion_starters')
        op.drop_index('ix_clarion_starters_org_rank', table_name='clarion_starters')
        op.drop_table('clarion_starters')

    if 'user_session_deltas' in existing_tables:
        op.drop_index('ix_user_session_deltas_org', table_name='user_session_deltas')
        op.drop_table('user_session_deltas')

    if 'clarion_briefs' in existing_tables:
        op.drop_index('ix_clarion_briefs_org_expires', table_name='clarion_briefs')
        op.drop_index('ix_clarion_briefs_org_generated', table_name='clarion_briefs')
        op.drop_table('clarion_briefs')
