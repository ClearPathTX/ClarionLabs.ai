"""Extend RLS tenant_isolation policies with facility filter (Epic 12 Phase 3.1).

Phase 1 added the `app.current_facility_id` session variable +
`activate_facility_session()` helper; no policy consumed it yet. This
migration extends every existing `tenant_isolation` RLS policy on a
table that carries a tenant-facility `facility_id` column to also filter
by it.

The new USING clause for each policy:

    organization_id = current_setting('app.current_org_id', true)
    AND (
      current_setting('app.current_facility_id', true) IS NULL
      OR current_setting('app.current_facility_id', true) = ''
      OR facility_id = current_setting('app.current_facility_id', true)::varchar
    )

The `IS NULL OR = ''` branch handles "all facilities" mode (org admins
viewing aggregate data via X-Facility-Id: all). When the var is empty
the policy degenerates to the org-only filter — same behavior as today.

Tables touched (5 in scope, 1 skipped):
  - call_level_data       — tenant facility_id (added in Phase 2.3)
  - crm_leads             — tenant facility_id (added in Phase 2.2)
  - dialer_call_attempts  — tenant facility_id (added in Phase 2.3)
  - power_dialer_leads    — tenant facility_id (added in Phase 2.3)
  - facility_reps         — SKIPPED. Its facility_id FKs dialer_facilities,
                            not the tenant facility tier. Filtering by the
                            tenant var here would silently hide rows.

Other facility-scoped tables (ad-account ownership tables, override
tables, organization_salesforce_leads, organization_salesforce_opps,
organization_meta_leads) do NOT have RLS policies enabled today —
they're filtered application-layer only via apply_org_filter. Phase 3
module agents will add `apply_facility_filter` at the query layer for
those. Adding RLS policies to them is out of scope for this migration.

Revision ID: 219_extend_rls_with_facility_filter
Revises: 218_rename_crm_enhancement_to_crm_leads
Create Date: 2026-05-20
"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "219_extend_rls_with_facility_filter"
down_revision: Union[str, None] = "218_rename_crm_enhancement_to_crm_leads"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Tables that should get the facility-aware RLS policy. Each has
# `facility_id VARCHAR(36) REFERENCES facilities(id)` (the tenant tier),
# not the dialer-facility tier.
_FACILITY_RLS_TABLES = (
    "call_level_data",
    "crm_enhancement",
    "dialer_call_attempts",
    "power_dialer_leads",
)


# Combined org + facility USING clause. The double NULL/empty check on
# the facility var is intentional — current_setting(..., true) returns
# NULL when the var is unset and '' when set to an empty string (which
# is what activate_facility_session(None) writes for all-facilities mode).
_USING_CLAUSE = """(
  organization_id = current_setting('app.current_org_id', true)
  AND (
    current_setting('app.current_facility_id', true) IS NULL
    OR current_setting('app.current_facility_id', true) = ''
    OR facility_id = current_setting('app.current_facility_id', true)
  )
)"""


# Original (org-only) USING clause we revert to on downgrade.
_USING_CLAUSE_ORG_ONLY = (
    "organization_id = current_setting('app.current_org_id', true)"
)


def upgrade() -> None:
    # No `FOR ALL TO <role>` clause — the existing tenant_isolation
    # policies have no role attached (visible as roles={public} in
    # pg_policies). Match the existing convention so we don't end up
    # with role-mismatched policies between tables.
    for table in _FACILITY_RLS_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table};")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation ON {table}
              USING {_USING_CLAUSE};
            """
        )


def downgrade() -> None:
    for table in _FACILITY_RLS_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table};")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation ON {table}
              USING ({_USING_CLAUSE_ORG_ONLY});
            """
        )
