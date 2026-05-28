"""Flagler Patient Details parity columns (Issue 8).

Revision ID: 223_flagler_patient_details_fields
Revises: 222_flagler_secondary_insurance_fields
Create Date: 2026-05-28

What this does
--------------
Adds the 5 columns that bridge Michelle's 2026-05-28 Patient Details
target screenshot to what crm_enhancement already supports
(FLAGLER_TESTING_ISSUES.md Issue 8).

    preferred_name           VARCHAR(255)  — patient's preferred name (often
                                             differs from legal patient_name
                                             — e.g. nicknames, chosen names
                                             for trans patients)
    is_transgender           BOOLEAN       — distinct from patient_gender so
                                             clinical screening can honor
                                             trans-affirming care pathways
    guest_email              VARCHAR(255)  — analog to existing guest_phone
                                             for when caller != patient
    time_zone                VARCHAR(100)  — IANA timezone (e.g.
                                             "America/Los_Angeles") for
                                             call-scheduling awareness
    patient_ssn_encrypted    TEXT          — EncryptedString at ORM layer;
                                             distinct from
                                             subscriber_ssn_encrypted which
                                             is the insurance subscriber

Reuses 11 existing columns (patient_name, first_name_last_initial,
patient_dob, patient_age, patient_gender, contact_phone, guest_phone,
contact_address, contact_city, contact_state, contact_zip) — the rewritten
Patient Details section reads from those existing slots without DB changes.

PHI handling
------------
patient_ssn_encrypted is stored as TEXT and wrapped at the ORM layer with
EncryptedString so the value at rest is the encrypted blob. Naming
convention mirrors the existing subscriber_ssn_encrypted column.

Idempotency
-----------
ADD COLUMN IF NOT EXISTS — safe to replay.
"""
from alembic import op
import sqlalchemy as sa


revision = "223_flagler_patient_details_fields"
down_revision = "222_flagler_secondary_insurance_fields"
branch_labels = None
depends_on = None


_NEW_COLUMNS = [
    ("preferred_name",        "VARCHAR(255)", "NULL"),
    ("is_transgender",        "BOOLEAN",      "DEFAULT FALSE"),
    ("guest_email",           "VARCHAR(255)", "NULL"),
    ("time_zone",             "VARCHAR(100)", "NULL"),
    ("patient_ssn_encrypted", "TEXT",         "NULL"),
]


def upgrade() -> None:
    conn = op.get_bind()
    for col_name, col_type, null in _NEW_COLUMNS:
        conn.execute(sa.text(
            f"ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS "
            f"{col_name} {col_type} {null}"
        ))


def downgrade() -> None:
    conn = op.get_bind()
    for col_name, _col_type, _null in reversed(_NEW_COLUMNS):
        conn.execute(sa.text(
            f"ALTER TABLE crm_enhancement DROP COLUMN IF EXISTS {col_name}"
        ))
