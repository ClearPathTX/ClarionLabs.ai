"""
Power Dialer analytics service.

Pure data-access layer for dialer KPIs. Used by both the Auto-Dialer reports
endpoints (app/routes/auto_dialer/reports.py) and the AI Analyst
fetch_dialer_analytics tool (app/llm/analyst_tools.py).

All functions are org-scoped and return plain dicts — the callers wrap them in
Pydantic response models or serialize them as JSON tool results.

Data sources are strictly dialer-domain:
- dialer_call_attempts (primary source for call KPIs)
- rep_daily_stats (utilization / session time)
- power_dialer_leads (lead funnel, claim rates)
- users (rep name lookup only)
"""

from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import Date, cast, extract, func, case
from sqlalchemy.orm import Session

from app.constants.dialer_outcomes import (
    ANSWERED_OUTCOMES,
    MIN_TALK_SECONDS,
    is_transfer_case,
)
from app.models.sqlalchemy_models import (
    DialerCallAttemptDB,
    PowerDialerLead,
    RepDailyStatsDB,
    User,
)


DCA = DialerCallAttemptDB


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _dt_range(d_start: date, d_end: date) -> Tuple[datetime, datetime]:
    return (
        datetime.combine(d_start, datetime.min.time()),
        datetime.combine(d_end + timedelta(days=1), datetime.min.time()),
    )


def _base_filter(org_id: str, d_start: date, d_end: date):
    start_dt, end_dt = _dt_range(d_start, d_end)
    return (
        DCA.organization_id == org_id,
        DCA.started_at >= start_dt,
        DCA.started_at < end_dt,
    )


def _safe_rate(numerator: int, denominator: int) -> float:
    if not denominator:
        return 0.0
    return round((numerator / denominator) * 100, 1)


def _is_connected_case():
    return case(
        (
            DCA.outcome.in_(ANSWERED_OUTCOMES) &
            (DCA.talk_time != None) &
            (DCA.talk_time >= MIN_TALK_SECONDS),
            1,
        ),
        else_=0,
    )


# ---------------------------------------------------------------------------
# KPI queries
# ---------------------------------------------------------------------------

def get_summary(
    db: Session, org_id: str, d_start: date, d_end: date
) -> Dict[str, Any]:
    """Top-level KPI summary for the date range."""
    filters = _base_filter(org_id, d_start, d_end)

    row = db.query(
        func.count(DCA.id).label('total_calls'),
        func.sum(case((DCA.outcome.in_(ANSWERED_OUTCOMES), 1), else_=0)).label('calls_answered'),
        func.sum(is_transfer_case(DCA)).label('calls_transferred'),
        func.sum(case((DCA.outcome == 'completed', 1), else_=0)).label('calls_completed'),
        func.sum(_is_connected_case()).label('truly_connected'),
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

    start_dt, end_dt = _dt_range(d_start, d_end)
    claims = db.query(func.count(PowerDialerLead.id)).filter(
        PowerDialerLead.organization_id == org_id,
        PowerDialerLead.claimed_at >= start_dt,
        PowerDialerLead.claimed_at < end_dt,
    ).scalar() or 0

    total = row.total_calls or 0
    answered = row.calls_answered or 0
    connected = row.truly_connected or 0
    days = max((d_end - d_start).days + 1, 1)
    reps = max(row.active_reps or 0, 1)
    unique_leads = row.unique_leads or 0

    session_time = session_row.session_time if session_row else 0
    avail_time = session_row.avail_time if session_row else 0

    return {
        "total_calls": total,
        "calls_answered": answered,
        "calls_transferred": row.calls_transferred or 0,
        "calls_completed": row.calls_completed or 0,
        "truly_connected_calls": connected,
        "no_answers": row.no_answers or 0,
        "busy_signals": row.busy_signals or 0,
        "voicemails": row.voicemails or 0,
        "screening_detected": row.screening_detected or 0,
        "failed_calls": row.failed_calls or 0,
        "outcome_null": row.outcome_null or 0,
        "answer_rate": _safe_rate(answered, total),
        "true_connection_rate": _safe_rate(connected, total),
        "transfer_rate": _safe_rate(row.calls_transferred or 0, answered),
        "completion_rate": _safe_rate(row.calls_completed or 0, row.calls_transferred or 0),
        "avg_talk_time": round(float(row.avg_talk or 0), 1),
        "avg_ring_time": round(float(row.avg_ring or 0), 1),
        "avg_wait_time": round(float(row.avg_wait or 0), 1),
        "total_talk_time": row.total_talk_time or 0,
        "total_session_time": session_time,
        "total_available_time": avail_time,
        "total_paused_time": session_row.paused_time if session_row else 0,
        "utilization_rate": _safe_rate(avail_time, session_time),
        "calls_per_rep_per_day": round(total / (reps * days), 1) if total else 0.0,
        "unique_leads_called": unique_leads,
        "leads_claimed": claims,
        "leads_claimed_rate": _safe_rate(claims, unique_leads),
        "active_reps": row.active_reps or 0,
        "total_logins": session_row.logins if session_row else 0,
        "days_in_range": days,
        "start_date": d_start.isoformat(),
        "end_date": d_end.isoformat(),
    }


def get_daily_trends(
    db: Session, org_id: str, d_start: date, d_end: date
) -> List[Dict[str, Any]]:
    filters = _base_filter(org_id, d_start, d_end)

    day_col = cast(DCA.started_at, Date).label('day')
    rows = db.query(
        day_col,
        func.count(DCA.id).label('total'),
        func.sum(_is_connected_case()).label('connected'),
        func.sum(case((DCA.outcome == 'no_answer', 1), else_=0)).label('no_answers'),
        func.sum(case((DCA.outcome == 'voicemail', 1), else_=0)).label('voicemails'),
        func.sum(case((DCA.outcome == 'screening_detected', 1), else_=0)).label('screening'),
        func.sum(case((DCA.outcome == 'busy', 1), else_=0)).label('busy'),
        func.sum(is_transfer_case(DCA)).label('transfers'),
        func.avg(case((DCA.talk_time > 0, DCA.talk_time), else_=None)).label('avg_talk'),
        func.count(func.distinct(DCA.rep_id)).label('active_reps'),
    ).filter(*filters).group_by(day_col).order_by(day_col).all()

    return [
        {
            "date": r.day.isoformat() if hasattr(r.day, 'isoformat') else str(r.day),
            "total_calls": r.total or 0,
            "connected": r.connected or 0,
            "no_answers": r.no_answers or 0,
            "voicemails": r.voicemails or 0,
            "screening": r.screening or 0,
            "busy": r.busy or 0,
            "transfers": r.transfers or 0,
            "avg_talk_time": round(float(r.avg_talk or 0), 1),
            "active_reps": r.active_reps or 0,
        }
        for r in rows
    ]


def get_rep_leaderboard(
    db: Session,
    org_id: str,
    d_start: date,
    d_end: date,
    rep_ids: Optional[List[int]] = None,
) -> List[Dict[str, Any]]:
    """Per-rep performance. If rep_ids is provided, restricts to those reps."""
    filters = list(_base_filter(org_id, d_start, d_end))
    if rep_ids is not None:
        if not rep_ids:
            return []
        filters.append(DCA.rep_id.in_(rep_ids))

    rows = db.query(
        DCA.rep_id,
        func.count(DCA.id).label('total_calls'),
        func.sum(case((DCA.outcome.in_(ANSWERED_OUTCOMES), 1), else_=0)).label('answered'),
        func.sum(_is_connected_case()).label('connected'),
        func.sum(is_transfer_case(DCA)).label('transfers'),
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

    row_rep_ids = [r.rep_id for r in rows]
    users = db.query(User.id, User.full_name).filter(User.id.in_(row_rep_ids)).all()
    name_map = {u.id: u.full_name or f"Rep #{u.id}" for u in users}

    start_dt, end_dt = _dt_range(d_start, d_end)
    claim_rows = db.query(
        PowerDialerLead.claimed_by_rep_id,
        func.count(PowerDialerLead.id),
    ).filter(
        PowerDialerLead.organization_id == org_id,
        PowerDialerLead.claimed_at >= start_dt,
        PowerDialerLead.claimed_at < end_dt,
        PowerDialerLead.claimed_by_rep_id.in_(row_rep_ids),
    ).group_by(PowerDialerLead.claimed_by_rep_id).all()
    claims_map = {r[0]: r[1] for r in claim_rows}

    session_rows = db.query(
        RepDailyStatsDB.rep_id,
        func.coalesce(func.sum(RepDailyStatsDB.total_session_time_seconds), 0).label('session_time'),
        func.coalesce(func.sum(RepDailyStatsDB.total_available_time_seconds), 0).label('avail_time'),
    ).filter(
        RepDailyStatsDB.organization_id == org_id,
        RepDailyStatsDB.stat_date >= d_start,
        RepDailyStatsDB.stat_date <= d_end,
        RepDailyStatsDB.rep_id.in_(row_rep_ids),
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

        result.append({
            "rep_id": r.rep_id,
            "rep_name": name_map.get(r.rep_id, f"Rep #{r.rep_id}"),
            "total_calls": total,
            "connected_calls": connected,
            "transfers": r.transfers or 0,
            "no_answers": r.no_answers or 0,
            "voicemails": r.voicemails or 0,
            "screening": r.screening or 0,
            "busy": r.busy or 0,
            "failed": r.failed or 0,
            "answer_rate": _safe_rate(answered, total),
            "true_connection_rate": _safe_rate(connected, total),
            "transfer_rate": _safe_rate(r.transfers or 0, answered),
            "avg_talk_time": round(float(r.avg_talk or 0), 1),
            "avg_ring_time": round(float(r.avg_ring or 0), 1),
            "total_session_time": sess_time,
            "utilization_rate": _safe_rate(avail_time, sess_time),
            "unique_leads": unique,
            "leads_claimed": claimed,
            "claim_rate": _safe_rate(claimed, unique),
            "calls_per_day": round(total / days, 1),
            "days_active": r.days_active or 0,
        })

    result.sort(key=lambda x: x["total_calls"], reverse=True)
    return result


def get_facility_breakdown(
    db: Session, org_id: str, d_start: date, d_end: date
) -> List[Dict[str, Any]]:
    """
    Per-facility call + lead breakdown for the date range.

    Every column is date-scoped to [d_start, d_end]:
      - total_calls / transfers: count of dialer_call_attempts where
        started_at falls in the range.
      - total_leads: leads CREATED in the range (created_time with
        created_at fallback — same field the dialer uses for age groups).
      - claimed_leads: leads CLAIMED in the range (claimed_at in range).
        Independent of when the lead was created — a lead created last
        month and claimed today counts toward today's claim total.
      - new_leads: leads created in the range that are still in
        dialer_status='new' (un-worked backlog from the range).

    `dialer_call_attempts.facility_name` was previously NULL on rows
    written by the live dialer (fixed 2026-05-29 + migration 226
    backfilled history). We resolve the facility via LEFT JOIN to
    `power_dialer_leads.facility_name` and COALESCE so newer rows that
    write the denormalized column correctly keep working too.
    """
    filters = _base_filter(org_id, d_start, d_end)
    start_dt, end_dt = _dt_range(d_start, d_end)

    facility_expr = func.coalesce(DCA.facility_name, PowerDialerLead.facility_name).label('facility_name')
    call_rows = db.query(
        facility_expr,
        func.count(DCA.id).label('total_calls'),
        func.sum(is_transfer_case(DCA)).label('transfers'),
        func.sum(_is_connected_case()).label('connected'),
    ).outerjoin(
        PowerDialerLead, PowerDialerLead.id == DCA.lead_id,
    ).filter(
        *filters,
    ).group_by(facility_expr).having(facility_expr != None).all()

    facility_calls = {
        r.facility_name: (r.total_calls, r.transfers or 0, r.connected or 0)
        for r in call_rows
    }

    # Leads created in the date range, grouped by facility.
    # `total_leads`, `new_leads` both date-scope on creation. Use COALESCE
    # of created_time/created_at to match the dialer's effective-created
    # convention (Meta Ads submission time falls back to DB insert time).
    effective_created = func.coalesce(
        PowerDialerLead.created_time, PowerDialerLead.created_at
    )
    created_rows = db.query(
        PowerDialerLead.facility_name,
        func.count(PowerDialerLead.id).label('total'),
        func.sum(case((PowerDialerLead.dialer_status == 'new', 1), else_=0)).label('new_leads'),
    ).filter(
        PowerDialerLead.organization_id == org_id,
        PowerDialerLead.facility_name != None,
        effective_created >= start_dt,
        effective_created < end_dt,
    ).group_by(PowerDialerLead.facility_name).all()
    created_map = {r.facility_name: r for r in created_rows}

    # Leads CLAIMED in the date range, grouped by facility. Independent
    # from creation — a lead claimed today but created last month still
    # counts as a claim today.
    claimed_rows = db.query(
        PowerDialerLead.facility_name,
        func.count(PowerDialerLead.id).label('claimed'),
    ).filter(
        PowerDialerLead.organization_id == org_id,
        PowerDialerLead.facility_name != None,
        PowerDialerLead.claimed_at >= start_dt,
        PowerDialerLead.claimed_at < end_dt,
    ).group_by(PowerDialerLead.facility_name).all()
    claimed_map = {r.facility_name: r.claimed for r in claimed_rows}

    all_facilities = (
        set(facility_calls.keys()) | set(created_map.keys()) | set(claimed_map.keys())
    )

    result = []
    for fac in all_facilities:
        calls, transfers, connected = facility_calls.get(fac, (0, 0, 0))
        created_info = created_map.get(fac)
        total_leads = created_info.total if created_info else 0
        new_leads = (created_info.new_leads if created_info else 0) or 0
        claimed_leads = claimed_map.get(fac, 0)

        result.append({
            "facility_name": fac,
            "total_calls": calls,
            "connected_calls": connected,
            "connection_rate": _safe_rate(connected, calls),
            "transfers": transfers,
            "transfer_rate": _safe_rate(transfers, calls),
            "total_leads": total_leads,
            "claimed_leads": claimed_leads,
            "claim_rate": _safe_rate(claimed_leads, total_leads),
            "new_leads": new_leads,
        })

    result.sort(key=lambda x: x["total_calls"], reverse=True)
    return result


def get_hourly_heatmap(
    db: Session, org_id: str, d_start: date, d_end: date
) -> List[Dict[str, Any]]:
    filters = _base_filter(org_id, d_start, d_end)

    hour_col = extract('hour', DCA.started_at).label('hour')
    rows = db.query(
        hour_col,
        func.count(DCA.id).label('total'),
        func.sum(_is_connected_case()).label('connected'),
    ).filter(*filters).group_by(hour_col).order_by(hour_col).all()

    hour_map = {int(r.hour): r for r in rows}
    result = []
    for h in range(24):
        r = hour_map.get(h)
        total = r.total if r else 0
        connected = (r.connected or 0) if r else 0
        result.append({
            "hour": h,
            "total_calls": total,
            "connected_calls": connected,
            "connection_rate": _safe_rate(connected, total),
        })
    return result


def get_lead_funnel(
    db: Session, org_id: str, d_start: date, d_end: date
) -> Dict[str, Any]:
    start_dt, end_dt = _dt_range(d_start, d_end)

    status_rows = db.query(
        PowerDialerLead.dialer_status,
        func.count(PowerDialerLead.id),
    ).filter(
        PowerDialerLead.organization_id == org_id,
    ).group_by(PowerDialerLead.dialer_status).all()
    status_breakdown = {r[0]: r[1] for r in status_rows if r[0]}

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

    avg_attempts = db.query(
        func.avg(PowerDialerLead.attempts),
    ).filter(
        PowerDialerLead.organization_id == org_id,
        PowerDialerLead.claimed_at != None,
    ).scalar() or 0.0

    connected = db.query(
        func.count(func.distinct(DCA.lead_id)),
    ).filter(
        DCA.organization_id == org_id,
        DCA.outcome.in_(ANSWERED_OUTCOMES),
        DCA.talk_time != None,
        DCA.talk_time >= MIN_TALK_SECONDS,
    ).scalar() or 0

    return {
        "total_leads": stats.total or 0,
        "contacted": stats.contacted or 0,
        "connected": connected,
        "claimed": stats.claimed or 0,
        "claimed_in_range": stats.claimed_in_range or 0,
        "exhausted": stats.exhausted or 0,
        "avg_attempts_to_claim": round(float(avg_attempts), 1),
        "status_breakdown": status_breakdown,
    }


def get_outcome_distribution(
    db: Session, org_id: str, d_start: date, d_end: date
) -> Dict[str, Any]:
    filters = _base_filter(org_id, d_start, d_end)

    row = db.query(
        func.count(DCA.id).label('total'),
        func.sum(_is_connected_case()).label('connected'),
        func.sum(case((DCA.outcome == 'no_answer', 1), else_=0)).label('no_answer'),
        func.sum(case((DCA.outcome == 'busy', 1), else_=0)).label('busy'),
        func.sum(case((DCA.outcome == 'voicemail', 1), else_=0)).label('voicemail'),
        func.sum(case((DCA.outcome == 'screening_detected', 1), else_=0)).label('screening'),
        func.sum(case((DCA.outcome == 'failed', 1), else_=0)).label('failed'),
        func.sum(case((DCA.outcome == None, 1), else_=0)).label('pending'),
    ).filter(*filters).first()

    total = row.total or 0
    connected = row.connected or 0

    outcomes_raw = [
        ("Connected", connected),
        ("No Answer", row.no_answer or 0),
        ("Voicemail", row.voicemail or 0),
        ("Busy", row.busy or 0),
        ("Screening", row.screening or 0),
        ("Failed", row.failed or 0),
        ("Pending", row.pending or 0),
    ]

    outcomes = [
        {"outcome": name, "count": count, "percentage": _safe_rate(count, total)}
        for name, count in outcomes_raw if count > 0
    ]

    return {
        "total_calls": total,
        "truly_connected": connected,
        "outcomes": outcomes,
    }


def get_state_breakdown(
    db: Session, org_id: str, d_start: date, d_end: date
) -> List[Dict[str, Any]]:
    filters = _base_filter(org_id, d_start, d_end)

    rows = db.query(
        DCA.lead_state,
        func.count(DCA.id).label('total'),
        func.sum(_is_connected_case()).label('connected'),
    ).filter(
        *filters,
        DCA.lead_state != None,
    ).group_by(DCA.lead_state).order_by(
        func.count(DCA.id).desc()
    ).limit(20).all()

    return [
        {
            "state": r.lead_state,
            "total_calls": r.total or 0,
            "connected": r.connected or 0,
            "connection_rate": _safe_rate(r.connected or 0, r.total or 0),
        }
        for r in rows
    ]


def resolve_rep_ids_by_name(
    db: Session, org_id: str, name_query: str
) -> List[Dict[str, Any]]:
    """Fuzzy-match a rep name within the org. Returns [{rep_id, rep_name}, ...]."""
    from app.models.sqlalchemy_models import OrganizationMember

    q = name_query.strip()
    if not q:
        return []

    pattern = f"%{q}%"
    matches = (
        db.query(User.id, User.full_name)
        .join(OrganizationMember, OrganizationMember.user_id == User.id)
        .filter(
            OrganizationMember.organization_id == org_id,
            User.full_name.ilike(pattern),
        )
        .all()
    )
    return [{"rep_id": m.id, "rep_name": m.full_name or f"Rep #{m.id}"} for m in matches]
