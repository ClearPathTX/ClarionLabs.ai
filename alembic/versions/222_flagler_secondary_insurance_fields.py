"""Flagler secondary-insurance parity columns + DOB type fix (Issue 11).

Revision ID: 222_flagler_secondary_insurance_fields
Revises: 221_flagler_primary_insurance_fields
Create Date: 2026-05-28

What this does
--------------
Mirrors Issue 10's Primary Insurance changes onto Secondary so the two
cards have parity. Two new columns:

    sec_funding_type    VARCHAR(50)   — Self-funded / Fully-insured /
                                        Government / Marketplace. Shares the
                                        `funding_type` picklist with primary
                                        insurance.
    sec_verify_tx_link  VARCHAR(500)  — secondary "VerifyTX Info" URL

Also fixes a type drift between primary and secondary subscriber DOB:

    Primary: subscriber_dob is `Date` (sqlalchemy_models.py line 364)
    Secondary: sec_subscriber_dob is `String(20)` (line 374)

The String(20) origin was a quick fix when secondary insurance was added —
it accepted any DOB format ("01/15/1985", "1985-01-15", "Jan 15 1985").
The mismatch breaks `type="date"` inline-edit on the secondary card and
makes age-derivation logic asymmetric.

This migration:
  1. Logs how many rows currently hold non-ISO values (visible in alembic
     output so the operator can decide whether to backfill those manually).
  2. Adds a new sec_subscriber_dob_date DATE column.
  3. Copies parseable ISO-format strings into the new column.
  4. Drops the String column and renames the Date column to match.

Non-ISO rows lose their DOB value. If pre-flight count is > 0, run a
manual backfill against the captured rows before this migration in prod.

Idempotency
-----------
ADD COLUMN IF NOT EXISTS + a guard around the rename so re-running after
a partial failure is safe.
"""
from alembic import op
import sqlalchemy as sa
from loguru import logger


revision = "222_flagler_secondary_insurance_fields"
down_revision = "221_flagler_primary_insurance_fields"
branch_labels = None
depends_on = None


_NEW_COLUMNS = [
    ("sec_funding_type",   "VARCHAR(50)",  "NULL"),
    ("sec_verify_tx_link", "VARCHAR(500)", "NULL"),
]


def upgrade() -> None:
    conn = op.get_bind()

    # 1. Add the two new columns.
    for col_name, col_type, null in _NEW_COLUMNS:
        conn.execute(sa.text(
            f"ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS "
            f"{col_name} {col_type} {null}"
        ))

    # 2. Pre-flight: count non-ISO sec_subscriber_dob values so the operator
    #    knows whether manual backfill is needed before this migration drops
    #    those values.
    result = conn.execute(sa.text("""
        SELECT COUNT(*) AS bad_count
        FROM crm_enhancement
        WHERE sec_subscriber_dob IS NOT NULL
          AND sec_subscriber_dob !~ '^\\d{4}-\\d{2}-\\d{2}$'
    """)).fetchone()
    bad_count = (result[0] if result else 0) or 0
    if bad_count > 0:
        logger.warning(
            f"[222] {bad_count} sec_subscriber_dob rows hold non-ISO values "
            "and will be NULLed by the type conversion. Pre-flight backfill "
            "these manually before re-running this migration if the data "
            "matters."
        )
    else:
        logger.info("[222] sec_subscriber_dob: all non-null rows are ISO-formatted.")

    # 3. Add the new DATE column and copy parseable values.
    conn.execute(sa.text(
        "ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS "
        "sec_subscriber_dob_date DATE"
    ))
    conn.execute(sa.text("""
        UPDATE crm_enhancement
           SET sec_subscriber_dob_date = sec_subscriber_dob::date
         WHERE sec_subscriber_dob ~ '^\\d{4}-\\d{2}-\\d{2}$'
           AND sec_subscriber_dob_date IS NULL
    """))

    # 4. Drop the String column, rename the Date column.
    #    Guarded so a partial run is safe to retry.
    conn.execute(sa.text("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM information_schema.columns
                WHERE table_name = 'crm_enhancement'
                  AND column_name = 'sec_subscriber_dob'
                  AND data_type   = 'character varying'
            ) THEN
                ALTER TABLE crm_enhancement DROP COLUMN sec_subscriber_dob;
                ALTER TABLE crm_enhancement RENAME COLUMN sec_subscriber_dob_date TO sec_subscriber_dob;
            END IF;
        END $$;
    """))


def downgrade() -> None:
    conn = op.get_bind()

    # Reverse the type conversion: rename Date column back, add String back.
    # Non-ISO values from the original String(20) cannot be recovered.
    conn.execute(sa.text("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM information_schema.columns
                WHERE table_name = 'crm_enhancement'
                  AND column_name = 'sec_subscriber_dob'
                  AND data_type   = 'date'
            ) THEN
                ALTER TABLE crm_enhancement RENAME COLUMN sec_subscriber_dob TO sec_subscriber_dob_date;
                ALTER TABLE crm_enhancement ADD COLUMN sec_subscriber_dob VARCHAR(20);
                UPDATE crm_enhancement SET sec_subscriber_dob = sec_subscriber_dob_date::text;
                ALTER TABLE crm_enhancement DROP COLUMN sec_subscriber_dob_date;
            END IF;
        END $$;
    """))

    # Drop the two new columns.
    for col_name, _col_type, _null in reversed(_NEW_COLUMNS):
        conn.execute(sa.text(
            f"ALTER TABLE crm_enhancement DROP COLUMN IF EXISTS {col_name}"
        ))
