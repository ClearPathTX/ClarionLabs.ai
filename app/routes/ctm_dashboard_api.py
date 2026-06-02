"""
CTM Dashboard API

Comprehensive analytics endpoints for the call_level_data table.
Powers the CTM Dashboard in the Command Center.

SaaS users: scoped directly to their organization_id, excluding auto-dialer records.
Internal users: scoped to ClearPath internal org with optional client keyword filter.

Performance notes:
- Date boundaries are converted from ET to UTC in Python so the index on
  call_datetime can be used directly (no function wrapper on the column).
- The /all endpoint caches its full response for 2 minutes.
- Agent wait-time window functions are cached for 5 minutes.
- Agent profile responses are cached for 2 minutes.
- Requires indexes: ix_call_org_dir_datetime, ix_call_org_agent_datetime,
  ix_call_org_source (migration 104).
"""
from datetime import date, datetime, timedelta
from typing import Optional
from urllib.parse import unquote

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from loguru import logger
from sqlalchemy import func, cast, Date, distinct, case, text, Integer as IntType
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.session import get_db
from app.models.sqlalchemy_models import CallLevelData, Organization, OrganizationMember, User
from app.services.cache_service import cache_get, cache_set, generate_cache_key
from app.services.facility_resolver import FacilityResolver

router = APIRouter(prefix="/ctm-dashboard", tags=["CTM Dashboard"])

# ClearPath internal org — the agency's CTM account that holds all client calls
INTERNAL_ORG_ID = "00000000-0000-4000-a000-000000000001"

# Cache TTLs
_DASHBOARD_CACHE_TTL = 120   # 2 minutes for full dashboard / agent profile
_WAIT_TIME_CACHE_TTL = 300   # 5 minutes for expensive window-function query

# Max gap (seconds) counted as "waiting" — anything longer is a break
_WAIT_CAP_SECONDS = 600  # 10 minutes


# =============================================================================
# Helpers
# =============================================================================


def _get_user_org_id(user: User, db: Session) -> Optional[str]:
    """Get the user's organization_id via organization_members table."""
    member = db.query(OrganizationMember.organization_id).filter(
        OrganizationMember.user_id == user.id,
    ).first()
    return member.organization_id if member else None


def _is_internal_user(user: User, db: Session) -> bool:
    """Internal users belong to the ClearPath agency org (or have no org)."""
    org_id = _get_user_org_id(user, db)
    return not org_id or org_id == INTERNAL_ORG_ID


def _resolve_scope(
    client_param: Optional[str],
    user: User,
    db: Session,
) -> tuple[str, Optional[str]]:
    """Return (organization_id, client_keyword) for query scoping.

    - SaaS users: scoped directly to their org's organization_id. No keyword needed.
    - Internal users: scoped to INTERNAL_ORG_ID with optional client keyword filter.
    """
    if _is_internal_user(user, db):
        return INTERNAL_ORG_ID, client_param

    # SaaS user — scope directly to their organization
    org_id = _get_user_org_id(user, db)
    if not org_id:
        raise HTTPException(status_code=403, detail="No organization found")
    return org_id, None


def _resolve_facility_scope(x_facility_id: Optional[str]) -> Optional[str]:
    """Normalize the X-Facility-Id header to a facility_id or None.

    Epic 12 Phase B — mirrors synth_report_api / dashboard scope resolution.
    'all' / 'aggregate' / '*' / '' / whitespace → None (org-aggregate, no
    facility filter). `apiFetch` attaches this header from the global facility
    selector or the per-view ?facility= override, so CTM honors both without
    extra query params.
    """
    if x_facility_id is None:
        return None
    raw = x_facility_id.strip()
    if not raw or raw.lower() in {"all", "aggregate", "*"}:
        return None
    return raw


def _resolve_org_tz(db: Session, org_id: str) -> str:
    """Fetch the IANA timezone configured on the organization's settings."""
    from app.models.sqlalchemy_models import Organization
    org = db.query(Organization.settings).filter(Organization.id == org_id).first()
    if not org or not org.settings:
        return "America/New_York"
    return org.settings.get("timezone") or "America/New_York"


def _local_to_utc(d: date, tz_name: str = "America/New_York") -> datetime:
    """Convert a calendar date (midnight in the given IANA timezone) to a
    naive UTC datetime suitable for comparison against UTC TIMESTAMP columns.

    Using the org's configured TZ (rather than a fixed Eastern offset) means
    DST transitions are handled correctly and west-coast users see their own
    calendar day boundaries.
    """
    from zoneinfo import ZoneInfo

    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("America/New_York")
    local_midnight = datetime(d.year, d.month, d.day, tzinfo=tz)
    utc_dt = local_midnight.astimezone(ZoneInfo("UTC"))
    return utc_dt.replace(tzinfo=None)  # Naive UTC for Postgres comparison


# Backwards-compatible alias — preserved for any in-flight callers.
def _et_to_utc(d: date) -> datetime:
    return _local_to_utc(d, "America/New_York")


def _et(col, tz_name: str = "America/New_York"):
    """Convert a UTC timestamp column to the given IANA timezone (display only)."""
    return func.timezone(tz_name, func.timezone("UTC", col))


def _base_filters(
    start: date,
    end: date,
    org_id: str,
    client: Optional[str],
    tz_name: str = "America/New_York",
    *,
    db: Optional[Session] = None,
    facility_id: Optional[str] = None,
):
    """Build base filter list: org scope + inbound + date range + no dialer data.

    Date boundaries are converted from the org TZ to UTC in Python so the
    index on call_datetime is used directly (sargable).

    Epic 12 Phase B — when `facility_id` is set (a specific facility is in
    scope), a CTM tracking-number clause is appended so the query only returns
    that facility's calls. `call_level_data.tracking_number IN (<facility's
    numbers>)`, or a `__no_ctm__` sentinel when the facility has none (zero
    rows, never an org-wide leak). `facility_id=None` (all-facilities) adds no
    clause. Requires `db` to build the resolver; callers that pass a
    facility_id must also pass db.
    """
    start_utc = _local_to_utc(start, tz_name)
    end_utc = _local_to_utc(end + timedelta(days=1), tz_name)

    filters = [
        CallLevelData.organization_id == org_id,
        CallLevelData.call_datetime >= start_utc,
        CallLevelData.call_datetime < end_utc,
        CallLevelData.direction == "inbound",
        func.lower(CallLevelData.source).notlike("%outbound%"),
    ]
    if client:
        filters.append(func.lower(CallLevelData.source).like(f"%{client.lower()}%"))
    if facility_id is not None and db is not None:
        resolver = FacilityResolver(db, org_id, prewarmed=False)
        # Scope by tracking_SOURCE, not tracking_number: the Settings
        # facility-mapper assigns CTM sources (ctm_source_facility_mappings),
        # and call_level_data carries that source label. (Mapping by number was
        # the wrong dimension — it ignored the Settings mappings entirely.)
        sources = resolver.get_facility_tracking_sources(facility_id)
        if sources:
            filters.append(CallLevelData.tracking_source.in_(sources))
        else:
            # Facility has no CTM sources mapped — zero rows, never org data.
            filters.append(CallLevelData.tracking_source == "__no_ctm__")
    return filters


def _resolve_dates(
    days: int,
    start_date: Optional[str],
    end_date: Optional[str],
    tz_name: str = "America/New_York",
):
    """Return (start, end) as date objects, with 'today' resolved in the org's TZ."""
    if start_date and end_date:
        try:
            return date.fromisoformat(start_date), date.fromisoformat(end_date)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD.")
    from zoneinfo import ZoneInfo
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("America/New_York")
    today = datetime.now(tz).date()
    return today - timedelta(days=days - 1), today


def _round_or_zero(val, decimals=1):
    """Safely round a nullable numeric value."""
    return round(float(val), decimals) if val else 0


# =============================================================================
# Clients with call data (for client selector dropdown)
# =============================================================================


@router.get("/clients")
async def get_ctm_clients(
    days: int = Query(90, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return distinct client names derived from the source column.

    Only available to internal users. SaaS users are auto-scoped to their org.

    Intentionally org-level (NOT facility-scoped): this is the client-selector
    dropdown source for internal users — facility scoping it would hide
    clients the user can otherwise select. Mirrors how synth_report_api leaves
    /filter-options org-level. The data endpoints (/kpis, /all, etc.) ARE
    facility-scoped.
    """
    if not _is_internal_user(current_user, db):
        return []  # SaaS users don't need the client list

    tz_name = _resolve_org_tz(db, INTERNAL_ORG_ID)
    start, end = _resolve_dates(days, start_date, end_date, tz_name)
    start_utc = _local_to_utc(start, tz_name)
    end_utc = _local_to_utc(end + timedelta(days=1), tz_name)

    try:
        # Extract client name: everything before the first ' - '
        client_expr = func.trim(func.split_part(CallLevelData.source, ' - ', 1))
        rows = (
            db.query(
                client_expr.label("client_name"),
                func.count(CallLevelData.call_id).label("call_count"),
            )
            .filter(
                CallLevelData.organization_id == INTERNAL_ORG_ID,
                CallLevelData.direction == "inbound",
                CallLevelData.call_datetime >= start_utc,
                CallLevelData.call_datetime < end_utc,
                CallLevelData.source.isnot(None),
                CallLevelData.source != "",
            )
            .group_by(client_expr)
            .order_by(func.count(CallLevelData.call_id).desc())
            .all()
        )
        return [
            {"client": r.client_name, "call_count": r.call_count}
            for r in rows
            if r.client_name  # skip empty
        ]
    except Exception as e:
        logger.error(f"CTM clients error: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to fetch CTM clients")


# =============================================================================
# KPIs
# =============================================================================


@router.get("/kpis")
async def get_ctm_kpis(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    client: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
):
    """Aggregate KPI metrics from call_level_data (single query)."""
    org_id, resolved_client = _resolve_scope(client, current_user, db)
    tz_name = _resolve_org_tz(db, org_id)
    start, end = _resolve_dates(days, start_date, end_date, tz_name)
    facility_id = _resolve_facility_scope(x_facility_id)
    f = _base_filters(
        start, end, org_id, resolved_client, tz_name,
        db=db, facility_id=facility_id,
    )

    # Whether the scoped facility actually has CTM tracking SOURCES mapped
    # (ctm_source_facility_mappings — the dimension Settings assigns). Lets the
    # frontend tell apart "no mappings → guide to Settings" from "mapped but no
    # calls in this range → just empty" (the prior empty state always claimed
    # the former). Response key stays `facility_has_ctm_numbers` for FE compat.
    facility_has_ctm_numbers = True
    if facility_id is not None:
        _resolver = FacilityResolver(db, org_id, prewarmed=False)
        facility_has_ctm_numbers = bool(_resolver.get_facility_tracking_sources(facility_id))

    try:
        row = db.query(
            func.count(CallLevelData.call_id).label("total_calls"),
            func.count(distinct(CallLevelData.caller_phone_hash)).label("unique_callers"),
            func.count(case((CallLevelData.call_status == "answered", 1))).label("answered"),
            func.count(case((
                CallLevelData.call_status.in_(["no answer", "hangup", "busy", "canceled"]), 1
            ))).label("missed"),
            func.count(case((
                (CallLevelData.call_status == "answered") & (CallLevelData.call_duration_seconds >= 120), 1
            ))).label("qualified"),
            func.avg(case((
                CallLevelData.call_status == "answered", CallLevelData.call_duration_seconds
            ))).label("avg_duration"),
            func.avg(case((
                CallLevelData.call_status == "answered", CallLevelData.talk_time
            ))).label("avg_talk_time"),
            func.avg(CallLevelData.ring_time).label("avg_ring_time"),
        ).filter(*f).one()

        total = row.total_calls or 0
        answered = int(row.answered or 0)
        missed = int(row.missed or 0)

        answer_rate = round(answered / total * 100, 1) if total > 0 else 0
        miss_rate = round(missed / total * 100, 1) if total > 0 else 0
        avg_duration_seconds = _round_or_zero(row.avg_duration)
        qualified = int(row.qualified or 0)
        qualified_call_rate = round(qualified / total * 100, 1) if total > 0 else 0
        avg_ring_time_seconds = _round_or_zero(row.avg_ring_time)

        # Epic 12 — benchmarks. Resolve org/facility KPI bands and tag the
        # metrics that have a CTM baseline so the dashboard can color the
        # KPI cards. Best-effort — a resolver failure must not break KPIs.
        # Each displayed key now maps to a real-key-aligned ctm baseline
        # (answer_rate / miss_rate / avg_call_duration_seconds / ...), not the
        # legacy connect_rate / voicemail_rate / avg_handle_time_seconds names.
        bands: dict = {}
        try:
            from app.llm.kpi_baselines import band_for, build_baseline_resolver
            _bench = build_baseline_resolver(db, org_id, _resolve_facility_scope(x_facility_id))
            bands = {
                "answer_rate": band_for("ctm", "answer_rate", answer_rate, _bench),
                "miss_rate": band_for("ctm", "miss_rate", miss_rate, _bench),
                "avg_duration_seconds": band_for(
                    "ctm", "avg_call_duration_seconds", avg_duration_seconds, _bench
                ),
                "qualified_call_rate": band_for(
                    "ctm", "qualified_call_rate", qualified_call_rate, _bench
                ),
                "avg_ring_time_seconds": band_for(
                    "ctm", "avg_ring_time_seconds", avg_ring_time_seconds, _bench
                ),
            }
        except Exception:  # noqa: BLE001
            bands = {}

        return {
            "total_calls": total,
            "answered_calls": answered,
            "missed_calls": missed,
            "qualified_calls": qualified,
            "qualified_call_rate": qualified_call_rate,
            "unique_callers": row.unique_callers or 0,
            "answer_rate": answer_rate,
            "miss_rate": miss_rate,
            "avg_duration_seconds": avg_duration_seconds,
            "avg_ring_time_seconds": avg_ring_time_seconds,
            "avg_talk_time_seconds": _round_or_zero(row.avg_talk_time),
            "date_range": {"start": start.isoformat(), "end": end.isoformat()},
            "bands": bands,
            "facility_has_ctm_numbers": facility_has_ctm_numbers,
        }
    except Exception as e:
        logger.error(f"CTM KPIs error: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to fetch CTM KPIs")


# =============================================================================
# Volume Trend (daily)
# =============================================================================


@router.get("/volume-trend")
async def get_volume_trend(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    client: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
):
    """Daily call volume over the date range."""
    org_id, resolved_client = _resolve_scope(client, current_user, db)
    tz_name = _resolve_org_tz(db, org_id)
    start, end = _resolve_dates(days, start_date, end_date, tz_name)
    f = _base_filters(
        start, end, org_id, resolved_client, tz_name,
        db=db, facility_id=_resolve_facility_scope(x_facility_id),
    )

    try:
        rows = (
            db.query(
                cast(_et(CallLevelData.call_datetime, tz_name), Date).label("call_date"),
                func.count(CallLevelData.call_id).label("total"),
                func.count(case((CallLevelData.call_status == "answered", 1))).label("answered"),
                func.count(case((CallLevelData.call_status.in_(["no answer", "hangup", "busy", "canceled"]), 1))).label("missed"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
            )
            .filter(*f)
            .group_by(cast(_et(CallLevelData.call_datetime, tz_name), Date))
            .order_by(cast(_et(CallLevelData.call_datetime, tz_name), Date))
            .all()
        )
        return [
            {
                "date": str(r.call_date),
                "total": r.total,
                "answered": int(r.answered or 0),
                "missed": int(r.missed or 0),
                "avg_duration": _round_or_zero(r.avg_duration),
            }
            for r in rows
        ]
    except Exception as e:
        logger.error(f"CTM volume trend error: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to fetch volume trend")


# =============================================================================
# Call Status
# =============================================================================


@router.get("/call-status")
async def get_call_status(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    client: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
):
    """Breakdown by call_status field."""
    org_id, resolved_client = _resolve_scope(client, current_user, db)
    tz_name = _resolve_org_tz(db, org_id)
    start, end = _resolve_dates(days, start_date, end_date, tz_name)
    f = _base_filters(
        start, end, org_id, resolved_client, tz_name,
        db=db, facility_id=_resolve_facility_scope(x_facility_id),
    )

    try:
        rows = (
            db.query(
                CallLevelData.call_status,
                func.count(CallLevelData.call_id).label("count"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
            )
            .filter(*f)
            .group_by(CallLevelData.call_status)
            .order_by(func.count(CallLevelData.call_id).desc())
            .all()
        )
        return [
            {
                "status": r.call_status or "unknown",
                "count": r.count,
                "avg_duration": _round_or_zero(r.avg_duration),
            }
            for r in rows
        ]
    except Exception as e:
        logger.error(f"CTM call status error: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to fetch call status")


# =============================================================================
# Call Outcomes
# =============================================================================


@router.get("/outcomes")
async def get_call_outcomes(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    client: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
):
    """Breakdown by call_outcome field."""
    org_id, resolved_client = _resolve_scope(client, current_user, db)
    tz_name = _resolve_org_tz(db, org_id)
    start, end = _resolve_dates(days, start_date, end_date, tz_name)
    f = _base_filters(
        start, end, org_id, resolved_client, tz_name,
        db=db, facility_id=_resolve_facility_scope(x_facility_id),
    )

    try:
        rows = (
            db.query(
                CallLevelData.call_outcome,
                func.count(CallLevelData.call_id).label("count"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
            )
            .filter(*f, CallLevelData.call_outcome.isnot(None))
            .group_by(CallLevelData.call_outcome)
            .order_by(func.count(CallLevelData.call_id).desc())
            .all()
        )
        return [
            {
                "outcome": r.call_outcome,
                "count": r.count,
                "avg_duration": _round_or_zero(r.avg_duration),
            }
            for r in rows
        ]
    except Exception as e:
        logger.error(f"CTM outcomes error: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to fetch outcomes")


# =============================================================================
# Tracking Sources
# =============================================================================


@router.get("/tracking-sources")
async def get_tracking_sources(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    limit: int = Query(25, ge=1, le=100),
    client: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
):
    """Performance by tracking_source."""
    org_id, resolved_client = _resolve_scope(client, current_user, db)
    tz_name = _resolve_org_tz(db, org_id)
    start, end = _resolve_dates(days, start_date, end_date, tz_name)
    f = _base_filters(
        start, end, org_id, resolved_client, tz_name,
        db=db, facility_id=_resolve_facility_scope(x_facility_id),
    )

    try:
        rows = (
            db.query(
                CallLevelData.tracking_source,
                func.count(CallLevelData.call_id).label("total_calls"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
                func.sum(CallLevelData.call_duration_seconds).label("total_duration"),
                func.count(distinct(CallLevelData.caller_phone_hash)).label("unique_callers"),
            )
            .filter(*f, CallLevelData.tracking_source.isnot(None))
            .group_by(CallLevelData.tracking_source)
            .order_by(func.count(CallLevelData.call_id).desc())
            .limit(limit)
            .all()
        )
        return [
            {
                "tracking_source": r.tracking_source,
                "total_calls": r.total_calls,
                "avg_duration": _round_or_zero(r.avg_duration),
                "total_duration": int(r.total_duration or 0),
                "unique_callers": r.unique_callers,
            }
            for r in rows
        ]
    except Exception as e:
        logger.error(f"CTM tracking sources error: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to fetch tracking sources")


# =============================================================================
# Tracking Numbers
# =============================================================================


@router.get("/tracking-numbers")
async def get_tracking_numbers(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    limit: int = Query(25, ge=1, le=100),
    client: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
):
    """Performance by tracking_number."""
    org_id, resolved_client = _resolve_scope(client, current_user, db)
    tz_name = _resolve_org_tz(db, org_id)
    start, end = _resolve_dates(days, start_date, end_date, tz_name)
    f = _base_filters(
        start, end, org_id, resolved_client, tz_name,
        db=db, facility_id=_resolve_facility_scope(x_facility_id),
    )

    try:
        rows = (
            db.query(
                CallLevelData.tracking_number,
                CallLevelData.tracking_source,
                func.count(CallLevelData.call_id).label("total_calls"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
                func.count(distinct(CallLevelData.caller_phone_hash)).label("unique_callers"),
            )
            .filter(*f, CallLevelData.tracking_number.isnot(None))
            .group_by(CallLevelData.tracking_number, CallLevelData.tracking_source)
            .order_by(func.count(CallLevelData.call_id).desc())
            .limit(limit)
            .all()
        )
        return [
            {
                "tracking_number": r.tracking_number,
                "tracking_source": r.tracking_source,
                "total_calls": r.total_calls,
                "avg_duration": _round_or_zero(r.avg_duration),
                "unique_callers": r.unique_callers,
            }
            for r in rows
        ]
    except Exception as e:
        logger.error(f"CTM tracking numbers error: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to fetch tracking numbers")


# =============================================================================
# Top Keywords
# =============================================================================


@router.get("/top-keywords")
async def get_top_keywords(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=100),
    client: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
):
    """Top keywords by call volume."""
    org_id, resolved_client = _resolve_scope(client, current_user, db)
    tz_name = _resolve_org_tz(db, org_id)
    start, end = _resolve_dates(days, start_date, end_date, tz_name)
    f = _base_filters(
        start, end, org_id, resolved_client, tz_name,
        db=db, facility_id=_resolve_facility_scope(x_facility_id),
    )

    try:
        rows = (
            db.query(
                CallLevelData.keyword,
                func.count(CallLevelData.call_id).label("call_count"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
            )
            .filter(*f, CallLevelData.keyword.isnot(None), CallLevelData.keyword != "")
            .group_by(CallLevelData.keyword)
            .order_by(func.count(CallLevelData.call_id).desc())
            .limit(limit)
            .all()
        )
        return [
            {
                "keyword": r.keyword,
                "call_count": r.call_count,
                "avg_duration": _round_or_zero(r.avg_duration),
            }
            for r in rows
        ]
    except Exception as e:
        logger.error(f"CTM keywords error: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to fetch keywords")


# =============================================================================
# Agent Performance
# =============================================================================


def _get_agent_wait_times(
    db: Session,
    org_id: str,
    start: date,
    end: date,
    resolved_client: Optional[str],
    facility_id: Optional[str] = None,
) -> dict[str, int]:
    """Compute per-agent wait time using window functions (cached 5 min).

    Uses raw SQL with LAG() to find gaps between consecutive calls per agent.
    Gaps > 10 min are excluded (breaks/off-hours).

    Epic 12 Phase B — when `facility_id` is set, restricts to the facility's
    CTM tracking numbers (resolved via the FacilityResolver cache) so the
    wait-time window is computed only over that facility's calls. The facility
    is part of the cache key so a scoped request never serves an org-wide
    cached result. A facility with no numbers yields zero agents.
    """
    facility_sources: Optional[list[str]] = None
    if facility_id is not None:
        resolver = FacilityResolver(db, org_id, prewarmed=False)
        facility_sources = resolver.get_facility_tracking_sources(facility_id)
        if not facility_sources:
            # No sources mapped → no calls for this facility.
            return {}

    cache_key = generate_cache_key(
        "ctm:agent_wait",
        org=org_id, start=start.isoformat(), end=end.isoformat(),
        client=resolved_client or "", facility=facility_id or "all",
    )
    cached = cache_get(cache_key)
    if cached is not None:
        return cached

    start_utc = _et_to_utc(start)
    end_utc = _et_to_utc(end + timedelta(days=1))

    wait_sql = text("""
        WITH agent_calls AS (
            SELECT
                agent_name,
                call_datetime,
                COALESCE(call_duration_seconds, 0) AS dur,
                LAG(call_datetime + (COALESCE(call_duration_seconds, 0) || ' seconds')::interval)
                    OVER (PARTITION BY agent_name ORDER BY call_datetime) AS prev_call_end
            FROM call_level_data
            WHERE organization_id = :org_id
              AND direction = 'inbound'
              AND LOWER(COALESCE(source, '')) NOT LIKE :outbound_pat
              AND call_datetime >= :start_utc
              AND call_datetime < :end_utc
              AND agent_name IS NOT NULL AND agent_name != ''
              {client_filter}
              {facility_filter}
        ),
        gaps AS (
            SELECT agent_name,
                   GREATEST(EXTRACT(EPOCH FROM (call_datetime - prev_call_end)), 0) AS gap_secs
            FROM agent_calls WHERE prev_call_end IS NOT NULL
        )
        SELECT agent_name,
               COALESCE(SUM(CASE WHEN gap_secs <= :cap THEN gap_secs ELSE 0 END), 0)::bigint AS total_wait_time
        FROM gaps GROUP BY agent_name
    """.format(
        client_filter="AND LOWER(COALESCE(source, '')) LIKE :client_pat" if resolved_client else "",
        facility_filter="AND tracking_source = ANY(:facility_sources)" if facility_sources else "",
    ))
    params: dict = {
        "org_id": org_id, "outbound_pat": "%outbound%",
        "start_utc": start_utc, "end_utc": end_utc,
        "cap": _WAIT_CAP_SECONDS,
    }
    if resolved_client:
        params["client_pat"] = f"%{resolved_client.lower()}%"
    if facility_sources:
        params["facility_sources"] = facility_sources

    wait_rows = db.execute(wait_sql, params).fetchall()
    result = {r.agent_name: int(r.total_wait_time) for r in wait_rows}
    cache_set(cache_key, result, ttl_seconds=_WAIT_TIME_CACHE_TTL)
    return result


@router.get("/agents")
async def get_agent_performance(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    client: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
):
    """Call metrics grouped by agent_name, including idle wait time between calls."""
    org_id, resolved_client = _resolve_scope(client, current_user, db)
    tz_name = _resolve_org_tz(db, org_id)
    start, end = _resolve_dates(days, start_date, end_date, tz_name)
    f = _base_filters(
        start, end, org_id, resolved_client, tz_name,
        db=db, facility_id=_resolve_facility_scope(x_facility_id),
    )

    try:
        rows = (
            db.query(
                CallLevelData.agent_name,
                func.count(CallLevelData.call_id).label("total_calls"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
                func.avg(CallLevelData.talk_time).label("avg_talk_time"),
                func.avg(CallLevelData.likelihood).label("avg_likelihood"),
                func.coalesce(func.sum(CallLevelData.ring_time), 0).label("total_ring_time"),
                func.coalesce(func.sum(CallLevelData.talk_time), 0).label("total_talk_time"),
                func.coalesce(func.sum(CallLevelData.call_duration_seconds), 0).label("total_duration"),
            )
            .filter(*f, CallLevelData.agent_name.isnot(None), CallLevelData.agent_name != "")
            .group_by(CallLevelData.agent_name)
            .order_by(func.count(CallLevelData.call_id).desc())
            .all()
        )

        wait_by_agent = _get_agent_wait_times(
            db, org_id, start, end, resolved_client,
            facility_id=_resolve_facility_scope(x_facility_id),
        )

        return [
            {
                "agent_name": r.agent_name,
                "total_calls": r.total_calls,
                "avg_duration": _round_or_zero(r.avg_duration),
                "avg_talk_time": _round_or_zero(r.avg_talk_time),
                "avg_likelihood": _round_or_zero(r.avg_likelihood),
                "total_ring_time": int(r.total_ring_time),
                "total_talk_time": int(r.total_talk_time),
                "total_duration": int(r.total_duration),
                "total_wait_time": wait_by_agent.get(r.agent_name, 0),
                "total_time": int(r.total_ring_time) + int(r.total_talk_time) + wait_by_agent.get(r.agent_name, 0),
            }
            for r in rows
        ]
    except Exception as e:
        logger.error(f"CTM agents error: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to fetch agent performance")


# =============================================================================
# Geographic Distribution
# =============================================================================


@router.get("/geo")
async def get_geo_distribution(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    limit: int = Query(25, ge=1, le=60),
    client: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
):
    """Call distribution by state."""
    org_id, resolved_client = _resolve_scope(client, current_user, db)
    tz_name = _resolve_org_tz(db, org_id)
    start, end = _resolve_dates(days, start_date, end_date, tz_name)
    f = _base_filters(
        start, end, org_id, resolved_client, tz_name,
        db=db, facility_id=_resolve_facility_scope(x_facility_id),
    )

    try:
        rows = (
            db.query(
                CallLevelData.state,
                func.count(CallLevelData.call_id).label("call_count"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
            )
            .filter(*f, CallLevelData.state.isnot(None), CallLevelData.state != "")
            .group_by(CallLevelData.state)
            .order_by(func.count(CallLevelData.call_id).desc())
            .limit(limit)
            .all()
        )
        total = sum(r.call_count for r in rows)
        return [
            {
                "state": r.state,
                "call_count": r.call_count,
                "percentage": round(r.call_count / total * 100, 1) if total > 0 else 0,
                "avg_duration": _round_or_zero(r.avg_duration),
            }
            for r in rows
        ]
    except Exception as e:
        logger.error(f"CTM geo error: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to fetch geo distribution")


# =============================================================================
# Source Attribution (UTM / GA)
# =============================================================================


@router.get("/attribution")
async def get_attribution(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    limit: int = Query(25, ge=1, le=100),
    client: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
):
    """UTM / GA attribution breakdown from call records."""
    org_id, resolved_client = _resolve_scope(client, current_user, db)
    tz_name = _resolve_org_tz(db, org_id)
    start, end = _resolve_dates(days, start_date, end_date, tz_name)
    f = _base_filters(
        start, end, org_id, resolved_client, tz_name,
        db=db, facility_id=_resolve_facility_scope(x_facility_id),
    )

    try:
        utm_rows = (
            db.query(
                CallLevelData.utm_source, CallLevelData.utm_medium, CallLevelData.utm_campaign,
                func.count(CallLevelData.call_id).label("call_count"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
            )
            .filter(*f, CallLevelData.utm_source.isnot(None))
            .group_by(CallLevelData.utm_source, CallLevelData.utm_medium, CallLevelData.utm_campaign)
            .order_by(func.count(CallLevelData.call_id).desc())
            .limit(limit)
            .all()
        )

        ga_rows = (
            db.query(
                CallLevelData.ga_source, CallLevelData.ga_medium, CallLevelData.ga_campaign,
                func.count(CallLevelData.call_id).label("call_count"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
            )
            .filter(*f, CallLevelData.ga_source.isnot(None))
            .group_by(CallLevelData.ga_source, CallLevelData.ga_medium, CallLevelData.ga_campaign)
            .order_by(func.count(CallLevelData.call_id).desc())
            .limit(limit)
            .all()
        )

        return {
            "utm": [
                {"source": r.utm_source, "medium": r.utm_medium, "campaign": r.utm_campaign,
                 "call_count": r.call_count, "avg_duration": _round_or_zero(r.avg_duration)}
                for r in utm_rows
            ],
            "ga": [
                {"source": r.ga_source, "medium": r.ga_medium, "campaign": r.ga_campaign,
                 "call_count": r.call_count, "avg_duration": _round_or_zero(r.avg_duration)}
                for r in ga_rows
            ],
        }
    except Exception as e:
        logger.error(f"CTM attribution error: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to fetch attribution")


# =============================================================================
# First Call Analysis
# =============================================================================


@router.get("/first-call")
async def get_first_call_analysis(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    client: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
):
    """First-time vs repeat caller analysis."""
    org_id, resolved_client = _resolve_scope(client, current_user, db)
    tz_name = _resolve_org_tz(db, org_id)
    start, end = _resolve_dates(days, start_date, end_date, tz_name)
    f = _base_filters(
        start, end, org_id, resolved_client, tz_name,
        db=db, facility_id=_resolve_facility_scope(x_facility_id),
    )

    try:
        rows = (
            db.query(
                CallLevelData.is_first_call,
                func.count(CallLevelData.call_id).label("call_count"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
                func.avg(CallLevelData.likelihood).label("avg_likelihood"),
            )
            .filter(*f, CallLevelData.is_first_call.isnot(None))
            .group_by(CallLevelData.is_first_call)
            .all()
        )

        first = next((r for r in rows if r.is_first_call), None)
        repeat = next((r for r in rows if not r.is_first_call), None)
        total = (first.call_count if first else 0) + (repeat.call_count if repeat else 0)

        return {
            "first_call_count": first.call_count if first else 0,
            "repeat_call_count": repeat.call_count if repeat else 0,
            "total": total,
            "first_call_rate": round((first.call_count if first else 0) / total * 100, 1) if total > 0 else 0,
            "first_call_avg_duration": _round_or_zero(first.avg_duration if first else None),
            "repeat_call_avg_duration": _round_or_zero(repeat.avg_duration if repeat else None),
            "first_call_avg_likelihood": _round_or_zero(first.avg_likelihood if first else None),
            "repeat_call_avg_likelihood": _round_or_zero(repeat.avg_likelihood if repeat else None),
        }
    except Exception as e:
        logger.error(f"CTM first call error: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to fetch first call analysis")


# =============================================================================
# Recent Call Log
# =============================================================================


@router.get("/calls")
async def get_recent_calls(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    call_status: Optional[str] = Query(None),
    agent_name: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    client: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
):
    """Paginated recent call log with key fields."""
    org_id, resolved_client = _resolve_scope(client, current_user, db)
    tz_name = _resolve_org_tz(db, org_id)
    start, end = _resolve_dates(days, start_date, end_date, tz_name)
    f = _base_filters(
        start, end, org_id, resolved_client, tz_name,
        db=db, facility_id=_resolve_facility_scope(x_facility_id),
    )

    if call_status:
        f.append(CallLevelData.call_status == call_status)
    if agent_name:
        f.append(CallLevelData.agent_name == agent_name)

    try:
        total = db.query(func.count(CallLevelData.call_id)).filter(*f).scalar() or 0

        rows = (
            db.query(
                CallLevelData.call_id,
                CallLevelData.call_datetime,
                CallLevelData.call_status,
                CallLevelData.call_duration_seconds,
                CallLevelData.talk_time,
                CallLevelData.ring_time,
                CallLevelData.call_outcome,
                CallLevelData.agent_name,
                CallLevelData.tracking_source,
                CallLevelData.tracking_number,
                CallLevelData.keyword,
                CallLevelData.state,
                CallLevelData.is_first_call,
                CallLevelData.likelihood,
                CallLevelData.utm_source,
                CallLevelData.utm_medium,
                CallLevelData.utm_campaign,
                CallLevelData.source,
                CallLevelData.recording_url,
            )
            .filter(*f)
            .order_by(CallLevelData.call_datetime.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )

        calls = [
            {
                "call_id": r.call_id,
                "call_datetime": r.call_datetime.isoformat() if r.call_datetime else None,
                "call_status": r.call_status,
                "call_duration_seconds": r.call_duration_seconds,
                "talk_time": r.talk_time,
                "ring_time": r.ring_time,
                "call_outcome": r.call_outcome,
                "agent_name": r.agent_name,
                "tracking_source": r.tracking_source,
                "tracking_number": r.tracking_number,
                "keyword": r.keyword,
                "state": r.state,
                "is_first_call": r.is_first_call,
                "likelihood": r.likelihood,
                "utm_source": r.utm_source,
                "utm_medium": r.utm_medium,
                "utm_campaign": r.utm_campaign,
                "source": r.source,
                "recording_url": r.recording_url,
            }
            for r in rows
        ]

        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size,
            "calls": calls,
        }
    except Exception as e:
        logger.error(f"CTM call log error: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to fetch call log")


# =============================================================================
# Likelihood Score Distribution
# =============================================================================


@router.get("/likelihood")
async def get_likelihood_distribution(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    client: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
):
    """Distribution of CTM likelihood scores (0-100) in buckets of 10."""
    org_id, resolved_client = _resolve_scope(client, current_user, db)
    tz_name = _resolve_org_tz(db, org_id)
    start, end = _resolve_dates(days, start_date, end_date, tz_name)
    f = _base_filters(
        start, end, org_id, resolved_client, tz_name,
        db=db, facility_id=_resolve_facility_scope(x_facility_id),
    )

    try:
        bucket_expr = case(
            (CallLevelData.likelihood == 100, 100),
            else_=func.floor(CallLevelData.likelihood / 10).cast(IntType) * 10,
        )
        rows = (
            db.query(bucket_expr.label("bucket"), func.count(CallLevelData.call_id).label("cnt"))
            .filter(*f, CallLevelData.likelihood.isnot(None))
            .group_by(bucket_expr)
            .order_by(bucket_expr)
            .all()
        )
        bucket_labels = {i: f"{i}-{i+9}" for i in range(0, 100, 10)}
        bucket_labels[100] = "100"
        counts = {label: 0 for label in bucket_labels.values()}
        for r in rows:
            b = int(r.bucket)
            label = bucket_labels.get(b)
            if label:
                counts[label] = r.cnt
        return [{"range": label, "count": counts[label]} for label in bucket_labels.values()]
    except Exception as e:
        logger.error(f"CTM likelihood error: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to fetch likelihood distribution")


# =============================================================================
# Agent Profile — detailed view for a single agent
# =============================================================================


@router.get("/agents/{agent_name_path}")
async def get_agent_profile(
    agent_name_path: str,
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    client: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
):
    """Full profile for a single agent: KPIs, daily trend, status breakdown,
    top keywords, top sources, geo, hourly heatmap, and recent calls.

    Cached for 2 minutes to avoid repeated expensive queries.
    """
    agent_name = unquote(agent_name_path)
    org_id, resolved_client = _resolve_scope(client, current_user, db)
    tz_name = _resolve_org_tz(db, org_id)
    start, end = _resolve_dates(days, start_date, end_date, tz_name)

    # Check cache first. Facility is part of the key (Epic 12 Phase B) so a
    # facility-scoped request never serves an org-wide cached profile.
    facility_id = _resolve_facility_scope(x_facility_id)
    cache_key = generate_cache_key(
        "ctm:agent_profile",
        org=org_id, agent=agent_name,
        start=start.isoformat(), end=end.isoformat(), client=resolved_client or "",
        facility=facility_id or "all",
    )
    cached = cache_get(cache_key)
    if cached is not None:
        return cached

    f = _base_filters(
        start, end, org_id, resolved_client, tz_name,
        db=db, facility_id=facility_id,
    )
    f.append(CallLevelData.agent_name == agent_name)

    try:
        # --- KPIs: single conditional-aggregation query instead of 8 round-trips ---
        kpi_row = db.query(
            func.count(CallLevelData.call_id).label("total"),
            func.count(distinct(CallLevelData.caller_phone_hash)).label("unique_callers"),
            func.count(case((CallLevelData.call_status == "answered", 1))).label("answered"),
            func.count(case((
                CallLevelData.call_status.in_(["no answer", "hangup", "busy", "canceled"]), 1
            ))).label("missed"),
            func.count(case((
                (CallLevelData.call_status == "answered") & (CallLevelData.call_duration_seconds >= 120), 1
            ))).label("qualified"),
            func.count(case((CallLevelData.is_first_call == True, 1))).label("first_calls"),
            func.avg(case((CallLevelData.call_status == "answered", CallLevelData.call_duration_seconds))).label("avg_duration"),
            func.avg(case((CallLevelData.call_status == "answered", CallLevelData.talk_time))).label("avg_talk_time"),
            func.avg(case((CallLevelData.call_status == "answered", CallLevelData.ring_time))).label("avg_ring_time"),
            func.avg(case((CallLevelData.call_status == "answered", CallLevelData.likelihood))).label("avg_likelihood"),
            func.sum(case((CallLevelData.call_status == "answered", CallLevelData.call_duration_seconds), else_=0)).label("total_duration"),
            func.sum(case((CallLevelData.call_status == "answered", CallLevelData.talk_time), else_=0)).label("total_talk_time"),
            func.sum(case((CallLevelData.call_status == "answered", CallLevelData.ring_time), else_=0)).label("total_ring_time"),
        ).filter(*f).one()

        total = kpi_row.total or 0
        if total == 0:
            raise HTTPException(status_code=404, detail=f"No calls found for agent '{agent_name}'")

        answered = int(kpi_row.answered or 0)
        missed = int(kpi_row.missed or 0)
        qualified = int(kpi_row.qualified or 0)

        kpis = {
            "total_calls": total,
            "answered_calls": answered,
            "missed_calls": missed,
            "qualified_calls": qualified,
            "unique_callers": kpi_row.unique_callers or 0,
            "first_calls": int(kpi_row.first_calls or 0),
            "answer_rate": round(answered / total * 100, 1) if total > 0 else 0,
            "miss_rate": round(missed / total * 100, 1) if total > 0 else 0,
            "qualification_rate": round(qualified / answered * 100, 1) if answered > 0 else 0,
            "avg_duration_seconds": _round_or_zero(kpi_row.avg_duration),
            "avg_talk_time_seconds": _round_or_zero(kpi_row.avg_talk_time),
            "avg_ring_time_seconds": _round_or_zero(kpi_row.avg_ring_time),
            "avg_likelihood": _round_or_zero(kpi_row.avg_likelihood),
            "total_duration": int(kpi_row.total_duration or 0),
            "total_talk_time": int(kpi_row.total_talk_time or 0),
            "total_ring_time": int(kpi_row.total_ring_time or 0),
            "date_range": {"start": start.isoformat(), "end": end.isoformat()},
        }

        # --- Daily volume trend ---
        daily_rows = (
            db.query(
                cast(_et(CallLevelData.call_datetime, tz_name), Date).label("call_date"),
                func.count(CallLevelData.call_id).label("total"),
                func.count(case((CallLevelData.call_status == "answered", 1))).label("answered"),
                func.count(case((CallLevelData.call_status.in_(["no answer", "hangup", "busy", "canceled"]), 1))).label("missed"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
            )
            .filter(*f)
            .group_by(cast(_et(CallLevelData.call_datetime, tz_name), Date))
            .order_by(cast(_et(CallLevelData.call_datetime, tz_name), Date))
            .all()
        )
        daily_trend = [
            {
                "date": str(r.call_date),
                "total": r.total,
                "answered": int(r.answered or 0),
                "missed": int(r.missed or 0),
                "avg_duration": _round_or_zero(r.avg_duration),
            }
            for r in daily_rows
        ]

        # --- Call status breakdown ---
        status_rows = (
            db.query(
                CallLevelData.call_status,
                func.count(CallLevelData.call_id).label("count"),
            )
            .filter(*f)
            .group_by(CallLevelData.call_status)
            .order_by(func.count(CallLevelData.call_id).desc())
            .all()
        )
        status_breakdown = [
            {"status": r.call_status or "unknown", "count": r.count}
            for r in status_rows
        ]

        # --- Outcomes breakdown ---
        outcome_rows = (
            db.query(
                CallLevelData.call_outcome,
                func.count(CallLevelData.call_id).label("count"),
            )
            .filter(*f, CallLevelData.call_outcome.isnot(None))
            .group_by(CallLevelData.call_outcome)
            .order_by(func.count(CallLevelData.call_id).desc())
            .all()
        )
        outcomes = [
            {"outcome": r.call_outcome, "count": r.count}
            for r in outcome_rows
        ]

        # --- Top keywords ---
        kw_rows = (
            db.query(
                CallLevelData.keyword,
                func.count(CallLevelData.call_id).label("call_count"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
            )
            .filter(*f, CallLevelData.keyword.isnot(None), CallLevelData.keyword != "")
            .group_by(CallLevelData.keyword)
            .order_by(func.count(CallLevelData.call_id).desc())
            .limit(15)
            .all()
        )
        top_keywords = [
            {"keyword": r.keyword, "call_count": r.call_count,
             "avg_duration": _round_or_zero(r.avg_duration)}
            for r in kw_rows
        ]

        # --- Top tracking sources ---
        src_rows = (
            db.query(
                CallLevelData.tracking_source,
                func.count(CallLevelData.call_id).label("call_count"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
            )
            .filter(*f, CallLevelData.tracking_source.isnot(None))
            .group_by(CallLevelData.tracking_source)
            .order_by(func.count(CallLevelData.call_id).desc())
            .limit(10)
            .all()
        )
        top_sources = [
            {"source": r.tracking_source, "call_count": r.call_count,
             "avg_duration": _round_or_zero(r.avg_duration)}
            for r in src_rows
        ]

        # --- Geographic distribution ---
        geo_rows = (
            db.query(
                CallLevelData.state,
                func.count(CallLevelData.call_id).label("call_count"),
            )
            .filter(*f, CallLevelData.state.isnot(None), CallLevelData.state != "")
            .group_by(CallLevelData.state)
            .order_by(func.count(CallLevelData.call_id).desc())
            .limit(15)
            .all()
        )
        geo_total = sum(r.call_count for r in geo_rows)
        geo = [
            {"state": r.state, "call_count": r.call_count,
             "percentage": round(r.call_count / geo_total * 100, 1) if geo_total > 0 else 0}
            for r in geo_rows
        ]

        # --- Hourly heatmap (hour of day in ET) ---
        hour_expr = func.extract("hour", _et(CallLevelData.call_datetime, tz_name))
        dow_expr = func.extract("dow", _et(CallLevelData.call_datetime, tz_name))  # 0=Sun
        heatmap_rows = (
            db.query(
                dow_expr.label("dow"),
                hour_expr.label("hour"),
                func.count(CallLevelData.call_id).label("count"),
            )
            .filter(*f)
            .group_by(dow_expr, hour_expr)
            .order_by(dow_expr, hour_expr)
            .all()
        )
        hourly_heatmap = [
            {"dow": int(r.dow), "hour": int(r.hour), "count": r.count}
            for r in heatmap_rows
        ]

        # --- Hourly totals (for simple bar chart) ---
        hourly_rows = (
            db.query(
                hour_expr.label("hour"),
                func.count(CallLevelData.call_id).label("count"),
            )
            .filter(*f)
            .group_by(hour_expr)
            .order_by(hour_expr)
            .all()
        )
        hourly_totals = {int(r.hour): r.count for r in hourly_rows}
        hourly_distribution = [
            {"hour": h, "count": hourly_totals.get(h, 0)}
            for h in range(24)
        ]

        # --- Likelihood distribution ---
        lk_bucket = case(
            (CallLevelData.likelihood == 100, 100),
            else_=func.floor(CallLevelData.likelihood / 10).cast(IntType) * 10,
        )
        lk_rows = (
            db.query(lk_bucket.label("bucket"), func.count(CallLevelData.call_id).label("cnt"))
            .filter(*f, CallLevelData.likelihood.isnot(None))
            .group_by(lk_bucket)
            .order_by(lk_bucket)
            .all()
        )
        bucket_labels = {i: f"{i}-{i+9}" for i in range(0, 100, 10)}
        bucket_labels[100] = "100"
        lk_counts = {label: 0 for label in bucket_labels.values()}
        for r in lk_rows:
            b = int(r.bucket)
            label = bucket_labels.get(b)
            if label:
                lk_counts[label] = r.cnt
        likelihood_dist = [{"range": lbl, "count": lk_counts[lbl]} for lbl in bucket_labels.values()]

        # --- Recent calls (last 20) ---
        recent_rows = (
            db.query(
                CallLevelData.call_id,
                CallLevelData.call_datetime,
                CallLevelData.call_status,
                CallLevelData.call_duration_seconds,
                CallLevelData.talk_time,
                CallLevelData.ring_time,
                CallLevelData.call_outcome,
                CallLevelData.tracking_source,
                CallLevelData.keyword,
                CallLevelData.state,
                CallLevelData.is_first_call,
                CallLevelData.likelihood,
                CallLevelData.recording_url,
            )
            .filter(*f)
            .order_by(CallLevelData.call_datetime.desc())
            .limit(20)
            .all()
        )
        recent_calls = [
            {
                "call_id": r.call_id,
                "call_datetime": r.call_datetime.isoformat() if r.call_datetime else None,
                "call_status": r.call_status,
                "call_duration_seconds": r.call_duration_seconds,
                "talk_time": r.talk_time,
                "ring_time": r.ring_time,
                "call_outcome": r.call_outcome,
                "tracking_source": r.tracking_source,
                "keyword": r.keyword,
                "state": r.state,
                "is_first_call": r.is_first_call,
                "likelihood": r.likelihood,
                "recording_url": r.recording_url,
            }
            for r in recent_rows
        ]

        result = {
            "agent_name": agent_name,
            "kpis": kpis,
            "daily_trend": daily_trend,
            "status_breakdown": status_breakdown,
            "outcomes": outcomes,
            "top_keywords": top_keywords,
            "top_sources": top_sources,
            "geo": geo,
            "hourly_heatmap": hourly_heatmap,
            "hourly_distribution": hourly_distribution,
            "likelihood_distribution": likelihood_dist,
            "recent_calls": recent_calls,
        }

        cache_set(cache_key, result, ttl_seconds=_DASHBOARD_CACHE_TTL)
        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"CTM agent profile error for '{agent_name}': {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to fetch agent profile")


# =============================================================================
# Batch endpoint — all dashboard data in ONE request (cached 2 min)
# =============================================================================


@router.get("/all")
async def get_all_dashboard_data(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    client: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
):
    """Return ALL dashboard sections in a single response.

    Cached for 2 minutes. KPIs computed via conditional aggregation in one query.
    Date boundaries converted from ET→UTC in Python for index-friendly filtering.
    """
    org_id, resolved_client = _resolve_scope(client, current_user, db)
    tz_name = _resolve_org_tz(db, org_id)
    start, end = _resolve_dates(days, start_date, end_date, tz_name)

    # Check cache first. Facility is part of the key (Epic 12 Phase B) so a
    # facility-scoped request never serves an org-wide cached dashboard.
    facility_id = _resolve_facility_scope(x_facility_id)
    cache_key = generate_cache_key(
        "ctm:all",
        org=org_id, start=start.isoformat(), end=end.isoformat(), client=resolved_client or "",
        facility=facility_id or "all",
    )
    cached = cache_get(cache_key)
    if cached is not None:
        return cached

    f = _base_filters(
        start, end, org_id, resolved_client, tz_name,
        db=db, facility_id=facility_id,
    )

    try:
        # ── KPIs: one query instead of six ────────────────────────────
        kpi_row = db.query(
            func.count(CallLevelData.call_id).label("total_calls"),
            func.count(distinct(CallLevelData.caller_phone_hash)).label("unique_callers"),
            func.count(case((CallLevelData.call_status == "answered", 1))).label("answered"),
            func.count(case((
                CallLevelData.call_status.in_(["no answer", "hangup", "busy", "canceled"]), 1
            ))).label("missed"),
            func.count(case((
                (CallLevelData.call_status == "answered") & (CallLevelData.call_duration_seconds >= 120), 1
            ))).label("qualified"),
            func.avg(case((
                CallLevelData.call_status == "answered", CallLevelData.call_duration_seconds
            ))).label("avg_duration"),
            func.avg(case((
                CallLevelData.call_status == "answered", CallLevelData.talk_time
            ))).label("avg_talk_time"),
            func.avg(CallLevelData.ring_time).label("avg_ring_time"),
        ).filter(*f).one()

        total = kpi_row.total_calls or 0
        answered = int(kpi_row.answered or 0)
        missed = int(kpi_row.missed or 0)

        kpis = {
            "total_calls": total,
            "answered_calls": answered,
            "missed_calls": missed,
            "qualified_calls": int(kpi_row.qualified or 0),
            "unique_callers": kpi_row.unique_callers or 0,
            "answer_rate": round(answered / total * 100, 1) if total > 0 else 0,
            "miss_rate": round(missed / total * 100, 1) if total > 0 else 0,
            "avg_duration_seconds": _round_or_zero(kpi_row.avg_duration),
            "avg_ring_time_seconds": _round_or_zero(kpi_row.avg_ring_time),
            "avg_talk_time_seconds": _round_or_zero(kpi_row.avg_talk_time),
            "date_range": {"start": start.isoformat(), "end": end.isoformat()},
        }

        # ── Volume trend (daily) ──────────────────────────────────────
        vt_rows = (
            db.query(
                cast(_et(CallLevelData.call_datetime, tz_name), Date).label("call_date"),
                func.count(CallLevelData.call_id).label("total"),
                func.count(case((CallLevelData.call_status == "answered", 1))).label("answered"),
                func.count(case((CallLevelData.call_status.in_(["no answer", "hangup", "busy", "canceled"]), 1))).label("missed"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
            )
            .filter(*f)
            .group_by(cast(_et(CallLevelData.call_datetime, tz_name), Date))
            .order_by(cast(_et(CallLevelData.call_datetime, tz_name), Date))
            .all()
        )
        volume_trend = [
            {
                "date": str(r.call_date),
                "total": r.total,
                "answered": int(r.answered or 0),
                "missed": int(r.missed or 0),
                "avg_duration": _round_or_zero(r.avg_duration),
            }
            for r in vt_rows
        ]

        # ── Call status breakdown ─────────────────────────────────────
        cs_rows = (
            db.query(
                CallLevelData.call_status,
                func.count(CallLevelData.call_id).label("count"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
            )
            .filter(*f)
            .group_by(CallLevelData.call_status)
            .order_by(func.count(CallLevelData.call_id).desc())
            .all()
        )
        call_status = [
            {"status": r.call_status or "unknown", "count": r.count,
             "avg_duration": _round_or_zero(r.avg_duration)}
            for r in cs_rows
        ]

        # ── Tracking sources ──────────────────────────────────────────
        ts_rows = (
            db.query(
                CallLevelData.tracking_source,
                func.count(CallLevelData.call_id).label("total_calls"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
                func.sum(CallLevelData.call_duration_seconds).label("total_duration"),
                func.count(distinct(CallLevelData.caller_phone_hash)).label("unique_callers"),
            )
            .filter(*f, CallLevelData.tracking_source.isnot(None))
            .group_by(CallLevelData.tracking_source)
            .order_by(func.count(CallLevelData.call_id).desc())
            .limit(25)
            .all()
        )
        tracking_sources = [
            {
                "tracking_source": r.tracking_source,
                "total_calls": r.total_calls,
                "avg_duration": _round_or_zero(r.avg_duration),
                "total_duration": int(r.total_duration or 0),
                "unique_callers": r.unique_callers,
            }
            for r in ts_rows
        ]

        # ── Tracking numbers ──────────────────────────────────────────
        tn_rows = (
            db.query(
                CallLevelData.tracking_number,
                CallLevelData.tracking_source,
                func.count(CallLevelData.call_id).label("total_calls"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
                func.count(distinct(CallLevelData.caller_phone_hash)).label("unique_callers"),
            )
            .filter(*f, CallLevelData.tracking_number.isnot(None))
            .group_by(CallLevelData.tracking_number, CallLevelData.tracking_source)
            .order_by(func.count(CallLevelData.call_id).desc())
            .limit(25)
            .all()
        )
        tracking_numbers = [
            {
                "tracking_number": r.tracking_number,
                "tracking_source": r.tracking_source,
                "total_calls": r.total_calls,
                "avg_duration": _round_or_zero(r.avg_duration),
                "unique_callers": r.unique_callers,
            }
            for r in tn_rows
        ]

        # ── Top keywords ──────────────────────────────────────────────
        kw_rows = (
            db.query(
                CallLevelData.keyword,
                func.count(CallLevelData.call_id).label("call_count"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
            )
            .filter(*f, CallLevelData.keyword.isnot(None), CallLevelData.keyword != "")
            .group_by(CallLevelData.keyword)
            .order_by(func.count(CallLevelData.call_id).desc())
            .limit(20)
            .all()
        )
        top_keywords = [
            {"keyword": r.keyword, "call_count": r.call_count,
             "avg_duration": _round_or_zero(r.avg_duration)}
            for r in kw_rows
        ]

        # ── Agents ────────────────────────────────────────────────────
        ag_rows = (
            db.query(
                CallLevelData.agent_name,
                func.count(CallLevelData.call_id).label("total_calls"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
                func.avg(CallLevelData.talk_time).label("avg_talk_time"),
                func.avg(CallLevelData.likelihood).label("avg_likelihood"),
                func.coalesce(func.sum(CallLevelData.ring_time), 0).label("total_ring_time"),
                func.coalesce(func.sum(CallLevelData.talk_time), 0).label("total_talk_time"),
                func.coalesce(func.sum(CallLevelData.call_duration_seconds), 0).label("total_duration"),
            )
            .filter(*f, CallLevelData.agent_name.isnot(None), CallLevelData.agent_name != "")
            .group_by(CallLevelData.agent_name)
            .order_by(func.count(CallLevelData.call_id).desc())
            .all()
        )

        wait_by_agent = _get_agent_wait_times(
            db, org_id, start, end, resolved_client,
            facility_id=_resolve_facility_scope(x_facility_id),
        )

        agents = [
            {
                "agent_name": r.agent_name,
                "total_calls": r.total_calls,
                "avg_duration": _round_or_zero(r.avg_duration),
                "avg_talk_time": _round_or_zero(r.avg_talk_time),
                "avg_likelihood": _round_or_zero(r.avg_likelihood),
                "total_ring_time": int(r.total_ring_time),
                "total_talk_time": int(r.total_talk_time),
                "total_duration": int(r.total_duration),
                "total_wait_time": wait_by_agent.get(r.agent_name, 0),
                "total_time": int(r.total_ring_time) + int(r.total_talk_time) + wait_by_agent.get(r.agent_name, 0),
            }
            for r in ag_rows
        ]

        # ── Geo ────────────────────────────────────────────────���──────
        geo_rows = (
            db.query(
                CallLevelData.state,
                func.count(CallLevelData.call_id).label("call_count"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
            )
            .filter(*f, CallLevelData.state.isnot(None), CallLevelData.state != "")
            .group_by(CallLevelData.state)
            .order_by(func.count(CallLevelData.call_id).desc())
            .limit(25)
            .all()
        )
        geo_total = sum(r.call_count for r in geo_rows)
        geo = [
            {"state": r.state, "call_count": r.call_count,
             "percentage": round(r.call_count / geo_total * 100, 1) if geo_total > 0 else 0,
             "avg_duration": _round_or_zero(r.avg_duration)}
            for r in geo_rows
        ]

        # ── Attribution ───────────────────────────────────────────────
        utm_rows = (
            db.query(
                CallLevelData.utm_source, CallLevelData.utm_medium, CallLevelData.utm_campaign,
                func.count(CallLevelData.call_id).label("call_count"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
            )
            .filter(*f, CallLevelData.utm_source.isnot(None))
            .group_by(CallLevelData.utm_source, CallLevelData.utm_medium, CallLevelData.utm_campaign)
            .order_by(func.count(CallLevelData.call_id).desc())
            .limit(25)
            .all()
        )
        ga_rows = (
            db.query(
                CallLevelData.ga_source, CallLevelData.ga_medium, CallLevelData.ga_campaign,
                func.count(CallLevelData.call_id).label("call_count"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
            )
            .filter(*f, CallLevelData.ga_source.isnot(None))
            .group_by(CallLevelData.ga_source, CallLevelData.ga_medium, CallLevelData.ga_campaign)
            .order_by(func.count(CallLevelData.call_id).desc())
            .limit(25)
            .all()
        )
        attribution = {
            "utm": [
                {"source": r.utm_source, "medium": r.utm_medium, "campaign": r.utm_campaign,
                 "call_count": r.call_count, "avg_duration": _round_or_zero(r.avg_duration)}
                for r in utm_rows
            ],
            "ga": [
                {"source": r.ga_source, "medium": r.ga_medium, "campaign": r.ga_campaign,
                 "call_count": r.call_count, "avg_duration": _round_or_zero(r.avg_duration)}
                for r in ga_rows
            ],
        }

        # ── First call analysis ───────────────────────────────────────
        fc_rows = (
            db.query(
                CallLevelData.is_first_call,
                func.count(CallLevelData.call_id).label("call_count"),
                func.avg(CallLevelData.call_duration_seconds).label("avg_duration"),
                func.avg(CallLevelData.likelihood).label("avg_likelihood"),
            )
            .filter(*f, CallLevelData.is_first_call.isnot(None))
            .group_by(CallLevelData.is_first_call)
            .all()
        )
        first = next((r for r in fc_rows if r.is_first_call), None)
        repeat = next((r for r in fc_rows if not r.is_first_call), None)
        fc_total = (first.call_count if first else 0) + (repeat.call_count if repeat else 0)
        first_call = {
            "first_call_count": first.call_count if first else 0,
            "repeat_call_count": repeat.call_count if repeat else 0,
            "total": fc_total,
            "first_call_rate": round((first.call_count if first else 0) / fc_total * 100, 1) if fc_total > 0 else 0,
            "first_call_avg_duration": _round_or_zero(first.avg_duration if first else None),
            "repeat_call_avg_duration": _round_or_zero(repeat.avg_duration if repeat else None),
            "first_call_avg_likelihood": _round_or_zero(first.avg_likelihood if first else None),
            "repeat_call_avg_likelihood": _round_or_zero(repeat.avg_likelihood if repeat else None),
        }

        # ── Likelihood distribution ───────────────────────────────────
        lk_bucket = case(
            (CallLevelData.likelihood == 100, 100),
            else_=func.floor(CallLevelData.likelihood / 10).cast(IntType) * 10,
        )
        lk_rows = (
            db.query(lk_bucket.label("bucket"), func.count(CallLevelData.call_id).label("cnt"))
            .filter(*f, CallLevelData.likelihood.isnot(None))
            .group_by(lk_bucket)
            .order_by(lk_bucket)
            .all()
        )
        bucket_labels = {i: f"{i}-{i+9}" for i in range(0, 100, 10)}
        bucket_labels[100] = "100"
        lk_counts = {label: 0 for label in bucket_labels.values()}
        for r in lk_rows:
            b = int(r.bucket)
            label = bucket_labels.get(b)
            if label:
                lk_counts[label] = r.cnt
        likelihood = [{"range": lbl, "count": lk_counts[lbl]} for lbl in bucket_labels.values()]

        result = {
            "kpis": kpis,
            "volume_trend": volume_trend,
            "call_status": call_status,
            "tracking_sources": tracking_sources,
            "tracking_numbers": tracking_numbers,
            "top_keywords": top_keywords,
            "agents": agents,
            "geo": geo,
            "attribution": attribution,
            "first_call": first_call,
            "likelihood": likelihood,
        }

        cache_set(cache_key, result, ttl_seconds=_DASHBOARD_CACHE_TTL)
        return result
    except Exception as e:
        logger.error(f"CTM /all batch error: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to fetch dashboard data")
