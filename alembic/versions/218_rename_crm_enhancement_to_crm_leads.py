"""Rename crm_enhancement → crm_leads (Epic 13 Phase 2.9a) — NEUTRALIZED.

  *** This migration has been turned into a NO-OP. ***

Originally this renamed `crm_enhancement` → `crm_leads`. During the
2026-06-03 merge of origin/main into feature/multi-facility-epic, the Epic 13
rename was REVERTED per product decision: main's 56 CRM commits (Salesforce
bidirectional sync, Flagler field parity, etc.) all hard-depend on the
`crm_enhancement` table/`CRMEnhancement` model name, and main wins. The
rename was branch-only and NEVER ran on production, so neutralizing the
migration is safe — prod's `crm_enhancement` table is untouched.

The companion code revert (CrmLead→CRMEnhancement, crm_leads→crm_enhancement
across 71 backend files) lands in the same merge commit. The revision id +
down_revision are preserved so the migration chain stays intact for any DB
(local/staging) that already recorded this revision in alembic_version.

If a forward rename is ever desired again, do it as a NEW migration after
auditing main's Salesforce-sync coupling — do not resurrect this one.

Revision ID: 218_rename_crm_enhancement_to_crm_leads
Revises: 217_add_facility_id_to_crm_enhancement_and_meta_leads
Create Date: 2026-05-20
"""
from typing import Sequence, Union


# revision identifiers, used by Alembic.
revision: str = "218_rename_crm_enhancement_to_crm_leads"
down_revision: Union[str, None] = "217_add_facility_id_to_crm_enhancement_and_meta_leads"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # No-op: the crm_enhancement → crm_leads rename was reverted in the
    # 2026-06-03 main merge. See module docstring.
    pass


def downgrade() -> None:
    # No-op (the upgrade did nothing).
    pass
