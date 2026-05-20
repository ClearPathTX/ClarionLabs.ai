"""Add facility_id to crm_enhancement + organization_meta_leads
(Epic 12 Phase 2.2).

The largest backfill in Phase 2:
  - crm_enhancement: 866K rows (the big one — Google Ads leads + CRM
    enhancement fields, has encrypted columns).
  - organization_meta_leads: 5K rows (Meta lead-form submissions).

Backfill strategy:

  crm_enhancement:
    1. Internal-org rows with campaign_id IS NOT NULL: join via
       google_ads_campaigns to find the campaign's owning customer_id,
       then look up that ad account's facility_id. This is the
       high-attribution path.
    2. Everyone else: org default facility (correct for SaaS orgs).

  organization_meta_leads:
    1. Rows with campaign_id IS NOT NULL: join via meta_ads_campaigns
       to find the campaign's owning account_id, then look up that ad
       account's facility_id.
    2. Everyone else: org default.

Idempotent via `WHERE facility_id IS NULL`. Single-statement UPDATEs
work fine for local Postgres at this row count; the prod operator
should schedule the migration off-peak per project convention for
large-table backfills.

Revision ID: 217_add_facility_id_to_crm_enhancement_and_meta_leads
Revises: 216_add_facility_id_to_organization_salesforce_opportunities
Create Date: 2026-05-20
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "217_add_facility_id_to_crm_enhancement_and_meta_leads"
down_revision: Union[str, None] = "216_add_facility_id_to_organization_salesforce_opportunities"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _add_facility_id_column(inspector, table_name: str) -> None:
    if table_name not in set(inspector.get_table_names()):
        return

    existing_columns = {c["name"]: c for c in inspector.get_columns(table_name)}

    # Special-case `crm_enhancement`: there's a legacy `facility_id` column
    # of type Integer that was added speculatively (866K rows, all NULL,
    # zero code references). Drop it before adding the new VARCHAR(36)
    # column with the canonical name. Index named `ix_crm_enhancement_facility_id`
    # may also exist for the legacy column; drop that too.
    if "facility_id" in existing_columns:
        col_type = str(existing_columns["facility_id"]["type"]).lower()
        if "integer" in col_type or "int" in col_type:
            # Drop legacy index if it exists.
            existing_indexes = {ix["name"] for ix in inspector.get_indexes(table_name)}
            for legacy_idx in (
                f"ix_{table_name}_facility_id",
                "ix_crm_enhancement_facility_id",
            ):
                if legacy_idx in existing_indexes:
                    op.drop_index(legacy_idx, table_name=table_name)
            op.drop_column(table_name, "facility_id")
            # Refresh — the column is now gone.
            existing_columns = {}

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

    existing_indexes = {ix["name"] for ix in inspect(op.get_bind()).get_indexes(table_name)}
    index_name = f"ix_{table_name}_facility_id"
    if index_name not in existing_indexes:
        op.create_index(index_name, table_name, ["facility_id"])


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())

    # ── Phase A — schema additions ─────────────────────────────────────────
    for table_name in ("crm_enhancement", "organization_meta_leads"):
        _add_facility_id_column(inspector, table_name)

    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())

    # ── crm_enhancement: campaign_id attribution then org default ─────────
    if "crm_enhancement" in existing_tables:
        # Step 1: Google attribution via campaign_id → google_ads_campaigns
        # → organization_google_ads_accounts. The crm_enhancement.campaign_id
        # is a BigInteger; google_ads_campaigns.campaign_id is the same
        # type. Same-org guard prevents cross-tenant leakage.
        op.execute(
            """
            UPDATE crm_enhancement c
            SET facility_id = oga.facility_id
            FROM google_ads_campaigns gac
            JOIN organization_google_ads_accounts oga
              ON oga.customer_id = gac.customer_id
             AND oga.organization_id = gac.organization_id
            WHERE gac.campaign_id = c.campaign_id
              AND gac.organization_id = c.organization_id
              AND oga.facility_id IS NOT NULL
              AND c.facility_id IS NULL;
            """
        )
        # Step 2: org default fallback.
        op.execute(
            """
            UPDATE crm_enhancement c
            SET facility_id = f.id
            FROM facilities f
            WHERE f.organization_id = c.organization_id
              AND f.is_default = true
              AND c.facility_id IS NULL;
            """
        )

    # ── organization_meta_leads: campaign_id attribution then default ────
    if "organization_meta_leads" in existing_tables:
        op.execute(
            """
            UPDATE organization_meta_leads m
            SET facility_id = oma.facility_id
            FROM meta_ads_campaigns mac
            JOIN organization_meta_ads_accounts oma
              ON oma.account_id = mac.account_id
             AND oma.organization_id = mac.organization_id
            WHERE mac.campaign_id = m.campaign_id
              AND mac.organization_id = m.organization_id
              AND oma.facility_id IS NOT NULL
              AND m.facility_id IS NULL;
            """
        )
        op.execute(
            """
            UPDATE organization_meta_leads m
            SET facility_id = f.id
            FROM facilities f
            WHERE f.organization_id = m.organization_id
              AND f.is_default = true
              AND m.facility_id IS NULL;
            """
        )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())

    for table_name in ("organization_meta_leads", "crm_enhancement"):
        if table_name not in existing_tables:
            continue
        existing_indexes = {ix["name"] for ix in inspector.get_indexes(table_name)}
        index_name = f"ix_{table_name}_facility_id"
        if index_name in existing_indexes:
            op.drop_index(index_name, table_name=table_name)
        existing_columns = {c["name"] for c in inspector.get_columns(table_name)}
        if "facility_id" in existing_columns:
            op.drop_column(table_name, "facility_id")
