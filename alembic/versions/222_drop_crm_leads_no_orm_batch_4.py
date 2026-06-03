"""Drop 10 CPTS-orphaned columns from crm_leads — batch 4 (Epic 13) — NEUTRALIZED.

  *** This migration has been turned into a NO-OP. ***

Originally this dropped 10 columns from the leads table:
  source_system (475,886 rows), is_converted / last_modified_date / owner_id
  (109,158 rows each), email (75,367), stage_status (71,382),
  landing_page_url (36,665), keyword (25,261), searchterm (1,444),
  converted_date (262).

During the 2026-06-03 merge of origin/main this was REVERTED per product
decision. Main shipped a Salesforce <-> Clarion bidirectional sync
(migration 227 + salesforce_*_tasks) that reads/writes exactly these
Salesforce/CPTS columns (source_system, is_converted, owner_id, stage_status,
last_modified_date, ...). Dropping them would break main's sync AND destroy
~476k rows of live ingest data (the down-migration only re-adds empty
columns — the data is not recoverable). This migration was branch-only and
NEVER ran on production, so neutralizing it is safe.

Revision id + down_revision preserved so the chain stays intact for any DB
that already recorded this revision.

Revision ID: 222_drop_crm_leads_no_orm_batch_4
Revises: 221_drop_crm_leads_dead_columns_batch_2
Create Date: 2026-05-20
"""
from typing import Sequence, Union


# revision identifiers, used by Alembic.
revision: str = "222_drop_crm_leads_no_orm_batch_4"
down_revision: Union[str, None] = "221_drop_crm_leads_dead_columns_batch_2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # No-op: batch-4 column drops reverted in the 2026-06-03 main merge —
    # these Salesforce/CPTS columns are required by main's SF sync. See docstring.
    pass


def downgrade() -> None:
    pass
