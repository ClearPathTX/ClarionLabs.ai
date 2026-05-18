"""Add Leads Access health columns to organization_meta_pages.

Revision ID: 201_meta_leads_access_health_columns
Revises: 200_add_salesforce_id_to_crm_enhancement
Create Date: 2026-05-18

Adds three nullable columns so the meta_leads_health_tasks probe (every 6h)
can persist per-Page Leads Access assignment status. Meta requires a manual
"Business Settings → Integrations → Leads Access → Assign CRM" step in
Business Manager — webhook subscription via `subscribed_apps` is necessary
but not sufficient. The probe detects when that assignment is missing or
has been revoked.

  - organization_meta_pages.lead_access_status         VARCHAR(32) nullable
                                                       (healthy|revoked|stale|unchecked)
  - organization_meta_pages.lead_access_last_checked_at TIMESTAMPTZ nullable
  - organization_meta_pages.lead_access_last_error      TEXT       nullable

Idempotent: CPTS shares this DB.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "201_meta_leads_access_health_columns"
down_revision = "200_add_salesforce_id_to_crm_enhancement"
branch_labels = None
depends_on = None


_COLUMNS = [
    ("lead_access_status", "VARCHAR(32)", sa.String(length=32)),
    ("lead_access_last_checked_at", "TIMESTAMP WITH TIME ZONE", sa.DateTime(timezone=True)),
    ("lead_access_last_error", "TEXT", sa.Text()),
]


def upgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    dialect = bind.dialect.name

    if "organization_meta_pages" not in insp.get_table_names():
        return

    existing_cols = {c["name"] for c in insp.get_columns("organization_meta_pages")}

    for name, pg_type, sa_type in _COLUMNS:
        if name in existing_cols:
            continue
        if dialect == "postgresql":
            op.execute(
                f"ALTER TABLE organization_meta_pages "
                f"ADD COLUMN IF NOT EXISTS {name} {pg_type}"
            )
        else:
            op.add_column(
                "organization_meta_pages",
                sa.Column(name, sa_type, nullable=True),
            )


def downgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    dialect = bind.dialect.name

    if "organization_meta_pages" not in insp.get_table_names():
        return

    existing_cols = {c["name"] for c in insp.get_columns("organization_meta_pages")}

    for name, _pg, _sa in _COLUMNS:
        if name not in existing_cols:
            continue
        if dialect == "postgresql":
            op.execute(
                f"ALTER TABLE organization_meta_pages DROP COLUMN IF EXISTS {name}"
            )
        else:
            op.drop_column("organization_meta_pages", name)
