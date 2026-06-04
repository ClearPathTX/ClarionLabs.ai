"""Backfill lead status 'open' → 'new'.

Revision ID: 232_backfill_open_to_new
Revises: 231_merge_226_and_230
Create Date: 2026-06-01

What this does
--------------
Rewrites every `crm_enhancement` row with `status = 'open'` (case-insensitive)
to `status = 'new'`.

Why
---
2026-06-01: the intake default was reverted from 'open' back to 'new', and a
new "New" canonical pipeline stage was added before "Needs F/U". Leads created
under the 2026-05-29 'open' default were showing "Open" in the Stage dropdown
but "Needs F/U" on the top stepper (because 'open' mapped to Needs F/U). This
backfill lands them all on "New" in both places.

`is_pipeline_visible` is a STORED generated column (status NOT IN excluded...).
'new' is not an excluded status, so the column recomputes to true on UPDATE —
no rows drop out of the pipeline list.

Idempotent — re-running finds no remaining 'open' rows. SQLite (tests) is a
no-op; the leads list / generated columns are Postgres-only concerns.
"""
from alembic import op
import sqlalchemy as sa


revision = "232_backfill_open_to_new"
down_revision = "231_merge_226_and_230"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        # Tests run on SQLite; this is a prod data cleanup only.
        return

    result = bind.execute(sa.text(
        "UPDATE crm_enhancement SET status = 'new' WHERE lower(status) = 'open'"
    ))
    # result.rowcount is reliable for UPDATE on psycopg2.
    print(f"[232] Rewrote {result.rowcount} crm_enhancement rows from 'open' -> 'new'")


def downgrade() -> None:
    # No-op: we don't want to re-introduce the deprecated 'open' status.
    pass
