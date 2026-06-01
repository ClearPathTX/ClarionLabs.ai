"""CRM list-view `view_kind` — mark system views (Hotlist).

Revision ID: 233_crm_list_view_kind
Revises: 232_backfill_open_to_new
Create Date: 2026-06-01

What this does
--------------
The Leads page is gaining advanced filters + saved Views, and the "Hotlist"
quick-filter is being promoted from a hardcoded stage frozenset into an
admin-editable, org-level saved View. To distinguish that system View from
ordinary user-created views, add a nullable `view_kind` discriminator on
`crm_list_views`:

    view_kind  VARCHAR(32)  NULL
        NULL        → ordinary user view (unchanged behavior)
        'hotlist'   → the org's Hotlist definition (one per org, admin-editable)

A partial index supports the per-org Hotlist lookup in list_opportunities.

There is no DB-level uniqueness constraint on (org, 'hotlist') — the endpoint
enforces "one Hotlist view per org" so the migration stays purely additive and
idempotent (and replay-safe on staging/prod parity).

Idempotency
-----------
ADD COLUMN IF NOT EXISTS / CREATE INDEX IF NOT EXISTS — safe to replay.
"""
from alembic import op
import sqlalchemy as sa


revision = "233_crm_list_view_kind"
down_revision = "232_backfill_open_to_new"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text(
        "ALTER TABLE crm_list_views ADD COLUMN IF NOT EXISTS "
        "view_kind VARCHAR(32) NULL"
    ))
    conn.execute(sa.text(
        "CREATE INDEX IF NOT EXISTS ix_crm_list_views_kind "
        "ON crm_list_views (organization_id, view_kind) "
        "WHERE view_kind IS NOT NULL"
    ))


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("DROP INDEX IF EXISTS ix_crm_list_views_kind"))
    conn.execute(sa.text(
        "ALTER TABLE crm_list_views DROP COLUMN IF EXISTS view_kind"
    ))
