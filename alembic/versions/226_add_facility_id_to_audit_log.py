"""Add facility_id to audit_log (Epic 12 Phase 4.6).

HIPAA audit-trail rows need to carry facility_id so compliance queries
("show me everything user X did to resources in facility Y last quarter")
can filter at the audit_log level instead of joining out to the resource.

Schema choice: nullable VARCHAR(36), indexed, NO foreign key to
facilities.id. Audit logs are forensic records — they must survive
facility deletion. A dangling facility_id value is acceptable; a CASCADE
on delete is not.

Backfill: NONE. Existing rows get facility_id=NULL. Going forward, the
log_audit() helper accepts the kwarg and persists it.

Revision ID: 226_add_facility_id_to_audit_log
Revises: 225_restore_searchterm_on_crm_leads
Create Date: 2026-05-20
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "226_add_facility_id_to_audit_log"
down_revision: Union[str, None] = "225_restore_searchterm_on_crm_leads"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if "audit_log" not in set(inspector.get_table_names()):
        return
    existing_cols = {c["name"] for c in inspector.get_columns("audit_log")}
    if "facility_id" in existing_cols:
        return
    op.add_column(
        "audit_log",
        sa.Column("facility_id", sa.String(36), nullable=True),
    )
    op.create_index(
        "ix_audit_log_facility_id",
        "audit_log",
        ["facility_id"],
    )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if "audit_log" not in set(inspector.get_table_names()):
        return
    existing_cols = {c["name"] for c in inspector.get_columns("audit_log")}
    if "facility_id" not in existing_cols:
        return
    try:
        op.drop_index("ix_audit_log_facility_id", table_name="audit_log")
    except Exception:
        pass
    op.drop_column("audit_log", "facility_id")
