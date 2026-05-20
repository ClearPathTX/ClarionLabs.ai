"""Add facility_id to ad-account ownership tables (Epic 12 Phase 2.1).

Adds a nullable `facility_id` column (VARCHAR(36) FK to facilities.id with
ON DELETE SET NULL) plus an index to each of:
  - organization_google_ads_accounts (52 rows locally)
  - organization_meta_ads_accounts   (127 rows locally)
  - organization_ga4_accounts        (80 rows locally)
  - organization_ctm_accounts        (5 rows locally — no SQLAlchemy model here)
  - organization_ctm_tracking_numbers (10 rows locally — no SQLAlchemy model)

Backfill: every existing row's facility_id ← that row's org's default
facility (the is_default=true row created by migration 206 for every org).
Idempotent via `WHERE facility_id IS NULL`.

This migration does NOT do internal-org's specific facility reassignment
— that's migration 212 (Phase 2.5c), which runs after the override schema
exists and the 12 named internal facilities have been seeded.

Revision ID: 210_add_facility_id_to_ad_account_tables
Revises: 209_users_default_facility_id
Create Date: 2026-05-20
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "210_add_facility_id_to_ad_account_tables"
down_revision: Union[str, None] = "209_users_default_facility_id"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Tables that get facility_id in this migration. Listed in dependency-free
# order (none of these reference each other).
_TARGET_TABLES = (
    "organization_google_ads_accounts",
    "organization_meta_ads_accounts",
    "organization_ga4_accounts",
    "organization_ctm_accounts",
    "organization_ctm_tracking_numbers",
)


def _add_facility_id_column(inspector, table_name: str) -> None:
    """Add facility_id column + index, idempotent."""
    if table_name not in set(inspector.get_table_names()):
        # Table missing entirely (CPTS may not have populated it locally) —
        # skip silently. Production will have it; the migration just no-ops
        # on environments where the table isn't present.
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


def _backfill_facility_id(table_name: str) -> None:
    """Set facility_id ← org's default facility for every row where it's NULL."""
    op.execute(
        sa.text(
            f"""
            UPDATE {table_name} t
            SET facility_id = f.id
            FROM facilities f
            WHERE f.organization_id = t.organization_id
              AND f.is_default = true
              AND t.facility_id IS NULL;
            """
        )
    )


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)

    # Phase A — schema additions for all target tables (idempotent).
    for table_name in _TARGET_TABLES:
        _add_facility_id_column(inspector, table_name)

    # Refresh inspector after DDL so the backfill loop sees the new columns.
    inspector = inspect(conn)

    # Phase B — backfill every row to its org's default facility.
    for table_name in _TARGET_TABLES:
        if table_name in set(inspector.get_table_names()):
            _backfill_facility_id(table_name)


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
