"""Add users.default_facility_id + backfill to org's default facility
(Epic 12 Phase 1.1).

Adds a per-user pointer to a "default" facility — the one the user lands
on at login if no X-Facility-Id is explicitly chosen. Backfill: every
existing user's default_facility_id is set to their org's default
facility row (created in migration 206). After this lands, every active
user has a non-null default, so single-facility users never see a
facility-picker step and multi-facility users get a sane starting point
on first login.

Schema:
  - default_facility_id VARCHAR(36) NULL — matches facilities.id type.
  - FK to facilities(id) ON DELETE SET NULL — a deleted facility shouldn't
    cascade-kill the user row. The next login picks an alternative.

Backfill source-of-truth: join users → organization_members → facilities
WHERE is_default = true. Users with no organization_member row (rare —
internal/system users not attached to any org) stay at NULL. Users in
multiple orgs (also rare but exists) get the default from the FIRST org
returned by the join — they can later switch via the facility switcher
in Phase 2.8.

Idempotent: `IF NOT EXISTS` column check via inspector, and the backfill
only touches rows where `default_facility_id IS NULL`.

Revision ID: 209_users_default_facility_id
Revises: 208_backfill_user_facility_assignments
Create Date: 2026-05-19
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "209_users_default_facility_id"
down_revision: Union[str, None] = "208_backfill_user_facility_assignments"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_columns = {c["name"] for c in inspector.get_columns("users")}

    if "default_facility_id" not in existing_columns:
        op.add_column(
            "users",
            sa.Column(
                "default_facility_id",
                sa.String(36),
                sa.ForeignKey("facilities.id", ondelete="SET NULL"),
                nullable=True,
            ),
        )

    # Backfill — only touch NULL rows so re-running is safe.
    # Uses DISTINCT ON to pick exactly one facility per user when a user
    # belongs to multiple orgs (picks the first one by org id; users can
    # switch later).
    op.execute(
        """
        UPDATE users u
        SET default_facility_id = sub.facility_id
        FROM (
            SELECT DISTINCT ON (om.user_id)
                om.user_id,
                f.id AS facility_id
            FROM organization_members om
            JOIN facilities f
              ON f.organization_id = om.organization_id
             AND f.is_default = true
            ORDER BY om.user_id, om.organization_id
        ) sub
        WHERE u.id = sub.user_id
          AND u.default_facility_id IS NULL;
        """
    )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_columns = {c["name"] for c in inspector.get_columns("users")}

    if "default_facility_id" not in existing_columns:
        return

    op.drop_column("users", "default_facility_id")
