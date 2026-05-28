"""Add facility_id to organization_meta_pages (Epic 12 Phase 8a follow-up).

Meta pages are the natural per-facility unit on the Meta side — one
brand = one Facebook page, while ad accounts aggregate multiple brands.
This migration moves the per-facility identity onto pages so:

  - The recommendation engine clusters from page names instead of ad
    account names (much cleaner signal).
  - Read paths can derive a Meta lead's facility from its page (via
    organization_meta_leads.page_id) without needing facility_id on
    every ad account row.

Ad accounts keep their facility_id — operators can still pin a shared
account to a facility, and the FacilityResolver still consults both.

Idempotent: ADD COLUMN IF NOT EXISTS + CREATE INDEX IF NOT EXISTS.

Revision ID: 232_add_facility_id_to_meta_pages
Revises: 231_create_facility_recommendation_dismissals
Create Date: 2026-05-26
"""
from typing import Sequence, Union

from alembic import op
from sqlalchemy import text


revision: str = "232_add_facility_id_to_meta_pages"
down_revision: Union[str, None] = "231_create_facility_recommendation_dismissals"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        text(
            """
            ALTER TABLE organization_meta_pages
              ADD COLUMN IF NOT EXISTS facility_id VARCHAR(36)
              REFERENCES facilities(id) ON DELETE SET NULL
            """
        )
    )
    op.execute(
        text(
            """
            CREATE INDEX IF NOT EXISTS ix_org_meta_pages_facility_id
              ON organization_meta_pages(facility_id)
            """
        )
    )


def downgrade() -> None:
    op.execute(text("DROP INDEX IF EXISTS ix_org_meta_pages_facility_id"))
    op.execute(text("ALTER TABLE organization_meta_pages DROP COLUMN IF EXISTS facility_id"))
