"""Add facility_id to call-data tables (Epic 12 Phase 2.3).

Tags every power-dialer lead, dialer call attempt, and CTM call-level
record with the facility that owns it. Phase 3 read paths will then
filter call analytics by current_facility_id.

Tables touched:
  - power_dialer_leads     (22K rows locally)
  - dialer_call_attempts   (34K rows locally)
  - call_level_data        (0 locally — prod has 2M+; schema-only here)

Backfill strategy:

  power_dialer_leads:
    1. Slug-match `facility_name` (existing text column populated from
       Google-Sheet tab names) against facilities.slug or lower(name)
       within the same org. One single UPDATE statement; the table is
       small enough (22K) that batching adds complexity without benefit.
    2. Any row still NULL → org default facility (single UPDATE).

  dialer_call_attempts (34K rows):
    1. Inherit facility_id from the parent power_dialer_lead via lead_id.
    2. Anything still NULL → org default.

  call_level_data:
    1. Single UPDATE → org default. Empty locally; prod has 2M+ rows
       which would normally warrant batching, but ALTER TABLE plus the
       UPDATE will be run inside a single alembic transaction either
       way — the prod operator will want to schedule this off-peak
       regardless. Batching the migration body provides no transaction
       safety benefit. Document the off-peak requirement instead.

Idempotency: every UPDATE has `WHERE facility_id IS NULL` so re-running
is a no-op.

Revision ID: 214_add_facility_id_to_call_data_tables
Revises: 213_create_facility_lead_source_overrides
Create Date: 2026-05-20
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "214_add_facility_id_to_call_data_tables"
down_revision: Union[str, None] = "213_create_facility_lead_source_overrides"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_TARGET_TABLES = (
    "power_dialer_leads",
    "dialer_call_attempts",
    "call_level_data",
)


def _add_facility_id_column(inspector, table_name: str) -> None:
    """Add facility_id column + index, idempotent."""
    if table_name not in set(inspector.get_table_names()):
        return
    existing_columns = {c["name"] for c in inspector.get_columns(table_name)}
    if "facility_id" not in existing_columns:
        op.add_column(
            table_name,
            sa.Column(
                "facility_id",
                sa.String(36),
                sa.ForeignKey("facilities.id", ondelete="SET NULL"),
                nullable=True,
            ),
        )
    existing_indexes = {ix["name"] for ix in inspector.get_indexes(table_name)}
    index_name = f"ix_{table_name}_facility_id"
    if index_name not in existing_indexes:
        op.create_index(index_name, table_name, ["facility_id"])


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)

    # ── Phase A — schema additions for all 3 tables ───────────────────────
    for table_name in _TARGET_TABLES:
        _add_facility_id_column(inspector, table_name)

    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())

    # ── power_dialer_leads — slug-match first, then default fallback ──────
    if "power_dialer_leads" in existing_tables:
        # Step 1: slug-match facility_name against facilities.slug
        # (regexp_replace mirrors migration 206's slugify) OR against
        # lower(facilities.name). Same-org only.
        op.execute(
            """
            UPDATE power_dialer_leads p
            SET facility_id = f.id
            FROM facilities f
            WHERE f.organization_id = p.organization_id
              AND p.facility_id IS NULL
              AND (
                f.slug = trim(both '-' from regexp_replace(lower(coalesce(p.facility_name, '')), '[^a-z0-9]+', '-', 'g'))
                OR lower(f.name) = lower(coalesce(p.facility_name, ''))
              )
              AND coalesce(p.facility_name, '') <> '';
            """
        )
        # Step 2: anything still NULL → org default.
        op.execute(
            """
            UPDATE power_dialer_leads p
            SET facility_id = f.id
            FROM facilities f
            WHERE f.organization_id = p.organization_id
              AND f.is_default = true
              AND p.facility_id IS NULL;
            """
        )

    # ── dialer_call_attempts — inherit from parent lead, then default ─────
    if "dialer_call_attempts" in existing_tables:
        op.execute(
            """
            UPDATE dialer_call_attempts d
            SET facility_id = pdl.facility_id
            FROM power_dialer_leads pdl
            WHERE pdl.id = d.lead_id
              AND pdl.facility_id IS NOT NULL
              AND d.facility_id IS NULL;
            """
        )
        op.execute(
            """
            UPDATE dialer_call_attempts d
            SET facility_id = f.id
            FROM facilities f
            WHERE f.organization_id = d.organization_id
              AND f.is_default = true
              AND d.facility_id IS NULL;
            """
        )

    # ── call_level_data — org default only (0 rows locally, 2M+ in prod) ──
    if "call_level_data" in existing_tables:
        op.execute(
            """
            UPDATE call_level_data c
            SET facility_id = f.id
            FROM facilities f
            WHERE f.organization_id = c.organization_id
              AND f.is_default = true
              AND c.facility_id IS NULL;
            """
        )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())

    for table_name in reversed(_TARGET_TABLES):
        if table_name not in existing_tables:
            continue
        existing_indexes = {ix["name"] for ix in inspector.get_indexes(table_name)}
        index_name = f"ix_{table_name}_facility_id"
        if index_name in existing_indexes:
            op.drop_index(index_name, table_name=table_name)
        existing_columns = {c["name"] for c in inspector.get_columns(table_name)}
        if "facility_id" in existing_columns:
            op.drop_column(table_name, "facility_id")
