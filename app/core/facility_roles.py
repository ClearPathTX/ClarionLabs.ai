"""Facility role + access-level enums and helpers.

Unified role model (Epic 12 Phase 8b refactor):

The facility-level role enum mirrors the org-level role enum exactly.
A user's role applies the same way regardless of scope — if you're a
manager, you're a manager wherever you're assigned. The difference is
just *where*: org-scope = sees all facilities, facility-scope = sees
only the facilities listed in UserFacilityAssignment.

Role semantics (same as OrganizationMember.role):
  rep     — front-line work: claim leads, log calls, run the dialer.
  manager — rep capabilities + manage rep queues, view team-level reports.
  admin   — manager capabilities + manage users, billing, settings.
  biller  — billing-only access (queues, invoices, payments).

Org admins/owners (organization_members.role IN ('admin','owner'))
have implicit admin access to every facility — no UserFacilityAssignment
row needed. That's enforced at the route-guard layer.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional


class FacilityAccessRole(str, Enum):
    """Role a user has within a specific facility.

    Values match `OrganizationMember.role` so the same enum can be used
    for both org-level and facility-level scope.
    """

    REP = "rep"
    MANAGER = "manager"
    ADMIN = "admin"
    BILLER = "biller"


class FacilityAccessLevel(str, Enum):
    """Scope of a user's access across facilities in an org.

    SPECIFIC: user has explicit rows in user_facility_assignments.
    ALL:      user is an org-level admin OR has no per-facility rows;
              implicit access to every facility in the org.
    """

    SPECIFIC = "specific"
    ALL = "all"


# Hierarchy for "role_at_least" comparisons. Biller is parallel to rep
# (different lane: billing vs operations) but treated as its own thing —
# a biller is not "above" a rep, just orthogonal. We give it the same
# rung as rep so `role_at_least(biller, rep)` is True but
# `role_at_least(biller, manager)` is False.
_ROLE_HIERARCHY: dict[FacilityAccessRole, int] = {
    FacilityAccessRole.REP: 0,
    FacilityAccessRole.BILLER: 0,
    FacilityAccessRole.MANAGER: 1,
    FacilityAccessRole.ADMIN: 2,
}


# Legacy roles that may still exist on old rows. Migrated by the route
# guards via `normalize_role`.
_LEGACY_ALIASES: dict[str, str] = {
    "viewer": "rep",
    "editor": "manager",
    "member": "rep",
}


def role_at_least(
    actual: FacilityAccessRole | str | None,
    required: FacilityAccessRole | str,
) -> bool:
    """Check whether `actual` satisfies the `required` role (hierarchy-aware).

    Accepts either enum values or their string forms so callers don't
    need to normalize before checking.

    Returns False if `actual` is None (no assignment = no access).
    Raises ValueError on unknown role strings — that's a programmer
    error, not a runtime concern.
    """
    if actual is None:
        return False

    actual_enum = _to_enum(actual)
    required_enum = _to_enum(required)
    if actual_enum is None or required_enum is None:
        return False
    return _ROLE_HIERARCHY[actual_enum] >= _ROLE_HIERARCHY[required_enum]


def normalize_role(value: Optional[str]) -> Optional[FacilityAccessRole]:
    """Coerce a raw string to FacilityAccessRole, returning None on empty.

    Translates legacy values (viewer→rep, editor→manager, member→rep)
    so old UserFacilityAssignment rows continue to resolve cleanly. The
    underlying DB column is VARCHAR — we don't backfill, we just map at
    read time and rewrite to the new value on the next save.
    """
    if not value:
        return None
    aliased = _LEGACY_ALIASES.get(value.lower(), value)
    return FacilityAccessRole(aliased)


def _to_enum(value: FacilityAccessRole | str) -> Optional[FacilityAccessRole]:
    if isinstance(value, FacilityAccessRole):
        return value
    aliased = _LEGACY_ALIASES.get(value.lower(), value)
    try:
        return FacilityAccessRole(aliased)
    except ValueError:
        return None
