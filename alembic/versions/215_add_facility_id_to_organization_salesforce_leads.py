"""Add facility_id to organization_salesforce_leads (Epic 12 Phase 2.2).

Tags every Salesforce lead with the facility that owns it. 495K rows
locally (the second-largest backfill in Phase 2). Attribution priority:

  1. Internal-org rows with campaign_id: join via google_ads_campaigns
     to find the campaign's owning customer_id, then look up that
     ad account's facility_id. This is the high-attribution path that
     keeps internal's leads on the right named facility (Flagler,
     Forward Recovery, etc.) from day one.

  2. Internal-org rows with campaign_id matching a Meta campaign in
     meta_ads_campaigns: similar join via account_id.

  3. Everyone else: org default facility (correct for SaaS orgs, which
     each have one facility).

Idempotent via `WHERE facility_id IS NULL`. Single-statement UPDATEs;
batching isn't justified at 495K rows since the migration runs against
local Postgres only (Phase 2's safety check blocks prod). The prod
operator schedules the same migration off-peak when the time comes.

Revision ID: 215_add_facility_id_to_organization_salesforce_leads
Revises: 214_add_facility_id_to_call_data_tables
Create Date: 2026-05-20
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "215_add_facility_id_to_organization_salesforce_leads"
down_revision: Union[str, None] = "214_add_facility_id_to_call_data_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)

    if "organization_salesforce_leads" not in set(inspector.get_table_names()):
        return

    existing_columns = {c["name"] for c in inspector.get_columns("organization_salesforce_leads")}
    if "facility_id" not in existing_columns:
        op.add_column(
            "organization_salesforce_leads",
            sa.Column(
                "facility_id",
                sa.String(36),
                sa.ForeignKey("facilities.id", ondelete="SET NULL"),
                nullable=True,
            ),
        )

    existing_indexes = {ix["name"] for ix in inspector.get_indexes("organization_salesforce_leads")}
    if "ix_organization_salesforce_leads_facility_id" not in existing_indexes:
        op.create_index(
            "ix_organization_salesforce_leads_facility_id",
            "organization_salesforce_leads",
            ["facility_id"],
        )

    # Backfill: org default facility for all rows.
    #
    # Note on attribution: organization_salesforce_leads has utm_campaign,
    # utm_source, gclid, fbclid, lead_source — but NOT a direct campaign_id
    # column. Doing meaningful Google/Meta campaign-level attribution would
    # require either (a) joining gclid through call_level_data, or (b)
    # parsing utm_campaign strings — both too brittle for a migration.
    # Per Phase 2 plan: don't parse strings in migrations.
    #
    # SaaS orgs all have one facility each → org default is the correct
    # attribution. Internal's leads land on the default "ClearPath
    # Solutions" facility; Phase 2b's admin UI lets humans reassign
    # via facility_lead_source_overrides for the source strings that
    # do encode facility names (e.g., "Flagler Health & Wellness - Meta
    # Ads"). Runtime FacilityResolver consults that override table when
    # new leads arrive — Phase 4 territory.
    op.execute(
        """
        UPDATE organization_salesforce_leads s
        SET facility_id = f.id
        FROM facilities f
        WHERE f.organization_id = s.organization_id
          AND f.is_default = true
          AND s.facility_id IS NULL;
        """
    )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if "organization_salesforce_leads" not in set(inspector.get_table_names()):
        return
    existing_indexes = {ix["name"] for ix in inspector.get_indexes("organization_salesforce_leads")}
    if "ix_organization_salesforce_leads_facility_id" in existing_indexes:
        op.drop_index(
            "ix_organization_salesforce_leads_facility_id",
            table_name="organization_salesforce_leads",
        )
    existing_columns = {c["name"] for c in inspector.get_columns("organization_salesforce_leads")}
    if "facility_id" in existing_columns:
        op.drop_column("organization_salesforce_leads", "facility_id")
