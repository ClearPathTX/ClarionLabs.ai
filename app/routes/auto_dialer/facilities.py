"""
Auto-Dialer Facilities endpoints for facility management.

Provides facility management functionality for:
- Listing all facilities
- Creating and updating facilities
- Assigning/removing reps to/from facilities
- Getting facility statistics
"""

import logging
import uuid
from typing import List
from datetime import datetime

from fastapi import APIRouter, HTTPException, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, or_
from pydantic import BaseModel, Field

from app.db.session import get_db
from app.models.sqlalchemy_models import (
    User,
    FacilityRepAssignmentDB,
    DialerFacility as FacilityDB,
    FacilityRep as FacilityRepDB,
    PowerDialerLead,
)
from app.models.auto_dialer_schemas import (
    Facility,
    AssignRepToFacilityRequest,
    RemoveRepFromFacilityRequest,
    FacilityCreateRequest,
    FacilityUpdateRequest,
    FacilityResponse,
    FacilityAssignRepsRequest,
    FacilityAssignRepsResponse,
    FacilityRepInfo,
    FacilityRemoveRepResponse,
)
from app.core.security import get_current_user
from app.services.auto_dialer_service import get_rep_dialer_session_sync
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Auto-Dialer - Facilities"])


# =============================================================================
# Authorization Dependencies
# =============================================================================

async def require_rep_admin(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    """
    Dependency to require `dialer.admin` authority over dialer facilities.

    Capability-first: SaaS-tenant managers/admins resolve via their
    org-membership role. The Clarion-internal `User.role` legacy axis
    remains for staff accounts without an org membership.
    """
    from app.core.security import user_has_capability
    if user_has_capability(current_user, "dialer.admin", db):
        return current_user

    if (
        getattr(current_user, "user_type", "internal") == "internal"
        and current_user.role in ("admin", "rep_admin")
    ):
        return current_user

    raise HTTPException(
        status_code=403,
        detail="Rep admin access required"
    )


async def get_current_active_user(current_user: User = Depends(get_current_user)) -> User:
    """
    Dependency to require an active user.
    """
    if not current_user.is_active:
        raise HTTPException(
            status_code=403,
            detail="Inactive user"
        )
    return current_user


# =============================================================================
# Helper Functions
# =============================================================================

def _get_facility_lead_stats(db: Session, facility_name: str, organization_id: str = None) -> dict:
    """Helper to get lead stats for a facility."""
    try:
        # Get today's start timestamp (UTC)
        today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)

        base_filters = [PowerDialerLead.facility_name == facility_name]
        if organization_id:
            base_filters.append(PowerDialerLead.organization_id == organization_id)

        total = db.query(func.count(PowerDialerLead.id)).filter(
            *base_filters
        ).scalar() or 0

        pending = db.query(func.count(PowerDialerLead.id)).filter(
            *base_filters,
            PowerDialerLead.dialer_status.in_(['pending', 'new', 'retry', 'retry_scheduled'])
        ).scalar() or 0

        # Count leads that were called today (have last_call_at >= today)
        calls_today = db.query(func.count(PowerDialerLead.id)).filter(
            *base_filters,
            PowerDialerLead.last_call_at >= today_start
        ).scalar() or 0

        return {"total_leads": total, "pending_leads": pending, "calls_today": calls_today}
    except Exception as e:
        logger.warning(f"Could not fetch lead stats for facility {facility_name}: {e}")
        return {"total_leads": 0, "pending_leads": 0, "calls_today": 0}


def _build_facility_response(
    facility: FacilityDB,
    db: Session,
    include_stats: bool = True,
    organization_id: str = None,
) -> FacilityResponse:
    """Helper to build a FacilityResponse from a facility model."""
    # Get assigned reps with user info
    assigned_reps = []
    for assignment in facility.rep_assignments:
        if assignment.is_active:
            # Try to get user info from app database
            user = db.query(User).filter(User.id == assignment.rep_id).first()
            assigned_reps.append(FacilityRepInfo(
                rep_id=assignment.rep_id,
                rep_name=user.full_name if user else None,
                rep_email=user.email if user else None,
                assigned_at=assignment.assigned_at,
                assigned_by=assignment.assigned_by,
                is_active=assignment.is_active
            ))

    # Get lead stats if requested
    stats = {"total_leads": 0, "pending_leads": 0, "calls_today": 0}
    if include_stats:
        stats = _get_facility_lead_stats(db, facility.name, organization_id=organization_id)

    return FacilityResponse(
        id=facility.id,
        name=facility.name,
        transfer_number=facility.transfer_number,
        external_transfer_number=facility.external_transfer_number,
        npi=facility.npi,
        is_active=facility.is_active,
        created_at=facility.created_at,
        updated_at=facility.updated_at,
        created_by=facility.created_by,
        total_leads=stats["total_leads"],
        pending_leads=stats["pending_leads"],
        calls_today=stats["calls_today"],
        assigned_reps_count=len(assigned_reps),
        assigned_reps=assigned_reps
    )


# =============================================================================
# Facility Management (Facilities come from power_dialer_leads)
# =============================================================================

@router.get("/facilities", response_model=List[Facility])
async def get_all_facilities(
    limit: int = Query(100, ge=1, le=500, description="Maximum facilities to return"),
    offset: int = Query(0, ge=0, description="Number of facilities to skip"),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get all facilities with their lead counts and assigned reps with pagination.
    Facility names come from power_dialer_leads.facility_name.
    """
    service = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )
    facilities = service.get_all_facilities()
    return facilities[offset:offset + limit]


@router.post("/facilities/assign-rep")
async def assign_rep_to_facility(
    request: AssignRepToFacilityRequest,
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Assign a rep to a facility.
    The rep will be able to handle leads from this facility.
    """
    service = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )
    success = service.assign_rep_to_facility(
        facility_name=request.facility_name,
        rep_id=request.rep_id,
        rep_name=request.rep_name
    )
    if not success:
        raise HTTPException(status_code=500, detail="Failed to assign rep to facility")
    return {"success": True, "message": f"Rep assigned to {request.facility_name}"}


@router.post("/facilities/remove-rep")
async def remove_rep_from_facility_legacy(
    request: RemoveRepFromFacilityRequest,
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Remove a rep from a facility."""
    service = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )
    success = service.remove_rep_from_facility(
        facility_name=request.facility_name,
        rep_id=request.rep_id
    )
    if not success:
        raise HTTPException(status_code=500, detail="Failed to remove rep from facility")
    return {"success": True, "message": f"Rep removed from {request.facility_name}"}


@router.get("/facilities/stats")
async def get_facility_stats(
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get statistics about facilities and their leads."""
    service = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )
    return service.get_facility_stats()


@router.get("/reps/{rep_id}/facilities")
async def get_facilities_for_rep(
    rep_id: int,
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get all facilities assigned to a specific rep."""
    service = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )
    return {"facilities": service.get_facilities_for_rep(rep_id)}


# =============================================================================
# FACILITY MANAGEMENT ENDPOINTS (Admin CRUD)
# =============================================================================

@router.get("/facilities/all", response_model=List[FacilityResponse])
async def list_all_facilities(
    limit: int = Query(100, ge=1, le=500, description="Maximum facilities to return"),
    offset: int = Query(0, ge=0, description="Number of facilities to skip"),
    current_user: User = Depends(require_rep_admin),
    db: Session = Depends(get_db),
    include_inactive: bool = False,
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    List all facilities with their stats and assigned reps with pagination.

    Requires rep_admin role.

    Args:
        limit: Maximum facilities to return
        offset: Number of facilities to skip
        include_inactive: If True, include inactive facilities
    """
    query = db.query(FacilityDB)
    query = apply_org_filter(query, FacilityDB, ctx.org_id)
    if not include_inactive:
        query = query.filter(FacilityDB.is_active == True)

    facilities = query.order_by(FacilityDB.name).offset(offset).limit(limit).all()

    return [_build_facility_response(f, db, include_stats=True, organization_id=ctx.org_id) for f in facilities]


@router.get("/facilities/my-assigned", response_model=List[FacilityResponse])
async def list_my_assigned_facilities(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Return the facilities the current user is assigned to.

    Rep-readable counterpart to `/facilities/all` (which is admin-only). The
    Live Call Coach / standalone-mode warm-transfer panel needs each
    facility's `transfer_number` + `external_transfer_number` to populate
    its transfer dropdown — these values are not on the legacy
    `FacilityRepAssignmentDB` table, so the panel previously hit the
    admin endpoint and 403'd for every non-admin user.

    Same `FacilityResponse` shape as `/facilities/all` but omits stats
    (lead counts, cross-rep assignment lists). Includes only facilities
    the rep is *actively* assigned to (FacilityRep.is_active == True).
    """
    rows = (
        db.query(FacilityDB)
        .join(FacilityRepDB, FacilityRepDB.facility_id == FacilityDB.id)
        .filter(
            FacilityDB.organization_id == ctx.org_id,
            FacilityDB.is_active == True,
            FacilityRepDB.rep_id == current_user.id,
            FacilityRepDB.is_active == True,
            FacilityRepDB.organization_id == ctx.org_id,
        )
        .order_by(FacilityDB.name)
        .all()
    )

    return [
        _build_facility_response(f, db, include_stats=False, organization_id=ctx.org_id)
        for f in rows
    ]


@router.post("/facilities/create", response_model=FacilityResponse)
async def create_facility(
    request: FacilityCreateRequest,
    current_user: User = Depends(require_rep_admin),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Create a new facility.

    Requires rep_admin role.
    """
    # Check if facility with same name already exists (within org)
    existing = db.query(FacilityDB).filter(
        FacilityDB.name == request.name,
        FacilityDB.organization_id == ctx.org_id,
    ).first()
    if existing:
        raise HTTPException(
            status_code=400,
            detail=f"Facility with name '{request.name}' already exists"
        )

    # Create new facility
    facility = FacilityDB(
        id=str(uuid.uuid4()),
        name=request.name,
        transfer_number=request.transfer_number,
        external_transfer_number=request.external_transfer_number,
        npi=request.npi,
        is_active=request.is_active,
        created_by=current_user.id,
        organization_id=ctx.org_id,
    )

    db.add(facility)
    db.commit()
    db.refresh(facility)

    logger.info(f"Facility '{facility.name}' created by user {current_user.id}")

    return _build_facility_response(facility, db, include_stats=False, organization_id=ctx.org_id)


@router.put("/facilities/{facility_id}", response_model=FacilityResponse)
async def update_facility(
    facility_id: str,
    request: FacilityUpdateRequest,
    current_user: User = Depends(require_rep_admin),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Update a facility.

    Requires rep_admin role.
    """
    facility = db.query(FacilityDB).filter(
        FacilityDB.id == facility_id,
        FacilityDB.organization_id == ctx.org_id,
    ).first()
    if not facility:
        raise HTTPException(status_code=404, detail="Facility not found")

    # Check for name conflict if renaming (within org)
    if request.name and request.name != facility.name:
        existing = db.query(FacilityDB).filter(
            FacilityDB.name == request.name,
            FacilityDB.id != facility_id,
            FacilityDB.organization_id == ctx.org_id,
        ).first()
        if existing:
            raise HTTPException(
                status_code=400,
                detail=f"Facility with name '{request.name}' already exists"
            )
        facility.name = request.name

    # Update other fields if provided
    if request.transfer_number is not None:
        facility.transfer_number = request.transfer_number

    if request.external_transfer_number is not None:
        facility.external_transfer_number = request.external_transfer_number

    if request.npi is not None:
        facility.npi = request.npi

    # Track whether this update is a disable transition so we can cascade
    # the rep unassignment after the facility flag is flipped.
    is_disabling = (
        request.is_active is not None
        and request.is_active is False
        and facility.is_active is True
    )

    if request.is_active is not None:
        facility.is_active = request.is_active

    db.commit()
    db.refresh(facility)

    if is_disabling:
        # Cascade: deactivate every rep assignment in BOTH tables. The dialer
        # reads from FacilityRepAssignmentDB (legacy table) via the in-memory
        # cache loaded at session start; FacilityRep is the newer canonical
        # table used by the admin UI. Both must be deactivated so:
        #   - the in-memory cache no longer routes leads from this facility
        #     to the rep on the next reload
        #   - the admin Reps modal shows the rep as unassigned
        # Soft delete via is_active=False — re-enabling a facility does NOT
        # auto-restore assignments; admin must re-assign reps explicitly.
        now = datetime.utcnow()
        rep_count_canonical = db.query(FacilityRepDB).filter(
            FacilityRepDB.facility_id == facility.id,
            FacilityRepDB.is_active == True,
        ).update(
            {FacilityRepDB.is_active: False},
            synchronize_session=False,
        )
        rep_count_legacy = db.query(FacilityRepAssignmentDB).filter(
            FacilityRepAssignmentDB.facility_name == facility.name,
            FacilityRepAssignmentDB.is_active == True,
            FacilityRepAssignmentDB.organization_id == ctx.org_id,
        ).update(
            {
                FacilityRepAssignmentDB.is_active: False,
                FacilityRepAssignmentDB.updated_at: now,
            },
            synchronize_session=False,
        )
        db.commit()
        logger.info(
            f"Facility '{facility.name}' disabled by user {current_user.id}: "
            f"unassigned {rep_count_canonical} FacilityRep rows + "
            f"{rep_count_legacy} legacy FacilityRepAssignment rows"
        )

    logger.info(f"Facility '{facility.name}' (ID: {facility_id}) updated by user {current_user.id}")

    return _build_facility_response(facility, db, include_stats=True, organization_id=ctx.org_id)


class UpdateTransferNumberRequest(BaseModel):
    transfer_number: str = Field(..., description="Transfer phone number for this facility")


class UpdateTransferNumberResponse(BaseModel):
    facility_name: str
    transfer_number: str
    leads_updated: int


@router.patch("/facilities/{facility_name}/transfer-number", response_model=UpdateTransferNumberResponse)
async def update_facility_transfer_number(
    facility_name: str,
    request: UpdateTransferNumberRequest,
    current_user: User = Depends(require_rep_admin),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Update a facility's transfer number.

    Updates the Facility table and backfills all leads so the auto-dialer
    routes calls to the correct number.

    Requires rep_admin role.
    """
    transfer_number = request.transfer_number.strip()
    if not transfer_number:
        raise HTTPException(status_code=400, detail="Transfer number cannot be empty")

    # Update or create the facility record
    facility = db.query(FacilityDB).filter(
        FacilityDB.name == facility_name,
        FacilityDB.organization_id == ctx.org_id,
    ).first()
    if facility:
        facility.transfer_number = transfer_number
    else:
        facility = FacilityDB(
            id=str(uuid.uuid4()),
            name=facility_name,
            transfer_number=transfer_number,
            is_active=True,
            organization_id=ctx.org_id,
            created_at=datetime.utcnow(),
        )
        db.add(facility)

    # Backfill all leads for this facility
    leads_query = db.query(PowerDialerLead).filter(
        PowerDialerLead.facility_name == facility_name,
        or_(
            PowerDialerLead.facility_transfer_number.is_(None),
            PowerDialerLead.facility_transfer_number != transfer_number,
        )
    )
    if ctx.org_id:
        leads_query = leads_query.filter(PowerDialerLead.organization_id == ctx.org_id)
    leads_updated = leads_query.update(
        {PowerDialerLead.facility_transfer_number: transfer_number},
        synchronize_session=False,
    )

    db.commit()

    logger.info(f"Updated transfer number for '{facility_name}' to {transfer_number}, backfilled {leads_updated} leads")

    return UpdateTransferNumberResponse(
        facility_name=facility_name,
        transfer_number=transfer_number,
        leads_updated=leads_updated,
    )


@router.post("/facilities/{facility_id}/assign-reps", response_model=FacilityAssignRepsResponse)
async def assign_reps_to_facility(
    facility_id: str,
    request: FacilityAssignRepsRequest,
    current_user: User = Depends(require_rep_admin),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Assign reps to a facility.

    Requires rep_admin role.

    This creates FacilityRep entries linking reps to the facility.
    If a rep is already assigned, they are skipped (counted in already_assigned_count).

    Also syncs to the legacy FacilityRepAssignmentDB table (in marketing_db) which is
    used by power_dialer_leads_api.py for lead filtering.
    """
    facility = db.query(FacilityDB).filter(
        FacilityDB.id == facility_id,
        FacilityDB.organization_id == ctx.org_id,
    ).first()
    if not facility:
        raise HTTPException(status_code=404, detail="Facility not found")

    assigned_count = 0
    already_assigned_count = 0
    assigned_rep_info = []  # Track (rep_id, rep_name) for legacy table sync

    for rep_id in request.rep_ids:
        # Check if user exists and has appropriate role
        user = db.query(User).filter(User.id == rep_id).first()
        if not user:
            logger.warning(f"User {rep_id} not found when assigning to facility {facility_id}")
            continue

        if user.role not in ['rep', 'rep_admin']:
            logger.warning(f"User {rep_id} has role '{user.role}', not rep or rep_admin")
            continue

        # Check if already assigned
        existing = db.query(FacilityRepDB).filter(
            FacilityRepDB.facility_id == facility_id,
            FacilityRepDB.rep_id == rep_id
        ).first()

        if existing:
            # Reactivate if was deactivated
            if not existing.is_active:
                existing.is_active = True
                existing.assigned_at = datetime.utcnow()
                existing.assigned_by = current_user.id
                assigned_count += 1
                assigned_rep_info.append((rep_id, user.full_name or user.email))
            else:
                already_assigned_count += 1
        else:
            # Create new assignment
            assignment = FacilityRepDB(
                facility_id=facility_id,
                rep_id=rep_id,
                assigned_by=current_user.id,
                is_active=True
            )
            db.add(assignment)
            assigned_count += 1
            assigned_rep_info.append((rep_id, user.full_name or user.email))

    db.commit()

    # Sync to legacy FacilityRepAssignmentDB table
    # This table is used by power_dialer_leads_api.py for lead filtering
    if assigned_rep_info:
        try:
            for rep_id, rep_name in assigned_rep_info:
                # Check if record exists
                existing_legacy = db.query(FacilityRepAssignmentDB).filter(
                    FacilityRepAssignmentDB.facility_name == facility.name,
                    FacilityRepAssignmentDB.rep_id == rep_id
                ).first()

                if existing_legacy:
                    # Reactivate if was deactivated
                    existing_legacy.is_active = True
                    existing_legacy.rep_name = rep_name
                    existing_legacy.updated_at = datetime.utcnow()
                else:
                    # Create new assignment
                    legacy_assignment = FacilityRepAssignmentDB(
                        facility_name=facility.name,
                        rep_id=rep_id,
                        rep_name=rep_name,
                        is_active=True,
                        organization_id=ctx.org_id,
                    )
                    db.add(legacy_assignment)

            db.commit()
            logger.info(f"Synced {len(assigned_rep_info)} rep assignments to legacy FacilityRepAssignmentDB")
        except Exception as e:
            logger.error(f"Failed to sync to legacy FacilityRepAssignmentDB: {e}")
            # Don't fail the request - the primary FacilityRep table was updated successfully

    logger.info(
        f"Assigned {assigned_count} reps to facility '{facility.name}' "
        f"({already_assigned_count} already assigned) by user {current_user.id}"
    )

    return FacilityAssignRepsResponse(
        facility_id=facility_id,
        facility_name=facility.name,
        assigned_count=assigned_count,
        already_assigned_count=already_assigned_count,
        rep_ids=request.rep_ids
    )


@router.get("/facilities/{facility_id}/reps", response_model=List[FacilityRepInfo])
async def get_facility_reps(
    facility_id: str,
    current_user: User = Depends(require_rep_admin),
    db: Session = Depends(get_db),
    include_inactive: bool = False,
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get all reps assigned to a facility.

    Requires rep_admin role.
    """
    facility = db.query(FacilityDB).filter(
        FacilityDB.id == facility_id,
        FacilityDB.organization_id == ctx.org_id,
    ).first()
    if not facility:
        raise HTTPException(status_code=404, detail="Facility not found")

    reps = []
    for assignment in facility.rep_assignments:
        if not include_inactive and not assignment.is_active:
            continue

        user = db.query(User).filter(User.id == assignment.rep_id).first()
        reps.append(FacilityRepInfo(
            rep_id=assignment.rep_id,
            rep_name=user.full_name if user else None,
            rep_email=user.email if user else None,
            assigned_at=assignment.assigned_at,
            assigned_by=assignment.assigned_by,
            is_active=assignment.is_active
        ))

    return reps


@router.delete("/facilities/{facility_id}/reps/{rep_id}", response_model=FacilityRemoveRepResponse)
async def remove_rep_from_facility(
    facility_id: str,
    rep_id: int,
    current_user: User = Depends(require_rep_admin),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Remove a rep from a facility.

    Requires rep_admin role.

    This soft-deletes the assignment by setting is_active=False.

    Also syncs to the legacy FacilityRepAssignmentDB table (in marketing_db) which is
    used by power_dialer_leads_api.py for lead filtering.
    """
    facility = db.query(FacilityDB).filter(
        FacilityDB.id == facility_id,
        FacilityDB.organization_id == ctx.org_id,
    ).first()
    if not facility:
        raise HTTPException(status_code=404, detail="Facility not found")

    assignment = db.query(FacilityRepDB).filter(
        FacilityRepDB.facility_id == facility_id,
        FacilityRepDB.rep_id == rep_id
    ).first()

    if not assignment:
        raise HTTPException(
            status_code=404,
            detail=f"Rep {rep_id} is not assigned to this facility"
        )

    if not assignment.is_active:
        return FacilityRemoveRepResponse(
            facility_id=facility_id,
            rep_id=rep_id,
            success=True,
            message="Rep was already removed from this facility"
        )

    # Soft delete - set is_active to False
    assignment.is_active = False
    db.commit()

    # Sync to legacy FacilityRepAssignmentDB table
    # This table is used by power_dialer_leads_api.py for lead filtering
    try:
        existing_legacy = db.query(FacilityRepAssignmentDB).filter(
            FacilityRepAssignmentDB.facility_name == facility.name,
            FacilityRepAssignmentDB.rep_id == rep_id
        ).first()

        if existing_legacy:
            existing_legacy.is_active = False
            existing_legacy.updated_at = datetime.utcnow()
            db.commit()
            logger.info(f"Deactivated rep {rep_id} in legacy FacilityRepAssignmentDB for facility '{facility.name}'")
    except Exception as e:
        logger.error(f"Failed to sync removal to legacy FacilityRepAssignmentDB: {e}")
        # Don't fail the request - the primary FacilityRep table was updated successfully

    logger.info(
        f"Removed rep {rep_id} from facility '{facility.name}' "
        f"(ID: {facility_id}) by user {current_user.id}"
    )

    return FacilityRemoveRepResponse(
        facility_id=facility_id,
        rep_id=rep_id,
        success=True,
        message=f"Rep successfully removed from facility '{facility.name}'"
    )
