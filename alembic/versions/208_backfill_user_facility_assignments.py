"""Backfill user_facility_assignments — every user gets admin everywhere
in their org (Epic 12 Phase 0.5).

Preserves today's behavior exactly. Every existing user in
organization_members gets an `admin` role assignment for every facility
that belongs to their organization. Single-facility orgs (the common
case at this point in the epic) become: each user has admin on the one
default facility. That's identical to current behavior — every user can
do everything within their org.

Phase 1 later sources the JWT's facility_access claim from this table.
Phase 2 user-invite UI starts creating non-admin rows. Phase 7 lets
admins downgrade existing users from admin to editor/viewer per
facility.

Idempotent via `WHERE NOT EXISTS`.

Revision ID: 208_backfill_user_facility_assignments
Revises: 207_create_user_facility_assignments
Create Date: 2026-05-19
"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "208_backfill_user_facility_assignments"
down_revision: Union[str, None] = "207_create_user_facility_assignments"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # For each (user, org) pair from organization_members, create one
    # `admin` assignment for every facility in that org. assigned_by_user_id
    # is NULL = system-assigned during backfill (audit-distinguishable from
    # human-assigned rows once the invite UI ships in Phase 2.9).
    op.execute(
        """
        INSERT INTO user_facility_assignments (
            user_id,
            facility_id,
            role,
            assigned_by_user_id
        )
        SELECT
            om.user_id,
            f.id,
            'admin',
            NULL
        FROM organization_members om
        JOIN facilities f ON f.organization_id = om.organization_id
        WHERE NOT EXISTS (
            SELECT 1 FROM user_facility_assignments ufa
            WHERE ufa.user_id = om.user_id AND ufa.facility_id = f.id
        );
        """
    )


def downgrade() -> None:
    # Remove every system-assigned row (assigned_by_user_id IS NULL).
    # Preserves human-assigned rows that might exist by the time someone
    # downgrades this migration.
    op.execute(
        """
        DELETE FROM user_facility_assignments
        WHERE assigned_by_user_id IS NULL;
        """
    )
