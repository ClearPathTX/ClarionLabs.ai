"""Create org_economic_targets table (Epic 12 — benchmarks economics).

Org-wide economic anchors the facility owner sets — target_cost_per_admit,
monthly_admit_goal, target_admit_rate, spend_cap. Clarion back-calculates
acceptable CPL/CPC ceilings, required lead volume, and a suggested budget from
these plus the org's measured funnel conversion rates, so it judges metrics
against the customer's economics rather than the generic rubric.

ORG-WIDE only (no facility_id) by product decision. Distinct from facility_goals
(per-facility versioned target values) and kpi_threshold_overrides (the 4-tier
band structure). Current-only; one active row per (org, metric).

Revision ID: 240_create_org_economic_targets
Revises: 239_add_facility_id_to_notifications
Create Date: 2026-06-02
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect, text


# revision identifiers, used by Alembic.
revision: str = "240_create_org_economic_targets"
down_revision: Union[str, None] = "239_add_facility_id_to_notifications"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    is_postgres = conn.dialect.name == "postgresql"

    if "org_economic_targets" in set(inspector.get_table_names()):
        return

    op.create_table(
        "org_economic_targets",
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
        sa.Column("metric", sa.String(64), nullable=False),
        sa.Column("target_value", sa.Numeric(14, 4), nullable=False),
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
            "updated_at",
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
    )

    # One active anchor per (org, metric). Partial unique index — Postgres only
    # (the SQLite test path never relies on this constraint).
    if is_postgres:
        op.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_org_economic_target "
            "ON org_economic_targets (organization_id, metric) "
            "WHERE is_active"
        )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)

    if "org_economic_targets" in set(inspector.get_table_names()):
        if conn.dialect.name == "postgresql":
            try:
                op.drop_index("uq_org_economic_target", table_name="org_economic_targets")
            except Exception:
                pass
        op.drop_table("org_economic_targets")
