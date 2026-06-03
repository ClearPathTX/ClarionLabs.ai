"""Extend facility RLS with a MY-FACILITIES (IN-list) branch (Epic 12).

Migration 219 gave the facility tables an RLS policy that matches a single
`app.current_facility_id` session var (or passes through when it's NULL/'').
This adds a second branch for the "All my facilities" aggregate: a
multi-facility NON-admin user viewing data across only the facilities they're
assigned to.

A new session var `app.current_facility_ids` carries a comma-joined list of
facility ids (written by activate_facility_session(..., facility_ids=[...])).
The USING clause passes a row when:
  - org matches, AND
  - ( single-facility var unset/empty AND list var unset/empty )  → whole org
    OR facility_id = the single-facility var                       → SINGLE
    OR facility_id = ANY(list var split on ',')                    → MY-FACILITIES

Idempotent: DROP POLICY IF EXISTS then CREATE. Applies to the same four
tables as 219. Downgrade restores the 219 (single-var) clause.

Revision ID: 242_rls_my_facilities_list
Revises: 241_merge_main_crm_into_multi_facility_epic
Create Date: 2026-06-03
"""
from typing import Sequence, Union

from alembic import op


revision: str = "242_rls_my_facilities_list"
down_revision: Union[str, None] = "241_merge_main_crm_into_multi_facility_epic"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# NOTE: call_level_data is intentionally EXCLUDED. Migration 227 (the Phase 4
# rearchitect) dropped its facility_id column — call_level_data derives facility
# at read time from tracking_number → organization_ctm_tracking_numbers.facility_id
# (code-side), and 227 reverted its RLS policy to org-only on purpose. A facility
# RLS clause referencing facility_id here would fail ("column does not exist") on
# any DB at/after 227. So the my-facilities list clause applies ONLY to the three
# tables that actually carry a facility_id column.
_FACILITY_RLS_TABLES = (
    "crm_enhancement",
    "dialer_call_attempts",
    "power_dialer_leads",
)


# New clause: org match + (whole-org OR single-facility OR my-facilities list).
# string_to_array(NULLIF(...,''), ',') yields NULL when the list var is empty,
# and `= ANY(NULL)` is NULL (row excluded by that branch) — so the empty-list
# case correctly contributes nothing and the other branches decide.
_USING_CLAUSE = """(
  organization_id = current_setting('app.current_org_id', true)
  AND (
    (
      (current_setting('app.current_facility_id', true) IS NULL
        OR current_setting('app.current_facility_id', true) = '')
      AND (current_setting('app.current_facility_ids', true) IS NULL
        OR current_setting('app.current_facility_ids', true) = '')
    )
    OR facility_id = current_setting('app.current_facility_id', true)
    OR facility_id = ANY(
      string_to_array(
        NULLIF(current_setting('app.current_facility_ids', true), ''),
        ','
      )
    )
  )
)"""


# The 219 single-var clause we revert to on downgrade.
_USING_CLAUSE_219 = """(
  organization_id = current_setting('app.current_org_id', true)
  AND (
    current_setting('app.current_facility_id', true) IS NULL
    OR current_setting('app.current_facility_id', true) = ''
    OR facility_id = current_setting('app.current_facility_id', true)
  )
)"""


def upgrade() -> None:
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
              USING {_USING_CLAUSE_219};
            """
        )
