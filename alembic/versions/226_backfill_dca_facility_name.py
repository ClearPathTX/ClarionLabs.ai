"""Backfill dialer_call_attempts.facility_name from power_dialer_leads.

Revision ID: 226_backfill_dca_facility_name
Revises: 225_flagler_lead_information_fields
Create Date: 2026-05-29

What this does
--------------
For every row in `dialer_call_attempts` where `facility_name IS NULL` and
`lead_id` resolves to a `power_dialer_leads` row with a non-null
`facility_name`, copy the facility name onto the call-attempt row.

Why
---
`_place_call` in `app/services/auto_dialer_service.py` had been passing
`lead.facility_name` against a `DialerLead` Pydantic model that actually
exposes the field as `account_name`. The `hasattr(lead, 'facility_name')`
guard masked the AttributeError silently, so every analytics row written
since the column was added went out with `facility_name = NULL`.

The code path is now fixed (uses `account_name` with a fallback), but the
analytics service also JOINs to `power_dialer_leads` for facility
resolution so the reports work without this backfill. This migration is
the durable cleanup so the denormalized column is correct for any future
consumer that doesn't JOIN.

Idempotent — only updates rows still NULL, so safe to replay.
"""
from alembic import op
import sqlalchemy as sa


revision = "226_backfill_dca_facility_name"
down_revision = "225_flagler_lead_information_fields"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    # Chunked UPDATE: a single update over 17k+ rows is fine, but
    # we keep the WHERE narrow to minimize the lock window.
    result = conn.execute(sa.text("""
        UPDATE dialer_call_attempts a
        SET facility_name = l.facility_name
        FROM power_dialer_leads l
        WHERE a.lead_id = l.id
          AND a.facility_name IS NULL
          AND l.facility_name IS NOT NULL
    """))
    # rowcount is available on the CursorResult from execute().
    try:
        print(f"[226] Backfilled facility_name on {result.rowcount} dialer_call_attempts rows")
    except Exception:
        pass


def downgrade() -> None:
    # Backfill is data-only; no schema change to reverse.
    pass
