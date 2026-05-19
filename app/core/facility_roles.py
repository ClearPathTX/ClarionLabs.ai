"""Facility role + access-level enums and helpers (Epic 12 Phase 0.6).

Central source of truth for the names and semantics of per-facility roles.
Used by:
  - app/core/security.py route guards (Phase 1.2)
  - JWT facility_access claim shape (Phase 1.1)
  - Admin invite + reassignment UIs (Phase 2.9)
  - Frontend permission predicates (mirror in Front_End_UI .../facilityRoles.ts)

Role semantics:
  viewer  — read-only access to facility-scoped data.
  editor  — read + write own-facility actions (create leads, update
            campaigns, etc.). Cannot manage users.
  admin   — read + write + manage users/settings for that facility.

Org-level admins (organization_members.role == 'admin') have implicit
admin to every facility in their org and never need rows in
user_facility_assignments. That's handled at the route-guard layer, not
here — this module just defines the per-facility role shape.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional


class FacilityAccessRole(str, Enum):
    """Role a user has within a specific facility."""

    VIEWER = "viewer"
    EDITOR = "editor"
    ADMIN = "admin"


class FacilityAccessLevel(str, Enum):
    """Scope of a user's access across facilities in an org.

    SPECIFIC: user has explicit rows in user_facility_assignments.
    ALL:      user is an org-level admin; implicit access to all
              facilities in the org (current + future).
    """

    SPECIFIC = "specific"
    ALL = "all"


# Hierarchy. Higher integer = more powerful. Used by `role_at_least`.
_ROLE_HIERARCHY: dict[FacilityAccessRole, int] = {
    FacilityAccessRole.VIEWER: 0,
    FacilityAccessRole.EDITOR: 1,
    FacilityAccessRole.ADMIN: 2,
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

    actual_enum = (
        actual if isinstance(actual, FacilityAccessRole) else FacilityAccessRole(actual)
    )
    required_enum = (
        required
        if isinstance(required, FacilityAccessRole)
        else FacilityAccessRole(required)
    )
    return _ROLE_HIERARCHY[actual_enum] >= _ROLE_HIERARCHY[required_enum]


def normalize_role(value: Optional[str]) -> Optional[FacilityAccessRole]:
    """Coerce a raw string to FacilityAccessRole, returning None on empty.

    Useful when reading role from DB rows where the column type is
    VARCHAR(20). Returns None for empty/None inputs; raises ValueError on
    unknown values (caller decides whether to swallow or propagate).
    """
    if not value:
        return None
    return FacilityAccessRole(value)
