"""Drop facility_id from sync-written fact tables + revert call_level_data RLS (Epic 12 Phase 4 rearchitect).

The 5 fact tables below were previously stamped with facility_id at
write time, requiring CPTS Backend / Meta Pipeline to know Clarion's
facility mapping rules. Phase 4 rearchitect moves attribution to
read-time derivation via FacilityResolver caches — see commits
8f5c5609 (helpers) and c5d3d01f (read-site migration).

Tables touched:
  - call_level_data          (derivation: tracking_number → organization_ctm_tracking_numbers.facility_id)
  - campaign_performance     (derivation: customer_id / campaign_id → google account+override)
  - meta_ads_insights_daily  (derivation: account_id / campaign_id → meta account+override)
  - organization_meta_leads  (derivation: campaign_id → meta account+override)
  - organization_salesforce_leads (derivation: lead_source → facility_lead_source_overrides)

For `call_level_data` we must revert its tenant_isolation RLS policy
to org-only BEFORE dropping the column — the Phase 3 policy (migration
219) references facility_id in its USING clause and Postgres refuses
to drop a column that's in use by a policy.

Each column drops together with its index. Idempotent — skips if absent.
Downgrade re-adds as plain nullable VARCHAR(36) with no FK and restores
the facility-aware RLS policy; original data is unrecoverable but
tables stay schema-compatible if rollback is ever required.

Revision ID: 227_drop_facility_id_from_sync_tables
Revises: 226_add_facility_id_to_audit_log
Create Date: 2026-05-21
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "227_drop_facility_id_from_sync_tables"
down_revision: Union[str, None] = "226_add_facility_id_to_audit_log"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# (table_name, index_name_or_None).
# Index names come from the original migrations that added each column.
_TARGETS = (
    ("call_level_data", "ix_call_level_data_facility_id"),
    ("campaign_performance", "ix_campaign_performance_facility_id"),
    ("meta_ads_insights_daily", "ix_meta_ads_insights_daily_facility_id"),
    ("organization_meta_leads", "ix_organization_meta_leads_facility_id"),
    ("organization_salesforce_leads", "ix_organization_salesforce_leads_facility_id"),
)


# Org-only RLS USING clause (matches migration 219's downgrade text for
# call_level_data). Used to revert the Phase 3 facility-aware policy
# before the column drop.
_USING_CLAUSE_ORG_ONLY = (
    "organization_id = current_setting('app.current_org_id', true)"
)

# Phase 3 facility-aware USING clause (restored on downgrade).
_USING_CLAUSE_WITH_FACILITY = """(
  organization_id = current_setting('app.current_org_id', true)
  AND (
    current_setting('app.current_facility_id', true) IS NULL
    OR current_setting('app.current_facility_id', true) = ''
    OR facility_id = current_setting('app.current_facility_id', true)
  )
)"""


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())

    # Step 1: revert call_level_data RLS policy to org-only so the
    # column can be dropped. Other Phase 3 RLS tables (crm_leads,
    # dialer_call_attempts, power_dialer_leads) keep their
    # facility-aware policies — they're not in the drop set.
    if "call_level_data" in existing_tables:
        op.execute("DROP POLICY IF EXISTS tenant_isolation ON call_level_data;")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation ON call_level_data
              USING ({_USING_CLAUSE_ORG_ONLY});
            """
        )

    # Step 2: drop the 5 columns + their indexes. Idempotent.
    for table, index_name in _TARGETS:
        if table not in existing_tables:
            continue
        existing_cols = {c["name"] for c in inspector.get_columns(table)}
        if "facility_id" not in existing_cols:
            continue
        if index_name:
            try:
                op.drop_index(index_name, table_name=table)
            except Exception:
                pass
        op.drop_column(table, "facility_id")


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())

    # Step 1: re-add columns + indexes.
    for table, index_name in reversed(_TARGETS):
        if table not in existing_tables:
            continue
        existing_cols = {c["name"] for c in inspector.get_columns(table)}
        if "facility_id" in existing_cols:
            continue
        op.add_column(
            table,
            sa.Column("facility_id", sa.String(36), nullable=True),
        )
        if index_name:
            op.create_index(index_name, table, ["facility_id"])

    # Step 2: restore call_level_data's facility-aware RLS policy.
    if "call_level_data" in existing_tables:
        op.execute("DROP POLICY IF EXISTS tenant_isolation ON call_level_data;")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation ON call_level_data
              USING {_USING_CLAUSE_WITH_FACILITY};
            """
        )
