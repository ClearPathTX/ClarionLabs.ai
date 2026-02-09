"""
Auto-Dialer Admin endpoints for rep management and lead assignment.

Provides admin dashboard functionality for:
- Viewing all rep session statuses
- Assigning and unassigning leads to reps
- Getting lead summaries by facility and rep
"""

import logging
from typing import List

from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.db.session import get_app_db, get_marketing_db
from app.models.sqlalchemy_models import User, PowerDialerLead, RepDialerSessionDB
from app.models.auto_dialer_schemas import (
    AdminDashboardResponse,
    RepSessionStatus,
    LeadAssignmentRequest,
    LeadAssignmentResponse,
    UnassignLeadsRequest,
    UnassignLeadsResponse,
    FacilityLeadSummary,
)
from app.core.security import get_current_user
from app.services.auto_dialer_service import RepDialerSessionManager

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Auto-Dialer - Admin"])


# =============================================================================
# Authorization Dependencies
# =============================================================================

async def require_rep_admin(current_user: User = Depends(get_current_user)) -> User:
    """
    Dependency to require rep_admin role.

    Rep admins can:
    - View all reps' session status
    - Assign leads to reps
    - Control other reps' dialers
    """
    if current_user.role not in ('rep_admin', 'admin'):
        raise HTTPException(
            status_code=403,
            detail="Rep admin or admin access required"
        )
    return current_user


# =============================================================================
# Admin Dashboard & Lead Assignment (Per-Rep Sessions)
# =============================================================================

@router.get("/admin/reps/status", response_model=AdminDashboardResponse)
async def get_all_reps_status(
    current_user: User = Depends(require_rep_admin),
    db: Session = Depends(get_app_db),
    mkt_db: Session = Depends(get_marketing_db),
):
    """
    Get status of all rep dialer sessions for admin dashboard.

    Returns:
    - List of all reps with their session status
    - Whether they're logged in, dialer active, available, on call
    - Total active calls across all reps
    """
    # Get all rep users from app database
    reps = db.query(User).filter(
        User.role.in_(['rep', 'rep_admin']),
        User.is_active == True
    ).all()

    # Get session manager for live status
    manager = await RepDialerSessionManager.get_instance()
    live_sessions = {s['rep_id']: s for s in manager.get_all_sessions_status()}

    # Get persisted sessions from marketing database
    persisted_sessions = mkt_db.query(RepDialerSessionDB).all()
    persisted_map = {s.rep_id: s for s in persisted_sessions}

    rep_statuses = []
    total_active = 0

    for rep in reps:
        # Check live session first, then persisted
        live = live_sessions.get(rep.id)
        persisted = persisted_map.get(rep.id)

        if live:
            status = RepSessionStatus(
                rep_id=rep.id,
                rep_name=rep.full_name or rep.email,
                dialer_status=live.get('status', 'stopped'),
                is_available=live.get('is_available', False),
                active_calls=live.get('active_calls', 0),
                completed_today=live.get('completed_today', 0),
                transferred_today=live.get('transferred_today', 0),
                no_answers_today=live.get('no_answers_today', 0),
            )
            total_active += live.get('active_calls', 0)
        elif persisted:
            status = RepSessionStatus(
                rep_id=rep.id,
                rep_name=rep.full_name or rep.email,
                dialer_status=persisted.status,
                is_available=persisted.is_available,
                active_calls=persisted.active_calls,
                completed_today=persisted.completed_today,
                transferred_today=persisted.transferred_today,
                no_answers_today=persisted.no_answers_today,
            )
        else:
            # No session exists yet for this rep
            status = RepSessionStatus(
                rep_id=rep.id,
                rep_name=rep.full_name or rep.email,
                dialer_status='stopped',
                is_available=False,
                active_calls=0,
            )

        rep_statuses.append(status)

    return AdminDashboardResponse(
        reps=rep_statuses,
        total_active_calls=total_active,
    )


@router.post("/admin/leads/assign", response_model=LeadAssignmentResponse)
async def assign_leads_to_rep(
    request: LeadAssignmentRequest,
    current_user: User = Depends(require_rep_admin),
    mkt_db: Session = Depends(get_marketing_db),
):
    """
    Assign leads to a specific rep.

    Can assign:
    - Individual leads by ID list
    - All leads from a facility (by facility_name)

    Options:
    - overwrite_existing=False: Only assign unassigned leads (default)
    - overwrite_existing=True: Reassign even if already assigned to another rep
    """
    query = mkt_db.query(PowerDialerLead)

    if request.lead_ids:
        # Individual lead assignment
        query = query.filter(PowerDialerLead.id.in_(request.lead_ids))
    elif request.facility_name:
        # Bulk facility assignment
        query = query.filter(PowerDialerLead.facility_name == request.facility_name)
    else:
        raise HTTPException(
            status_code=400,
            detail="Must provide either lead_ids or facility_name"
        )

    # Filter by assignment status if not overwriting
    if not request.overwrite_existing:
        query = query.filter(PowerDialerLead.assigned_rep_id == None)

    # Update leads
    leads = query.all()
    assigned_count = 0
    skipped_count = 0

    for lead in leads:
        if lead.assigned_rep_id is not None and not request.overwrite_existing:
            skipped_count += 1
        else:
            lead.assigned_rep_id = request.rep_id
            assigned_count += 1

    mkt_db.commit()

    logger.info(f"Admin {current_user.email} assigned {assigned_count} leads to rep {request.rep_id}")

    return LeadAssignmentResponse(
        assigned_count=assigned_count,
        skipped_count=skipped_count,
    )


@router.post("/admin/leads/unassign", response_model=UnassignLeadsResponse)
async def unassign_leads(
    request: UnassignLeadsRequest,
    current_user: User = Depends(require_rep_admin),
    mkt_db: Session = Depends(get_marketing_db),
):
    """
    Unassign leads (set assigned_rep_id to NULL).

    Can unassign:
    - Individual leads by ID list
    - All leads from a facility
    - All leads assigned to a specific rep
    """
    query = mkt_db.query(PowerDialerLead)

    if request.lead_ids:
        query = query.filter(PowerDialerLead.id.in_(request.lead_ids))
    elif request.facility_name:
        query = query.filter(PowerDialerLead.facility_name == request.facility_name)
    elif request.rep_id:
        query = query.filter(PowerDialerLead.assigned_rep_id == request.rep_id)
    else:
        raise HTTPException(
            status_code=400,
            detail="Must provide lead_ids, facility_name, or rep_id"
        )

    # Only update assigned leads
    query = query.filter(PowerDialerLead.assigned_rep_id != None)

    leads = query.all()
    unassigned_count = len(leads)

    for lead in leads:
        lead.assigned_rep_id = None

    mkt_db.commit()

    logger.info(f"Admin {current_user.email} unassigned {unassigned_count} leads")

    return UnassignLeadsResponse(unassigned_count=unassigned_count)


@router.get("/admin/leads/unassigned", response_model=List[FacilityLeadSummary])
async def get_unassigned_leads_summary(
    current_user: User = Depends(require_rep_admin),
    mkt_db: Session = Depends(get_marketing_db),
):
    """
    Get summary of unassigned leads by facility.

    Returns count of unassigned leads per facility for assignment UI.
    """
    # Group unassigned leads by facility
    results = mkt_db.query(
        PowerDialerLead.facility_name,
        func.count(PowerDialerLead.id).label('count')
    ).filter(
        PowerDialerLead.assigned_rep_id == None,
        PowerDialerLead.dialer_status.in_(['pending', 'retry_scheduled']),
    ).group_by(
        PowerDialerLead.facility_name
    ).all()

    return [
        FacilityLeadSummary(
            facility_name=row.facility_name or "Unknown",
            unassigned_count=row.count,
        )
        for row in results
    ]


@router.get("/admin/leads/by-rep/{rep_id}", response_model=List[FacilityLeadSummary])
async def get_rep_lead_summary(
    rep_id: int,
    current_user: User = Depends(require_rep_admin),
    mkt_db: Session = Depends(get_marketing_db),
):
    """
    Get summary of leads assigned to a specific rep, grouped by facility.
    """
    results = mkt_db.query(
        PowerDialerLead.facility_name,
        func.count(PowerDialerLead.id).label('count')
    ).filter(
        PowerDialerLead.assigned_rep_id == rep_id,
        PowerDialerLead.dialer_status.in_(['pending', 'retry_scheduled']),
    ).group_by(
        PowerDialerLead.facility_name
    ).all()

    return [
        FacilityLeadSummary(
            facility_name=row.facility_name or "Unknown",
            unassigned_count=row.count,  # Reusing field for count
        )
        for row in results
    ]
