"""Flagler primary-insurance parity columns (Issue 10).

Revision ID: 222_flagler_primary_insurance_fields
Revises: 221_create_meta_ads_change_events
Create Date: 2026-05-28

What this does
--------------
Adds the Primary Insurance fields Michelle requested in the 2026-05-28
testing pass (FLAGLER_TESTING_ISSUES.md Issue 10):

    member_id               VARCHAR(100)   — member/subscriber ID from
                                             insurance card (distinct from
                                             policy_number)
    funding_type            VARCHAR(50)    — Self-funded / Fully-insured /
                                             Government / Marketplace / etc.
                                             Picklist value.
    subscriber_name         TEXT           — encrypted-at-rest (EncryptedString
                                             at the ORM level). Stored as TEXT
                                             so EncryptedString's base64 blob
                                             fits without truncation.
    subscriber_relationship VARCHAR(20)    — relationship of the subscriber
                                             to the patient: self / spouse /
                                             parent / child / other.

Also performs a one-time data move:

    UPDATE crm_enhancement
       SET subscriber_relationship = primary_subscriber
     WHERE subscriber_relationship IS NULL
       AND primary_subscriber IS NOT NULL

The legacy `primary_subscriber` column was semantically misnamed — its
SUBSCRIBER_OPTIONS dropdown stored relationship values (self / spouse /
parent / other) not subscriber names. We keep `primary_subscriber` as a
read-through shim for one release so existing reads don't break; drop in
a follow-up migration once the frontend stops writing to it.

Idempotency
-----------
ADD COLUMN IF NOT EXISTS — safe to replay. The UPDATE is gated so it only
fires on rows where subscriber_relationship is still NULL.
"""
from alembic import op
import sqlalchemy as sa


revision = "222_flagler_primary_insurance_fields"
down_revision = "221_create_meta_ads_change_events"
branch_labels = None
depends_on = None


_NEW_COLUMNS = [
    ("member_id",               "VARCHAR(100)", "NULL"),
    ("funding_type",            "VARCHAR(50)",  "NULL"),
    ("subscriber_name",         "TEXT",         "NULL"),
    ("subscriber_relationship", "VARCHAR(20)",  "NULL"),
]


def upgrade() -> None:
    conn = op.get_bind()
    for col_name, col_type, null in _NEW_COLUMNS:
        conn.execute(sa.text(
            f"ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS "
            f"{col_name} {col_type} {null}"
        ))

    # Data move from the semantically-misnamed primary_subscriber column.
    # Only fires on rows where the new column is still NULL so re-running
    # never overwrites manual edits.
    conn.execute(sa.text("""
        UPDATE crm_enhancement
           SET subscriber_relationship = primary_subscriber
         WHERE subscriber_relationship IS NULL
           AND primary_subscriber IS NOT NULL
    """))


def downgrade() -> None:
    conn = op.get_bind()
    for col_name, _col_type, _null in reversed(_NEW_COLUMNS):
        conn.execute(sa.text(
            f"ALTER TABLE crm_enhancement DROP COLUMN IF EXISTS {col_name}"
        ))
