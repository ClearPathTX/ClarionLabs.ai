"""F6 + F10 lead-detail columns — primary insurance + Manager section.

Revision ID: 220_f6_f10_lead_detail_columns
Revises: 219_canonical_stage_and_disposition
Create Date: 2026-05-27

What this does
--------------
Adds two groups of columns to ``crm_enhancement`` for client-feedback
items F6 and F10:

F6 — Primary insurance parity (2 columns):
    plan_type        VARCHAR(100)   — mirrors existing sec_plan_type
    insurance_phone  VARCHAR(50)    — insurance provider phone

F10 — Manager section (14 columns). The reference screenshot from the
client's existing CRM shows fields like "VOB Approval / PA Approval
Status / Loss QA / File Priority" sitting on the LEAD row itself. The
analogous fields on ``crm_vob_records`` (added by migration 161) cover
the VOB record's lifecycle, not the lead-level summary the manager
section displays. These columns let the Manager section render and edit
at the lead level without round-tripping through a VOB-record JOIN.

    vob_approval               VARCHAR(50)    — picklist value (approved/denied/pending)
    vob_approved_denied_by_user_id INTEGER    — FK user.id (set on approve/deny)
    vob_denial_reason          TEXT           — free-text denial reason
    vob_approved               BOOLEAN        — checkbox shortcut
    vob_approval_notes         TEXT           — manager notes
    minimum_amount_needed      NUMERIC(12,2)  — currency
    submit_to_google           BOOLEAN        — "Good Payer/Submit to Google" checkbox
    pa_approval_status         VARCHAR(50)    — picklist value
    pa_reviewed_by_user_id     INTEGER        — FK user.id
    pa_approval_notes          TEXT
    program                    VARCHAR(100)   — picklist value
    file_priority              VARCHAR(20)    — picklist value (High/Med/Low)
    loss_qa                    BOOLEAN        — manager flag
    loss_review_by_user_id     INTEGER        — FK user.id

Idempotency
-----------
Uses ``ADD COLUMN IF NOT EXISTS`` — safe to replay. Matches the CPTS
alembic-conflict-friendly pattern from the project's other recent
migrations.
"""
from alembic import op
import sqlalchemy as sa


revision = "220_f6_f10_lead_detail_columns"
down_revision = "219_canonical_stage_and_disposition"
branch_labels = None
depends_on = None


# (column_name, ddl_type, nullable_clause) — kept as a flat list so we can
# generate the matching downgrade DROP statements automatically.
_F6_COLUMNS = [
    ("plan_type",       "VARCHAR(100)", "NULL"),
    ("insurance_phone", "VARCHAR(50)",  "NULL"),
]

_F10_COLUMNS = [
    ("vob_approval",                   "VARCHAR(50)",   "NULL"),
    ("vob_approved_denied_by_user_id", "INTEGER",       "NULL"),
    ("vob_denial_reason",              "TEXT",          "NULL"),
    ("vob_approved",                   "BOOLEAN",       "NULL"),
    ("vob_approval_notes",             "TEXT",          "NULL"),
    ("minimum_amount_needed",          "NUMERIC(12,2)", "NULL"),
    ("submit_to_google",               "BOOLEAN",       "NULL"),
    ("pa_approval_status",             "VARCHAR(50)",   "NULL"),
    ("pa_reviewed_by_user_id",         "INTEGER",       "NULL"),
    ("pa_approval_notes",              "TEXT",          "NULL"),
    ("program",                        "VARCHAR(100)",  "NULL"),
    ("file_priority",                  "VARCHAR(20)",   "NULL"),
    ("loss_qa",                        "BOOLEAN",       "NULL"),
    ("loss_review_by_user_id",         "INTEGER",       "NULL"),
]


def upgrade() -> None:
    conn = op.get_bind()
    for col_name, col_type, null in _F6_COLUMNS + _F10_COLUMNS:
        conn.execute(sa.text(
            f"ALTER TABLE crm_enhancement ADD COLUMN IF NOT EXISTS {col_name} {col_type} {null}"
        ))

    # FK indexes for the user-id columns so the Manager section's
    # "Reviewed By / Loss Review by" name lookup is cheap.
    conn.execute(sa.text(
        "CREATE INDEX IF NOT EXISTS ix_crm_enh_vob_approved_denied_by "
        "ON crm_enhancement (vob_approved_denied_by_user_id) "
        "WHERE vob_approved_denied_by_user_id IS NOT NULL"
    ))
    conn.execute(sa.text(
        "CREATE INDEX IF NOT EXISTS ix_crm_enh_pa_reviewed_by "
        "ON crm_enhancement (pa_reviewed_by_user_id) "
        "WHERE pa_reviewed_by_user_id IS NOT NULL"
    ))
    conn.execute(sa.text(
        "CREATE INDEX IF NOT EXISTS ix_crm_enh_loss_review_by "
        "ON crm_enhancement (loss_review_by_user_id) "
        "WHERE loss_review_by_user_id IS NOT NULL"
    ))


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("DROP INDEX IF EXISTS ix_crm_enh_vob_approved_denied_by"))
    conn.execute(sa.text("DROP INDEX IF EXISTS ix_crm_enh_pa_reviewed_by"))
    conn.execute(sa.text("DROP INDEX IF EXISTS ix_crm_enh_loss_review_by"))
    for col_name, _, _ in _F6_COLUMNS + _F10_COLUMNS:
        conn.execute(sa.text(f"ALTER TABLE crm_enhancement DROP COLUMN IF EXISTS {col_name}"))
