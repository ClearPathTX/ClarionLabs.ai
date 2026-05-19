"""Create user_facility_assignments join table (Epic 12 Phase 0.4).

Carries per-user, per-facility role assignments. The backbone of the
permission system in Phase 1: the JWT will carry facility_access derived
from this table, and route guards will check role per facility against it.

Schema:
  - VARCHAR(36) facility_id matches facilities.id (per Phase 0.2's decision
    to use string UUIDs everywhere).
  - INTEGER user_id matches users.id.
  - role is a CHECK-constrained string: viewer / editor / admin.
  - assigned_by_user_id is nullable for backfill rows (Phase 0.5 inserts
    these as system-assigned).
  - UNIQUE (user_id, facility_id) prevents duplicate assignments.

Org-level admins (organization_members.role = 'admin') get implicit
admin to all facilities — they do NOT need rows in this table. That
logic lives in app/core/security.py once Phase 1 lands.

Revision ID: 207_create_user_facility_assignments
Revises: 206_backfill_default_facilities
Create Date: 2026-05-19
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "207_create_user_facility_assignments"
down_revision: Union[str, None] = "206_backfill_default_facilities"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if "user_facility_assignments" in set(inspector.get_table_names()):
        return  # idempotent no-op

    op.create_table(
        "user_facility_assignments",
        sa.Column(
            "id",
            sa.String(36),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()::text"),
        ),
        sa.Column(
            "user_id",
            sa.Integer,
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "facility_id",
            sa.String(36),
            sa.ForeignKey("facilities.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column(
            "assigned_by_user_id",
            sa.Integer,
            sa.ForeignKey("users.id"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "user_id", "facility_id", name="uq_user_facility_assignment"
        ),
        sa.CheckConstraint(
            "role IN ('viewer','editor','admin')",
            name="ck_user_facility_assignment_role",
        ),
    )

    op.create_index(
        "ix_ufa_user_id", "user_facility_assignments", ["user_id"]
    )
    op.create_index(
        "ix_ufa_facility_id", "user_facility_assignments", ["facility_id"]
    )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if "user_facility_assignments" not in set(inspector.get_table_names()):
        return

    op.drop_index("ix_ufa_facility_id", table_name="user_facility_assignments")
    op.drop_index("ix_ufa_user_id", table_name="user_facility_assignments")
    op.drop_table("user_facility_assignments")
