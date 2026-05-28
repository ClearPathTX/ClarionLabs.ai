"""Add facility_recommendation_dismissals table (Epic 12 Phase 8a follow-up).

Lets an admin reject an auto-generated facility recommendation. The
recommendations endpoint filters dismissed rows out of its output, so a
rejected proposal does not come back on every page load.

Two dismissal kinds, both stored in one table keyed by `kind`:
  - 'existing_match'  → ignore the suggestion to attach (platform, account_id)
                        to facility_id.
  - 'new_proposal'    → ignore the suggestion to create a new facility named
                        proposed_name, optionally scoped to a specific
                        (platform, account_id) so the user can reject one
                        cluster member without dropping the whole cluster.

Idempotent: `CREATE TABLE IF NOT EXISTS` + `CREATE INDEX IF NOT EXISTS`.

Revision ID: 231_create_facility_recommendation_dismissals
Revises: 230_merge_main_into_multi_facility_epic
Create Date: 2026-05-26
"""
from typing import Sequence, Union

from alembic import op
from sqlalchemy import text


revision: str = "231_create_facility_recommendation_dismissals"
down_revision: Union[str, None] = "230_merge_main_into_multi_facility_epic"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS facility_recommendation_dismissals (
                id              VARCHAR(36) PRIMARY KEY DEFAULT gen_random_uuid()::text,
                organization_id VARCHAR(36) NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
                kind            VARCHAR(32) NOT NULL,
                platform        VARCHAR(16),
                account_id      VARCHAR(64),
                facility_id     VARCHAR(36) REFERENCES facilities(id) ON DELETE CASCADE,
                proposed_name   VARCHAR(255),
                dismissed_by_user_id INTEGER REFERENCES users(id),
                dismissed_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
                CONSTRAINT ck_frd_kind CHECK (kind IN ('existing_match', 'new_proposal'))
            )
            """
        )
    )
    op.execute(
        text(
            """
            CREATE INDEX IF NOT EXISTS ix_frd_org_kind
              ON facility_recommendation_dismissals(organization_id, kind)
            """
        )
    )
    # Targeted uniqueness so re-dismissing the same proposal is a no-op.
    # NULLs aren't unique in Postgres so we coalesce account_id/facility_id/
    # proposed_name to empty strings for the index expression.
    op.execute(
        text(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS uq_frd_dedupe
              ON facility_recommendation_dismissals (
                  organization_id,
                  kind,
                  COALESCE(platform, ''),
                  COALESCE(account_id, ''),
                  COALESCE(facility_id, ''),
                  COALESCE(proposed_name, '')
              )
            """
        )
    )


def downgrade() -> None:
    op.execute(text("DROP TABLE IF EXISTS facility_recommendation_dismissals"))
