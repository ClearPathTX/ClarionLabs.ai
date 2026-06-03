"""Merge revision — reunite multi-facility-epic with main's CRM head.

Revision ID: 241_merge_main_crm_into_multi_facility_epic
Revises: ('240_create_org_economic_targets', '237_crm_phone_unique_partial')

Background:
  The 2026-06-03 merge of origin/main into feature/multi-facility-epic brought
  in main's 21 new CRM migrations (216_crm_enhancement_contact_name_search …
  237_crm_phone_unique_partial — Flagler field parity, Salesforce sync,
  perf/dedup work) alongside this branch's facility chain, whose head was
  240_create_org_economic_targets.

  The two lineages diverged after this branch's earlier 230 merge node
  (which merged main at 217_ctm_call_transfer_schema). They share no
  conflicting revision strings — only cosmetically-overlapping numeric
  filename prefixes (two 216s, 218s, etc.) that Alembic ignores because it
  keys off the unique revision string inside each file.

  After the file-level merge there were two heads:
    - 240_create_org_economic_targets   (this branch)
    - 237_crm_phone_unique_partial       (main)

  This empty merge migration reunites them so `alembic upgrade head` runs
  cleanly in every environment.

No DDL — alembic just records the new revision row that has both parents.

Note on the reverted Epic 13 rename: migrations 218/222/225 were neutralized
to no-ops and 220/221 retargeted to `crm_enhancement` in this same merge
(the crm_enhancement → crm_leads rename was reverted because main's
Salesforce sync depends on the original table name). All of those were
branch-only and never ran on prod, so the chain remains valid.

Revision ID: 241_merge_main_crm_into_multi_facility_epic
Revises: ('240_create_org_economic_targets', '237_crm_phone_unique_partial')
Create Date: 2026-06-03
"""

from alembic import op  # noqa: F401 — required for alembic discovery


revision = "241_merge_main_crm_into_multi_facility_epic"
down_revision = (
    "240_create_org_economic_targets",
    "237_crm_phone_unique_partial",
)
branch_labels = None
depends_on = None


def upgrade() -> None:
    # No DDL — pure merge node uniting the two lineage heads.
    pass


def downgrade() -> None:
    # No DDL — splitting back into two heads is not supported / not needed.
    pass
