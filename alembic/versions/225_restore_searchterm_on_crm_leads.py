"""Restore crm_leads.searchterm — batch 4 regression fix (Epic 13 Phase 2.9c).

Batch 4 (migration 222) dropped 10 'no_orm' columns from crm_leads,
including `searchterm`. The audit script that produced batch 4's
candidate list looked for the literal pattern `<col_name> = Column(`
on the CrmLead class but missed Python-attribute-aliased declarations
(`search_term = Column('searchterm', ...)` at sqlalchemy_models.py:510).

Result: GET /crm/leads (and any other SELECT-* query against CrmLead)
returned HTTP 500 with `psycopg2.errors.UndefinedColumn: column
crm_leads.searchterm does not exist` because SQLAlchemy projects all
mapped columns including the aliased one.

This migration re-adds the column with the original type. The 9 other
columns dropped in batch 4 are confirmed unmapped and stay dropped.

Revision ID: 225_restore_searchterm_on_crm_leads
Revises: 224_add_facility_id_to_clarion_briefs
Create Date: 2026-05-20
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "225_restore_searchterm_on_crm_leads"
down_revision: Union[str, None] = "224_add_facility_id_to_clarion_briefs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if "crm_leads" not in set(inspector.get_table_names()):
        return
    existing_cols = {c["name"] for c in inspector.get_columns("crm_leads")}
    if "searchterm" in existing_cols:
        return
    op.add_column(
        "crm_leads",
        sa.Column("searchterm", sa.String(500), nullable=True),
    )
    op.create_index(
        "ix_crm_leads_searchterm",
        "crm_leads",
        ["searchterm"],
    )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if "crm_leads" not in set(inspector.get_table_names()):
        return
    existing_cols = {c["name"] for c in inspector.get_columns("crm_leads")}
    if "searchterm" not in existing_cols:
        return
    try:
        op.drop_index("ix_crm_leads_searchterm", table_name="crm_leads")
    except Exception:
        pass
    op.drop_column("crm_leads", "searchterm")
