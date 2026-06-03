"""
CRM Analytics API endpoints.

Provides endpoints for CRM analytics, conversion funnels, campaign performance,
call analytics, geographic analytics, and filter options.
"""

import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import and_, case, distinct, func, or_
from sqlalchemy.orm import Session

from app.middleware.rate_limiting import limiter as _limiter

from .helpers import (
    get_user_or_api_key,
    get_org_id_for_user,
    get_optional_facility_context,
    apply_facility_id_scope,
)
from app.core.facility_context import FacilityContext
from .schemas import (
    CRMAnalytics,
    ConversionFunnel,
    CampaignPerformanceSummary,
    CallAnalytics,
    CallDurationByCampaign,
    CallAnswerRateByHour,
    CallDurationAdmissionCorrelation,
    GeographicAnalytics,
    StateAnalytics,
    CityAnalytics,
    ConversionTimeseries,
    ConversionTimeseriesPoint,
    LeadGeographicAnalytics,
    LeadGeographicState,
    ActivitySummary,
    ActivityTimeseries,
    ActivityTimeseriesPoint,
    TeamPerformance,
    TeamMemberPerformance,
    StageTransitions,
    StageTransitionSummary,
)
from app.db.session import get_db  # CallLevelData, CampaignPerformance stay in clarion_postgres
from app.models.crm_models import CRMLead, CRMNote, CRMTask, CRMLeadStageTransition
from app.models.sqlalchemy_models import User, CallLevelData, CampaignPerformance
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.services.cache_service import cache_get, cache_set


logger = logging.getLogger(__name__)

router = APIRouter(tags=["CRM - Analytics"])


# =============================================================================
# Analytics result cache
# =============================================================================
# 2026-05-29: opening CRM Home fires two get_crm_analytics() calls in parallel
# (overall + quarter-to-date) — each does 4 GROUP BYs over crm_enhancement,
# taking ~1.5s at Flagler scale. Reps see ~3 seconds of "loading" before any
# CRM widget renders.
#
# Wrap the entire response object in Redis. Keys are per-org and per-date-range
# so different reps don't leak data and different time windows don't collide.
# 60s TTL matches the CRM Home polling cadence — fresh-enough numbers without
# making every page-load a 1.5s wait.
#
# We DON'T cache when the response is empty / errored / orgless — those are
# transient states we want to retry, not freeze.
_ANALYTICS_CACHE_TTL_SECONDS = 60


def _analytics_cache_key(prefix: str, org_id: str, **filters) -> str:
    """Stable Redis key for an analytics response.

    `prefix` distinguishes endpoints (e.g. 'crm_analytics' vs
    'conversion_ts'); `org_id` scopes per tenant; remaining filters
    (date_from, date_to, granularity, etc.) become sorted key=value
    fragments. Date params are ISO-stringified by the caller.
    """
    parts = [prefix, org_id]
    for k in sorted(filters.keys()):
        v = filters[k]
        if v is None or v == "":
            continue
        parts.append(f"{k}={v}")
    return "crm_analytics:" + ":".join(parts)


def _require_analytics_auth(user: Optional[User], org_id: Optional[str]) -> None:
    """Guard: analytics endpoints require a logged-in user with an org membership.

    API-key callers (user=None) and users with no org membership are rejected.
    This prevents unauthenticated or cross-org data leaks on all analytics routes.
    """
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required for CRM analytics")
    if not org_id:
        raise HTTPException(status_code=403, detail="No organization membership found")


@router.get("/analytics/overview", response_model=CRMAnalytics)
@_limiter.limit("10/minute")
async def get_crm_analytics(
    request: Request,
    date_from: Optional[datetime] = Query(None, description="Filter from date"),
    date_to: Optional[datetime] = Query(None, description="Filter to date"),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """
    Get CRM overview analytics.

    Performance note: this endpoint previously ran 6+ separate COUNT / GROUP BY
    queries. For large orgs (1.8M+ rows) that hammered the DB — the 2026-04-20
    load test measured p50 8.6s and RDS CPU 88%. Collapsed to 4 round trips
    (1 scalar aggregate + 3 GROUP BYs). The aggregate uses COUNT(CASE WHEN ...)
    so each metric is a single scan-with-predicate instead of a separate scan
    per metric. Expected 5-10× speedup at the same row volume.
    """
    try:
        org_id = get_org_id_for_user(user, app_db)
        _require_analytics_auth(user, org_id)

        # 60s Redis cache. CRM Home fires two get_crm_analytics() calls in
        # parallel (overall + quarter), each ~1.5s at Flagler scale —
        # caching saves up to 3s on every CRM Home mount. Key includes
        # the date window so different ranges don't collide.
        cache_key = _analytics_cache_key(
            "crm_analytics",
            org_id,
            date_from=date_from.isoformat() if date_from else None,
            date_to=date_to.isoformat() if date_to else None,
        )
        cached = cache_get(cache_key)
        if cached is not None:
            return CRMAnalytics(**cached)

        # Build the org + date filter once; reused across all queries so
        # each one is a single predicate-pushdown pass over the created-at index.
        seven_days_ago = datetime.now() - timedelta(days=7)
        # Terminal statuses and pre-pipeline prospects excluded so that
        # bulk-imported historical data doesn't inflate the KPI numbers.
        # Case-insensitive comparison: Salesforce imports may use 'Disqualified',
        # 'Closed_Lost', etc.  func.lower() normalises before the IN check.
        _EXCLUDED_STATUSES = (
            'closed_lost', 'disqualified', 'closed_won', 'inactive', 'deleted', 'lost',
            'prospect',
        )
        # Whitelist CRM-native lead_id prefixes — Salesforce IDs (00Q...),
        # CTM IDs (CTM-...), and SF-IMPORT-* are all external data.
        _crm_native = or_(
            func.coalesce(CRMLead.lead_id, '').like('PROSPECT-%'),
            func.coalesce(CRMLead.lead_id, '').like('MANUAL-%'),
            func.coalesce(CRMLead.lead_id, '').like('IMPORT-%'),
        )
        base_filters = [
            or_(CRMLead.is_deleted == False, CRMLead.is_deleted.is_(None)),
            func.lower(func.coalesce(CRMLead.status, '')).notin_(_EXCLUDED_STATUSES),
            _crm_native,
        ]
        if org_id:
            base_filters.append(CRMLead.organization_id == org_id)
        # Substrate facility_id filter (Epic 12 Phase 3.7)
        if facility_ctx is not None and facility_ctx.facility_id is not None:
            base_filters.append(CRMLead.facility_id == facility_ctx.facility_id)
        if date_from:
            base_filters.append(CRMLead.lead_created_at >= date_from)
        if date_to:
            base_filters.append(CRMLead.lead_created_at <= date_to)

        # Query 1 — aggregate all scalar counts in a single row.
        # Each COUNT(CASE WHEN ...) shares the same scan of crm_enhancement.
        agg = db.query(
            func.count(CRMLead.id).label("total"),
            func.count(case((CRMLead.vob_verified == True, 1))).label("vob_verified"),
            func.count(case((CRMLead.admitted == True, 1))).label("admitted"),
            func.count(case((CRMLead.lead_created_at >= seven_days_ago, 1))).label("recent"),
        )
        if base_filters:
            agg = agg.filter(and_(*base_filters))
        row = agg.one()
        total_leads = row.total or 0
        vob_verified_count = row.vob_verified or 0
        admitted_count = row.admitted or 0
        recent_activity_count = row.recent or 0

        # Query 2 — status histogram (can't collapse; GROUP BY produces N rows)
        status_query = db.query(
            CRMLead.status,
            func.count(CRMLead.id)
        )
        if base_filters:
            status_query = status_query.filter(and_(*base_filters))
        leads_by_status = {
            status: count
            for status, count in status_query.group_by(CRMLead.status).all()
            if status
        }

        # Query 3 — source histogram
        source_query = db.query(
            CRMLead.lead_source,
            func.count(CRMLead.id)
        )
        if base_filters:
            source_query = source_query.filter(and_(*base_filters))
        leads_by_source = {
            source: count
            for source, count in source_query.group_by(CRMLead.lead_source).all()
            if source
        }

        # Query 4 — VOB status histogram
        vob_status_query = db.query(
            CRMLead.vob_status,
            func.count(CRMLead.id)
        ).filter(
            CRMLead.vob_status.isnot(None),
            CRMLead.vob_status != '',
        )
        if base_filters:
            vob_status_query = vob_status_query.filter(and_(*base_filters))
        vob_by_status = {
            status: count
            for status, count in vob_status_query.group_by(CRMLead.vob_status).all()
            if status
        }

        # Calculate rates (as decimals 0.0-1.0, not percentages)
        vob_rate = (vob_verified_count / total_leads) if total_leads > 0 else 0
        admission_rate = (admitted_count / total_leads) if total_leads > 0 else 0
        conversion_rate = admission_rate  # Same as admission rate for now

        response = CRMAnalytics(
            total_leads=total_leads,
            vob_verified_count=vob_verified_count,
            admitted_count=admitted_count,
            vob_rate=round(vob_rate, 2),
            admission_rate=round(admission_rate, 2),
            conversion_rate=round(conversion_rate, 2),
            leads_by_status=leads_by_status,
            leads_by_source=leads_by_source,
            recent_activity_count=recent_activity_count,
            vob_by_status=vob_by_status,
        )
        # Cache the dict form (Pydantic .model_dump()) so cache_get can
        # rehydrate without keeping the model class in the cache layer.
        # Skip caching empty responses — those indicate transient issues
        # (rare, but if a query returned 0 rows from a misconfigured
        # filter we don't want to freeze that for 60s).
        if total_leads > 0:
            try:
                cache_set(
                    cache_key,
                    response.model_dump(mode="json"),
                    ttl_seconds=_ANALYTICS_CACHE_TTL_SECONDS,
                )
            except Exception as cache_err:
                # Cache write failure should never break the response.
                logger.warning(f"[crm_analytics] cache write failed: {cache_err}")
        return response

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching CRM analytics: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching analytics: {str(e)}")


@router.get("/analytics/funnel", response_model=ConversionFunnel)
async def get_conversion_funnel(
    date_from: Optional[datetime] = Query(None, description="Filter from date"),
    date_to: Optional[datetime] = Query(None, description="Filter to date"),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """
    Get conversion funnel data
    """
    try:
        org_id = get_org_id_for_user(user, app_db)
        _require_analytics_auth(user, org_id)

        query = db.query(CRMLead).filter(
            or_(CRMLead.is_deleted == False, CRMLead.is_deleted.is_(None)),
            func.lower(func.coalesce(CRMLead.status, '')) != 'call_only',
            or_(
                func.coalesce(CRMLead.lead_id, '').like('PROSPECT-%'),
                func.coalesce(CRMLead.lead_id, '').like('MANUAL-%'),
                func.coalesce(CRMLead.lead_id, '').like('IMPORT-%'),
            ),
        )

        if org_id:
            query = query.filter(CRMLead.organization_id == org_id)
        # Substrate facility_id filter (Epic 12 Phase 3.7)
        query = apply_facility_id_scope(query, CRMLead, facility_ctx)

        if date_from:
            query = query.filter(CRMLead.lead_created_at >= date_from)
        if date_to:
            query = query.filter(CRMLead.lead_created_at <= date_to)

        total_leads = query.count()

        # "contacted" = any status other than 'new' (case-insensitive).
        # Previously compared against "New Lead" which never matched.
        contacted = query.filter(
            func.lower(func.coalesce(CRMLead.status, '')) != 'new'
        ).count()
        vob_verified = query.filter(CRMLead.vob_verified == True).count()
        admitted = query.filter(CRMLead.admitted == True).count()

        # Calculate conversion rates
        conversion_rates = {
            "lead_to_contact": (contacted / total_leads * 100) if total_leads > 0 else 0,
            "contact_to_vob": (vob_verified / contacted * 100) if contacted > 0 else 0,
            "vob_to_admit": (admitted / vob_verified * 100) if vob_verified > 0 else 0,
            "lead_to_admit": (admitted / total_leads * 100) if total_leads > 0 else 0,
        }

        return ConversionFunnel(
            total_leads=total_leads,
            contacted=contacted,
            vob_verified=vob_verified,
            admitted=admitted,
            conversion_rates={k: round(v, 2) for k, v in conversion_rates.items()}
        )

    except Exception as e:
        logger.error(f"Error fetching conversion funnel: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching funnel: {str(e)}")


@router.get("/analytics/campaigns", response_model=List[CampaignPerformanceSummary])
async def get_campaign_performance(
    days: Optional[int] = Query(None, description="Number of days to look back"),
    date_from: Optional[datetime] = Query(None, description="Filter from date"),
    date_to: Optional[datetime] = Query(None, description="Filter to date"),
    campaign_ids: Optional[str] = Query(None, description="Comma-separated campaign IDs"),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get all campaign performance metrics from campaign_performance table
    """
    try:
        org_id = get_org_id_for_user(user, app_db)
        _require_analytics_auth(user, org_id)

        # Calculate date range
        if days:
            date_to = datetime.now()
            date_from = date_to - timedelta(days=days)

        # Base query aggregating campaign performance
        query = db.query(
            CampaignPerformance.campaign_id,
            CampaignPerformance.campaign_name,
            CampaignPerformance.campaign_status,
            func.sum(CampaignPerformance.impressions).label('total_impressions'),
            func.sum(CampaignPerformance.clicks).label('total_clicks'),
            func.sum(CampaignPerformance.cost_micros).label('total_cost_micros'),
            func.sum(CampaignPerformance.conversions).label('total_conversions'),
            func.avg(CampaignPerformance.click_through_rate).label('avg_ctr'),
            func.avg(CampaignPerformance.conversion_rate).label('avg_conversion_rate'),
            func.avg(CampaignPerformance.roas).label('avg_roas')
        )

        # Apply date filters
        if date_from:
            query = query.filter(CampaignPerformance.date >= date_from)
        if date_to:
            query = query.filter(CampaignPerformance.date <= date_to)

        # Apply campaign ID filter if provided
        if campaign_ids:
            campaign_id_list = [int(cid.strip()) for cid in campaign_ids.split(',')]
            query = query.filter(CampaignPerformance.campaign_id.in_(campaign_id_list))

        if org_id:
            query = query.filter(CampaignPerformance.organization_id == org_id)

        # Group by campaign
        results = query.filter(
            CampaignPerformance.campaign_id.isnot(None)
        ).group_by(
            CampaignPerformance.campaign_id,
            CampaignPerformance.campaign_name,
            CampaignPerformance.campaign_status
        ).all()

        campaign_list = []
        for row in results:
            impressions = int(row.total_impressions or 0)
            clicks = int(row.total_clicks or 0)
            cost_micros = float(row.total_cost_micros or 0)
            conversions = float(row.total_conversions or 0)

            # Convert cost from micros to dollars
            cost = cost_micros / 1_000_000.0

            # Calculate metrics
            ctr = (clicks / impressions * 100) if impressions > 0 else 0
            conversion_rate = (conversions / clicks * 100) if clicks > 0 else 0
            cost_per_conversion = (cost / conversions) if conversions > 0 else None

            campaign_list.append(CampaignPerformanceSummary(
                campaign_id=row.campaign_id,
                campaign_name=row.campaign_name or f"Campaign {row.campaign_id}",
                status=row.campaign_status or "UNKNOWN",
                impressions=impressions,
                clicks=clicks,
                ctr=round(ctr, 2),
                cost=round(cost, 2),
                conversions=round(conversions, 2),
                cost_per_conversion=round(cost_per_conversion, 2) if cost_per_conversion else None,
                conversion_rate=round(conversion_rate, 2),
                roas=round(float(row.avg_roas), 2) if row.avg_roas else None
            ))

        # Sort by cost descending
        campaign_list.sort(key=lambda x: x.cost, reverse=True)

        return campaign_list

    except Exception as e:
        logger.error(f"Error fetching campaign performance: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching campaign performance: {str(e)}")


@router.get("/filters/statuses", response_model=List[str])
async def get_lead_statuses(
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """
    Get list of unique lead statuses for filtering
    """
    try:
        org_id = get_org_id_for_user(user, app_db)
        _require_analytics_auth(user, org_id)

        query = db.query(distinct(CRMLead.status)).filter(
            CRMLead.status.isnot(None)
        )
        if org_id:
            query = query.filter(CRMLead.organization_id == org_id)
        # Substrate facility_id filter (Epic 12 Phase 3.7)
        query = apply_facility_id_scope(query, CRMLead, facility_ctx)
        statuses = query.all()

        return [status[0] for status in statuses if status[0]]

    except Exception as e:
        logger.error(f"Error fetching statuses: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching statuses: {str(e)}")


@router.get("/filters/sources", response_model=List[str])
async def get_lead_sources(
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """
    Get list of unique lead sources for filtering
    """
    try:
        org_id = get_org_id_for_user(user, app_db)
        _require_analytics_auth(user, org_id)

        query = db.query(distinct(CRMLead.lead_source)).filter(
            CRMLead.lead_source.isnot(None)
        )
        if org_id:
            query = query.filter(CRMLead.organization_id == org_id)
        # Substrate facility_id filter (Epic 12 Phase 3.7)
        query = apply_facility_id_scope(query, CRMLead, facility_ctx)
        sources = query.all()

        return [source[0] for source in sources if source[0]]

    except Exception as e:
        logger.error(f"Error fetching sources: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching sources: {str(e)}")


@router.get("/filters/call-outcomes", response_model=List[str])
async def get_call_outcomes(
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get list of unique call outcomes for filtering
    """
    try:
        org_id = get_org_id_for_user(user, app_db)
        _require_analytics_auth(user, org_id)

        query = app_db.query(distinct(CallLevelData.call_outcome)).filter(
            CallLevelData.call_outcome.isnot(None)
        )
        if org_id:
            query = query.filter(CallLevelData.organization_id == org_id)
        outcomes = query.all()

        return [outcome[0] for outcome in outcomes if outcome[0]]

    except Exception as e:
        logger.error(f"Error fetching call outcomes: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching call outcomes: {str(e)}")


@router.get("/analytics/call-analytics", response_model=CallAnalytics)
async def get_call_analytics(
    date_from: Optional[datetime] = Query(None, description="Filter from date"),
    date_to: Optional[datetime] = Query(None, description="Filter to date"),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get comprehensive call analytics including:
    - Average call duration by campaign
    - Call answer rate by hour of day
    - Correlation between call duration and admission rate
    """
    try:
        org_id = get_org_id_for_user(user, app_db)
        _require_analytics_auth(user, org_id)

        # Base query with date filters
        base_query = app_db.query(CallLevelData)
        if org_id:
            base_query = base_query.filter(CallLevelData.organization_id == org_id)
        if date_from:
            base_query = base_query.filter(CallLevelData.call_datetime >= date_from)
        if date_to:
            base_query = base_query.filter(CallLevelData.call_datetime <= date_to)

        # 1. Average call duration by campaign
        duration_by_campaign_data = (
            base_query
            .join(CampaignPerformance, CallLevelData.campaign_id == CampaignPerformance.campaign_id)
            .filter(CallLevelData.call_duration_seconds.isnot(None))
            .filter(CallLevelData.call_duration_seconds > 0)
            .with_entities(
                CallLevelData.campaign_id,
                CampaignPerformance.campaign_name,
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
                func.count(CallLevelData.call_id).label('total_calls')
            )
            .group_by(CallLevelData.campaign_id, CampaignPerformance.campaign_name)
            .all()
        )

        duration_by_campaign = [
            CallDurationByCampaign(
                campaign_id=row.campaign_id,
                campaign_name=row.campaign_name,
                avg_duration_seconds=float(row.avg_duration),
                total_calls=row.total_calls
            )
            for row in duration_by_campaign_data
        ]

        # 2. Call answer rate by hour of day
        # Consider calls "answered" if they have a duration > 0
        answer_rate_by_hour_data = (
            base_query
            .filter(CallLevelData.call_datetime.isnot(None))
            .with_entities(
                func.extract('hour', CallLevelData.call_datetime).label('hour'),
                func.count(CallLevelData.call_id).label('total_calls'),
                func.sum(
                    case(
                        (CallLevelData.call_duration_seconds > 0, 1),
                        else_=0
                    )
                ).label('answered_calls')
            )
            .group_by(func.extract('hour', CallLevelData.call_datetime))
            .order_by('hour')
            .all()
        )

        answer_rate_by_hour = [
            CallAnswerRateByHour(
                hour=int(row.hour),
                total_calls=row.total_calls,
                answered_calls=row.answered_calls,
                answer_rate=float(row.answered_calls / row.total_calls if row.total_calls > 0 else 0)
            )
            for row in answer_rate_by_hour_data
        ]

        # 3. Correlation between call duration and admission rate
        # Need to join with CRMLead to get admission data
        # Create duration buckets
        correlation_query = db.query(
            case(
                (CallLevelData.call_duration_seconds <= 60, '0-60s'),
                (CallLevelData.call_duration_seconds <= 180, '60-180s'),
                (CallLevelData.call_duration_seconds <= 300, '180-300s'),
                else_='300+'
            ).label('duration_bucket'),
            func.count(CallLevelData.call_id).label('total_calls'),
            func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
            func.sum(
                case(
                    (CRMLead.admitted == True, 1),
                    else_=0
                )
            ).label('admitted_count')
        ).join(
            CRMLead, CallLevelData.gclid == CRMLead.gclid, isouter=True
        ).filter(
            CallLevelData.call_duration_seconds.isnot(None),
            CallLevelData.call_duration_seconds > 0
        )

        if org_id:
            correlation_query = correlation_query.filter(CallLevelData.organization_id == org_id)
        if date_from:
            correlation_query = correlation_query.filter(CallLevelData.call_datetime >= date_from)
        if date_to:
            correlation_query = correlation_query.filter(CallLevelData.call_datetime <= date_to)

        correlation_data = correlation_query.group_by('duration_bucket').all()

        duration_admission_correlation = [
            CallDurationAdmissionCorrelation(
                duration_bucket=row.duration_bucket,
                total_calls=row.total_calls,
                admitted_count=row.admitted_count or 0,
                admission_rate=float((row.admitted_count or 0) / row.total_calls if row.total_calls > 0 else 0),
                avg_duration_seconds=float(row.avg_duration)
            )
            for row in correlation_data
        ]

        return CallAnalytics(
            duration_by_campaign=duration_by_campaign,
            answer_rate_by_hour=answer_rate_by_hour,
            duration_admission_correlation=duration_admission_correlation
        )

    except Exception as e:
        logger.error(f"Error fetching call analytics: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching call analytics: {str(e)}")


@router.get("/analytics/geographic", response_model=GeographicAnalytics)
async def get_geographic_analytics(
    date_from: Optional[datetime] = Query(None, description="Filter from date"),
    date_to: Optional[datetime] = Query(None, description="Filter to date"),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get geographic analytics showing call and lead metrics by state and city.
    Includes call volume, answer rates, and admission rates by geographic location.
    """
    try:
        # US state abbreviation to full name mapping
        state_names = {
            'AL': 'Alabama', 'AK': 'Alaska', 'AZ': 'Arizona', 'AR': 'Arkansas', 'CA': 'California',
            'CO': 'Colorado', 'CT': 'Connecticut', 'DE': 'Delaware', 'FL': 'Florida', 'GA': 'Georgia',
            'HI': 'Hawaii', 'ID': 'Idaho', 'IL': 'Illinois', 'IN': 'Indiana', 'IA': 'Iowa',
            'KS': 'Kansas', 'KY': 'Kentucky', 'LA': 'Louisiana', 'ME': 'Maine', 'MD': 'Maryland',
            'MA': 'Massachusetts', 'MI': 'Michigan', 'MN': 'Minnesota', 'MS': 'Mississippi', 'MO': 'Missouri',
            'MT': 'Montana', 'NE': 'Nebraska', 'NV': 'Nevada', 'NH': 'New Hampshire', 'NJ': 'New Jersey',
            'NM': 'New Mexico', 'NY': 'New York', 'NC': 'North Carolina', 'ND': 'North Dakota', 'OH': 'Ohio',
            'OK': 'Oklahoma', 'OR': 'Oregon', 'PA': 'Pennsylvania', 'RI': 'Rhode Island', 'SC': 'South Carolina',
            'SD': 'South Dakota', 'TN': 'Tennessee', 'TX': 'Texas', 'UT': 'Utah', 'VT': 'Vermont',
            'VA': 'Virginia', 'WA': 'Washington', 'WV': 'West Virginia', 'WI': 'Wisconsin', 'WY': 'Wyoming',
            'DC': 'District of Columbia', 'PR': 'Puerto Rico'
        }

        org_id = get_org_id_for_user(user, app_db)
        _require_analytics_auth(user, org_id)

        # Base query with date filters
        base_query = app_db.query(CallLevelData)
        if org_id:
            base_query = base_query.filter(CallLevelData.organization_id == org_id)
        if date_from:
            base_query = base_query.filter(CallLevelData.call_datetime >= date_from)
        if date_to:
            base_query = base_query.filter(CallLevelData.call_datetime <= date_to)

        # 1. Aggregate call data by state
        state_call_data = (
            base_query
            .filter(CallLevelData.state.isnot(None))
            .with_entities(
                CallLevelData.state,
                func.count(CallLevelData.call_id).label('total_calls'),
                func.sum(
                    case(
                        (CallLevelData.call_duration_seconds > 0, 1),
                        else_=0
                    )
                ).label('answered_calls'),
                func.avg(
                    case(
                        (CallLevelData.call_duration_seconds > 0, CallLevelData.call_duration_seconds),
                        else_=None
                    )
                ).label('avg_duration')
            )
            .group_by(CallLevelData.state)
            .all()
        )

        # 2. Get lead and admission data by state (via GCLID join)
        state_lead_data_query = (
            db.query(
                CallLevelData.state,
                func.count(distinct(CRMLead.id)).label('total_leads'),
                func.sum(
                    case(
                        (CRMLead.admitted == True, 1),
                        else_=0
                    )
                ).label('admitted_count')
            )
            .join(CRMLead, CallLevelData.gclid == CRMLead.gclid)
            .filter(CallLevelData.state.isnot(None))
        )

        if org_id:
            state_lead_data_query = state_lead_data_query.filter(CallLevelData.organization_id == org_id)
        if date_from:
            state_lead_data_query = state_lead_data_query.filter(CallLevelData.call_datetime >= date_from)
        if date_to:
            state_lead_data_query = state_lead_data_query.filter(CallLevelData.call_datetime <= date_to)

        state_lead_data = state_lead_data_query.group_by(CallLevelData.state).all()

        # Create a dict for easy lookup
        lead_data_by_state = {row.state: (row.total_leads, row.admitted_count or 0) for row in state_lead_data}

        # Combine call and lead data
        states = []
        for row in state_call_data:
            total_leads, admitted_count = lead_data_by_state.get(row.state, (0, 0))
            states.append(
                StateAnalytics(
                    state=row.state,
                    state_name=state_names.get(row.state, row.state),
                    total_calls=row.total_calls,
                    answered_calls=row.answered_calls or 0,
                    answer_rate=float((row.answered_calls or 0) / row.total_calls if row.total_calls > 0 else 0),
                    avg_duration_seconds=float(row.avg_duration or 0),
                    total_leads=total_leads,
                    admitted_count=admitted_count,
                    admission_rate=float(admitted_count / total_leads if total_leads > 0 else 0)
                )
            )

        # Sort by total calls descending
        states.sort(key=lambda x: x.total_calls, reverse=True)

        # 3. Get top cities by call volume
        city_data = (
            base_query
            .filter(CallLevelData.city.isnot(None))
            .filter(CallLevelData.state.isnot(None))
            .with_entities(
                CallLevelData.state,
                CallLevelData.city,
                func.count(CallLevelData.call_id).label('total_calls'),
                func.sum(
                    case(
                        (CallLevelData.call_duration_seconds > 0, 1),
                        else_=0
                    )
                ).label('answered_calls'),
                func.avg(
                    case(
                        (CallLevelData.call_duration_seconds > 0, CallLevelData.call_duration_seconds),
                        else_=None
                    )
                ).label('avg_duration')
            )
            .group_by(CallLevelData.state, CallLevelData.city)
            .order_by(func.count(CallLevelData.call_id).desc())
            .limit(20)
            .all()
        )

        top_cities = [
            CityAnalytics(
                state=row.state,
                city=row.city,
                total_calls=row.total_calls,
                answered_calls=row.answered_calls or 0,
                avg_duration_seconds=float(row.avg_duration or 0)
            )
            for row in city_data
        ]

        # Get total counts
        total_states_query = app_db.query(func.count(distinct(CallLevelData.state))).filter(CallLevelData.state.isnot(None))
        total_cities_query = app_db.query(func.count(distinct(CallLevelData.city))).filter(CallLevelData.city.isnot(None))
        if org_id:
            total_states_query = total_states_query.filter(CallLevelData.organization_id == org_id)
            total_cities_query = total_cities_query.filter(CallLevelData.organization_id == org_id)
        total_states = total_states_query.scalar() or 0
        total_cities = total_cities_query.scalar() or 0

        return GeographicAnalytics(
            states=states,
            top_cities=top_cities,
            total_states=total_states,
            total_cities=total_cities
        )

    except Exception as e:
        logger.error(f"Error fetching geographic analytics: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching geographic analytics: {str(e)}")


# =============================================================================
# CRM-NATIVE ANALYTICS (Dashboard & Activity Insights)
# All queries target clarion_crm DB only — no CallLevelData / crm_enhancement.
# =============================================================================

STATE_NAMES = {
    'AL': 'Alabama', 'AK': 'Alaska', 'AZ': 'Arizona', 'AR': 'Arkansas', 'CA': 'California',
    'CO': 'Colorado', 'CT': 'Connecticut', 'DE': 'Delaware', 'FL': 'Florida', 'GA': 'Georgia',
    'HI': 'Hawaii', 'ID': 'Idaho', 'IL': 'Illinois', 'IN': 'Indiana', 'IA': 'Iowa',
    'KS': 'Kansas', 'KY': 'Kentucky', 'LA': 'Louisiana', 'ME': 'Maine', 'MD': 'Maryland',
    'MA': 'Massachusetts', 'MI': 'Michigan', 'MN': 'Minnesota', 'MS': 'Mississippi', 'MO': 'Missouri',
    'MT': 'Montana', 'NE': 'Nebraska', 'NV': 'Nevada', 'NH': 'New Hampshire', 'NJ': 'New Jersey',
    'NM': 'New Mexico', 'NY': 'New York', 'NC': 'North Carolina', 'ND': 'North Dakota', 'OH': 'Ohio',
    'OK': 'Oklahoma', 'OR': 'Oregon', 'PA': 'Pennsylvania', 'RI': 'Rhode Island', 'SC': 'South Carolina',
    'SD': 'South Dakota', 'TN': 'Tennessee', 'TX': 'Texas', 'UT': 'Utah', 'VT': 'Vermont',
    'VA': 'Virginia', 'WA': 'Washington', 'WV': 'West Virginia', 'WI': 'Wisconsin', 'WY': 'Wyoming',
    'DC': 'District of Columbia', 'PR': 'Puerto Rico',
}


@router.get("/analytics/conversion-timeseries", response_model=ConversionTimeseries)
async def get_conversion_timeseries(
    date_from: Optional[datetime] = Query(None),
    date_to: Optional[datetime] = Query(None),
    interval: str = Query("week", regex="^(day|week|month)$"),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Conversion funnel metrics (total → contacted → VOB → admitted) bucketed over time."""
    try:
        org_id = get_org_id_for_user(user, app_db)
        _require_analytics_auth(user, org_id)

        # 60s Redis cache. CRM Home calls this once with a fixed 7-day
        # window to populate the sparkline. The query does a GROUP BY +
        # date_trunc over crm_enhancement which can be expensive on large orgs.
        cache_key = _analytics_cache_key(
            "conversion_ts",
            org_id,
            date_from=date_from.isoformat() if date_from else None,
            date_to=date_to.isoformat() if date_to else None,
            interval=interval,
        )
        cached = cache_get(cache_key)
        if cached is not None:
            return ConversionTimeseries(**cached)

        period_col = func.date_trunc(interval, CRMLead.lead_created_at).label("period")

        query = db.query(
            period_col,
            func.count(CRMLead.id).label("total"),
            func.sum(case((CRMLead.status != "new", 1), else_=0)).label("contacted"),
            func.sum(case((CRMLead.vob_verified == True, 1), else_=0)).label("vob"),
            func.sum(case((CRMLead.admitted == True, 1), else_=0)).label("admitted"),
        ).filter(
            CRMLead.is_deleted == False,
            func.lower(func.coalesce(CRMLead.status, '')) != 'call_only',
            or_(
                func.coalesce(CRMLead.lead_id, '').like('PROSPECT-%'),
                func.coalesce(CRMLead.lead_id, '').like('MANUAL-%'),
                func.coalesce(CRMLead.lead_id, '').like('IMPORT-%'),
            ),
        )

        if org_id:
            query = query.filter(CRMLead.organization_id == org_id)
        # Substrate facility_id filter (Epic 12 Phase 3.7)
        query = apply_facility_id_scope(query, CRMLead, facility_ctx)
        if date_from:
            query = query.filter(CRMLead.lead_created_at >= date_from)
        if date_to:
            query = query.filter(CRMLead.lead_created_at <= date_to)

        rows = query.group_by(period_col).order_by(period_col).all()

        series = []
        for row in rows:
            total = int(row.total or 0)
            contacted = int(row.contacted or 0)
            vob = int(row.vob or 0)
            admitted = int(row.admitted or 0)
            series.append(ConversionTimeseriesPoint(
                period=row.period.strftime("%Y-%m-%d") if row.period else "",
                total_leads=total,
                contacted=contacted,
                vob_verified=vob,
                admitted=admitted,
                contact_rate=round(contacted / total, 3) if total else 0,
                vob_rate=round(vob / total, 3) if total else 0,
                admit_rate=round(admitted / total, 3) if total else 0,
            ))

        response = ConversionTimeseries(interval=interval, series=series)
        if series:
            try:
                cache_set(
                    cache_key,
                    response.model_dump(mode="json"),
                    ttl_seconds=_ANALYTICS_CACHE_TTL_SECONDS,
                )
            except Exception as cache_err:
                logger.warning(f"[conversion_ts] cache write failed: {cache_err}")
        return response

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching conversion timeseries: {e}")
        raise HTTPException(status_code=500, detail="Error fetching conversion timeseries")


@router.get("/analytics/lead-geographic", response_model=LeadGeographicAnalytics)
async def get_lead_geographic(
    date_from: Optional[datetime] = Query(None),
    date_to: Optional[datetime] = Query(None),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Lead volume, VOB and admission metrics grouped by state (CRM-native)."""
    try:
        org_id = get_org_id_for_user(user, app_db)
        _require_analytics_auth(user, org_id)

        query = db.query(
            CRMLead.contact_state,
            func.count(CRMLead.id).label("total"),
            func.sum(case((CRMLead.vob_verified == True, 1), else_=0)).label("vob"),
            func.sum(case((CRMLead.admitted == True, 1), else_=0)).label("admitted"),
        ).filter(
            CRMLead.is_deleted == False,
            func.lower(func.coalesce(CRMLead.status, '')) != 'call_only',
            or_(
                func.coalesce(CRMLead.lead_id, '').like('PROSPECT-%'),
                func.coalesce(CRMLead.lead_id, '').like('MANUAL-%'),
                func.coalesce(CRMLead.lead_id, '').like('IMPORT-%'),
            ),
            CRMLead.contact_state.isnot(None),
            CRMLead.contact_state != "",
        )

        if org_id:
            query = query.filter(CRMLead.organization_id == org_id)
        # Substrate facility_id filter (Epic 12 Phase 3.7)
        query = apply_facility_id_scope(query, CRMLead, facility_ctx)
        if date_from:
            query = query.filter(CRMLead.lead_created_at >= date_from)
        if date_to:
            query = query.filter(CRMLead.lead_created_at <= date_to)

        rows = query.group_by(CRMLead.contact_state).all()

        states = []
        total_with_state = 0
        for row in rows:
            total = int(row.total or 0)
            vob = int(row.vob or 0)
            admitted = int(row.admitted or 0)
            total_with_state += total
            abbr = (row.contact_state or "").upper().strip()
            states.append(LeadGeographicState(
                state=abbr,
                state_name=STATE_NAMES.get(abbr, abbr),
                total_leads=total,
                vob_count=vob,
                admitted_count=admitted,
                vob_rate=round(vob / total, 3) if total else 0,
                admission_rate=round(admitted / total, 3) if total else 0,
            ))

        states.sort(key=lambda s: s.total_leads, reverse=True)

        return LeadGeographicAnalytics(
            states=states,
            total_states=len(states),
            total_leads_with_state=total_with_state,
        )

    except Exception as e:
        logger.error(f"Error fetching lead geographic analytics: {e}")
        raise HTTPException(status_code=500, detail="Error fetching prospect geographic analytics")


def _facility_lead_subq(db: Session, org_id: Optional[str], facility_id: Optional[str]):
    """Return a subquery of lead IDs in the given facility (org-scoped).

    Helper for analytics that aggregate CrmNote / CrmTask / LeadStageTransition
    rows that lack their own ``facility_id`` column. Returns None when no
    facility scope is in effect.
    """
    if facility_id is None:
        return None
    from sqlalchemy import select
    return (
        select(CRMLead.id)
        .where(
            CRMLead.organization_id == org_id,
            CRMLead.facility_id == facility_id,
        )
        .subquery()
    )


@router.get("/analytics/activity-summary", response_model=ActivitySummary)
async def get_activity_summary(
    date_from: Optional[datetime] = Query(None),
    date_to: Optional[datetime] = Query(None),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Summary of CRM note and task activity for a date range."""
    try:
        org_id = get_org_id_for_user(user, app_db)
        _require_analytics_auth(user, org_id)

        facility_id = facility_ctx.facility_id if facility_ctx else None
        lead_subq = _facility_lead_subq(db, org_id, facility_id)

        # Notes by type
        note_query = db.query(
            CRMNote.note_type,
            func.count(CRMNote.id).label("cnt"),
        ).filter(CRMNote.note_type.isnot(None))
        if org_id:
            note_query = note_query.filter(CRMNote.organization_id == org_id)
        # Substrate facility_id scope (Epic 12 Phase 3.7).
        if lead_subq is not None:
            from sqlalchemy import select
            note_query = note_query.filter(CRMNote.lead_id.in_(select(lead_subq)))
        if date_from:
            note_query = note_query.filter(CRMNote.created_at >= date_from)
        if date_to:
            note_query = note_query.filter(CRMNote.created_at <= date_to)
        note_rows = note_query.group_by(CRMNote.note_type).all()

        notes_by_type = {row.note_type: row.cnt for row in note_rows}
        total_notes = sum(notes_by_type.values())

        # Tasks by status
        task_query = db.query(
            CRMTask.status,
            func.count(CRMTask.id).label("cnt"),
        ).filter(CRMTask.is_deleted == False)
        if org_id:
            task_query = task_query.filter(CRMTask.organization_id == org_id)
        # Substrate facility_id scope (Epic 12 Phase 3.7).
        if lead_subq is not None:
            from sqlalchemy import select
            task_query = task_query.filter(
                or_(CRMTask.lead_id.is_(None), CRMTask.lead_id.in_(select(lead_subq))),
            )
        if date_from:
            task_query = task_query.filter(CRMTask.created_at >= date_from)
        if date_to:
            task_query = task_query.filter(CRMTask.created_at <= date_to)
        task_rows = task_query.group_by(CRMTask.status).all()

        tasks_by_status = {row.status: row.cnt for row in task_rows}
        total_tasks = sum(tasks_by_status.values())
        completed = tasks_by_status.get("done", 0)

        return ActivitySummary(
            total_notes=total_notes,
            notes_by_type=notes_by_type,
            total_tasks_created=total_tasks,
            tasks_by_status=tasks_by_status,
            tasks_completed=completed,
        )

    except Exception as e:
        logger.error(f"Error fetching activity summary: {e}")
        raise HTTPException(status_code=500, detail="Error fetching activity summary")


@router.get("/analytics/activity-timeseries", response_model=ActivityTimeseries)
async def get_activity_timeseries(
    date_from: Optional[datetime] = Query(None),
    date_to: Optional[datetime] = Query(None),
    interval: str = Query("week", regex="^(day|week|month)$"),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Activity volume (notes + completed tasks) bucketed over time."""
    try:
        org_id = get_org_id_for_user(user, app_db)
        _require_analytics_auth(user, org_id)

        facility_id = facility_ctx.facility_id if facility_ctx else None
        lead_subq = _facility_lead_subq(db, org_id, facility_id)

        period_col = func.date_trunc(interval, CRMNote.created_at).label("period")

        # Notes grouped by period and type
        note_query = db.query(
            period_col,
            CRMNote.note_type,
            func.count(CRMNote.id).label("cnt"),
        )
        if org_id:
            note_query = note_query.filter(CRMNote.organization_id == org_id)
        # Substrate facility_id scope (Epic 12 Phase 3.7).
        if lead_subq is not None:
            from sqlalchemy import select
            note_query = note_query.filter(CRMNote.lead_id.in_(select(lead_subq)))
        if date_from:
            note_query = note_query.filter(CRMNote.created_at >= date_from)
        if date_to:
            note_query = note_query.filter(CRMNote.created_at <= date_to)
        note_rows = note_query.group_by(period_col, CRMNote.note_type).all()

        # Tasks completed grouped by period
        task_period_col = func.date_trunc(interval, CRMTask.completed_at).label("period")
        task_query = db.query(
            task_period_col,
            func.count(CRMTask.id).label("cnt"),
        ).filter(
            CRMTask.status == "done",
            CRMTask.completed_at.isnot(None),
            CRMTask.is_deleted == False,
        )
        if org_id:
            task_query = task_query.filter(CRMTask.organization_id == org_id)
        # Substrate facility_id scope (Epic 12 Phase 3.7).
        if lead_subq is not None:
            from sqlalchemy import select
            task_query = task_query.filter(
                or_(CRMTask.lead_id.is_(None), CRMTask.lead_id.in_(select(lead_subq))),
            )
        if date_from:
            task_query = task_query.filter(CRMTask.completed_at >= date_from)
        if date_to:
            task_query = task_query.filter(CRMTask.completed_at <= date_to)
        task_rows = task_query.group_by(task_period_col).all()

        # Merge into timeline
        from collections import defaultdict
        buckets: Dict[str, dict] = defaultdict(lambda: {
            "notes": 0, "call_notes": 0, "status_changes": 0, "comments": 0, "tasks_completed": 0,
        })

        for row in note_rows:
            key = row.period.strftime("%Y-%m-%d") if row.period else ""
            buckets[key]["notes"] += row.cnt
            if row.note_type == "call_note":
                buckets[key]["call_notes"] += row.cnt
            elif row.note_type == "status_change":
                buckets[key]["status_changes"] += row.cnt
            elif row.note_type == "comment":
                buckets[key]["comments"] += row.cnt

        for row in task_rows:
            key = row.period.strftime("%Y-%m-%d") if row.period else ""
            buckets[key]["tasks_completed"] += row.cnt

        series = [
            ActivityTimeseriesPoint(
                period=period,
                notes_count=vals["notes"],
                call_notes_count=vals["call_notes"],
                status_changes_count=vals["status_changes"],
                comments_count=vals["comments"],
                tasks_completed=vals["tasks_completed"],
            )
            for period, vals in sorted(buckets.items())
        ]

        return ActivityTimeseries(interval=interval, series=series)

    except Exception as e:
        logger.error(f"Error fetching activity timeseries: {e}")
        raise HTTPException(status_code=500, detail="Error fetching activity timeseries")


@router.get("/analytics/team-performance", response_model=TeamPerformance)
async def get_team_performance(
    date_from: Optional[datetime] = Query(None),
    date_to: Optional[datetime] = Query(None),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Per-user activity metrics: notes created, tasks completed, leads touched."""
    try:
        org_id = get_org_id_for_user(user, app_db)
        _require_analytics_auth(user, org_id)

        facility_id = facility_ctx.facility_id if facility_ctx else None
        lead_subq = _facility_lead_subq(db, org_id, facility_id)

        # Notes per user + distinct leads touched
        note_query = db.query(
            CRMNote.user_id,
            func.count(CRMNote.id).label("note_count"),
            func.count(distinct(CRMNote.lead_id)).label("leads_touched"),
        ).filter(CRMNote.user_id.isnot(None))
        if org_id:
            note_query = note_query.filter(CRMNote.organization_id == org_id)
        # Substrate facility_id scope (Epic 12 Phase 3.7).
        if lead_subq is not None:
            from sqlalchemy import select
            note_query = note_query.filter(CRMNote.lead_id.in_(select(lead_subq)))
        if date_from:
            note_query = note_query.filter(CRMNote.created_at >= date_from)
        if date_to:
            note_query = note_query.filter(CRMNote.created_at <= date_to)
        note_rows = {
            row.user_id: (row.note_count, row.leads_touched)
            for row in note_query.group_by(CRMNote.user_id).all()
        }

        # Tasks completed per assignee
        task_query = db.query(
            CRMTask.assignee_id,
            func.count(CRMTask.id).label("completed"),
        ).filter(
            CRMTask.status == "done",
            CRMTask.assignee_id.isnot(None),
            CRMTask.is_deleted == False,
        )
        if org_id:
            task_query = task_query.filter(CRMTask.organization_id == org_id)
        # Substrate facility_id scope (Epic 12 Phase 3.7).
        if lead_subq is not None:
            from sqlalchemy import select
            task_query = task_query.filter(
                or_(CRMTask.lead_id.is_(None), CRMTask.lead_id.in_(select(lead_subq))),
            )
        if date_from:
            task_query = task_query.filter(CRMTask.completed_at >= date_from)
        if date_to:
            task_query = task_query.filter(CRMTask.completed_at <= date_to)
        task_rows = {
            row.assignee_id: row.completed
            for row in task_query.group_by(CRMTask.assignee_id).all()
        }

        # Collect all user IDs
        all_user_ids = set(note_rows.keys()) | set(task_rows.keys())

        # Resolve names from main DB
        user_names: Dict[int, str] = {}
        if all_user_ids:
            users = app_db.query(User.id, User.name).filter(User.id.in_(list(all_user_ids))).all()
            user_names = {u.id: u.name for u in users}

        members = []
        for uid in all_user_ids:
            notes, leads = note_rows.get(uid, (0, 0))
            tasks = task_rows.get(uid, 0)
            members.append(TeamMemberPerformance(
                user_id=uid,
                user_name=user_names.get(uid),
                notes_created=notes,
                tasks_completed=tasks,
                leads_touched=leads,
            ))

        members.sort(key=lambda m: m.notes_created + m.tasks_completed, reverse=True)

        return TeamPerformance(members=members)

    except Exception as e:
        logger.error(f"Error fetching team performance: {e}")
        raise HTTPException(status_code=500, detail="Error fetching team performance")


@router.get("/analytics/stage-transitions", response_model=StageTransitions)
async def get_stage_transitions(
    date_from: Optional[datetime] = Query(None),
    date_to: Optional[datetime] = Query(None),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Pipeline stage transition counts for the given date range."""
    try:
        org_id = get_org_id_for_user(user, app_db)
        _require_analytics_auth(user, org_id)

        facility_id = facility_ctx.facility_id if facility_ctx else None
        lead_subq = _facility_lead_subq(db, org_id, facility_id)

        query = db.query(
            CRMLeadStageTransition.from_stage_status,
            CRMLeadStageTransition.to_stage_status,
            func.count(CRMLeadStageTransition.id).label("cnt"),
        )
        if org_id:
            query = query.filter(CRMLeadStageTransition.organization_id == org_id)
        # Substrate facility_id scope (Epic 12 Phase 3.7) — transition rows
        # don't carry facility_id directly; filter via the lead.
        if lead_subq is not None:
            from sqlalchemy import select
            query = query.filter(CRMLeadStageTransition.lead_id.in_(select(lead_subq)))
        if date_from:
            query = query.filter(CRMLeadStageTransition.transitioned_at >= date_from)
        if date_to:
            query = query.filter(CRMLeadStageTransition.transitioned_at <= date_to)

        rows = query.group_by(
            CRMLeadStageTransition.from_stage_status,
            CRMLeadStageTransition.to_stage_status,
        ).order_by(func.count(CRMLeadStageTransition.id).desc()).all()

        transitions = [
            StageTransitionSummary(
                from_stage=row.from_stage_status,
                to_stage=row.to_stage_status,
                count=row.cnt,
            )
            for row in rows
        ]
        total = sum(t.count for t in transitions)

        return StageTransitions(transitions=transitions, total_transitions=total)

    except Exception as e:
        logger.error(f"Error fetching stage transitions: {e}")
        raise HTTPException(status_code=500, detail="Error fetching stage transitions")


# =========================================================================
# Pipeline Forecast
# =========================================================================

class ForecastStage(BaseModel):
    stage: str
    count: int
    probability: int
    weighted_count: float  # count * probability / 100


class ForecastByOwner(BaseModel):
    user_id: Optional[int] = None
    user_name: str
    stages: list


class PipelineForecast(BaseModel):
    total_leads: int
    total_weighted: float
    by_stage: list
    by_owner: list


@router.get("/analytics/pipeline-forecast", response_model=PipelineForecast)
async def get_pipeline_forecast(
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Pipeline forecast — leads by stage with weighted probability, grouped by owner."""
    from app.models.sqlalchemy_models import User as UserModel, CRMPicklistValue
    org_id = get_org_id_for_user(user, app_db)
    _require_analytics_auth(user, org_id)

    # Get pipeline stage picklist values (with probability metadata)
    stage_values = db.query(CRMPicklistValue).filter(
        CRMPicklistValue.organization_id == org_id,
        CRMPicklistValue.picklist_name == 'pipeline_stage',
        CRMPicklistValue.is_active == True,
    ).order_by(CRMPicklistValue.display_order).all()

    # Build stage → probability map (default 20%)
    stage_prob = {}
    for sv in stage_values:
        prob = 20
        if sv.metadata_json and isinstance(sv.metadata_json, dict):
            prob = sv.metadata_json.get('probability', 20)
        stage_prob[sv.value] = int(prob)

    # Count leads by status (active only) — GROUP BY at the DB level
    # so we never load millions of rows into Python (Flagler = 1.8M leads)
    active_filter_clauses = [
        CRMLead.organization_id == org_id,
        or_(CRMLead.is_deleted == False, CRMLead.is_deleted.is_(None)),
        func.lower(func.coalesce(CRMLead.status, '')) != 'prospect',
        ~func.coalesce(CRMLead.lead_id, '').like('SF-IMPORT-%'),
    ]
    # Substrate facility_id filter (Epic 12 Phase 3.7).
    if facility_ctx is not None and facility_ctx.facility_id is not None:
        active_filter_clauses.append(CRMLead.facility_id == facility_ctx.facility_id)
    active_filter = and_(*active_filter_clauses)

    # by_stage: status → count
    stage_rows = db.query(
        func.lower(func.coalesce(CRMLead.status, '')).label('status'),
        func.count().label('cnt'),
    ).filter(active_filter).group_by('status').all()

    stage_counts = {row.status: row.cnt for row in stage_rows}

    # by_owner: (owner_id, status) → count
    owner_id_col = func.coalesce(CRMLead.assigned_to_user_id, CRMLead.lead_owner_user_id)
    owner_rows = db.query(
        owner_id_col.label('owner_id'),
        func.lower(func.coalesce(CRMLead.status, '')).label('status'),
        func.count().label('cnt'),
    ).filter(active_filter).group_by('owner_id', 'status').all()

    owner_stage: dict = {}
    for row in owner_rows:
        uid = row.owner_id
        if uid not in owner_stage:
            owner_stage[uid] = {}
        owner_stage[uid][row.status] = row.cnt

    # Build by_stage
    by_stage = []
    total_weighted = 0.0
    for status, count in sorted(stage_counts.items(), key=lambda x: -x[1]):
        prob = stage_prob.get(status, 20)
        wc = count * prob / 100
        total_weighted += wc
        by_stage.append(ForecastStage(stage=status, count=count, probability=prob, weighted_count=round(wc, 1)))

    # Build by_owner (resolve names)
    user_ids = [uid for uid in owner_stage.keys() if uid]
    user_map = {}
    if user_ids:
        users = app_db.query(UserModel.id, UserModel.first_name, UserModel.last_name).filter(UserModel.id.in_(user_ids)).all()
        user_map = {u.id: f"{u.first_name or ''} {u.last_name or ''}".strip() or f"User {u.id}" for u in users}

    by_owner = []
    for uid, stages in owner_stage.items():
        owner_stages = []
        for s, c in stages.items():
            prob = stage_prob.get(s, 20)
            owner_stages.append(ForecastStage(stage=s, count=c, probability=prob, weighted_count=round(c * prob / 100, 1)))
        by_owner.append(ForecastByOwner(
            user_id=uid,
            user_name=user_map.get(uid, 'Unassigned') if uid else 'Unassigned',
            stages=owner_stages,
        ))

    return PipelineForecast(
        total_leads=sum(stage_counts.values()),
        total_weighted=round(total_weighted, 1),
        by_stage=by_stage,
        by_owner=sorted(by_owner, key=lambda o: -sum(s.weighted_count for s in o.stages)),
    )
