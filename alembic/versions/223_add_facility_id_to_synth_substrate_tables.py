"""Add facility_id to 4 SynthReport substrate tables (Epic 12 Phase 3.6 completion).

Phase 3.6 (SynthReport facility-awareness) shipped with local stand-in
helpers (`_facility_filter_if_supported`, `_HAS_TAKEAWAY_FACILITY`) in
`app/workers/synth_takeaway_tasks.py` because the substrate was
incomplete: 4 tables that the worker reads were missing `facility_id`.
Phase 3.6 deferred the substrate completion; this migration finishes it.

Tables touched (4):
  - synth_report_takeaways          — adds facility_id so the row key
                                       becomes (org, facility, report_type, window).
  - organization_salesforce_opportunities
                                    — sibling of organization_salesforce_leads
                                       which got facility_id in migration 200.
                                       Same FK shape (varchar(36) → facilities.id).
  - campaign_performance            — Google Ads daily campaign rows.
  - meta_ads_insights_daily         — Meta Ads daily insights rows.

All 4 columns are added as NULLABLE varchar(36) with NO FK and NO index
for now — same shape as the existing Phase 2.x facility_id additions on
crm_leads / call_level_data / power_dialer_leads. The model side adds
an explicit ForeignKey to facilities.id; the migration leaves the FK
off so we don't fail on rows that pre-date any facility row for the
org (when an org admin views aggregate data, facility_id=NULL is the
correct value).

Backfill strategy: NONE in this migration. Existing rows get facility_id
= NULL, which the canonical apply_facility_filter treats as
"all-facilities mode" — same behavior as today since the worker fell
back to org-only filtering when the column was missing.

Future writes from per-facility code paths will populate the column.

Revision ID: 223_add_facility_id_to_synth_substrate_tables
Revises: 222_drop_crm_leads_no_orm_batch_4
Create Date: 2026-05-20
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "223_add_facility_id_to_synth_substrate_tables"
down_revision: Union[str, None] = "222_drop_crm_leads_no_orm_batch_4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_TARGET_TABLES = (
    "synth_report_takeaways",
    "organization_salesforce_opportunities",
    "campaign_performance",
    "meta_ads_insights_daily",
)


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())
    for table in _TARGET_TABLES:
        if table not in existing_tables:
            # Table doesn't exist on this deployment yet — skip silently.
            # The model declaration carries the column so future
            # metadata.create_all() will include it.
            continue
        existing_cols = {c["name"] for c in inspector.get_columns(table)}
        if "facility_id" in existing_cols:
            continue
        op.add_column(
            table,
            sa.Column("facility_id", sa.String(36), nullable=True),
        )
        op.create_index(
            f"ix_{table}_facility_id",
            table,
            ["facility_id"],
        )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())
    for table in _TARGET_TABLES:
        if table not in existing_tables:
            continue
        existing_cols = {c["name"] for c in inspector.get_columns(table)}
        if "facility_id" not in existing_cols:
            continue
        # Drop index first if present, then column.
        try:
            op.drop_index(f"ix_{table}_facility_id", table_name=table)
        except Exception:
            pass
        op.drop_column(table, "facility_id")
