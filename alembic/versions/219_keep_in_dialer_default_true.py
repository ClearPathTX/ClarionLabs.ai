"""Flip power_dialer_leads.keep_in_dialer server_default to TRUE.

Revision ID: 219_keep_in_dialer_default_true
Revises: 218_lead_status_additions
Create Date: 2026-05-27

Why
---
Ingestion of new leads previously defaulted ``keep_in_dialer=False`` and
only set it to True for an Oscar-insurance allowlist via
``has_auto_queue_insurance``. As a result, ~9,500 fresh leads sat with
``keep_in_dialer=False`` and were invisible to the auto-dialer queue.

The application logic now treats every freshly ingested lead as dialable
(see ``meta_leads_api.py`` and the model ``default=True``). This
migration aligns the Postgres-side ``DEFAULT`` so that any path which
bypasses SQLAlchemy ORM (raw psql INSERTs, scripts, CPTS-side writes)
also sees the lead as dialable.

This migration is data-non-destructive: it only changes the column's
server-side default; existing rows are untouched. A separate one-off
backfill (run after deploy) is responsible for unsticking the historical
``keep_in_dialer=False`` leads.

Idempotent: ALTER COLUMN ... SET DEFAULT is safe to re-run.
"""

from alembic import op


revision = "219_keep_in_dialer_default_true"
down_revision = "218_lead_status_additions"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "ALTER TABLE power_dialer_leads "
        "ALTER COLUMN keep_in_dialer SET DEFAULT TRUE"
    )


def downgrade():
    op.execute(
        "ALTER TABLE power_dialer_leads "
        "ALTER COLUMN keep_in_dialer SET DEFAULT FALSE"
    )
