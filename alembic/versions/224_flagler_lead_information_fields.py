"""Flagler Lead Information section parity columns (Issue 7).

Revision ID: 224_flagler_lead_information_fields
Revises: 223_flagler_patient_details_fields
Create Date: 2026-05-28

What this does
--------------
Adds the 8 columns needed for the "Lead Information" section parity layout
(FLAGLER_TESTING_ISSUES.md Issue 7). The section also reuses 7 existing
columns: lead_owner_user_id, assigned_to_user_id, closer_user_id, lead_source,
how_did_you_hear, qualifying_factors, status (Stage), disposition.

New user-FK columns (each gets a partial index for cheap name-lookup
JOINs — pattern matches the Manager section's vob_approved_denied_by /
pa_reviewed_by / loss_review_by from migration 220):

    insurance_obtained_by_user_id  INTEGER
    pa_completed_by_user_id        INTEGER
    closer_assist_user_id          INTEGER
    finances_disclosed_by_user_id  INTEGER

New text/freeform columns:

    pitch_1               TEXT          — first pitch attempt notes
    pitch_2               TEXT          — second pitch attempt notes
    inbound_referral_org  VARCHAR(255)  — referring organization name
    comments              TEXT          — section-level free-text comments

Derived fields rendered by the section (no new columns):
  - Opportunity ID is formatted as f"L-{lead.id}" at the API layer
  - Last Note Date/Time + Last Written Note are computed from the latest
    CRMNote on the lead (added to _lead_to_opp_dict in a follow-up).

Idempotency
-----------
ADD COLUMN IF NOT EXISTS — safe to replay.
"""
from alembic import op
import sqlalchemy as sa


revision = "224_flagler_lead_information_fields"
down_revision = "223_flagler_patient_details_fields"
branch_labels = None
depends_on = None


_NEW_USER_FK_COLUMNS = [
    "insurance_obtained_by_user_id",
    "pa_completed_by_user_id",
    "closer_assist_user_id",
    "finances_disclosed_by_user_id",
]

_NEW_TEXT_COLUMNS = [
    ("pitch_1",              "TEXT",         "NULL"),
    ("pitch_2",              "TEXT",         "NULL"),
    ("inbound_referral_org", "VARCHAR(255)", "NULL"),
    ("comments",             "TEXT",         "NULL"),
]


def upgrade() -> None:
    conn = op.get_bind()

    for col_name in _NEW_USER_FK_COLUMNS:
        conn.execute(sa.text(
            f"ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS "
            f"{col_name} INTEGER NULL"
        ))
        # Partial index — only rows with the FK set get indexed, keeping the
        # index small while supporting the resolveUserName lookups.
        # Matches the pattern from migration 220 (Manager section).
        index_name = f"ix_crm_enh_{col_name[:-8]}"  # strip "_user_id" suffix
        # Safe truncation in case Postgres 63-char identifier limit hits.
        if len(index_name) > 63:
            index_name = index_name[:63]
        conn.execute(sa.text(
            f"CREATE INDEX IF NOT EXISTS {index_name} "
            f"ON crm_enhancement ({col_name}) "
            f"WHERE {col_name} IS NOT NULL"
        ))

    for col_name, col_type, null in _NEW_TEXT_COLUMNS:
        conn.execute(sa.text(
            f"ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS "
            f"{col_name} {col_type} {null}"
        ))


def downgrade() -> None:
    conn = op.get_bind()

    for col_name, _col_type, _null in reversed(_NEW_TEXT_COLUMNS):
        conn.execute(sa.text(
            f"ALTER TABLE crm_enhancement DROP COLUMN IF EXISTS {col_name}"
        ))

    for col_name in reversed(_NEW_USER_FK_COLUMNS):
        index_name = f"ix_crm_enh_{col_name[:-8]}"
        if len(index_name) > 63:
            index_name = index_name[:63]
        conn.execute(sa.text(f"DROP INDEX IF EXISTS {index_name}"))
        conn.execute(sa.text(
            f"ALTER TABLE crm_enhancement DROP COLUMN IF EXISTS {col_name}"
        ))
