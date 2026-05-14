"""
Auto-Dialer Admin endpoints for rep management and lead assignment.

Provides admin dashboard functionality for:
- Viewing all rep session statuses
- Assigning and unassigning leads to reps
- Getting lead summaries by facility and rep
- Rep analytics history
"""

import logging
from datetime import date, datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Depends, Query, Request
from sqlalchemy.orm import Session
from sqlalchemy import func, case

from app.db.session import get_db
from app.models.sqlalchemy_models import (
    User,
    OrganizationMember,
    PowerDialerLead,
    RepDialerSessionDB,
    DialerCallAttemptDB,
    RepDailyStatsDB,
)
from app.models.auto_dialer_schemas import (
    AdminDashboardResponse,
    RepSessionStatus,
    CallDurationStats,
    LeadAssignmentRequest,
    LeadAssignmentResponse,
    UnassignLeadsRequest,
    UnassignLeadsResponse,
    FacilityLeadSummary,
    RepHistoryResponse,
    RepDailyStatEntry,
    RepWeeklyAverage,
)
from app.core.security import get_current_user
from app.services.auto_dialer_service import RepDialerSessionManager
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.services.audit_service import log_audit, get_client_ip, ACTION_UPDATE

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Auto-Dialer - Admin"])


# =============================================================================
# Authorization Dependencies
# =============================================================================

async def require_rep_admin(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    """
    Dependency to require `dialer.admin` authority over dialer admin tooling.

    Capability-first: SaaS-tenant managers/admins resolve via their
    org-membership role. The Clarion-internal `User.role` legacy axis
    remains for staff accounts that don't have an org membership
    (standalone Auto-Dialer rep_admin / admin users).

    Authorized callers can:
    - View all reps' session status
    - Assign leads to reps
    - Control other reps' dialers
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
        detail="Rep admin or admin access required"
    )


# =============================================================================
# Admin Dashboard & Lead Assignment (Per-Rep Sessions)
# =============================================================================

@router.get("/admin/reps/status", response_model=AdminDashboardResponse)
async def get_all_reps_status(
    current_user: User = Depends(require_rep_admin),
    db: Session = Depends(get_db),
    mkt_db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get status of all rep dialer sessions for admin dashboard.

    Returns:
    - List of all reps with their session status, profile data, and analytics
    - Whether they're logged in, dialer active, available, on call
    - Lead breakdowns, call metrics, performance rates
    - Total active calls across all reps
    """
    # Get all rep users from app database (users linked via org membership)
    org_user_ids = db.query(OrganizationMember.user_id).filter(
        OrganizationMember.organization_id == ctx.org_id,
        OrganizationMember.status == 'active',
    )
    reps = db.query(User).filter(
        User.role.in_(['rep', 'rep_admin']),
        User.is_active == True,
        User.id.in_(org_user_ids),
    ).all()
    rep_ids = [r.id for r in reps]

    # Get session manager for live status
    manager = await RepDialerSessionManager.get_instance()
    live_sessions = {s['rep_id']: s for s in manager.get_all_sessions_status()}

    # Get persisted sessions from marketing database
    persisted_sessions = mkt_db.query(RepDialerSessionDB).filter(
        RepDialerSessionDB.organization_id == ctx.org_id,
    ).all()
    persisted_map = {s.rep_id: s for s in persisted_sessions}

    # Batch query: Lead status breakdown per rep
    lead_status_rows = (
        mkt_db.query(
            PowerDialerLead.assigned_rep_id,
            PowerDialerLead.dialer_status,
            func.count(PowerDialerLead.id),
        )
        .filter(
            PowerDialerLead.assigned_rep_id.in_(rep_ids),
            PowerDialerLead.organization_id == ctx.org_id,
        )
        .group_by(PowerDialerLead.assigned_rep_id, PowerDialerLead.dialer_status)
        .all()
    )
    lead_status_map = {}
    for rep_id, status_val, count in lead_status_rows:
        lead_status_map.setdefault(rep_id, {})[status_val or 'unknown'] = count

    # Batch query: Lead outcome breakdown per rep
    lead_outcome_rows = (
        mkt_db.query(
            PowerDialerLead.assigned_rep_id,
            PowerDialerLead.last_outcome,
            func.count(PowerDialerLead.id),
        )
        .filter(
            PowerDialerLead.assigned_rep_id.in_(rep_ids),
            PowerDialerLead.last_outcome != None,
            PowerDialerLead.organization_id == ctx.org_id,
        )
        .group_by(PowerDialerLead.assigned_rep_id, PowerDialerLead.last_outcome)
        .all()
    )
    lead_outcome_map = {}
    for rep_id, outcome_val, count in lead_outcome_rows:
        lead_outcome_map.setdefault(rep_id, {})[outcome_val or 'unknown'] = count

    # Batch query: Today's call attempts for duration stats per rep
    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    call_stats_rows = (
        mkt_db.query(
            DialerCallAttemptDB.rep_id,
            func.count(DialerCallAttemptDB.id).label('total'),
            func.avg(DialerCallAttemptDB.total_duration).label('avg_dur'),
            func.min(DialerCallAttemptDB.total_duration).label('min_dur'),
            func.max(DialerCallAttemptDB.total_duration).label('max_dur'),
            func.avg(DialerCallAttemptDB.ring_time).label('avg_ring'),
            func.avg(DialerCallAttemptDB.wait_time).label('avg_wait'),
            func.avg(DialerCallAttemptDB.talk_time).label('avg_talk'),
        )
        .filter(
            DialerCallAttemptDB.rep_id.in_(rep_ids),
            DialerCallAttemptDB.started_at >= today_start,
            DialerCallAttemptDB.status == 'completed',
            DialerCallAttemptDB.organization_id == ctx.org_id,
        )
        .group_by(DialerCallAttemptDB.rep_id)
        .all()
    )
    call_stats_map = {}
    for row in call_stats_rows:
        call_stats_map[row.rep_id] = {
            'avg': int(row.avg_dur or 0),
            'min': int(row.min_dur or 0),
            'max': int(row.max_dur or 0),
            'avg_ring_time': int(row.avg_ring or 0) if row.avg_ring else None,
            'avg_wait_time': int(row.avg_wait or 0) if row.avg_wait else None,
            'avg_talk_time': int(row.avg_talk or 0) if row.avg_talk else None,
        }

    # Batch query: Today's call status breakdown per rep
    call_outcome_rows = (
        mkt_db.query(
            DialerCallAttemptDB.rep_id,
            DialerCallAttemptDB.outcome,
            func.count(DialerCallAttemptDB.id),
        )
        .filter(
            DialerCallAttemptDB.rep_id.in_(rep_ids),
            DialerCallAttemptDB.started_at >= today_start,
            DialerCallAttemptDB.outcome != None,
            DialerCallAttemptDB.organization_id == ctx.org_id,
        )
        .group_by(DialerCallAttemptDB.rep_id, DialerCallAttemptDB.outcome)
        .all()
    )
    call_outcome_map = {}
    for rep_id, outcome_val, count in call_outcome_rows:
        call_outcome_map.setdefault(rep_id, {})[outcome_val or 'unknown'] = count

    # Batch query: Facility names per rep (from assigned leads)
    facility_rows = (
        mkt_db.query(
            PowerDialerLead.assigned_rep_id,
            func.array_agg(func.distinct(PowerDialerLead.facility_name)),
        )
        .filter(
            PowerDialerLead.assigned_rep_id.in_(rep_ids),
            PowerDialerLead.facility_name != None,
            PowerDialerLead.organization_id == ctx.org_id,
        )
        .group_by(PowerDialerLead.assigned_rep_id)
        .all()
    )
    facility_map = {rep_id: [f for f in facilities if f] for rep_id, facilities in facility_rows}

    # Batch query: Queue depth per rep (pending/retry_scheduled leads)
    queue_rows = (
        mkt_db.query(
            PowerDialerLead.assigned_rep_id,
            func.count(PowerDialerLead.id),
        )
        .filter(
            PowerDialerLead.assigned_rep_id.in_(rep_ids),
            PowerDialerLead.dialer_status.in_(['pending', 'new', 'retry_scheduled']),
            PowerDialerLead.organization_id == ctx.org_id,
        )
        .group_by(PowerDialerLead.assigned_rep_id)
        .all()
    )
    queue_map = {rep_id: count for rep_id, count in queue_rows}

    rep_statuses = []
    total_active = 0
    total_completed = 0
    total_online = 0
    total_dialing = 0

    for rep in reps:
        live = live_sessions.get(rep.id)
        persisted = persisted_map.get(rep.id)

        # Determine base session data
        if live:
            completed = live.get('completed_today', 0)
            transferred = live.get('transferred_today', 0)
            no_answers = live.get('no_answers_today', 0)
            dialer_status = live.get('status', 'stopped')
            is_available = live.get('is_available', False)
            act_calls = live.get('active_calls', 0)
            started_at = live.get('started_at')
            paused_at = live.get('paused_at')
            last_call_at = live.get('last_call_at')
            transfer_phone = live.get('transfer_phone')
            selected_age_group = live.get('selected_age_group', 'all')
            is_logged_in = True
            dialer_active = dialer_status in ('running', 'paused')
            total_active += act_calls
        elif persisted:
            completed = persisted.completed_today
            transferred = persisted.transferred_today
            no_answers = persisted.no_answers_today
            dialer_status = persisted.status
            is_available = persisted.is_available
            act_calls = persisted.active_calls
            started_at = persisted.started_at.isoformat() if persisted.started_at else None
            paused_at = persisted.paused_at.isoformat() if persisted.paused_at else None
            last_call_at = persisted.last_call_at.isoformat() if persisted.last_call_at else None
            transfer_phone = persisted.transfer_phone
            selected_age_group = persisted.selected_age_group
            is_logged_in = False
            dialer_active = False
        else:
            completed = 0
            transferred = 0
            no_answers = 0
            dialer_status = 'stopped'
            is_available = False
            act_calls = 0
            started_at = None
            paused_at = None
            last_call_at = None
            transfer_phone = None
            selected_age_group = None
            is_logged_in = False
            dialer_active = False

        total_completed += completed

        if is_logged_in:
            total_online += 1
        if dialer_active:
            total_dialing += 1

        # Calculate performance rates
        total_calls = completed + no_answers
        answer_rate = (completed / total_calls * 100) if total_calls > 0 else 0.0
        transfer_rate = (transferred / completed * 100) if completed > 0 else 0.0

        # Build duration stats
        dur_data = call_stats_map.get(rep.id)
        duration_stats = CallDurationStats(**dur_data) if dur_data else None

        status = RepSessionStatus(
            rep_id=rep.id,
            rep_name=rep.full_name or rep.email,
            is_logged_in=is_logged_in,
            dialer_active=dialer_active,
            dialer_status=dialer_status,
            is_available=is_available,
            active_calls=act_calls,
            # Direct stats fields (frontend uses these)
            completed_today=completed,
            transferred_today=transferred,
            no_answers_today=no_answers,
            stats_today={
                'completed': completed,
                'transferred': transferred,
                'no_answers': no_answers,
            },
            # Session metadata
            started_at=started_at,
            paused_at=paused_at,
            last_call_at=last_call_at,
            transfer_phone=transfer_phone,
            selected_age_group=selected_age_group,
            created_at=persisted.created_at if persisted else None,
            updated_at=persisted.updated_at if persisted else None,
            ctm_queue_number=persisted.ctm_queue_number if persisted else None,
            # Rep profile data
            email=rep.email,
            facilities=facility_map.get(rep.id, []),
            last_login=getattr(rep, 'last_login', None),
            # Lead metrics
            lead_status_breakdown=lead_status_map.get(rep.id, {}),
            lead_outcome_breakdown=lead_outcome_map.get(rep.id, {}),
            # Call metrics
            call_status_breakdown=call_outcome_map.get(rep.id, {}),
            call_duration_stats=duration_stats,
            # Calculated metrics
            answer_rate=round(answer_rate, 1),
            transfer_success_rate=round(transfer_rate, 1),
            queue_depth=queue_map.get(rep.id, 0),
        )

        rep_statuses.append(status)

    return AdminDashboardResponse(
        reps=rep_statuses,
        total_active_calls=total_active,
        total_completed_today=total_completed,
        total_reps_online=total_online,
        total_reps_dialing=total_dialing,
    )


@router.get("/admin/reps/{rep_id}/history", response_model=RepHistoryResponse)
async def get_rep_history(
    rep_id: int,
    days: int = Query(default=14, ge=1, le=90),
    current_user: User = Depends(require_rep_admin),
    mkt_db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get historical analytics for a rep over a date range.

    Returns daily stats, this week average, and last week average
    for charting in the rep detail History tab.
    """
    today = date.today()
    start_date = today - timedelta(days=days)

    # Query daily stats from pre-aggregated table
    stats = (
        mkt_db.query(RepDailyStatsDB)
        .filter(
            RepDailyStatsDB.rep_id == rep_id,
            RepDailyStatsDB.stat_date >= start_date,
            RepDailyStatsDB.stat_date <= today,
            RepDailyStatsDB.organization_id == ctx.org_id,
        )
        .order_by(RepDailyStatsDB.stat_date.asc())
        .all()
    )

    # Build daily entries
    daily_stats = []
    for s in stats:
        total = s.total_calls or 0
        answered = s.calls_answered or 0
        transferred = s.calls_transferred or 0

        answer_rate = (answered / total * 100) if total > 0 else 0.0
        transfer_rate = (transferred / total * 100) if total > 0 else 0.0

        # Calculate averages from totals
        avg_ring = round(s.total_ring_time / total, 1) if total > 0 and s.total_ring_time else None
        avg_wait = round(s.total_wait_time / total, 1) if total > 0 and s.total_wait_time else None
        avg_talk = round(s.total_talk_time / answered, 1) if answered > 0 and s.total_talk_time else None

        daily_stats.append(RepDailyStatEntry(
            date=s.stat_date.isoformat(),
            total_calls=total,
            calls_answered=answered,
            calls_transferred=transferred,
            no_answers=s.no_answers or 0,
            busy_signals=s.busy_signals or 0,
            voicemails=s.voicemails or 0,
            screening_detected=s.screening_detected or 0,
            answer_rate=round(answer_rate, 1),
            transfer_rate=round(transfer_rate, 1),
            avg_ring_time=avg_ring,
            avg_wait_time=avg_wait,
            avg_talk_time=avg_talk,
        ))

    # Calculate weekly averages
    this_week_start = today - timedelta(days=today.weekday())  # Monday
    last_week_start = this_week_start - timedelta(days=7)

    def calc_weekly_avg(entries: list) -> RepWeeklyAverage:
        if not entries:
            return RepWeeklyAverage()
        total_calls = sum(e.total_calls for e in entries)
        total_answered = sum(e.calls_answered for e in entries)
        ring_times = [e.avg_ring_time for e in entries if e.avg_ring_time is not None]
        wait_times = [e.avg_wait_time for e in entries if e.avg_wait_time is not None]
        talk_times = [e.avg_talk_time for e in entries if e.avg_talk_time is not None]

        return RepWeeklyAverage(
            avg_ring_time=round(sum(ring_times) / len(ring_times), 1) if ring_times else 0.0,
            avg_wait_time=round(sum(wait_times) / len(wait_times), 1) if wait_times else 0.0,
            avg_talk_time=round(sum(talk_times) / len(talk_times), 1) if talk_times else 0.0,
            answer_rate=round(total_answered / total_calls * 100, 1) if total_calls > 0 else 0.0,
            transfer_rate=round(
                sum(e.calls_transferred for e in entries) / total_calls * 100, 1
            ) if total_calls > 0 else 0.0,
            total_calls=total_calls,
        )

    this_week_entries = [
        e for e in daily_stats
        if date.fromisoformat(e.date) >= this_week_start
    ]
    last_week_entries = [
        e for e in daily_stats
        if last_week_start <= date.fromisoformat(e.date) < this_week_start
    ]

    return RepHistoryResponse(
        rep_id=rep_id,
        date_range={
            'start': start_date.isoformat(),
            'end': today.isoformat(),
        },
        daily_stats=daily_stats,
        this_week_average=calc_weekly_avg(this_week_entries),
        last_week_average=calc_weekly_avg(last_week_entries),
    )


@router.post("/admin/leads/assign", response_model=LeadAssignmentResponse)
async def assign_leads_to_rep(
    request: LeadAssignmentRequest,
    http_request: Request,
    current_user: User = Depends(require_rep_admin),
    mkt_db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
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
    query = mkt_db.query(PowerDialerLead).filter(
        PowerDialerLead.organization_id == ctx.org_id,
    )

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

    log_audit(mkt_db, ctx.org_id, current_user.id, ACTION_UPDATE, "PowerDialerLead",
              ip_address=get_client_ip(http_request),
              changes={"action": "assign", "rep_id": request.rep_id,
                       "assigned_count": assigned_count, "skipped_count": skipped_count})
    mkt_db.commit()

    logger.info(f"Admin user_id={current_user.id} assigned {assigned_count} leads to rep {request.rep_id}")

    return LeadAssignmentResponse(
        assigned_count=assigned_count,
        skipped_count=skipped_count,
    )


@router.post("/admin/leads/unassign", response_model=UnassignLeadsResponse)
async def unassign_leads(
    request: UnassignLeadsRequest,
    http_request: Request,
    current_user: User = Depends(require_rep_admin),
    mkt_db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Unassign leads (set assigned_rep_id to NULL).

    Can unassign:
    - Individual leads by ID list
    - All leads from a facility
    - All leads assigned to a specific rep
    """
    query = mkt_db.query(PowerDialerLead).filter(
        PowerDialerLead.organization_id == ctx.org_id,
    )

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

    log_audit(mkt_db, ctx.org_id, current_user.id, ACTION_UPDATE, "PowerDialerLead",
              ip_address=get_client_ip(http_request),
              changes={"action": "unassign", "unassigned_count": unassigned_count,
                       "facility_name": request.facility_name, "rep_id": request.rep_id})
    mkt_db.commit()

    logger.info(f"Admin user_id={current_user.id} unassigned {unassigned_count} leads")

    return UnassignLeadsResponse(unassigned_count=unassigned_count)


@router.get("/admin/leads/unassigned", response_model=List[FacilityLeadSummary])
async def get_unassigned_leads_summary(
    current_user: User = Depends(require_rep_admin),
    mkt_db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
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
        PowerDialerLead.organization_id == ctx.org_id,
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
    mkt_db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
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
        PowerDialerLead.organization_id == ctx.org_id,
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
