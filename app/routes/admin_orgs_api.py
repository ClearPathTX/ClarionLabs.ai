"""
Admin API for cross-org administration (Epic 12 Phase 6).

Platform-admin-only endpoints for managing per-organization overrides that
don't fit cleanly into the org's own Settings page — currently just the
facility-cap override used to grandfather enterprise customers above their
tier's free allotment without forcing a tier upgrade.

All endpoints require `is_platform_admin` (ClearPath org admin/owner).
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.feature_gate import require_admin_role
from app.core.tenant import TenantContext
from app.db.session import get_db, get_unscoped_session
from app.models.sqlalchemy_models import Organization
from app.services.audit_service import (
    ACTION_UPDATE,
    get_client_ip,
    log_audit,
)

router = APIRouter(prefix="/admin/orgs", tags=["Admin Orgs"])


async def require_platform_admin(
    ctx: TenantContext = Depends(require_admin_role),
) -> TenantContext:
    """Platform admin (ClearPath org admin/owner) only."""
    if not ctx.is_platform_admin:
        raise HTTPException(status_code=403, detail="Platform admin access required")
    return ctx


class FacilityCapOverrideRequest(BaseModel):
    """Update payload for `POST /admin/orgs/{org_id}/facility-cap-override`.

    `cap=None` clears the override (org reverts to tier default). A positive
    integer sets a hard cap that supersedes the tier's `facilities_included`.
    `reason` is required so the audit log captures why the change was made.
    """
    cap: Optional[int] = Field(
        default=None,
        ge=0,
        description="Override cap (None clears the override).",
    )
    reason: str = Field(min_length=1, max_length=500)


class FacilityCapOverrideResponse(BaseModel):
    org_id: str
    facility_cap_override: Optional[int]


@router.post(
    "/{org_id}/facility-cap-override",
    response_model=FacilityCapOverrideResponse,
)
async def set_facility_cap_override(
    org_id: str,
    body: FacilityCapOverrideRequest,
    http_request: Request,
    ctx: TenantContext = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> FacilityCapOverrideResponse:
    """Set or clear the per-org facility-cap override.

    Sales workflow: an Operator customer with 25 facilities under contract
    gets `cap=25` so they can keep their full footprint without the
    Billing page nagging them about overage. `cap=None` resets to the
    tier default.

    The org being modified is looked up via `get_unscoped_session` so the
    request-scoped RLS filter on the platform-admin's own org doesn't
    hide the target row.
    """
    # Use an unscoped session for the cross-tenant lookup — the
    # request-scoped `db` session has RLS pinned to the platform admin's
    # org and would otherwise return 404 for every other tenant.
    unscoped = get_unscoped_session()
    try:
        org = unscoped.query(Organization).filter(Organization.id == org_id).first()
        if org is None:
            raise HTTPException(status_code=404, detail="Organization not found")

        previous = org.facility_cap_override
        org.facility_cap_override = body.cap
        unscoped.commit()
        unscoped.refresh(org)
    finally:
        unscoped.close()

    log_audit(
        db,
        ctx.org_id,
        ctx.user.id,
        ACTION_UPDATE,
        "facility_cap_override",
        resource_id=org_id,
        ip_address=get_client_ip(http_request),
        changes={
            "previous": previous,
            "new": body.cap,
            "reason": body.reason,
        },
    )
    db.commit()

    logger.info(
        "facility_cap_override updated org_id={} previous={} new={} reason={!r} by_user={}",
        org_id, previous, body.cap, body.reason, ctx.user.id,
    )
    return FacilityCapOverrideResponse(
        org_id=org_id,
        facility_cap_override=body.cap,
    )
