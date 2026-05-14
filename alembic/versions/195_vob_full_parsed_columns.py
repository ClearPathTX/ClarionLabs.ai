"""Promote remaining VOB PDF parser fields to dedicated columns.

Revision ID: 195_vob_full_parsed_columns
Revises: 193_vob_expanded_columns

Migration 193 added 33 columns for the operationally-critical PDF fields and
landed everything else in ``parsed_pdf_data`` JSONB. The JSONB stash kept the
data from being lost but left ~26 fields unqueryable, unfilterable, and
invisible in the drawer without a JSON lookup.

This migration promotes those remaining fields to typed columns so reporting,
search, and the drawer UI can read them like any other VOB field. Six
Salesforce source-metadata fields (vob_name, owner, vob_status,
related_opportunity, created_by, last_modified_by) stay in JSONB on purpose —
they echo audit info the system already tracks natively, so a separate column
would be confusing rather than useful.

Categories:
  * Subscriber identity: subscriber_ssn, subscriber_relationship,
    subscriber_address
  * Pharmacy: pharmacy_vendor, pharmacy_vendor_phone
  * Coordination of benefits: date_of_last_cob
  * Policy flags (Y/N strings, kept as VARCHAR so "Yes for X" stays intact):
    aob_ptp, is_primary_policy, cobra, plan_through_employer,
    month_to_month_plan, aca_plan, vob_complete, ded_applies_to_oop,
    coins_apply_to_oop, ua_covered, freestanding_facility_covered
  * Plan attributes: plan_year_calendar_year, individual_family_plan
  * Cost-share rules: oon_fee_schedule, preexisting_exclusions,
    third_party_pricing
  * UA / drug screen: dollar_limits, ua_limits_restrictions, ua_code_80305
  * Misc: state_restrictions

Idempotent: every ADD COLUMN uses IF NOT EXISTS. CPTS Backend shares the DB
and may replay revisions; re-running this migration is a no-op.
"""

from alembic import op


revision = "195_vob_full_parsed_columns"
down_revision = "193_vob_expanded_columns"
branch_labels = None
depends_on = None


_NEW_COLUMNS: list[tuple[str, str]] = [
    # Subscriber identity
    ("subscriber_ssn",                "VARCHAR(50)"),
    ("subscriber_relationship",       "VARCHAR(50)"),
    ("subscriber_address",            "TEXT"),
    # Pharmacy
    ("pharmacy_vendor",               "VARCHAR(255)"),
    ("pharmacy_vendor_phone",         "VARCHAR(50)"),
    # Coordination of benefits
    ("date_of_last_cob",              "DATE"),
    # Policy flags (kept as VARCHAR — payers respond "Yes for X" style strings,
    # not strict booleans. Coercing to BOOLEAN would lose the qualifier text.)
    ("aob_ptp",                       "VARCHAR(20)"),
    ("is_primary_policy",             "VARCHAR(20)"),
    ("cobra",                         "VARCHAR(20)"),
    ("plan_through_employer",         "VARCHAR(20)"),
    ("month_to_month_plan",           "VARCHAR(20)"),
    ("aca_plan",                      "VARCHAR(20)"),
    ("vob_complete",                  "VARCHAR(20)"),
    ("ded_applies_to_oop",            "VARCHAR(20)"),
    ("coins_apply_to_oop",            "VARCHAR(20)"),
    ("ua_covered",                    "VARCHAR(20)"),
    ("freestanding_facility_covered", "VARCHAR(20)"),
    # Plan attributes
    ("plan_year_calendar_year",       "VARCHAR(50)"),
    ("individual_family_plan",        "VARCHAR(50)"),
    # Cost-share rules
    ("oon_fee_schedule",              "VARCHAR(255)"),
    ("preexisting_exclusions",        "TEXT"),
    ("third_party_pricing",           "VARCHAR(255)"),
    # UA / drug screen
    ("dollar_limits",                 "VARCHAR(255)"),
    ("ua_limits_restrictions",        "TEXT"),
    ("ua_code_80305",                 "VARCHAR(255)"),
    # Misc
    ("state_restrictions",            "TEXT"),
]


def upgrade() -> None:
    for col_name, col_type in _NEW_COLUMNS:
        op.execute(
            f"ALTER TABLE crm_vob_records "
            f"ADD COLUMN IF NOT EXISTS {col_name} {col_type}"
        )


def downgrade() -> None:
    for col_name, _ in _NEW_COLUMNS:
        op.execute(
            f"ALTER TABLE crm_vob_records DROP COLUMN IF EXISTS {col_name}"
        )
