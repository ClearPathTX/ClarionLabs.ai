"""Add facility_ids to organization_invitations (Epic 12 Phase 8b).

Unifies the invite flow: when an admin invites a user they now choose
the user's facility scope at the same time they pick the role. The
chosen facility ids are stored on the invitation row and re-played on
accept (one `UserFacilityAssignment` row per id).

Empty array (the default) = org-wide scope: the accepted user gets no
per-facility assignments, which means they see every facility in the
org (admin/owner) or are scoped to nothing specific (rep/manager
inherit the org-wide default).

Idempotent: ADD COLUMN IF NOT EXISTS.

Revision ID: 235_add_facility_ids_to_invitations
Revises: 234_drop_default_facility_concept
Create Date: 2026-05-27
"""
from typing import Sequence, Union

from alembic import op
from sqlalchemy import text


revision: str = "235_add_facility_ids_to_invitations"
down_revision: Union[str, None] = "234_drop_default_facility_concept"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        text(
            """
            ALTER TABLE organization_invitations
              ADD COLUMN IF NOT EXISTS facility_ids JSONB
              NOT NULL DEFAULT '[]'::jsonb
            """
        )
    )


def downgrade() -> None:
    op.execute(text("ALTER TABLE organization_invitations DROP COLUMN IF EXISTS facility_ids"))
