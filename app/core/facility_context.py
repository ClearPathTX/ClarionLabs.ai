"""Facility-Scoped Request Context (Epic 12 Phase 1.2).

Resolves the current facility for a request and exposes it via a typed
FacilityContext. Mirrors the multi-tenant pattern in app/core/tenant.py:
get_tenant_context resolves the org via X-Organization-Id header; this
module resolves the facility via X-Facility-Id header.

Phase 1 ships the dependency; no route uses it for query filtering yet.
Phase 3 starts adding `Depends(get_facility_context)` to every read-path
endpoint that should be facility-scoped, and Phase 3.1 introduces RLS
policies that read the `app.current_facility_id` session var set here.

Resolution order for the current facility:
  1. X-Facility-Id header (if user has access; else 403).
  2. user.default_facility_id (set by Phase 1.1 backfill or by Settings UI).
  3. Single-facility orgs: auto-select the only facility.
  4. Multi-facility orgs without a selection: 400 "select a facility".

Org admins (organization_members.role IN ('admin','owner')) have implicit
admin role on every facility in their org — no user_facility_assignments
row needed. Their `X-Facility-Id` header still validates against the org's
facility set; they just bypass the per-facility role check.

The "all facilities" mode (Phase 5 cross-facility benchmarking) sends
X-Facility-Id: "all". Org admins receive a FacilityContext with
facility=None; non-admins are denied with 403.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from fastapi import Depends, Header, HTTPException, Request
from loguru import logger
from sqlalchemy.orm import Session

from app.core.facility_roles import FacilityAccessRole, role_at_least
from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import _current_facility_id, activate_facility_session, get_db
from app.models.sqlalchemy_models import (
    Facility,
    User,
    UserFacilityAssignment,
)


# Header value used to opt into "all facilities" aggregate mode. Org admins
# only; non-admins sending this header are denied. Phase 5 cross-facility
# benchmarking is the primary consumer.
_ALL_FACILITIES_SENTINEL = "all"


@dataclass
class FacilityContext:
    """Resolved facility context for the current request.

    `facility` is None in "all facilities" mode (org admins on cross-facility
    views). In that case `role` is ADMIN — the only role permitted there.
    `facility_id` is None in all-facilities mode too; downstream queries
    that need to filter should check `facility_id is None` and skip the
    filter when it's None.
    """

    facility: Optional[Facility]
    role: FacilityAccessRole
    user: User
    facility_id: Optional[str]
    tenant: TenantContext


async def get_facility_context(
    request: Request,
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    x_facility_id: Optional[str] = Header(None),
) -> FacilityContext:
    """Resolve the current facility for a request.

    Depends on the existing tenant context (so the org is already validated
    and RLS is active). Then validates facility access, sets the session
    var, and returns the typed context.
    """
    user = tenant.user
    org_id = tenant.org_id

    is_org_admin = tenant.membership.role in ("admin", "owner")

    # --- "All facilities" sentinel ---
    if x_facility_id == _ALL_FACILITIES_SENTINEL:
        if not is_org_admin and not tenant.is_platform_admin:
            raise HTTPException(
                status_code=403,
                detail="All-facilities view requires org admin role",
            )
        _current_facility_id.set(None)
        activate_facility_session(db, None)
        return FacilityContext(
            facility=None,
            role=FacilityAccessRole.ADMIN,
            user=user,
            facility_id=None,
            tenant=tenant,
        )

    # --- Resolve which facility to use ---
    target_facility_id: Optional[str] = None

    if x_facility_id:
        target_facility_id = x_facility_id
    elif user.default_facility_id:
        target_facility_id = str(user.default_facility_id)
    else:
        # Fall back to the org's default facility (always exists post-Phase 0.3).
        default_row = (
            db.query(Facility)
            .filter(
                Facility.organization_id == org_id,
                Facility.is_default == True,  # noqa: E712 — SQLAlchemy boolean comparison
            )
            .first()
        )
        if default_row:
            target_facility_id = str(default_row.id)

    if not target_facility_id:
        # No selection AND no default — impossible for backfilled users
        # but possible for users that joined an org after a facility was
        # archived (theoretical Phase 2+ edge case). Block with a clear
        # error so the frontend can route the user to Settings.
        raise HTTPException(
            status_code=400,
            detail=(
                "No facility selected. Provide X-Facility-Id header or "
                "set a default facility in your profile."
            ),
        )

    # --- Validate facility exists + belongs to user's org ---
    facility = (
        db.query(Facility)
        .filter(
            Facility.id == target_facility_id,
            Facility.organization_id == org_id,
        )
        .first()
    )
    if not facility:
        raise HTTPException(
            status_code=403,
            detail=f"No access to facility {target_facility_id}",
        )

    # --- Resolve the user's role for this facility ---
    if is_org_admin or tenant.is_platform_admin:
        # Implicit admin on every facility in the org.
        role: FacilityAccessRole = FacilityAccessRole.ADMIN
    else:
        assignment = (
            db.query(UserFacilityAssignment)
            .filter(
                UserFacilityAssignment.user_id == user.id,
                UserFacilityAssignment.facility_id == facility.id,
            )
            .first()
        )
        if not assignment:
            raise HTTPException(
                status_code=403,
                detail=f"No access to facility {facility.name}",
            )
        try:
            role = FacilityAccessRole(assignment.role)
        except ValueError:
            # Bad role string in DB — log and fall back to viewer. This
            # shouldn't happen given the CHECK constraint on the column
            # but defensively prevents a 500 if the constraint is ever
            # dropped or bypassed.
            logger.warning(
                "Unknown role '{}' in user_facility_assignments id={}",
                assignment.role,
                assignment.id,
            )
            role = FacilityAccessRole.VIEWER

    # --- Activate the session var for downstream queries / RLS (Phase 3) ---
    _current_facility_id.set(str(facility.id))
    activate_facility_session(db, str(facility.id))

    return FacilityContext(
        facility=facility,
        role=role,
        user=user,
        facility_id=str(facility.id),
        tenant=tenant,
    )


def require_facility_role(min_role: FacilityAccessRole) -> Callable:
    """Dependency factory enforcing a minimum role on the current facility.

    Mirrors `require_access` in app/core/tenant.py. Use on write endpoints
    that need editor or admin access. Read endpoints typically only need
    `Depends(get_facility_context)` — viewer is implicit.

    Usage:
        @router.post("/leads", dependencies=[Depends(require_facility_role(FacilityAccessRole.EDITOR))])
        async def create_lead(ctx: FacilityContext = Depends(get_facility_context), ...): ...
    """

    async def _check(
        ctx: FacilityContext = Depends(get_facility_context),
    ) -> FacilityContext:
        if not role_at_least(ctx.role, min_role):
            raise HTTPException(
                status_code=403,
                detail=f"Requires {min_role.value} role for this facility",
            )
        return ctx

    return _check
