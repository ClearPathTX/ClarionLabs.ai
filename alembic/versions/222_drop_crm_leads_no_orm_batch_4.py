"""Drop 10 CPTS-orphaned columns from crm_leads — batch 4 (Epic 13 Phase 2.9c).

These 10 columns were originally written by the CPTS Backend codebase
(the second of the three codebases sharing this database) as part of
the Salesforce / Google Ads / CTM sync pipelines. They never had
SQLAlchemy ORM mappings on the CrmLead model — by design, since they
were CPTS-managed.

CPTS no longer writes to crm_leads. The 10 columns are dead historical
data with no ongoing source, no ORM read path, no raw-SQL read path
against crm_leads, and no CRM UI render.

Verification (2026-05-20, post batches 1-2, on local prod clone):
  - 0 references to `CrmLead.<col>` in app/ (excluding alembic)
  - 0 references to `crm_leads.<col>` in raw SQL strings in app/
  - 0 fieldKey=\"<col>\" or lead.<col> in CRM UI files
  - All 20 raw SQL queries against `crm_leads` were inspected and none
    SELECT any of these columns. Refs to e.g. `cld.keyword`,
    `cld.landing_page_url`, `cld.searchterm` target CallLevelData (the
    sibling call-level table), not crm_leads.
  - Refs to `stage_status`, `is_converted`, `converted_date` target
    OrganizationSalesforceLead (a separate table), not crm_leads.

Columns dropped (10 total):
  source_system        (475,886 rows)  varchar     CPTS ingest source tag
  email                ( 75,367 rows)  varchar     Salesforce-side email
  keyword              ( 25,261 rows)  varchar     Google Ads keyword
  landing_page_url     ( 36,665 rows)  text        Landing URL from sync
  is_converted         (109,158 rows)  boolean     Salesforce IsConverted
  last_modified_date   (109,158 rows)  timestamp   Salesforce LastModifiedDate
  owner_id             (109,158 rows)  varchar     Salesforce OwnerId
  stage_status         ( 71,382 rows)  varchar     Salesforce stage
  searchterm           (  1,444 rows)  varchar     Google Ads search term
  converted_date       (    262 rows)  timestamp   Salesforce ConvertedDate

Revision ID: 222_drop_crm_leads_no_orm_batch_4
Revises: 221_drop_crm_leads_dead_columns_batch_2
Create Date: 2026-05-20
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "222_drop_crm_leads_no_orm_batch_4"
down_revision: Union[str, None] = "221_drop_crm_leads_dead_columns_batch_2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# (column_name, type-for-downgrade, nullable-for-downgrade)
# These columns never had ORM declarations, so no model defaults to mirror.
_COLUMNS_TO_DROP = (
    ("source_system", sa.String(50), True),
    ("email", sa.String(255), True),
    ("keyword", sa.String(255), True),
    ("landing_page_url", sa.Text(), True),
    ("is_converted", sa.Boolean(), True),
    ("last_modified_date", sa.DateTime(), True),
    ("owner_id", sa.String(50), True),
    ("stage_status", sa.String(100), True),
    ("searchterm", sa.String(255), True),
    ("converted_date", sa.DateTime(), True),
)


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if "crm_leads" not in set(inspector.get_table_names()):
        return
    existing_columns = {c["name"] for c in inspector.get_columns("crm_leads")}
    for col_name, _type, _nullable in _COLUMNS_TO_DROP:
        if col_name in existing_columns:
            op.drop_column("crm_leads", col_name)


def downgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    if "crm_leads" not in set(inspector.get_table_names()):
        return
    existing_columns = {c["name"] for c in inspector.get_columns("crm_leads")}
    # Re-add as plain nullable columns. The historical data dropped here
    # is gone — CPTS no longer writes to this table so we cannot restore.
    for col_name, col_type, nullable in reversed(_COLUMNS_TO_DROP):
        if col_name not in existing_columns:
            op.add_column(
                "crm_leads",
                sa.Column(col_name, col_type, nullable=nullable),
            )
