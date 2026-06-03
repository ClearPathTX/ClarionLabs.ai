"""
CRM API - Lead and Call Management Module

Features:
- Lead CRUD with full Salesforce parity
- Call tracking and analytics
- B.E.N./VOB integration for eligibility checks
- Campaign performance analytics
- Geographic and conversion analytics
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.sqlalchemy_models import Organization, User
from .helpers import get_user_or_api_key, get_org_id_for_user, get_member_role, is_biller_role, apply_facility_filter

from .leads import router as leads_router
from .calls import router as calls_router
from .vob import router as vob_router
from .vob_records import router as vob_records_router
from .analytics import router as analytics_router
from .exports import router as exports_router
from .notes import router as notes_router
from .tasks import router as tasks_router
from .contacts import router as contacts_router
from .list_views import router as list_views_router
from .custom_fields import router as custom_fields_router
from .duplicates import router as duplicates_router
from .timeline import router as timeline_router
from .audit_history import router as audit_history_router
from .picklists import router as picklists_router
from .files import lead_files_router, vob_files_router
from .workflows import router as workflows_router
from .ctm_lead_sync import router as ctm_lead_sync_router
from .team_groups import router as team_groups_router
from .pre_screen import router as pre_screen_router
from .opportunities import router as opportunities_router
from .prospects import router as prospects_router
from .followers import router as followers_router
from .lead_messenger import router as lead_messenger_router
from .my_facilities import router as my_facilities_router
from .settings import router as settings_router


# ── Biller-gate dependency ──────────────────────────────────────────
# Applied to all non-VOB routers so biller-role users are restricted
# to VOB endpoints only.

async def _reject_biller_dep(
    user: Optional[User] = Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
):
    """FastAPI dependency that blocks biller-role users from non-VOB routes."""
    if user is None:
        return  # API-key auth — no restrictions
    org_id = get_org_id_for_user(user, db)
    if org_id and get_member_role(user, org_id, db) == 'biller':
        raise HTTPException(status_code=403, detail="Biller role can only access VOB endpoints")

_no_biller = [Depends(_reject_biller_dep)]


# Create main router with prefix
router = APIRouter(prefix="/crm", tags=["CRM"])

# ── VOB routes — biller-accessible ──────────────────────────────────
router.include_router(vob_router)
router.include_router(vob_records_router)
router.include_router(vob_files_router)

# ── All other routes — biller blocked ───────────────────────────────
router.include_router(leads_router, dependencies=_no_biller)
router.include_router(calls_router, dependencies=_no_biller)
router.include_router(analytics_router, dependencies=_no_biller)
router.include_router(exports_router, dependencies=_no_biller)
router.include_router(notes_router, dependencies=_no_biller)
router.include_router(tasks_router, dependencies=_no_biller)
router.include_router(contacts_router, dependencies=_no_biller)
router.include_router(list_views_router, dependencies=_no_biller)
router.include_router(custom_fields_router, dependencies=_no_biller)
router.include_router(duplicates_router, dependencies=_no_biller)
router.include_router(timeline_router, dependencies=_no_biller)
router.include_router(audit_history_router, dependencies=_no_biller)
router.include_router(picklists_router, dependencies=_no_biller)
router.include_router(lead_files_router, dependencies=_no_biller)
router.include_router(workflows_router, dependencies=_no_biller)
router.include_router(ctm_lead_sync_router)  # webhook — authenticates via verify_ctm_webhook_hmac, must NOT be wrapped in _no_biller (which requires user JWT)
router.include_router(team_groups_router, dependencies=_no_biller)
router.include_router(pre_screen_router, dependencies=_no_biller)
router.include_router(prospects_router, dependencies=_no_biller)
router.include_router(opportunities_router, dependencies=_no_biller)
router.include_router(followers_router, dependencies=_no_biller)
router.include_router(lead_messenger_router, dependencies=_no_biller)
router.include_router(my_facilities_router, dependencies=_no_biller)
router.include_router(settings_router, dependencies=_no_biller)


# ── Home bundle endpoint (perf Win 4) ───────────────────────────────
# Collapse the 8 parallel API calls CRM Home's first useEffect fires
# (analytics x2, my-tasks, task-stats, contact-stats, my-leads, conversion
# timeseries, opportunities-by-stage) into a single round trip. Browsers
# cap at 6 concurrent connections per host, so the original waterfall
# took 2 waves + per-request HTTPS overhead even when each query was
# fast. The bundle saves ~250-500ms of fixed cost regardless of caching.
#
# Implementation note: each sub-call runs against the same DB session and
# each individual failure is caught + returned as None so a problem in
# one widget doesn't blow up the whole CRM Home render. The wrapped
# Pydantic models are serialized via .model_dump() so the response is a
# plain dict the frontend already knows how to consume.

@router.get("/home/bundle")
async def get_crm_home_bundle(
    quarter_start: Optional[str] = None,
    today: Optional[str] = None,
    spark_from: Optional[str] = None,
    spark_interval: str = "day",
    my_tasks_page_size: int = 200,
    my_leads_page_size: int = 50,
    user=Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
):
    """Aggregate the 8 mount-time fetches CRM Home needs into one response.

    Query params let the caller pass through date windows that previously
    each sub-endpoint took as its own params. All are optional with safe
    defaults; the frontend passes them so the server uses the rep's
    timezone-aware quarter / day calculations.

    The handler tolerates per-widget failures — every sub-result is
    wrapped in try/except and returned as `None` if the call errored,
    matching the `.catch(() => null)` shape of the original frontend
    waterfall.
    """
    from datetime import datetime as _dt, date as _date, timedelta as _td

    org_id = get_org_id_for_user(user, db)
    today_d: Optional[_date] = None
    quarter_d: Optional[_date] = None
    spark_d: Optional[_date] = None
    try:
        today_d = _dt.fromisoformat(today).date() if today else _dt.utcnow().date()
        quarter_d = _dt.fromisoformat(quarter_start).date() if quarter_start else None
        spark_d = _dt.fromisoformat(spark_from).date() if spark_from else (today_d - _td(days=7))
    except Exception:
        # Bad date strings — fall back to defaults. The widgets that depend
        # on them just won't see a date filter; analytics returns its
        # all-time numbers in that case.
        today_d = _dt.utcnow().date()
        spark_d = today_d - _td(days=7)
        quarter_d = None

    out: dict = {}

    # ── 1. Overall analytics (all-time)
    out["analytics_overall"] = await _safe_bundle_call(
        "analytics_overall",
        lambda: _bundle_get_analytics(db, user, date_from=None, date_to=None),
    )

    # ── 2. Quarter-to-date analytics
    if quarter_d:
        out["analytics_quarter"] = await _safe_bundle_call(
            "analytics_quarter",
            lambda: _bundle_get_analytics(
                db, user,
                date_from=_dt.combine(quarter_d, _dt.min.time()),
                date_to=_dt.combine(today_d, _dt.max.time()),
            ),
        )
    else:
        out["analytics_quarter"] = None

    # ── 3. My tasks (200)
    out["my_tasks"] = await _safe_bundle_call(
        "my_tasks",
        lambda: _bundle_get_my_tasks(db, user, page_size=my_tasks_page_size),
    )

    # ── 4. Task stats
    out["task_stats"] = await _safe_bundle_call(
        "task_stats",
        lambda: _bundle_get_task_stats(db, user, org_id),
    )

    # ── 5. Contact stats
    out["contact_stats"] = await _safe_bundle_call(
        "contact_stats",
        lambda: _bundle_get_contact_stats(db, user, org_id),
    )

    # ── 6. My leads (50)
    out["my_leads"] = await _safe_bundle_call(
        "my_leads",
        lambda: _bundle_get_my_leads(db, user, page_size=my_leads_page_size),
    )

    # ── 7. Conversion timeseries (7d sparkline)
    out["conversion_spark7"] = await _safe_bundle_call(
        "conversion_spark7",
        lambda: _bundle_get_conversion_ts(
            db, user,
            date_from=_dt.combine(spark_d, _dt.min.time()) if spark_d else None,
            date_to=_dt.combine(today_d, _dt.max.time()) if today_d else None,
            interval=spark_interval,
        ),
    )

    # ── 8. Opportunities by stage
    out["opps_by_stage"] = await _safe_bundle_call(
        "opps_by_stage",
        lambda: _bundle_get_opps_by_stage(db, user),
    )

    return out


async def _safe_bundle_call(name: str, coro_factory):
    """Run a sub-call, swallow + log any error, return None on failure.

    The factory pattern (callable that returns a coroutine) lets us
    catch errors raised even before the coroutine begins executing.
    """
    try:
        return await coro_factory()
    except Exception as exc:
        # Don't log at error level — many sub-calls legitimately return
        # nothing for orgs that don't have data yet, and we don't want
        # to spam CloudWatch with non-actionable warnings.
        from loguru import logger as _log
        _log.debug(f"[crm_home_bundle] sub-call '{name}' failed: {exc}")
        return None


# Per-widget composition helpers. Each calls the actual handler function
# with stub Request/auth objects so the existing logic + caching paths
# fire just as if the frontend had called each endpoint directly.
async def _bundle_get_analytics(db, user, date_from, date_to):
    from app.routes.crm.analytics import get_crm_analytics
    from unittest.mock import MagicMock
    req = MagicMock()
    req.client = MagicMock(host="bundle")
    result = await get_crm_analytics(
        request=req,
        date_from=date_from,
        date_to=date_to,
        app_db=db,
        db=db,
        user=user,
    )
    return result.model_dump(mode="json") if hasattr(result, "model_dump") else result


async def _bundle_get_my_tasks(db, user, page_size):
    from app.routes.crm.tasks import get_my_tasks
    from unittest.mock import MagicMock
    req = MagicMock()
    req.client = MagicMock(host="bundle")
    result = await get_my_tasks(
        request=req,
        status=None,
        bucket=None,
        include_done=False,
        overdue_only=False,
        page=1,
        page_size=page_size,
        app_db=db,
        db=db,
        user=user,
    )
    return result.model_dump(mode="json") if hasattr(result, "model_dump") else result


async def _bundle_get_task_stats(db, user, org_id):
    from app.routes.crm.tasks import get_task_stats
    from unittest.mock import MagicMock
    req = MagicMock()
    req.client = MagicMock(host="bundle")
    result = await get_task_stats(request=req, app_db=db, db=db, user=user)
    return result.model_dump(mode="json") if hasattr(result, "model_dump") else result


async def _bundle_get_contact_stats(db, user, org_id):
    from app.routes.crm.contacts import get_contact_stats
    result = await get_contact_stats(app_db=db, db=db, user=user)
    return result.model_dump(mode="json") if hasattr(result, "model_dump") else result


async def _bundle_get_my_leads(db, user, page_size):
    from app.routes.crm.leads import get_my_leads
    from unittest.mock import MagicMock
    req = MagicMock()
    req.client = MagicMock(host="bundle")
    # get_my_leads has many optional filter params; pass page_size and
    # accept its defaults for everything else.
    return await get_my_leads(
        request=req,
        page=1,
        page_size=page_size,
        owner="all",
        created="all",
        app_db=db,
        db=db,
        user=user,
    )


async def _bundle_get_conversion_ts(db, user, date_from, date_to, interval):
    from app.routes.crm.analytics import get_conversion_timeseries
    result = await get_conversion_timeseries(
        date_from=date_from,
        date_to=date_to,
        interval=interval,
        app_db=db,
        db=db,
        user=user,
    )
    return result.model_dump(mode="json") if hasattr(result, "model_dump") else result


async def _bundle_get_opps_by_stage(db, user):
    from app.routes.crm.opportunities import opportunities_by_stage
    from unittest.mock import MagicMock
    req = MagicMock()
    req.client = MagicMock(host="bundle")
    return await opportunities_by_stage(request=req, db=db, auth=user)


# ── Lightweight org CRM config endpoint ─────────────────────────────
@router.get("/config")
async def get_crm_config(
    user=Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
):
    """Return CRM-specific org settings + user role for the current user's organization."""
    org_id = get_org_id_for_user(user, db)
    role = get_member_role(user, org_id, db) if org_id else "viewer"
    defaults = {"skip_prospect_stage": False, "disable_lead_delete": False, "user_role": role}
    if not org_id:
        return defaults
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        return defaults
    crm_settings = (org.settings or {}).get("crm", {})
    return {
        "skip_prospect_stage": crm_settings.get("skip_prospect_stage", False),
        "disable_lead_delete": crm_settings.get("disable_lead_delete", False),
        "facility_contact_email": crm_settings.get("facility_contact_email", ""),
        # Business Development inbox — emailed automatically on every
        # Refer Out so BD can track outgoing referrals without depending
        # on the rep to remember to cc them.
        "business_development_email": crm_settings.get("business_development_email", ""),
        "quarterly_admit_target": crm_settings.get("quarterly_admit_target", 18),
        "user_role": role,
    }


# ── Seller Hub: Quota endpoint ──────────────────────────────────────
@router.get("/quota")
async def get_crm_quota(
    user=Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
):
    """Return quarterly admit quota progress for the current user's organization."""
    from datetime import datetime, timedelta
    from sqlalchemy import func as sa_func, or_
    from app.models.crm_models import CRMLead

    org_id = get_org_id_for_user(user, db)
    now = datetime.utcnow()
    q_month = (now.month - 1) // 3 * 3 + 1
    quarter_start = datetime(now.year, q_month, 1)
    quarter_end = datetime(now.year, q_month + 3, 1) if q_month + 3 <= 12 else datetime(now.year + 1, (q_month + 3) - 12, 1)
    quarter_length = (quarter_end - quarter_start).days
    days_left = max(0, (quarter_end - now).days)
    elapsed_days = quarter_length - days_left

    # Get target from org settings
    target = 18
    if org_id:
        org = db.query(Organization).filter(Organization.id == org_id).first()
        if org:
            target = (org.settings or {}).get("crm", {}).get("quarterly_admit_target", 18)

    # Use admitted_at (backfilled from date_of_commitment/updated_at for legacy data)
    # COALESCE handles pre-migration rows where admitted_at is still NULL
    admit_ts = sa_func.coalesce(CRMLead.admitted_at, CRMLead.date_of_commitment, CRMLead.updated_at)
    not_deleted = or_(CRMLead.is_deleted == False, CRMLead.is_deleted.is_(None))

    # Count admitted this quarter (excluding soft-deleted)
    q = db.query(sa_func.count()).select_from(CRMLead).filter(
        CRMLead.admitted == True,
        not_deleted,
        admit_ts >= quarter_start,
        admit_ts < quarter_end,
    )
    if org_id:
        q = q.filter(CRMLead.organization_id == org_id)
    q = apply_facility_filter(q, user, db, CRMLead)
    current = q.scalar() or 0

    # Weekly admits for histogram (last 8 weeks + current partial week)
    eight_weeks_ago = now - timedelta(weeks=8)
    weekly_q = (
        db.query(
            sa_func.date_trunc('week', admit_ts).label("week"),
            sa_func.count().label("cnt"),
        )
        .filter(
            CRMLead.admitted == True,
            not_deleted,
            admit_ts >= eight_weeks_ago,
        )
    )
    if org_id:
        weekly_q = weekly_q.filter(CRMLead.organization_id == org_id)
    weekly_q = apply_facility_filter(weekly_q, user, db, CRMLead)
    weekly_rows = weekly_q.group_by("week").order_by("week").all()
    weekly = [{"week": str(r.week)[:10], "count": r.cnt} for r in weekly_rows]

    # Pace: how far along vs. where you should be at this point in the quarter
    elapsed_pct = round(elapsed_days / max(quarter_length, 1) * 100)
    expected_at_this_point = round(target * elapsed_pct / 100)
    progress_pct = round((current / max(target, 1)) * 100)
    pace_delta = current - expected_at_this_point

    return {
        "target": target,
        "current": current,
        "days_left": days_left,
        "quarter_length": quarter_length,
        "quarter": f"Q{(now.month - 1) // 3 + 1}",
        "progress_pct": progress_pct,
        "pace_delta": pace_delta,
        "weekly": weekly,
    }


# ── Seller Hub: Signals endpoint ────────────────────────────────────
@router.get("/signals")
async def get_crm_signals(
    user=Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
):
    """Return prioritized AI-generated action items for the Seller Hub."""
    from datetime import datetime, timedelta
    from sqlalchemy import func as sa_func, or_
    from app.models.crm_models import CRMLead
    from app.models.sqlalchemy_models import CRMVOBRecord

    org_id = get_org_id_for_user(user, db)
    now = datetime.utcnow()
    signals = []
    not_deleted = or_(CRMLead.is_deleted == False, CRMLead.is_deleted.is_(None))

    if not org_id:
        return {"signals": signals}

    # 1. Stalled VOBs — sent/in_progress status older than 24h
    stalled_cutoff = now - timedelta(hours=24)
    stalled_vobs = (
        db.query(sa_func.count())
        .select_from(CRMVOBRecord)
        .filter(
            CRMVOBRecord.organization_id == org_id,
            CRMVOBRecord.status.in_(["sent", "in_progress"]),
            CRMVOBRecord.updated_at < stalled_cutoff,
        )
        .scalar() or 0
    )
    if stalled_vobs > 0:
        signals.append({
            "kind": "alert",
            "text": f"{stalled_vobs} VOB{'s' if stalled_vobs != 1 else ''} stalled for 24+ hours — payor follow-up needed.",
            "action": "View VOB queue",
            "action_path": "/vob-dashboard",
            "priority": 1,
        })

    # 2. Untouched inquiries (new leads with no activity, created > 6h ago)
    sla_cutoff = now - timedelta(hours=6)
    untouched_q = (
        db.query(sa_func.count())
        .select_from(CRMLead)
        .filter(
            CRMLead.organization_id == org_id,
            not_deleted,
            CRMLead.last_activity_at.is_(None),
            CRMLead.created_at < sla_cutoff,
            CRMLead.created_at >= now - timedelta(days=7),
        )
    )
    untouched_q = apply_facility_filter(untouched_q, user, db, CRMLead)
    untouched = untouched_q.scalar() or 0
    if untouched > 0:
        signals.append({
            "kind": "alert",
            "text": f"{untouched} new inquir{'ies' if untouched != 1 else 'y'} untouched past 6h — first-touch SLA at risk.",
            "action": "Open queue",
            "action_path": "/prospects",
            "priority": 2,
        })

    # 3. Cooling prospects (last touch 48-168h ago, exclude leads in active
    #    VOB workflow — those are waiting on insurance, not truly cooling)
    cool_start = now - timedelta(hours=168)
    cool_end = now - timedelta(hours=48)
    active_vob_statuses = ['vob_pending', 'pending_vob', 'vob_sent', 'pending_approval']
    cooling_q = (
        db.query(sa_func.count())
        .select_from(CRMLead)
        .filter(
            CRMLead.organization_id == org_id,
            not_deleted,
            CRMLead.last_activity_at.between(cool_start, cool_end),
            CRMLead.admitted == False,
            ~CRMLead.status.in_(active_vob_statuses),
        )
    )
    cooling_q = apply_facility_filter(cooling_q, user, db, CRMLead)
    cooling = cooling_q.scalar() or 0
    if cooling > 0:
        signals.append({
            "kind": "heads-up",
            "text": f"{cooling} prospect{'s' if cooling != 1 else ''} cooling — no touch in 2-7 days.",
            "action": "View cooling",
            "action_path": "/my-prospects",
            "priority": 3,
        })

    # 4. VOB failures needing re-run
    denied_vobs = (
        db.query(sa_func.count())
        .select_from(CRMVOBRecord)
        .filter(
            CRMVOBRecord.organization_id == org_id,
            CRMVOBRecord.status == "denied",
            CRMVOBRecord.updated_at >= now - timedelta(days=7),
        )
        .scalar() or 0
    )
    if denied_vobs > 0:
        signals.append({
            "kind": "heads-up",
            "text": f"{denied_vobs} VOB{'s' if denied_vobs != 1 else ''} denied this week — check for secondary insurance.",
            "action": "View denied",
            "action_path": "/vob-dashboard",
            "priority": 4,
        })

    # 5. Wins — quarterly admit rate (not all-time, which barely moves)
    #    Both numerator and denominator use created_at >= quarter_start so
    #    the rate stays bounded (carry-over admits from prior quarters don't
    #    inflate the numerator beyond the denominator).
    q_month = (now.month - 1) // 3 * 3 + 1
    quarter_start = datetime(now.year, q_month, 1)

    q_total_q = (
        db.query(sa_func.count()).select_from(CRMLead)
        .filter(CRMLead.organization_id == org_id, not_deleted, CRMLead.created_at >= quarter_start)
    )
    q_total_q = apply_facility_filter(q_total_q, user, db, CRMLead)
    q_total = q_total_q.scalar() or 0

    q_admitted_q = (
        db.query(sa_func.count()).select_from(CRMLead)
        .filter(CRMLead.organization_id == org_id, CRMLead.admitted == True, not_deleted, CRMLead.created_at >= quarter_start)
    )
    q_admitted_q = apply_facility_filter(q_admitted_q, user, db, CRMLead)
    q_admitted = q_admitted_q.scalar() or 0

    if q_total > 0 and q_admitted > 0:
        rate = round(q_admitted / q_total * 100)
        if rate >= 15:
            signals.append({
                "kind": "win",
                "text": f"Q{(now.month - 1) // 3 + 1} admit rate at {rate}% ({q_admitted}/{q_total}) — keep the momentum.",
                "action": None,
                "action_path": None,
                "priority": 10,
            })

    signals.sort(key=lambda s: s["priority"])
    return {"signals": signals}


# ── Seller Hub: Narration endpoint (Claude Haiku) ───────────────────
@router.get("/narration")
async def get_crm_narration(
    user=Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
):
    """Generate a one-sentence AI narration for the Seller Hub hero banner.

    Uses Claude Haiku for speed (~300ms). Falls back to a template if the
    LLM call fails. Cached per org for 5 minutes to avoid redundant LLM calls.
    """
    from datetime import datetime, timedelta
    from sqlalchemy import func as sa_func, or_
    from app.models.crm_models import CRMLead
    from app.models.sqlalchemy_models import CRMVOBRecord
    from app.services.cache_service import cache_get, cache_set

    org_id = get_org_id_for_user(user, db)
    now = datetime.utcnow()

    if not org_id:
        return {"narration": "Add your first prospect to get started.", "source": "template"}

    # Check Redis cache first (5-min TTL per org)
    cache_key = f"crm:narration:{org_id}"
    cached = cache_get(cache_key)
    if cached:
        return cached

    not_deleted = or_(CRMLead.is_deleted == False, CRMLead.is_deleted.is_(None))

    # Gather lightweight context
    total = db.query(sa_func.count()).select_from(CRMLead).filter(
        CRMLead.organization_id == org_id,
        not_deleted,
    ).scalar() or 0

    admitted = db.query(sa_func.count()).select_from(CRMLead).filter(
        CRMLead.organization_id == org_id, CRMLead.admitted == True,
        not_deleted,
    ).scalar() or 0

    # Use 24h cutoff — consistent with signals endpoint
    stalled_vobs = db.query(sa_func.count()).select_from(CRMVOBRecord).filter(
        CRMVOBRecord.organization_id == org_id,
        CRMVOBRecord.status.in_(["sent", "in_progress"]),
        CRMVOBRecord.updated_at < now - timedelta(hours=24),
    ).scalar() or 0

    cooling = db.query(sa_func.count()).select_from(CRMLead).filter(
        CRMLead.organization_id == org_id,
        not_deleted,
        CRMLead.last_activity_at.between(now - timedelta(hours=168), now - timedelta(hours=48)),
        CRMLead.admitted == False,
    ).scalar() or 0

    overdue_tasks_count = 0
    try:
        from app.models.crm_models import CRMTask
        overdue_tasks_count = db.query(sa_func.count()).select_from(CRMTask).filter(
            CRMTask.organization_id == org_id,
            CRMTask.status != "done",
            CRMTask.due_date < now.date(),
        ).scalar() or 0
    except Exception:
        pass

    # Top prospect needing attention — anonymized for LLM context (HIPAA)
    top_prospect = None
    try:
        top = (
            db.query(CRMLead.contact_name, CRMLead.last_activity_at, CRMLead.lead_score)
            .filter(
                CRMLead.organization_id == org_id,
                not_deleted,
                CRMLead.last_activity_at.between(now - timedelta(hours=168), now - timedelta(hours=12)),
                CRMLead.admitted == False,
            )
            .order_by(CRMLead.lead_score.desc().nullslast())
            .first()
        )
        if top and top.contact_name:
            hrs = int((now - top.last_activity_at).total_seconds() / 3600) if top.last_activity_at else 0
            # Anonymize: use "top prospect" label + score for Claude, keep real name for template fallback only
            top_prospect = {
                "score": top.lead_score or 0,
                "hours_since_touch": hrs,
                "_name": top.contact_name,  # Internal only — NOT sent to LLM
            }
    except Exception:
        pass

    # Context sent to Claude — no PII (no patient names, no insurance names)
    context = {
        "total_pipeline": total,
        "admitted": admitted,
        "stalled_vobs": stalled_vobs,
        "cooling_prospects": cooling,
        "overdue_tasks": overdue_tasks_count,
        "top_prospect_score": top_prospect["score"] if top_prospect else None,
        "top_prospect_idle_hours": top_prospect["hours_since_touch"] if top_prospect else None,
    }

    # Try Claude Haiku for a natural narration
    try:
        from app.llm.llm_service import ClaudeService

        claude = ClaudeService()
        response = await claude.client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=120,
            system=(
                "You are Clarion, an AI admissions coach for behavioral health facilities. "
                "Generate ONE concise sentence (max 30 words) summarizing what the seller "
                "should focus on right now. Be direct and actionable. Use specific numbers. "
                "No greetings or filler. Never include patient names."
            ),
            messages=[{"role": "user", "content": f"Pipeline context: {context}"}],
        )
        narration = response.content[0].text.strip()
        result = {"narration": narration, "source": "claude"}
    except Exception as e:
        from loguru import logger
        logger.debug(f"Narration LLM fallback: {e}")
        # Template fallback — can use real name since it stays server-side → client (not sent to LLM)
        parts = []
        if stalled_vobs > 0:
            parts.append(f"{stalled_vobs} VOB{'s' if stalled_vobs != 1 else ''} need eyes")
        if cooling > 0:
            parts.append(f"{cooling} prospect{'s' if cooling != 1 else ''} cooling")
        if overdue_tasks_count > 0:
            parts.append(f"{overdue_tasks_count} overdue task{'s' if overdue_tasks_count != 1 else ''}")
        if top_prospect:
            parts.append(f"Start with {top_prospect['_name']}")
        narration = ". ".join(parts) + "." if parts else f"{total} prospects in pipeline, {admitted} admitted."
        result = {"narration": narration, "source": "template"}

    # Cache for 5 minutes (all users in same org see the same narration)
    cache_set(cache_key, result, ttl_seconds=300)
    return result
