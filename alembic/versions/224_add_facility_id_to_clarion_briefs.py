"""Add facility_id to clarion_briefs (Epic 12 Phase 3.5 completion).

ClarionBrief is the per-(org, module, day) launcher-card brief generated
nightly at 03:30 UTC by `app.workers.clarion_brief_tasks`. The writer
and reader have both been carrying transitional fallback paths because
the schema lacked the column. This migration adds it; the follow-up
commits strip the fallbacks.

After this migration, the row key becomes (org, facility, module, day):
one brief per facility per module per day. Orgs with zero facilities
write a single row per (org, module, day) with facility_id=NULL — same
as today.

Backfill: NONE. Existing rows get facility_id=NULL. The reader treats
NULL as "legacy / all-facilities" and includes those rows alongside
facility-scoped rows during the transition window.

Revision ID: 224_add_facility_id_to_clarion_briefs
Revises: 223_add_facility_id_to_synth_substrate_tables
Create Date: 2026-05-20
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "224_add_facility_id_to_clarion_briefs"
down_revision: Union[str, None] = "223_add_facility_id_to_synth_substrate_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if "clarion_briefs" not in set(inspector.get_table_names()):
        return
    existing_cols = {c["name"] for c in inspector.get_columns("clarion_briefs")}
    if "facility_id" in existing_cols:
        return
    op.add_column(
        "clarion_briefs",
        sa.Column("facility_id", sa.String(36), nullable=True),
    )
    op.create_index(
        "ix_clarion_briefs_facility_id",
        "clarion_briefs",
        ["facility_id"],
    )
    # Composite index supports the dedup query
    # `(organization_id, facility_id, module, generated_at)`.
    op.create_index(
        "ix_clarion_briefs_org_fac_module_gen",
        "clarion_briefs",
        ["organization_id", "facility_id", "module", "generated_at"],
    )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if "clarion_briefs" not in set(inspector.get_table_names()):
        return
    existing_cols = {c["name"] for c in inspector.get_columns("clarion_briefs")}
    if "facility_id" not in existing_cols:
        return
    for idx in (
        "ix_clarion_briefs_org_fac_module_gen",
        "ix_clarion_briefs_facility_id",
    ):
        try:
            op.drop_index(idx, table_name="clarion_briefs")
        except Exception:
            pass
    op.drop_column("clarion_briefs", "facility_id")
