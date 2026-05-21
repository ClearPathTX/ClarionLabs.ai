"""Create facility_goals table (Epic 12 Phase 5.5).

Per-facility per-metric target tracking. Each row represents a goal
that was active over a specific date range. Goals are versioned:
when a target is updated, the old row's effective_to is set to today
and a new row is created. Historical lookup via (facility_id, metric,
effective_from/to) is preserved.

Consumed by:
  - GET /saas/facilities/goals/current — bulk read for benchmark / analyst
  - GET /saas/facilities/{id}/goals — single facility history
  - Benchmark dashboard (Phase 5.2): overlay target reference lines
  - Analyst (Phase 5.3): answer "are we on target?" questions

Revision ID: 228_create_facility_goals
Revises: 227_drop_facility_id_from_sync_tables
Create Date: 2026-05-21
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect, text


# revision identifiers, used by Alembic.
revision: str = "228_create_facility_goals"
down_revision: Union[str, None] = "227_drop_facility_id_from_sync_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if "facility_goals" in set(inspector.get_table_names()):
        return

    op.create_table(
        "facility_goals",
        sa.Column(
            "id",
            sa.String(36),
            primary_key=True,
            server_default=text("gen_random_uuid()::text"),
        ),
        sa.Column(
            "organization_id",
            sa.String(36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "facility_id",
            sa.String(36),
            sa.ForeignKey("facilities.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("metric", sa.String(64), nullable=False),
        sa.Column("target_value", sa.Numeric(14, 4), nullable=False),
        sa.Column(
            "period",
            sa.String(10),
            nullable=False,
        ),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=text("true"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "created_by_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id"),
            nullable=True,
        ),
        sa.CheckConstraint(
            "period IN ('weekly', 'monthly', 'quarterly')",
            name="ck_facility_goals_period",
        ),
    )
    op.create_index(
        "idx_facility_goals_lookup",
        "facility_goals",
        ["facility_id", "metric", "is_active"],
    )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if "facility_goals" not in set(inspector.get_table_names()):
        return
    try:
        op.drop_index("idx_facility_goals_lookup", table_name="facility_goals")
    except Exception:
        pass
    op.drop_table("facility_goals")
