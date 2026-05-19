"""Backfill one default facility per organization (Epic 12 Phase 0.3).

Every existing organization gets one default facility row in `facilities`,
named after `organizations.name`. The slug is derived via the same lower-snake
transform we'll use everywhere else (matching the UI's slug-suggest logic).

This preserves today's behavior exactly: every org has exactly one facility
visible at all times. Future code that filters by current_facility_id will
just always pick this default for single-facility orgs.

Idempotent — uses `WHERE NOT EXISTS` so re-running is safe. The migration
also handles slug collisions defensively (`ON CONFLICT DO NOTHING` on the
unique constraint).

Revision ID: 206_backfill_default_facilities
Revises: 205_create_facilities_tenant_tier
Create Date: 2026-05-19
"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "206_backfill_default_facilities"
down_revision: Union[str, None] = "205_create_facilities_tenant_tier"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Insert one default facility per org that doesn't already have one.
    # The slug is the org name lowercased with any non-alphanumeric run
    # collapsed to a single dash. Edge cases:
    #   - All-special-chars name → slug becomes ''. Rare; falls back to
    #     org.id as the slug for those.
    #   - Slug collision within an org (impossible since one row per org).
    #   - Slug collision across orgs is fine (slugs are unique within org,
    #     not globally).
    op.execute(
        """
        INSERT INTO facilities (
            organization_id,
            name,
            slug,
            is_default,
            is_active
        )
        SELECT
            o.id,
            o.name,
            COALESCE(
                NULLIF(
                    trim(
                        both '-' from
                        regexp_replace(lower(o.name), '[^a-z0-9]+', '-', 'g')
                    ),
                    ''
                ),
                o.id
            ),
            true,
            true
        FROM organizations o
        WHERE NOT EXISTS (
            SELECT 1 FROM facilities f
            WHERE f.organization_id = o.id AND f.is_default = true
        )
        ON CONFLICT (organization_id, slug) DO NOTHING;
        """
    )


def downgrade() -> None:
    # Remove every facility row created by this backfill. We identify them
    # by the is_default=true marker — a clean approximation since no other
    # code path creates default facilities yet at this stage of the epic.
    # If later phases start creating non-default facilities via the UI,
    # those are preserved (we don't touch is_default=false rows).
    op.execute(
        """
        DELETE FROM facilities WHERE is_default = true;
        """
    )
