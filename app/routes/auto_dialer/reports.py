"""
Auto-Dialer Admin Reports — comprehensive analytics endpoints.

Uses dialer_call_attempts as the primary data source (always populated).
rep_daily_stats is used only when it has data for the requested range.
"""

from datetime import date, datetime, timedelta
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import Date, Integer, String, cast, extract, func, case
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    DialerCallAttemptDB,
    PowerDialerLead,
    RepDailyStatsDB,
    User,
)

from .admin import require_rep_admin

router = APIRouter(tags=["Auto-Dialer - Reports"])

DCA = DialerCallAttemptDB  # Alias for brevity


# =============================================================================
# Pydantic Response Schemas
# =============================================================================

class ReportSummaryResponse(BaseModel):
    total_calls: int = 0
    calls_answered: int = 0
    calls_transferred: int = 0
    calls_completed: int = 0
    truly_connected_calls: int = 0
    dead_air_calls: int = 0
    no_answers: int = 0
    busy_signals: int = 0
    voicemails: int = 0
    screening_detected: int = 0
    failed_calls: int = 0
    outcome_null: int = 0
    answer_rate: float = 0.0
    true_connection_rate: float = 0.0
    transfer_rate: float = 0.0
    completion_rate: float = 0.0
    avg_talk_time: float = 0.0
    avg_ring_time: float = 0.0
    avg_wait_time: float = 0.0
    total_talk_time: int = 0
    total_session_time: int = 0
    total_available_time: int = 0
    total_paused_time: int = 0
    utilization_rate: float = 0.0
    calls_per_rep_per_day: float = 0.0
    unique_leads_called: int = 0
    leads_claimed: int = 0
    leads_claimed_rate: float = 0.0
    active_reps: int = 0
    total_logins: int = 0
    days_in_range: int = 0
    start_date: str = ""
    end_date: str = ""


class DailyTrendEntry(BaseModel):
    date: str
    total_calls: int = 0
    connected: int = 0
    dead_air: int = 0
    no_answers: int = 0
    voicemails: int = 0
    screening: int = 0
    busy: int = 0
    transfers: int = 0
    avg_talk_time: float = 0.0
    active_reps: int = 0


class RepLeaderboardEntry(BaseModel):
    rep_id: int
    rep_name: str
    total_calls: int = 0
    connected_calls: int = 0
    dead_air_calls: int = 0
    transfers: int = 0
    no_answers: int = 0
    voicemails: int = 0
    screening: int = 0
    busy: int = 0
    failed: int = 0
    answer_rate: float = 0.0
    true_connection_rate: float = 0.0
    transfer_rate: float = 0.0
    avg_talk_time: float = 0.0
    avg_ring_time: float = 0.0
    total_session_time: int = 0
    utilization_rate: float = 0.0
    unique_leads: int = 0
    leads_claimed: int = 0
    claim_rate: float = 0.0
    calls_per_day: float = 0.0
    days_active: int = 0


class FacilityBreakdownEntry(BaseModel):
    facility_name: str
    total_calls: int = 0
    transfers: int = 0
    transfer_rate: float = 0.0
    total_leads: int = 0
    claimed_leads: int = 0
    claim_rate: float = 0.0
    new_leads: int = 0


class HourlyHeatmapEntry(BaseModel):
    hour: int
    total_calls: int = 0
    connected_calls: int = 0
    dead_air_calls: int = 0
    connection_rate: float = 0.0


class LeadFunnelResponse(BaseModel):
    total_leads: int = 0
    contacted: int = 0
    connected: int = 0
    claimed: int = 0
    claimed_in_range: int = 0
    exhausted: int = 0
    avg_attempts_to_claim: float = 0.0
    status_breakdown: Dict[str, int] = {}


class OutcomeDistributionEntry(BaseModel):
    outcome: str
    count: int = 0
    percentage: float = 0.0


class OutcomeDistributionResponse(BaseModel):
    total_calls: int = 0
    truly_connected: int = 0
    dead_air: int = 0
    outcomes: List[OutcomeDistributionEntry] = []


class StateBreakdownEntry(BaseModel):
    state: str
    total_calls: int = 0
    connected: int = 0
    dead_air: int = 0
    connection_rate: float = 0.0


# =============================================================================
# Helpers
# =============================================================================

# Outcomes that indicate the call was picked up (for dead air detection)
ANSWERED_OUTCOMES = ('transferred', 'completed', 'answered', 'external_transfer')
# Minimum talk_time in seconds to count as a real connection (not dead air)
MIN_TALK_SECONDS = 5


def _parse_dates(start_date: Optional[str], end_date: Optional[str]) -> tuple[date, date]:
    today = date.today()
    if end_date:
        d_end = datetime.strptime(end_date, "%Y-%m-%d").date()
    else:
        d_end = today
    if start_date:
        d_start = datetime.strptime(start_date, "%Y-%m-%d").date()
    else:
        d_start = d_end
    return d_start, d_end


def _dt_range(d_start: date, d_end: date):
    """Return datetime range for filtering started_at."""
    return (
        datetime.combine(d_start, datetime.min.time()),
        datetime.combine(d_end + timedelta(days=1), datetime.min.time()),
    )


def _safe_rate(numerator: int, denominator: int) -> float:
    if denominator == 0:
        return 0.0
    return round((numerator / denominator) * 100, 1)


def _safe_avg(total, count) -> float:
    if not count:
        return 0.0
    return round(float(total) / float(count), 1)


def _base_filter(db: Session, org_id: str, d_start: date, d_end: date):
    """Base query filter for dialer_call_attempts in date range."""
    start_dt, end_dt = _dt_range(d_start, d_end)
    return (
        DCA.organization_id == org_id,
        DCA.started_at >= start_dt,
        DCA.started_at < end_dt,
    )


def _is_dead_air_case():
    """SQLAlchemy case expression: 1 if dead air, else 0."""
    return case(
        (DCA.outcome == 'screening_detected', 1),
        (
            DCA.outcome.in_(ANSWERED_OUTCOMES) &
            ((DCA.talk_time == None) | (DCA.talk_time < MIN_TALK_SECONDS)),
            1,
        ),
        else_=0,
    )


def _is_connected_case():
    """SQLAlchemy case expression: 1 if truly connected (not dead air), else 0."""
    return case(
        (
            DCA.outcome.in_(ANSWERED_OUTCOMES) &
            (DCA.talk_time != None) &
            (DCA.talk_time >= MIN_TALK_SECONDS),
            1,
        ),
        else_=0,
    )


# =============================================================================
# Endpoints — all query dialer_call_attempts directly
# =============================================================================

@router.get("/admin/reports/summary", response_model=ReportSummaryResponse)
async def get_report_summary(
    start_date: Optional[str] = Query(None, description="Start date YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="End date YYYY-MM-DD"),
    current_user: User = Depends(require_rep_admin),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Top-level KPI summary for the date range."""
    d_start, d_end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    filters = _base_filter(db, org_id, d_start, d_end)

    row = db.query(
        func.count(DCA.id).label('total_calls'),
        func.sum(case((DCA.outcome.in_(ANSWERED_OUTCOMES), 1), else_=0)).label('calls_answered'),
        func.sum(case((DCA.outcome.in_(('transferred', 'external_transfer')), 1), else_=0)).label('calls_transferred'),
        func.sum(case((DCA.outcome == 'completed', 1), else_=0)).label('calls_completed'),
        func.sum(_is_connected_case()).label('truly_connected'),
        func.sum(_is_dead_air_case()).label('dead_air'),
        func.sum(case((DCA.outcome == 'no_answer', 1), else_=0)).label('no_answers'),
        func.sum(case((DCA.outcome == 'busy', 1), else_=0)).label('busy_signals'),
        func.sum(case((DCA.outcome == 'voicemail', 1), else_=0)).label('voicemails'),
        func.sum(case((DCA.outcome == 'screening_detected', 1), else_=0)).label('screening_detected'),
        func.sum(case((DCA.outcome == 'failed', 1), else_=0)).label('failed_calls'),
        func.sum(case((DCA.outcome == None, 1), else_=0)).label('outcome_null'),
        func.coalesce(func.sum(DCA.talk_time), 0).label('total_talk_time'),
        func.coalesce(func.sum(DCA.ring_time), 0).label('total_ring_time'),
        func.coalesce(func.sum(DCA.wait_time), 0).label('total_wait_time'),
        func.avg(case((DCA.talk_time > 0, DCA.talk_time), else_=None)).label('avg_talk'),
        func.avg(DCA.ring_time).label('avg_ring'),
        func.avg(case((DCA.wait_time > 0, DCA.wait_time), else_=None)).label('avg_wait'),
        func.count(func.distinct(DCA.rep_id)).label('active_reps'),
        func.count(func.distinct(DCA.lead_id)).label('unique_leads'),
        func.count(func.distinct(cast(DCA.started_at, Date))).label('active_days'),
    ).filter(*filters).first()

    # Session time from rep_daily_stats (may be sparse)
    session_row = db.query(
        func.coalesce(func.sum(RepDailyStatsDB.total_session_time_seconds), 0).label('session_time'),
        func.coalesce(func.sum(RepDailyStatsDB.total_available_time_seconds), 0).label('avail_time'),
        func.coalesce(func.sum(RepDailyStatsDB.total_paused_time_seconds), 0).label('paused_time'),
        func.coalesce(func.sum(RepDailyStatsDB.login_count), 0).label('logins'),
    ).filter(
        RepDailyStatsDB.organization_id == org_id,
        RepDailyStatsDB.stat_date >= d_start,
        RepDailyStatsDB.stat_date <= d_end,
    ).first()

    # Lead claims in range
    start_dt, end_dt = _dt_range(d_start, d_end)
    claims = db.query(func.count(PowerDialerLead.id)).filter(
        PowerDialerLead.organization_id == org_id,
        PowerDialerLead.claimed_at >= start_dt,
        PowerDialerLead.claimed_at < end_dt,
    ).scalar() or 0

    total = row.total_calls or 0
    answered = row.calls_answered or 0
    connected = row.truly_connected or 0
    dead_air = row.dead_air or 0
    days = max((d_end - d_start).days + 1, 1)
    reps = max(row.active_reps or 0, 1)
    unique_leads = row.unique_leads or 0

    return ReportSummaryResponse(
        total_calls=total,
        calls_answered=answered,
        calls_transferred=row.calls_transferred or 0,
        calls_completed=row.calls_completed or 0,
        truly_connected_calls=connected,
        dead_air_calls=dead_air,
        no_answers=row.no_answers or 0,
        busy_signals=row.busy_signals or 0,
        voicemails=row.voicemails or 0,
        screening_detected=row.screening_detected or 0,
        failed_calls=row.failed_calls or 0,
        outcome_null=row.outcome_null or 0,
        answer_rate=_safe_rate(answered, total),
        true_connection_rate=_safe_rate(connected, total),
        transfer_rate=_safe_rate(row.calls_transferred or 0, answered),
        completion_rate=_safe_rate(row.calls_completed or 0, row.calls_transferred or 0),
        avg_talk_time=round(float(row.avg_talk or 0), 1),
        avg_ring_time=round(float(row.avg_ring or 0), 1),
        avg_wait_time=round(float(row.avg_wait or 0), 1),
        total_talk_time=row.total_talk_time or 0,
        total_session_time=session_row.session_time if session_row else 0,
        total_available_time=session_row.avail_time if session_row else 0,
        total_paused_time=session_row.paused_time if session_row else 0,
        utilization_rate=_safe_rate(
            session_row.avail_time if session_row else 0,
            session_row.session_time if session_row else 0,
        ),
        calls_per_rep_per_day=round(total / (reps * days), 1) if total else 0.0,
        unique_leads_called=unique_leads,
        leads_claimed=claims,
        leads_claimed_rate=_safe_rate(claims, unique_leads),
        active_reps=row.active_reps or 0,
        total_logins=session_row.logins if session_row else 0,
        days_in_range=days,
        start_date=d_start.isoformat(),
        end_date=d_end.isoformat(),
    )


@router.get("/admin/reports/daily-trends", response_model=List[DailyTrendEntry])
async def get_daily_trends(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(require_rep_admin),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Daily trend data for area charts."""
    d_start, d_end = _parse_dates(start_date, end_date)
    filters = _base_filter(db, tenant.org_id, d_start, d_end)

    day_col = cast(DCA.started_at, Date).label('day')
    rows = db.query(
        day_col,
        func.count(DCA.id).label('total'),
        func.sum(_is_connected_case()).label('connected'),
        func.sum(_is_dead_air_case()).label('dead_air'),
        func.sum(case((DCA.outcome == 'no_answer', 1), else_=0)).label('no_answers'),
        func.sum(case((DCA.outcome == 'voicemail', 1), else_=0)).label('voicemails'),
        func.sum(case((DCA.outcome == 'screening_detected', 1), else_=0)).label('screening'),
        func.sum(case((DCA.outcome == 'busy', 1), else_=0)).label('busy'),
        func.sum(case((DCA.outcome.in_(('transferred', 'external_transfer')), 1), else_=0)).label('transfers'),
        func.avg(case((DCA.talk_time > 0, DCA.talk_time), else_=None)).label('avg_talk'),
        func.count(func.distinct(DCA.rep_id)).label('active_reps'),
    ).filter(*filters).group_by(day_col).order_by(day_col).all()

    return [
        DailyTrendEntry(
            date=r.day.isoformat() if hasattr(r.day, 'isoformat') else str(r.day),
            total_calls=r.total or 0,
            connected=r.connected or 0,
            dead_air=r.dead_air or 0,
            no_answers=r.no_answers or 0,
            voicemails=r.voicemails or 0,
            screening=r.screening or 0,
            busy=r.busy or 0,
            transfers=r.transfers or 0,
            avg_talk_time=round(float(r.avg_talk or 0), 1),
            active_reps=r.active_reps or 0,
        )
        for r in rows
    ]


@router.get("/admin/reports/rep-leaderboard", response_model=List[RepLeaderboardEntry])
async def get_rep_leaderboard(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(require_rep_admin),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Per-rep performance leaderboard."""
    d_start, d_end = _parse_dates(start_date, end_date)
    filters = _base_filter(db, tenant.org_id, d_start, d_end)

    rows = db.query(
        DCA.rep_id,
        func.count(DCA.id).label('total_calls'),
        func.sum(case((DCA.outcome.in_(ANSWERED_OUTCOMES), 1), else_=0)).label('answered'),
        func.sum(_is_connected_case()).label('connected'),
        func.sum(_is_dead_air_case()).label('dead_air'),
        func.sum(case((DCA.outcome.in_(('transferred', 'external_transfer')), 1), else_=0)).label('transfers'),
        func.sum(case((DCA.outcome == 'no_answer', 1), else_=0)).label('no_answers'),
        func.sum(case((DCA.outcome == 'voicemail', 1), else_=0)).label('voicemails'),
        func.sum(case((DCA.outcome == 'screening_detected', 1), else_=0)).label('screening'),
        func.sum(case((DCA.outcome == 'busy', 1), else_=0)).label('busy'),
        func.sum(case((DCA.outcome == 'failed', 1), else_=0)).label('failed'),
        func.avg(case((DCA.talk_time > 0, DCA.talk_time), else_=None)).label('avg_talk'),
        func.avg(DCA.ring_time).label('avg_ring'),
        func.count(func.distinct(DCA.lead_id)).label('unique_leads'),
        func.count(func.distinct(cast(DCA.started_at, Date))).label('days_active'),
    ).filter(*filters).group_by(DCA.rep_id).all()

    if not rows:
        return []

    # Rep names
    rep_ids = [r.rep_id for r in rows]
    users = db.query(User.id, User.full_name).filter(User.id.in_(rep_ids)).all()
    name_map = {u.id: u.full_name or f"Rep #{u.id}" for u in users}

    # Lead claims per rep
    start_dt, end_dt = _dt_range(d_start, d_end)
    claim_rows = db.query(
        PowerDialerLead.claimed_by_rep_id,
        func.count(PowerDialerLead.id),
    ).filter(
        PowerDialerLead.organization_id == tenant.org_id,
        PowerDialerLead.claimed_at >= start_dt,
        PowerDialerLead.claimed_at < end_dt,
        PowerDialerLead.claimed_by_rep_id.in_(rep_ids),
    ).group_by(PowerDialerLead.claimed_by_rep_id).all()
    claims_map = {r[0]: r[1] for r in claim_rows}

    # Session time per rep from daily stats
    session_rows = db.query(
        RepDailyStatsDB.rep_id,
        func.coalesce(func.sum(RepDailyStatsDB.total_session_time_seconds), 0).label('session_time'),
        func.coalesce(func.sum(RepDailyStatsDB.total_available_time_seconds), 0).label('avail_time'),
    ).filter(
        RepDailyStatsDB.organization_id == tenant.org_id,
        RepDailyStatsDB.stat_date >= d_start,
        RepDailyStatsDB.stat_date <= d_end,
        RepDailyStatsDB.rep_id.in_(rep_ids),
    ).group_by(RepDailyStatsDB.rep_id).all()
    session_map = {r.rep_id: (r.session_time, r.avail_time) for r in session_rows}

    result = []
    for r in rows:
        total = r.total_calls or 0
        answered = r.answered or 0
        connected = r.connected or 0
        days = max(r.days_active or 1, 1)
        claimed = claims_map.get(r.rep_id, 0)
        unique = r.unique_leads or 0
        sess_time, avail_time = session_map.get(r.rep_id, (0, 0))

        result.append(RepLeaderboardEntry(
            rep_id=r.rep_id,
            rep_name=name_map.get(r.rep_id, f"Rep #{r.rep_id}"),
            total_calls=total,
            connected_calls=connected,
            dead_air_calls=r.dead_air or 0,
            transfers=r.transfers or 0,
            no_answers=r.no_answers or 0,
            voicemails=r.voicemails or 0,
            screening=r.screening or 0,
            busy=r.busy or 0,
            failed=r.failed or 0,
            answer_rate=_safe_rate(answered, total),
            true_connection_rate=_safe_rate(connected, total),
            transfer_rate=_safe_rate(r.transfers or 0, answered),
            avg_talk_time=round(float(r.avg_talk or 0), 1),
            avg_ring_time=round(float(r.avg_ring or 0), 1),
            total_session_time=sess_time,
            utilization_rate=_safe_rate(avail_time, sess_time),
            unique_leads=unique,
            leads_claimed=claimed,
            claim_rate=_safe_rate(claimed, unique),
            calls_per_day=round(total / days, 1),
            days_active=r.days_active or 0,
        ))

    result.sort(key=lambda x: x.total_calls, reverse=True)
    return result


@router.get("/admin/reports/facility-breakdown", response_model=List[FacilityBreakdownEntry])
async def get_facility_breakdown(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(require_rep_admin),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Per-facility call and lead breakdown."""
    d_start, d_end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    filters = _base_filter(db, org_id, d_start, d_end)

    # Calls by facility from dialer_call_attempts
    call_rows = db.query(
        DCA.facility_name,
        func.count(DCA.id).label('total_calls'),
        func.sum(case((DCA.outcome.in_(('transferred', 'external_transfer')), 1), else_=0)).label('transfers'),
    ).filter(
        *filters,
        DCA.facility_name != None,
    ).group_by(DCA.facility_name).all()

    facility_calls = {r.facility_name: (r.total_calls, r.transfers or 0) for r in call_rows}

    # Lead counts by facility (all-time, not date filtered — shows full pipeline)
    lead_rows = db.query(
        PowerDialerLead.facility_name,
        func.count(PowerDialerLead.id).label('total'),
        func.sum(case((PowerDialerLead.claimed_at != None, 1), else_=0)).label('claimed'),
        func.sum(case((PowerDialerLead.dialer_status == 'new', 1), else_=0)).label('new_leads'),
    ).filter(
        PowerDialerLead.organization_id == org_id,
        PowerDialerLead.facility_name != None,
    ).group_by(PowerDialerLead.facility_name).all()

    lead_map = {r.facility_name: r for r in lead_rows}

    # Merge facility names from both sources
    all_facilities = set(facility_calls.keys()) | set(lead_map.keys())

    result = []
    for fac in all_facilities:
        calls, transfers = facility_calls.get(fac, (0, 0))
        lead_info = lead_map.get(fac)
        total_leads = lead_info.total if lead_info else 0
        claimed_leads = lead_info.claimed if lead_info else 0
        new_leads = lead_info.new_leads if lead_info else 0

        result.append(FacilityBreakdownEntry(
            facility_name=fac,
            total_calls=calls,
            transfers=transfers,
            transfer_rate=_safe_rate(transfers, calls),
            total_leads=total_leads,
            claimed_leads=claimed_leads,
            claim_rate=_safe_rate(claimed_leads, total_leads),
            new_leads=new_leads or 0,
        ))

    result.sort(key=lambda x: x.total_calls, reverse=True)
    return result


@router.get("/admin/reports/hourly-heatmap", response_model=List[HourlyHeatmapEntry])
async def get_hourly_heatmap(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(require_rep_admin),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Hourly call volume and connection rate heatmap."""
    d_start, d_end = _parse_dates(start_date, end_date)
    filters = _base_filter(db, tenant.org_id, d_start, d_end)

    hour_col = extract('hour', DCA.started_at).label('hour')
    rows = db.query(
        hour_col,
        func.count(DCA.id).label('total'),
        func.sum(_is_connected_case()).label('connected'),
        func.sum(_is_dead_air_case()).label('dead_air'),
    ).filter(*filters).group_by(hour_col).order_by(hour_col).all()

    hour_map = {int(r.hour): r for r in rows}
    result = []
    for h in range(24):
        r = hour_map.get(h)
        total = r.total if r else 0
        connected = (r.connected or 0) if r else 0
        dead_air = (r.dead_air or 0) if r else 0
        result.append(HourlyHeatmapEntry(
            hour=h,
            total_calls=total,
            connected_calls=connected,
            dead_air_calls=dead_air,
            connection_rate=_safe_rate(connected, total),
        ))
    return result


@router.get("/admin/reports/lead-funnel", response_model=LeadFunnelResponse)
async def get_lead_funnel(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(require_rep_admin),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Lead funnel showing progression from new to claimed."""
    d_start, d_end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt, end_dt = _dt_range(d_start, d_end)

    # Status distribution
    status_rows = db.query(
        PowerDialerLead.dialer_status,
        func.count(PowerDialerLead.id),
    ).filter(
        PowerDialerLead.organization_id == org_id,
    ).group_by(PowerDialerLead.dialer_status).all()
    status_breakdown = {r[0]: r[1] for r in status_rows if r[0]}

    # Aggregate lead stats
    stats = db.query(
        func.count(PowerDialerLead.id).label('total'),
        func.sum(case((PowerDialerLead.attempts > 0, 1), else_=0)).label('contacted'),
        func.sum(case((PowerDialerLead.claimed_at != None, 1), else_=0)).label('claimed'),
        func.sum(case(
            (
                (PowerDialerLead.claimed_at != None) &
                (PowerDialerLead.claimed_at >= start_dt) &
                (PowerDialerLead.claimed_at < end_dt),
                1,
            ),
            else_=0,
        )).label('claimed_in_range'),
        func.sum(case(
            (
                (PowerDialerLead.attempts >= PowerDialerLead.max_attempts) &
                (PowerDialerLead.claimed_at == None),
                1,
            ),
            else_=0,
        )).label('exhausted'),
    ).filter(
        PowerDialerLead.organization_id == org_id,
    ).first()

    # Average attempts to claim
    avg_attempts = db.query(
        func.avg(PowerDialerLead.attempts),
    ).filter(
        PowerDialerLead.organization_id == org_id,
        PowerDialerLead.claimed_at != None,
    ).scalar() or 0.0

    # Count leads that had a real connection (talk_time >= 5)
    connected = db.query(
        func.count(func.distinct(DCA.lead_id)),
    ).filter(
        DCA.organization_id == org_id,
        DCA.outcome.in_(ANSWERED_OUTCOMES),
        DCA.talk_time != None,
        DCA.talk_time >= MIN_TALK_SECONDS,
    ).scalar() or 0

    return LeadFunnelResponse(
        total_leads=stats.total or 0,
        contacted=stats.contacted or 0,
        connected=connected,
        claimed=stats.claimed or 0,
        claimed_in_range=stats.claimed_in_range or 0,
        exhausted=stats.exhausted or 0,
        avg_attempts_to_claim=round(float(avg_attempts), 1),
        status_breakdown=status_breakdown,
    )


@router.get("/admin/reports/outcome-distribution", response_model=OutcomeDistributionResponse)
async def get_outcome_distribution(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(require_rep_admin),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Call outcome distribution for donut chart."""
    d_start, d_end = _parse_dates(start_date, end_date)
    filters = _base_filter(db, tenant.org_id, d_start, d_end)

    row = db.query(
        func.count(DCA.id).label('total'),
        func.sum(_is_connected_case()).label('connected'),
        func.sum(_is_dead_air_case()).label('dead_air'),
        func.sum(case((DCA.outcome == 'no_answer', 1), else_=0)).label('no_answer'),
        func.sum(case((DCA.outcome == 'busy', 1), else_=0)).label('busy'),
        func.sum(case((DCA.outcome == 'voicemail', 1), else_=0)).label('voicemail'),
        func.sum(case((DCA.outcome == 'screening_detected', 1), else_=0)).label('screening'),
        func.sum(case((DCA.outcome == 'failed', 1), else_=0)).label('failed'),
        func.sum(case((DCA.outcome == None, 1), else_=0)).label('pending'),
    ).filter(*filters).first()

    total = row.total or 0
    connected = row.connected or 0
    dead_air = row.dead_air or 0

    outcomes_raw = [
        ("Connected", connected),
        ("Dead Air", dead_air),
        ("No Answer", row.no_answer or 0),
        ("Voicemail", row.voicemail or 0),
        ("Busy", row.busy or 0),
        ("Screening", row.screening or 0),
        ("Failed", row.failed or 0),
        ("Pending", row.pending or 0),
    ]

    outcomes = [
        OutcomeDistributionEntry(
            outcome=name,
            count=count,
            percentage=_safe_rate(count, total),
        )
        for name, count in outcomes_raw if count > 0
    ]

    return OutcomeDistributionResponse(
        total_calls=total,
        truly_connected=connected,
        dead_air=dead_air,
        outcomes=outcomes,
    )


@router.get("/admin/reports/state-breakdown", response_model=List[StateBreakdownEntry])
async def get_state_breakdown(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(require_rep_admin),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Geographic breakdown by lead state."""
    d_start, d_end = _parse_dates(start_date, end_date)
    filters = _base_filter(db, tenant.org_id, d_start, d_end)

    rows = db.query(
        DCA.lead_state,
        func.count(DCA.id).label('total'),
        func.sum(_is_connected_case()).label('connected'),
        func.sum(_is_dead_air_case()).label('dead_air'),
    ).filter(
        *filters,
        DCA.lead_state != None,
    ).group_by(DCA.lead_state).order_by(
        func.count(DCA.id).desc()
    ).limit(20).all()

    return [
        StateBreakdownEntry(
            state=r.lead_state,
            total_calls=r.total or 0,
            connected=r.connected or 0,
            dead_air=r.dead_air or 0,
            connection_rate=_safe_rate(r.connected or 0, r.total or 0),
        )
        for r in rows
    ]
