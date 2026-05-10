"""
SaaS Admin Console API

Endpoints for organization administrators to manage their org:
- Overview dashboard aggregation
- Facility management
- All require admin/owner role
"""
from typing import Optional, List
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.sqlalchemy_models import OrganizationMember
from app.core.tenant import TenantContext, get_tenant_context, require_access
from app.core.feature_gate import require_admin_role, get_available_features
from app.services import usage_service
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE
from app.services.organization_service import deep_merge

router = APIRouter(prefix="/saas/admin", tags=["SaaS Admin"])


# =============================================================================
# Pydantic Models
# =============================================================================

class FacilityRequest(BaseModel):
    name: str
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    zip_code: Optional[str] = None
    phone: Optional[str] = None


# =============================================================================
# Overview
# =============================================================================

@router.get("/overview")
async def get_admin_overview(
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """
    Aggregated admin overview for the organization.

    Returns member count, connection count, subscription info, usage summary,
    trial status, and active add-ons.
    """
    org = ctx.organization

    # Member count
    member_count = db.query(OrganizationMember).filter(
        OrganizationMember.organization_id == org.id,
        OrganizationMember.status == 'active',
    ).count()

    # Usage summary
    usage = usage_service.get_usage_summary(db, org.id)

    # Available features
    features = get_available_features(org)

    return {
        "organization": {
            "id": org.id,
            "name": org.name,
            "industry": org.industry,
        },
        "subscription": {
            "tier": org.subscription_tier,
            "status": org.subscription_status,
            "current_period_end": org.subscription_current_period_end.isoformat() if org.subscription_current_period_end else None,
            "cancel_at_period_end": org.subscription_cancel_at_period_end or False,
        },
        "trial": {
            "days_remaining": ctx.trial_days_remaining,
            "is_expired": ctx.is_trial_expired,
            "is_grace": ctx.is_trial_grace,
            "ends_at": org.trial_ends_at.isoformat() if org.trial_ends_at else None,
        },
        "members": {
            "count": member_count,
        },
        "usage": usage,
        "features": features,
        "add_ons": org.add_ons or {},
    }


# =============================================================================
# Facility Management
# =============================================================================

@router.get("/facilities")
async def list_facilities(
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """List all facilities for the organization."""
    settings = ctx.organization.settings or {}
    return {"facilities": settings.get("facilities", [])}


@router.post(
    "/facilities",
    dependencies=[Depends(require_access("banner_only"))],
)
async def add_facility(
    request: FacilityRequest,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Add a facility to the organization."""
    org = ctx.organization
    settings = org.settings or {}
    facilities = settings.get("facilities", [])

    facility = request.model_dump(exclude_none=True)
    facilities.append(facility)

    settings["facilities"] = facilities
    org.settings = settings
    log_audit(db, ctx.org_id, ctx.user.id, ACTION_CREATE, "facility",
              ip_address=get_client_ip(http_request),
              changes={"name": facility.get("name")})
    db.commit()

    return {"status": "added", "facility": facility, "total": len(facilities)}


@router.put(
    "/facilities/{index}",
    dependencies=[Depends(require_access("banner_only"))],
)
async def update_facility(
    index: int,
    request: FacilityRequest,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Update a facility by index."""
    org = ctx.organization
    settings = org.settings or {}
    facilities = settings.get("facilities", [])

    if index < 0 or index >= len(facilities):
        raise HTTPException(status_code=404, detail="Facility not found")

    facilities[index] = request.model_dump(exclude_none=True)
    settings["facilities"] = facilities
    org.settings = settings
    log_audit(db, ctx.org_id, ctx.user.id, ACTION_UPDATE, "facility",
              resource_id=str(index), ip_address=get_client_ip(http_request),
              changes={"name": facilities[index].get("name")})
    db.commit()

    return {"status": "updated", "facility": facilities[index]}


@router.delete(
    "/facilities/{index}",
    dependencies=[Depends(require_access("banner_only"))],
)
async def remove_facility(
    index: int,
    request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Remove a facility by index."""
    org = ctx.organization
    settings = org.settings or {}
    facilities = settings.get("facilities", [])

    if index < 0 or index >= len(facilities):
        raise HTTPException(status_code=404, detail="Facility not found")

    removed = facilities.pop(index)
    settings["facilities"] = facilities
    org.settings = settings
    log_audit(db, ctx.org_id, ctx.user.id, ACTION_DELETE, "facility",
              resource_id=str(index), ip_address=get_client_ip(request),
              changes={"name": removed.get("name")})
    db.commit()

    return {"status": "removed", "facility": removed, "remaining": len(facilities)}
