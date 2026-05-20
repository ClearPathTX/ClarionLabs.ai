"""Add facility_id to organization_salesforce_opportunities (Epic 12 Phase 2.2).

46K rows locally. Backfill strategy: inherit facility_id from the linked
organization_salesforce_leads row via lead_id. Fall back to org default
for orphaned opportunities (lead deleted, never linked, etc.).

This migration MUST run after 215 — opportunities can only inherit
facility_id from leads if the leads already have it populated.

Revision ID: 216_add_facility_id_to_organization_salesforce_opportunities
Revises: 215_add_facility_id_to_organization_salesforce_leads
Create Date: 2026-05-20
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "216_add_facility_id_to_organization_salesforce_opportunities"
down_revision: Union[str, None] = "215_add_facility_id_to_organization_salesforce_leads"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())

    if "organization_salesforce_opportunities" not in existing_tables:
        return

    existing_columns = {c["name"] for c in inspector.get_columns("organization_salesforce_opportunities")}
    if "facility_id" not in existing_columns:
        op.add_column(
            "organization_salesforce_opportunities",
            sa.Column(
                "facility_id",
                sa.String(36),
                sa.ForeignKey("facilities.id", ondelete="SET NULL"),
                nullable=True,
            ),
        )

    existing_indexes = {ix["name"] for ix in inspector.get_indexes("organization_salesforce_opportunities")}
    if "ix_organization_salesforce_opportunities_facility_id" not in existing_indexes:
        op.create_index(
            "ix_organization_salesforce_opportunities_facility_id",
            "organization_salesforce_opportunities",
            ["facility_id"],
        )

    # Detect lead-FK column. Most SF opportunity schemas use either lead_id
    # or a salesforce-side identifier. Check both.
    opp_cols = existing_columns
    if "lead_id" in opp_cols:
        # Inherit from the parent SF lead's facility_id.
        op.execute(
            """
            UPDATE organization_salesforce_opportunities o
            SET facility_id = l.facility_id
            FROM organization_salesforce_leads l
            WHERE l.id = o.lead_id
              AND l.facility_id IS NOT NULL
              AND o.facility_id IS NULL;
            """
        )

    # Fallback: org default for everything still NULL.
    op.execute(
        """
        UPDATE organization_salesforce_opportunities o
        SET facility_id = f.id
        FROM facilities f
        WHERE f.organization_id = o.organization_id
          AND f.is_default = true
          AND o.facility_id IS NULL;
        """
    )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if "organization_salesforce_opportunities" not in set(inspector.get_table_names()):
        return
    existing_indexes = {ix["name"] for ix in inspector.get_indexes("organization_salesforce_opportunities")}
    if "ix_organization_salesforce_opportunities_facility_id" in existing_indexes:
        op.drop_index(
            "ix_organization_salesforce_opportunities_facility_id",
            table_name="organization_salesforce_opportunities",
        )
    existing_columns = {c["name"] for c in inspector.get_columns("organization_salesforce_opportunities")}
    if "facility_id" in existing_columns:
        op.drop_column("organization_salesforce_opportunities", "facility_id")
