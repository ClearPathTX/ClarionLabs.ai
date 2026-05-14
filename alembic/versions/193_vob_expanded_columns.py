"""Expand crm_vob_records with the columns the PDF parser already extracts.

Revision ID: 193_vob_expanded_columns
Revises: 192_backfill_vob_status_from_eligibility

Before this migration the VOB PDF parser extracted ~80 fields from billing
company Salesforce PDFs but the schema only had 11 benefit-summary columns,
so ~63 fields per VOB were silently dropped after parsing. This migration
adds the operationally-critical columns the biller fills in on every VOB
call so we stop losing the data the parser is already pulling out.

Categories:
  * Policy info: group_number, payer_id, funding_type, insurance_phone,
    claims_address, effective_date, term_date, policy_comments
  * Patient responsibility: remaining_deductible, remaining_oop,
    total_remaining_pr, pr_comments
  * Authorization: auth_required, auth_phone_number, authorization_dept,
    day_limits, pre_cert_penalty
  * Level-of-care coverage (5 LoCs × yes/no + details): coverage_detox,
    coverage_residential, coverage_php, coverage_iop, coverage_op, plus
    *_details for each, plus coverage_comments
  * Reference / proof-of-call: insurance_rep, reference_number, verified_by,
    verified_date_time

Idempotent: every ADD COLUMN uses IF NOT EXISTS. CPTS Backend shares the DB
and may replay revisions; re-running this migration is a no-op.
"""

from alembic import op
import sqlalchemy as sa


revision = "193_vob_expanded_columns"
down_revision = "192_backfill_vob_status_from_eligibility"
branch_labels = None
depends_on = None


# (column_name, sql_type) pairs. Keeping the SQL inline (not the SA dialect)
# because IF NOT EXISTS is Postgres-specific and op.add_column does not
# support it portably.
_NEW_COLUMNS: list[tuple[str, str]] = [
    # Policy info
    ("group_number",          "VARCHAR(100)"),
    ("payer_id",              "VARCHAR(50)"),
    ("funding_type",          "VARCHAR(50)"),
    ("insurance_phone",       "VARCHAR(50)"),
    ("claims_address",        "TEXT"),
    ("effective_date",        "DATE"),
    ("term_date",             "DATE"),
    ("policy_comments",       "TEXT"),
    # Patient responsibility (remaining amounts — distinct from accumulators)
    ("remaining_deductible",  "NUMERIC(12, 2)"),
    ("remaining_oop",         "NUMERIC(12, 2)"),
    ("total_remaining_pr",    "NUMERIC(12, 2)"),
    ("pr_comments",           "TEXT"),
    # Authorization
    ("auth_required",         "VARCHAR(255)"),
    ("auth_phone_number",     "VARCHAR(50)"),
    ("authorization_dept",    "VARCHAR(255)"),
    ("day_limits",            "TEXT"),
    ("pre_cert_penalty",      "TEXT"),
    # Level-of-care coverage
    ("coverage_detox",        "VARCHAR(50)"),
    ("coverage_detox_details", "TEXT"),
    ("coverage_residential",  "VARCHAR(50)"),
    ("coverage_residential_details", "TEXT"),
    ("coverage_php",          "VARCHAR(50)"),
    ("coverage_php_details",  "TEXT"),
    ("coverage_iop",          "VARCHAR(50)"),
    ("coverage_iop_details",  "TEXT"),
    ("coverage_op",           "VARCHAR(50)"),
    ("coverage_op_details",   "TEXT"),
    ("coverage_comments",     "TEXT"),
    # Reference / audit
    ("insurance_rep",         "VARCHAR(255)"),
    ("reference_number",      "VARCHAR(100)"),
    ("verified_by",           "VARCHAR(255)"),
    ("verified_date_time",    "VARCHAR(100)"),
]


def upgrade() -> None:
    for col_name, col_type in _NEW_COLUMNS:
        op.execute(
            f"ALTER TABLE crm_vob_records "
            f"ADD COLUMN IF NOT EXISTS {col_name} {col_type}"
        )

    # Reporting index for "VOBs expiring in next N days" — small table, but
    # the alternative is a full scan every time the dashboard refreshes.
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_crm_vob_records_term_date "
        "ON crm_vob_records (term_date)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_crm_vob_records_term_date")
    for col_name, _ in _NEW_COLUMNS:
        op.execute(
            f"ALTER TABLE crm_vob_records DROP COLUMN IF EXISTS {col_name}"
        )
