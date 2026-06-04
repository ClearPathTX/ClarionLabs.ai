"""Add `meta_lead_id` to `crm_enhancement` (admit-funnel join key).

The Meta change-events admit-funnel feature joins
`crm_enhancement.meta_lead_id` ↔ `organization_meta_leads.meta_lead_id` to
trace which leads attributed to a change actually admitted. The model side
already declares the column; without this migration the production schema
is missing it and every funnel query returns a 500 ("column does not
exist").

Idempotent — uses IF NOT EXISTS so re-runs and staging-already-applied
states are safe. Chains off 243 (the current head as of the multi-facility
Epic 12 series).

Revision ID: 244_add_meta_lead_id_to_crm_enhancement
Revises: 243_create_user_capability_overrides
Create Date: 2026-06-04
"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "244_add_meta_lead_id_to_crm_enhancement"
down_revision: Union[str, None] = "243_create_user_capability_overrides"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Column — VARCHAR(50) to match organization_meta_leads.meta_lead_id.
    # Nullable because backfill is downstream of this migration and most
    # rows will never be Meta-sourced.
    op.execute(
        "ALTER TABLE crm_enhancement "
        "ADD COLUMN IF NOT EXISTS meta_lead_id VARCHAR(50)"
    )
    # Index on the join column. Single-column suffices since the funnel
    # query already narrows by organization_id (RLS) before the join, and
    # the right-hand side (organization_meta_leads.meta_lead_id) is already
    # indexed.
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_crm_enhancement_meta_lead_id "
        "ON crm_enhancement (meta_lead_id)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_crm_enhancement_meta_lead_id")
    op.execute(
        "ALTER TABLE crm_enhancement DROP COLUMN IF EXISTS meta_lead_id"
    )
