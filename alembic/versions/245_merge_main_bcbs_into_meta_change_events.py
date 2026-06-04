"""Merge revision — collapse main's BCBS prefix-confidence head with this
branch's meta-change-events head.

This branch (`meta-historical-change-implementation`) was cut off
`feature/multi-facility-epic`. While the branch was open, main merged
PR #263 (BCBS routing) which added `238_bcbs_prefix_confidence`
(revision id `218_bcbs_prefix_confidence` — filename/id mismatch but
documented). After re-syncing `origin/main` into this branch via merge,
the alembic chain has two heads:

  - `244_add_meta_lead_id_to_crm_enhancement` (branch — admit-funnel join key)
  - `218_bcbs_prefix_confidence` (main — BCBS routing)

This empty merge revision unifies them so `alembic upgrade head` is
deterministic in production. No DDL — both upstream migrations are
already idempotent and self-contained.

Revision ID: 245_merge_main_bcbs_into_meta_change_events
Revises: 244_add_meta_lead_id_to_crm_enhancement,
         218_bcbs_prefix_confidence
Create Date: 2026-06-04
"""
from typing import Sequence, Union


# revision identifiers, used by Alembic.
revision: str = "245_merge_main_bcbs_into_meta_change_events"
down_revision = (
    "244_add_meta_lead_id_to_crm_enhancement",
    "218_bcbs_prefix_confidence",
)
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # No-op merge — both parents carry their own DDL.
    pass


def downgrade() -> None:
    # No-op merge — downgrading splits the chain back into two heads.
    pass
