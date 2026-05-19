"""Add Tracking Source linkage columns to ctm_form_reactors.

Revision ID: 202_ctm_reactor_tracking_source
Revises: 201_meta_leads_access_health_columns
Create Date: 2026-05-19

In CTM, a FormReactor and a Tracking Source are separate objects with
separate IDs. When CTM records a call/form-submission activity, the
activity is tagged with the **Tracking Source** id (`source_id` =
numeric `filter_id`, `source_sid` = TSOF-prefixed SID) — NOT the
FormReactor id. So to answer "is this lead in CTM under the reactor we
expect", we need each reactor row to know its companion tracking source
id, populated by matching CTM's /sources.json to /form_reactors.json
(usually by name; a manual override is allowed).

  - ctm_form_reactors.ctm_tracking_source_id   VARCHAR(64)   nullable
                                                (CTM's numeric filter_id
                                                as string, e.g. "2275191")
  - ctm_form_reactors.ctm_tracking_source_sid  VARCHAR(255)  nullable
                                                (CTM's TSOF SID, for
                                                cross-reference)
  - ctm_form_reactors.tracking_source_linked_at TIMESTAMPTZ nullable

Idempotent: CPTS shares this DB.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "202_ctm_reactor_tracking_source"
down_revision = "201_meta_leads_access_health_columns"
branch_labels = None
depends_on = None


_COLUMNS = [
    ("ctm_tracking_source_id", "VARCHAR(64)", sa.String(length=64)),
    ("ctm_tracking_source_sid", "VARCHAR(255)", sa.String(length=255)),
    ("tracking_source_linked_at", "TIMESTAMP WITH TIME ZONE", sa.DateTime(timezone=True)),
]


def upgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    dialect = bind.dialect.name

    if "ctm_form_reactors" not in insp.get_table_names():
        return

    existing_cols = {c["name"] for c in insp.get_columns("ctm_form_reactors")}

    for name, pg_type, sa_type in _COLUMNS:
        if name in existing_cols:
            continue
        if dialect == "postgresql":
            op.execute(
                f"ALTER TABLE ctm_form_reactors "
                f"ADD COLUMN IF NOT EXISTS {name} {pg_type}"
            )
        else:
            op.add_column(
                "ctm_form_reactors",
                sa.Column(name, sa_type, nullable=True),
            )

    # Lookup index for the matching field — small table so the cost is
    # negligible, and the presence endpoint will filter by this column often.
    indexes = {ix["name"] for ix in insp.get_indexes("ctm_form_reactors")}
    if "ix_ctm_form_reactors_tracking_source_id" not in indexes:
        if dialect == "postgresql":
            op.execute(
                "CREATE INDEX IF NOT EXISTS ix_ctm_form_reactors_tracking_source_id "
                "ON ctm_form_reactors (ctm_tracking_source_id)"
            )
        else:
            op.create_index(
                "ix_ctm_form_reactors_tracking_source_id",
                "ctm_form_reactors",
                ["ctm_tracking_source_id"],
            )


def downgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    dialect = bind.dialect.name

    if "ctm_form_reactors" not in insp.get_table_names():
        return

    indexes = {ix["name"] for ix in insp.get_indexes("ctm_form_reactors")}
    if "ix_ctm_form_reactors_tracking_source_id" in indexes:
        if dialect == "postgresql":
            op.execute("DROP INDEX IF EXISTS ix_ctm_form_reactors_tracking_source_id")
        else:
            op.drop_index("ix_ctm_form_reactors_tracking_source_id", table_name="ctm_form_reactors")

    existing_cols = {c["name"] for c in insp.get_columns("ctm_form_reactors")}
    for name, _pg, _sa in _COLUMNS:
        if name not in existing_cols:
            continue
        if dialect == "postgresql":
            op.execute(f"ALTER TABLE ctm_form_reactors DROP COLUMN IF EXISTS {name}")
        else:
            op.drop_column("ctm_form_reactors", name)
