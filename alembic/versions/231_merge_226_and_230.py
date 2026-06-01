"""Merge revision — reunite the 226 / 230 branched heads.

Revision ID: 231_merge_226_and_230
Revises: ('226_backfill_dca_facility_name', '230_pitch_by_user_fk')

Background:
  225_flagler_lead_information_fields forked into two siblings that were
  never reunited:

    225
     ├── 226_backfill_dca_facility_name              (dialer facility_name backfill)
     └── 227_salesforce_sync → 228 → 229 → 230_pitch_by_user_fk

  That left TWO alembic heads (226 and 230), so `alembic upgrade head`
  failed in production with "Multiple head revisions are present for given
  argument 'head'". The prod DB was stuck before 230, so the running
  backend's CRMEnhancement model referenced columns
  (pitch_1_by_user_id / pitch_2_by_user_id) that didn't exist yet —
  every /crm/opportunities query 500'd (surfaced in the browser as a CORS
  error because 500 responses carry no CORS header).

  226 is an idempotent data backfill on dialer_call_attempts; the 227→230
  branch is schema/index work on crm_enhancement. They are independent and
  commute, so an empty merge node is safe — no DDL, alembic just records
  the merge revision and collapses the chain back to a single head.

This empty migration is the merge node. After it, `upgrade head` resolves
to a single target again.
"""

from alembic import op  # noqa: F401 — required for alembic discovery


revision = "231_merge_226_and_230"
down_revision = ("226_backfill_dca_facility_name", "230_pitch_by_user_fk")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
