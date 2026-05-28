"""Add ctm_source_facility_mappings table (Epic 12 Phase 8a follow-up).

The Settings → Facilities CTM section was pulling its list from
`organization_ctm_tracking_numbers` (a CPTS-synced snapshot of CTM's
own tracking-number rows). That source is incomplete on orgs where the
CTM sync hasn't kept up, and the relevant unit for operator mapping is
the **tracking source label** ("Google Ads CTC", "Maple Moon Website",
etc.) not the phone number.

This migration adds a lightweight mapping table keyed by
`(organization_id, tracking_source)` that the section now reads from.
The list itself is sourced from `call_level_data` (distinct
tracking_source values), so the UI surfaces every source the org has
actually received calls on — independent of CTM sync state.

`organization_ctm_tracking_numbers.facility_id` stays in place; nothing
downstream is removed by this migration.

Idempotent: CREATE TABLE IF NOT EXISTS + CREATE INDEX IF NOT EXISTS.

Revision ID: 233_create_ctm_source_facility_mappings
Revises: 232_add_facility_id_to_meta_pages
Create Date: 2026-05-26
"""
from typing import Sequence, Union

from alembic import op
from sqlalchemy import text


revision: str = "233_create_ctm_source_facility_mappings"
down_revision: Union[str, None] = "232_add_facility_id_to_meta_pages"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS ctm_source_facility_mappings (
                id              VARCHAR(36) PRIMARY KEY DEFAULT gen_random_uuid()::text,
                organization_id VARCHAR(36) NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
                tracking_source VARCHAR(255) NOT NULL,
                facility_id     VARCHAR(36) NOT NULL REFERENCES facilities(id) ON DELETE CASCADE,
                created_by_user_id INTEGER REFERENCES users(id),
                created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
                updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
                CONSTRAINT uq_ctm_source_org UNIQUE (organization_id, tracking_source)
            )
            """
        )
    )
    op.execute(
        text(
            """
            CREATE INDEX IF NOT EXISTS ix_ctm_source_facility_org
              ON ctm_source_facility_mappings(organization_id)
            """
        )
    )
    op.execute(
        text(
            """
            CREATE INDEX IF NOT EXISTS ix_ctm_source_facility_facility
              ON ctm_source_facility_mappings(facility_id)
            """
        )
    )


def downgrade() -> None:
    op.execute(text("DROP TABLE IF EXISTS ctm_source_facility_mappings"))
