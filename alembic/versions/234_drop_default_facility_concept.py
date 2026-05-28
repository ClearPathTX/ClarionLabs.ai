"""Drop the default-facility concept entirely (Epic 12 Phase 8b).

Default facilities served three conflated roles — landing zone for
unmapped data, an "all of org" identity, and a schema-level safety
net. The first is now expressed as `facility_id IS NULL` (rows that
belong to the org as a whole, not any sub-facility). The second is
handled by `OrganizationMember.role` and `UserFacilityAssignment`. The
third was load-bearing only for code that assumed every org had at
least one facility — that assumption is dropped.

Operational shape:
  Golden Road  → org only, zero Facility rows
  Quadrant     → org + N real-brand facilities (no catch-all)
  ClearPath    → org + N real-brand facilities (no "ClearPath
                  Solutions" catch-all; that ID is preserved as a
                  real Facility iff already used as a brand, otherwise
                  unmapped)

Migration:
  1. Re-attribute every row that points at a current default facility
     back to NULL (= org-attributed). Covers Google/Meta accounts,
     GA4, CTM (legacy), Meta pages, lead-source overrides,
     campaign-level overrides, user-facility assignments.
  2. Delete the default Facility rows themselves. The cascade FKs
     would have cleaned up the dependents in step 1 anyway, but doing
     it explicitly keeps the audit log accurate (we're not deleting
     data; we're re-attributing it).
  3. Drop the `is_default` column.

Idempotent: all UPDATEs filter by `is_default = true`; DELETE filters
the same way; column drop uses `IF EXISTS`.

Revision ID: 234_drop_default_facility_concept
Revises: 233_create_ctm_source_facility_mappings
Create Date: 2026-05-27
"""
from typing import Sequence, Union

from alembic import op
from sqlalchemy import text


revision: str = "234_drop_default_facility_concept"
down_revision: Union[str, None] = "233_create_ctm_source_facility_mappings"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Tables that carry a `facility_id` referencing facilities.id. We null
# them out before deleting any Facility rows so reads that join on
# facility_id continue to work (and surface the un-attributed data as
# org-level).
_FACILITY_REFS = (
    "organization_google_ads_accounts",
    "organization_meta_ads_accounts",
    "organization_meta_pages",
    "organization_ga4_accounts",
    "organization_ctm_tracking_numbers",
)


def upgrade() -> None:
    conn = op.get_bind()

    # Snapshot of default facility ids per org for audit / rollback.
    default_ids = [
        row[0]
        for row in conn.execute(
            text("SELECT id FROM facilities WHERE is_default = true")
        )
    ]
    if default_ids:
        # Step 1: re-attribute dependents to NULL.
        for tbl in _FACILITY_REFS:
            conn.execute(
                text(
                    f"UPDATE {tbl} SET facility_id = NULL "
                    "WHERE facility_id = ANY(:ids)"
                ),
                {"ids": default_ids},
            )
        # Override tables: facility_id is NOT NULL → must delete the rows.
        conn.execute(
            text(
                "DELETE FROM facility_campaign_overrides "
                "WHERE facility_id = ANY(:ids)"
            ),
            {"ids": default_ids},
        )
        conn.execute(
            text(
                "DELETE FROM facility_lead_source_overrides "
                "WHERE facility_id = ANY(:ids)"
            ),
            {"ids": default_ids},
        )
        conn.execute(
            text(
                "DELETE FROM ctm_source_facility_mappings "
                "WHERE facility_id = ANY(:ids)"
            ),
            {"ids": default_ids},
        )
        conn.execute(
            text(
                "DELETE FROM user_facility_assignments "
                "WHERE facility_id = ANY(:ids)"
            ),
            {"ids": default_ids},
        )
        # facility_recommendation_dismissals carries an optional facility_id;
        # NULL it rather than delete so the dismissal is preserved.
        conn.execute(
            text(
                "UPDATE facility_recommendation_dismissals "
                "SET facility_id = NULL WHERE facility_id = ANY(:ids)"
            ),
            {"ids": default_ids},
        )
        # facility_goals points at facility_id NOT NULL — drop goals on the
        # default since they were always misleading (org-wide pseudo-goals).
        conn.execute(
            text(
                "DELETE FROM facility_goals WHERE facility_id = ANY(:ids)"
            ),
            {"ids": default_ids},
        )

        # Step 2: delete the default Facility rows themselves.
        conn.execute(
            text("DELETE FROM facilities WHERE is_default = true"),
        )

    # Step 3: drop the column. The partial unique index from the original
    # migration was scoped to is_default=true so it gets dropped when the
    # column goes.
    op.execute(text("ALTER TABLE facilities DROP COLUMN IF EXISTS is_default"))


def downgrade() -> None:
    """Best-effort restore.

    Adds is_default back as a NULLable boolean with server_default=false.
    Does NOT attempt to resurrect deleted default rows or re-attribute
    nulled facility_ids — that data is lost on downgrade.
    """
    op.execute(
        text(
            "ALTER TABLE facilities "
            "ADD COLUMN IF NOT EXISTS is_default BOOLEAN NOT NULL DEFAULT FALSE"
        )
    )
