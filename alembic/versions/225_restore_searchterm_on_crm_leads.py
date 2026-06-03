"""Restore crm_leads.searchterm — batch 4 regression fix (Epic 13) — NEUTRALIZED.

  *** This migration has been turned into a NO-OP. ***

This migration only existed to undo a regression from batch 4 (migration
222), which dropped `searchterm`. In the 2026-06-03 main merge, batch 4 was
neutralized (searchterm is never dropped), so there is nothing to restore.
Additionally the table is `crm_enhancement` (the Epic 13 rename was reverted),
not `crm_leads`, so the original op targeted a table that doesn't exist on
prod. Branch-only migration, never ran on prod — safe to neutralize.

Revision id + down_revision preserved so the chain stays intact.

Revision ID: 225_restore_searchterm_on_crm_leads
Revises: 224_add_facility_id_to_clarion_briefs
Create Date: 2026-05-20
"""
from typing import Sequence, Union


# revision identifiers, used by Alembic.
revision: str = "225_restore_searchterm_on_crm_leads"
down_revision: Union[str, None] = "224_add_facility_id_to_clarion_briefs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # No-op: batch 4 (the drop this fixed) was neutralized in the main merge.
    pass


def downgrade() -> None:
    pass
