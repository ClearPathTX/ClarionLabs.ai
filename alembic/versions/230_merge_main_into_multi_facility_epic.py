"""Merge revision — reunite multi-facility-epic with main's three heads.

Revision ID: 230_merge_main_into_multi_facility_epic
Revises: ('229_add_facility_cap_override', '212_b_notes', '212_bcbs_prefix_learned')

Background:
  When Epic 12 multi-facility branched off main at `203_ben_dependent_address`,
  the chain advanced through 204_rename_facilities_to_dialer_facilities →
  ... → 229_add_facility_cap_override (Phase 6).

  In parallel, main grew three new lineages:
    1. Email infrastructure (204_outbound_email_log → 205 → 206) joined the
       schedule module (207-210) at 211_merge_ec_optin_and_schedule.
    2. 212_b_notes added the floating per-user notepad bubble off 211.
    3. 212_bcbs_prefix_learned added the BlueCard prefix-learner off 211.

  After merging main into feature/multi-facility-epic, alembic sees three
  branch tips. This empty merge migration reunites them so
  `alembic upgrade head` runs cleanly in every environment.

No DDL — alembic just records the new revision row that has all three
parents.
"""

from alembic import op  # noqa: F401 — required for alembic discovery


revision = "230_merge_main_into_multi_facility_epic"
down_revision = (
    "229_add_facility_cap_override",
    "212_b_notes",
    "212_bcbs_prefix_learned",
)
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
