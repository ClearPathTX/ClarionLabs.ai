"""Merge revision — reunite multi-facility-epic with main's head.

Revision ID: 230_merge_main_into_multi_facility_epic
Revises: ('229_add_facility_cap_override', '217_ctm_call_transfer_schema')

Background:
  When Epic 12 multi-facility branched off main at `203_ben_dependent_address`,
  the chain advanced through 204_rename_facilities_to_dialer_facilities →
  ... → 229_add_facility_cap_override (Phase 6).

  In parallel, main grew its own lineage post-203:
    - Email infrastructure (204_outbound_email_log → 205 → 206)
    - Schedule module (207-210)
    - 211_merge_ec_optin_and_schedule (merged 210 with 198_ec_email_opt_in)
    - 212_b_notes + 212_bcbs_prefix_learned (parallel siblings off 211)
    - 213_ben_provider_affiliation_status (merged 212_b_notes + 212_bcbs)
    - 214_ben_is_aso + 215_schedule_rotation_engine (parallel siblings off 213)
    - 216_widen_meta_free_text_columns (merged 214 + 215)
    - 217_ctm_call_transfer_schema (cross-tenant CTM transfer, composite PK
      on call_level_data) — main's current head.

  This empty merge migration reunites the two heads (229 from this branch,
  217 from main) so `alembic upgrade head` runs cleanly in every
  environment.

No DDL — alembic just records the new revision row that has both parents.

NOTE: An earlier version of this file listed `212_b_notes` and
`212_bcbs_prefix_learned` as parents directly. That worked briefly but
the 212 pair were absorbed downstream when main added 213-217, so they
stopped being heads. Updating the parent set to `217_ctm_call_transfer_schema`
restores the single-head invariant.
"""

from alembic import op  # noqa: F401 — required for alembic discovery


revision = "230_merge_main_into_multi_facility_epic"
down_revision = (
    "229_add_facility_cap_override",
    "217_ctm_call_transfer_schema",
)
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
