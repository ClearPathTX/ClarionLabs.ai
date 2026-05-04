"""Add module + headline_metric columns to clarion_briefs.

v2.3 reframes the daily Clarion brief as one row per (org, module, day) —
scoped to Meta Ads, Google Ads, and CTM Dashboard for now. Each module's
launcher card on the dashboard reads its own brief's severity (drives the
red/amber/green dot) and headline_metric (drives the inline metric in the
bottom-right of the card).

Schema changes:
  - clarion_briefs.module          VARCHAR(32) NULL
      Module key — 'meta' | 'googleads' | 'ctm' (extensible). Nullable so
      pre-v2.3 rows (single-finding briefs from v2.0) don't blow up.
  - clarion_briefs.headline_metric JSONB NULL
      One key inline metric for the launcher card. Shape:
        { value, prefix?, suffix?, label }
      e.g. { "value": 19.10, "prefix": "$", "suffix": null, "label": "CPM" }
  - Partial unique index on (organization_id, module, DATE(generated_at AT TIME ZONE 'UTC'))
      Where module IS NOT NULL — prevents duplicate briefs for the same
      (org, module, day) without disturbing legacy NULL-module rows.

Forward-only. Idempotent on rerun.

Revision ID: 141_module_briefs
Revises: 140_clarion_starters_add_source
Create Date: 2026-04-29
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text
from sqlalchemy.dialects import postgresql


revision = '141_module_briefs'
down_revision = '140_clarion_starters_add_source'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)

    if 'clarion_briefs' not in set(inspector.get_table_names()):
        # 139 hasn't been applied — nothing to alter.
        return

    cols = {c['name'] for c in inspector.get_columns('clarion_briefs')}

    if 'module' not in cols:
        op.add_column(
            'clarion_briefs',
            sa.Column('module', sa.String(32), nullable=True),
        )

    if 'headline_metric' not in cols:
        op.add_column(
            'clarion_briefs',
            sa.Column('headline_metric',
                      postgresql.JSONB(astext_type=sa.Text()),
                      nullable=True),
        )

    # Dedup index — module-aware. Postgres requires the date expression to
    # be IMMUTABLE for an index expression. `DATE(generated_at AT TIME ZONE 'UTC')`
    # is IMMUTABLE because the timezone literal is fixed. Partial on
    # `module IS NOT NULL` so legacy single-finding rows don't conflict.
    existing_indexes = {idx['name'] for idx in inspector.get_indexes('clarion_briefs')}
    if 'ix_clarion_briefs_org_module_day' not in existing_indexes:
        conn.execute(text("""
            CREATE UNIQUE INDEX ix_clarion_briefs_org_module_day
              ON clarion_briefs (
                organization_id,
                module,
                (DATE(generated_at AT TIME ZONE 'UTC'))
              )
              WHERE module IS NOT NULL
        """))


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)

    if 'clarion_briefs' not in set(inspector.get_table_names()):
        return

    existing_indexes = {idx['name'] for idx in inspector.get_indexes('clarion_briefs')}
    if 'ix_clarion_briefs_org_module_day' in existing_indexes:
        conn.execute(text('DROP INDEX IF EXISTS ix_clarion_briefs_org_module_day'))

    cols = {c['name'] for c in inspector.get_columns('clarion_briefs')}
    if 'headline_metric' in cols:
        op.drop_column('clarion_briefs', 'headline_metric')
    if 'module' in cols:
        op.drop_column('clarion_briefs', 'module')
