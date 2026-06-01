"""Create kpi_threshold_overrides table + Facility BH attributes (Epic 12 — benchmarks).

Per-tenant override of the global KPI good/bad bands. The global rubric lives in
`app/llm/kpi_baselines.yaml` and is applied by `kpi_baselines.classify()`; this
table lets an org redefine "what good/bad means" per (platform, metric), with an
optional per-facility override. Resolution order at read time:
    facility override → org override (facility_id IS NULL) → global YAML default.

Also adds two behavioral-health attribute columns to `facilities` (bed_count,
level_of_care) so the data starts accumulating. Auto-tuning benchmark bands from
capacity is a future epic — these columns are unused for now.

Distinct from `facility_goals` (a single target *value*) — this stores the full
4-tier band structure the analyst, Pulse, and confidence chips consume.

Revision ID: 236_create_kpi_threshold_overrides
Revises: 235_add_facility_ids_to_invitations
Create Date: 2026-05-30
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect, text
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "236_create_kpi_threshold_overrides"
down_revision: Union[str, None] = "235_add_facility_ids_to_invitations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    is_postgres = conn.dialect.name == "postgresql"

    # --- Facility BH attribute columns (idempotent) ---
    facility_cols = {c["name"] for c in inspector.get_columns("facilities")}
    with op.batch_alter_table("facilities") as batch:
        if "bed_count" not in facility_cols:
            batch.add_column(sa.Column("bed_count", sa.Integer(), nullable=True))
        if "level_of_care" not in facility_cols:
            batch.add_column(sa.Column("level_of_care", sa.String(64), nullable=True))

    # --- kpi_threshold_overrides table (idempotent) ---
    if "kpi_threshold_overrides" in set(inspector.get_table_names()):
        return

    # JSONB on Postgres, JSON elsewhere (SQLite test path).
    bands_type = postgresql.JSONB() if is_postgres else sa.JSON()

    op.create_table(
        "kpi_threshold_overrides",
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
            nullable=True,
            index=True,
        ),
        sa.Column("platform", sa.String(32), nullable=False),
        sa.Column("metric", sa.String(64), nullable=False),
        sa.Column("bands", bands_type, nullable=False),
        sa.Column("direction", sa.String(20), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=True),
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

    op.create_index(
        "idx_kpi_threshold_lookup",
        "kpi_threshold_overrides",
        ["organization_id", "facility_id", "platform", "metric", "is_active"],
    )

    # Partial unique index using COALESCE — Postgres only (SQLite can't index
    # an expression here the same way, and the test path never relies on this
    # constraint). One active override per (org, facility-or-org-default,
    # platform, metric).
    if is_postgres:
        op.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_kpi_threshold_scope "
            "ON kpi_threshold_overrides "
            "(organization_id, COALESCE(facility_id, ''), platform, metric) "
            "WHERE is_active"
        )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)

    if "kpi_threshold_overrides" in set(inspector.get_table_names()):
        for idx in ("uq_kpi_threshold_scope", "idx_kpi_threshold_lookup"):
            try:
                op.drop_index(idx, table_name="kpi_threshold_overrides")
            except Exception:
                pass
        op.drop_table("kpi_threshold_overrides")

    facility_cols = {c["name"] for c in inspector.get_columns("facilities")}
    with op.batch_alter_table("facilities") as batch:
        if "level_of_care" in facility_cols:
            batch.drop_column("level_of_care")
        if "bed_count" in facility_cols:
            batch.drop_column("bed_count")
