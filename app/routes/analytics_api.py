from datetime import datetime, timedelta, date
from typing import List, Optional, Dict, Any
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Query, Path, Request
from loguru import logger
from pydantic import BaseModel
from sqlalchemy import func, distinct, Integer, case, cast, Date, extract, and_
from urllib.parse import urlparse
from sqlalchemy.orm import Session

from app.core.security import get_api_key, get_current_user
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    User,
    CRMEnhancement,
    AdGroupPerformance,
    CallLevelData,
    CampaignPerformance,
    GoogleAdsCampaign,
    KeywordPerformance,
)
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from app.services.cache_service import (
    cache_get, cache_set, generate_cache_key,
    CachePrefix, CacheTTL
)

router = APIRouter(prefix="/analytics", tags=["Analytics Dashboard"])
security = HTTPBearer(auto_error=False)


# Helper function to get user from JWT or allow API key
async def get_user_or_api_key(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    app_db: Session = Depends(get_db)
) -> Optional[User]:
    """
    Accept either JWT token (for user auth) or API key (legacy).
    Returns User object if JWT is valid, None if API key is used.
    """
    if credentials:
        try:
            # Try JWT authentication - use app_db for user lookup
            user = await get_current_user(request=request, credentials=credentials, db=app_db)
            return user
        except Exception:
            # If JWT fails, try API key
            pass

    # Fall back to API key authentication
    try:
        await get_api_key(credentials.credentials if credentials else None)
        return None  # API key auth - no user restrictions
    except Exception:
        raise HTTPException(
            status_code=401,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )




class KPIData(BaseModel):
    """KPI metric with trend data"""
    value: float
    delta: float
    trend: List[float]


class KPIResponse(BaseModel):
    """Dashboard KPI metrics"""
    leads: KPIData
    vob: KPIData
    admissions: KPIData
    cost_per_conversion: KPIData
    roas: KPIData
    click_to_lead_rate: KPIData


class CampaignSummary(BaseModel):
    """Campaign performance summary"""
    campaign_id: int
    campaign_name: str
    status: str
    impressions: int
    clicks: int
    ctr: float
    cost: float
    conversions: float
    cost_per_conversion: float
    conversion_rate: float
    roas: float


class TimeSeriesPoint(BaseModel):
    """Time series data point"""
    date: str
    clicks: int
    cost: float
    conversions: float
    impressions: int


class FacilityInfo(BaseModel):
    """Facility/Customer information"""
    name: str
    campaign_ids: List[int]


# ============================================
# Campaign Detail Models
# ============================================

class CampaignInfo(BaseModel):
    """Campaign basic information"""
    campaign_id: int
    campaign_name: str
    status: str
    campaign_type: Optional[str] = None
    budget_amount: Optional[float] = None
    bid_strategy_type: Optional[str] = None
    start_date: Optional[str] = None
    optimization_score: Optional[float] = None
    serving_status: Optional[str] = None
    advertising_channel_type: Optional[str] = None
    target_roas: Optional[float] = None


class CampaignKPIs(BaseModel):
    """Campaign performance KPIs"""
    total_spend: float
    total_conversions: float
    total_clicks: int
    total_impressions: int
    avg_ctr: float
    avg_cpc: float
    avg_quality_score: float
    conversion_rate: float
    cost_per_conversion: float
    roas: float
    lead_count: int
    vob_count: int
    admission_count: int
    admission_rate: float


class KeywordPerformanceDetail(BaseModel):
    """Individual keyword performance"""
    keyword_text: str
    match_type: str
    quality_score: Optional[int]
    impressions: int
    clicks: int
    ctr: float
    conversions: float
    cost_per_conversion: float
    status: str


class MatchTypeMetrics(BaseModel):
    """Metrics aggregated by match type"""
    keyword_count: int
    total_conversions: float
    avg_ctr: float
    avg_cost_per_conversion: float


class KeywordAnalysis(BaseModel):
    """Comprehensive keyword analysis"""
    total_keywords: int
    avg_quality_score: float
    top_performers: List[KeywordPerformanceDetail]
    low_quality_keywords: List[KeywordPerformanceDetail]
    quality_score_distribution: Dict[str, int]
    match_type_breakdown: Dict[str, MatchTypeMetrics]


class QSDataPoint(BaseModel):
    """Single date-quality_score data point for trend history"""
    date: str
    quality_score: int


class KeywordQSTrend(BaseModel):
    """Quality score trend for a single keyword"""
    keyword_text: str
    match_type: str
    campaign_name: str
    campaign_id: int
    current_qs: Optional[int]
    previous_qs: Optional[int]
    qs_change: int
    trend: str  # IMPROVING | DECLINING | STABLE | NO_DATA
    history: List[QSDataPoint]


class QSTrendsSummary(BaseModel):
    """Aggregate summary of quality score trends"""
    total_keywords: int
    improving_count: int
    declining_count: int
    stable_count: int
    avg_qs_change: float


class KeywordQSTrendsResponse(BaseModel):
    """Full quality score trends response"""
    summary: QSTrendsSummary
    improving: List[KeywordQSTrend]
    declining: List[KeywordQSTrend]
    stable: List[KeywordQSTrend]


class AdGroupPerformanceDetail(BaseModel):
    """Individual ad group performance"""
    ad_group_id: int
    ad_group_name: str
    status: str
    impressions: int
    clicks: int
    ctr: float
    conversions: float
    cost: float
    cost_per_conversion: float
    roas: float


class AdGroupAnalysis(BaseModel):
    """Comprehensive ad group analysis"""
    total_ad_groups: int
    top_performers: List[AdGroupPerformanceDetail]
    low_performers: List[AdGroupPerformanceDetail]


class LocationMetric(BaseModel):
    """Call location metrics"""
    city: str
    state: str
    call_count: int


class HourlyCallMetric(BaseModel):
    """Call volume by hour"""
    hour: int
    call_count: int
    avg_duration: float


class CallSummary(BaseModel):
    """Individual call summary"""
    call_id: int
    call_datetime: str
    duration_seconds: int
    outcome: Optional[str]
    caller_gender: Optional[str]
    caller_age: Optional[int]
    transcript_preview: Optional[str]


class CallDemographics(BaseModel):
    """Call demographic breakdown"""
    age_distribution: Dict[str, int]
    gender_distribution: Dict[str, int]
    top_locations: List[LocationMetric]


class CallAnalysis(BaseModel):
    """Comprehensive call analysis"""
    total_calls: int
    avg_duration_seconds: float
    outcome_breakdown: Dict[str, int]
    demographics: CallDemographics
    hourly_distribution: List[HourlyCallMetric]
    recent_calls: List[CallSummary]


class LeadFunnelMetrics(BaseModel):
    """Lead funnel conversion metrics"""
    impressions: int
    clicks: int
    leads: int
    vob_verified: int
    admissions: int
    impression_to_click_rate: float
    click_to_lead_rate: float
    lead_to_vob_rate: float
    vob_to_admission_rate: float
    overall_conversion_rate: float


class LandingPagePerformance(BaseModel):
    """Landing page performance aggregated from call tracking data"""
    landing_page_url: str        # normalized: scheme+host+path, no query params
    display_url: str             # host+path for display
    total_calls: int
    total_leads: int
    vob_count: int
    admissions_count: int
    call_to_lead_rate: float
    lead_to_vob_rate: float
    vob_to_admission_rate: float
    avg_talk_time_seconds: Optional[float] = None   # avg engaged talk time (non-zero)
    top_search_term: Optional[str] = None           # most frequent search query for this page
    avg_lead_score: Optional[float] = None          # avg CRM lead score via gclid
    est_cost: Optional[float] = None                # proportional spend estimate ($)
    est_cost_per_lead: Optional[float] = None       # est_cost / total_leads


class CampaignTimeSeriesPoint(BaseModel):
    """Time series data point for campaign"""
    date: str
    impressions: int
    clicks: int
    conversions: float
    cost: float
    cpc: float  # Cost per click
    leads: int
    vob: int
    admissions: int


class OptimizationRecommendation(BaseModel):
    """AI-generated optimization recommendation"""
    category: str
    priority: str
    title: str
    description: str
    expected_impact: str
    action_items: List[str]


class CampaignDetailResponse(BaseModel):
    """Complete campaign detail response"""
    campaign_info: CampaignInfo
    kpis: CampaignKPIs
    keywords: KeywordAnalysis
    ad_groups: AdGroupAnalysis
    calls: CallAnalysis
    lead_funnel: LeadFunnelMetrics
    time_series: List[CampaignTimeSeriesPoint]
    recommendations: List[OptimizationRecommendation]


@router.get("/facilities")
async def get_facilities(
    user: Optional[User] = Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get list of unique facilities/customers from campaigns.
    Filtered by user permissions if authenticated via JWT.
    Results are cached for 10 minutes.
    """
    try:
        # Check cache first
        cache_key = generate_cache_key(
            CachePrefix.ANALYTICS_FACILITIES,
            org=ctx.org_id
        )
        cached_result = cache_get(cache_key)
        if cached_result:
            logger.debug(f"Facilities cache hit for key: {cache_key}")
            return cached_result

        # Get unique campaign names from ad_group_performance
        facilities = apply_org_filter(
            db.query(
                AdGroupPerformance.campaign_name,
                AdGroupPerformance.campaign_id
            ),
            AdGroupPerformance,
            ctx.org_id,
        ).distinct().all()

        # Group by facility name (extract facility from campaign name)
        facility_map = {}
        for campaign_name, campaign_id in facilities:
            if not campaign_name:
                continue

            # Extract facility name - prioritize the first meaningful part
            # Examples:
            # "Wellness Haven | Leads-Search - CPTS" -> "Wellness Haven"
            # "ForwardRecovery|CPTS | Search Campaign" -> "ForwardRecovery"
            # "CPTS | Search Campaign" -> "CPTS"

            # First try splitting by '|'
            if '|' in campaign_name:
                facility = campaign_name.split('|')[0].strip()
            # Then try splitting by '-'
            elif '-' in campaign_name:
                facility = campaign_name.split('-')[0].strip()
            else:
                facility = campaign_name.strip()

            if facility not in facility_map:
                facility_map[facility] = []
            facility_map[facility].append(campaign_id)

        result = [
            {"name": name, "campaign_ids": list(set(ids))}
            for name, ids in facility_map.items()
        ]

        # Cache the result for 10 minutes
        cache_set(cache_key, result, CacheTTL.ANALYTICS)
        logger.success(f"Retrieved {len(result)} facilities for user {user.email if user else 'API_KEY'} (cached)")
        return result

    except Exception as e:
        logger.error(f"Error fetching facilities: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.get("/kpis")
async def get_kpis(
    days: int = Query(default=30, description="Number of days for current period"),
    campaign_ids: Optional[str] = Query(None, description="Comma-separated campaign IDs"),
    start_date: Optional[str] = Query(None, description="Custom start date (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="Custom end date (YYYY-MM-DD)"),
    user: Optional[User] = Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get KPI metrics with trends.
    Filtered by user permissions if authenticated via JWT.
    Results are cached for 5 minutes.
    """
    logger.info(f"Fetching KPIs for last {days} days")

    try:
        # Parse campaign IDs if provided
        campaign_id_list = None
        if campaign_ids:
            campaign_id_list = [int(id.strip()) for id in campaign_ids.split(',')]



        # Check cache first
        cache_key = generate_cache_key(
            CachePrefix.DASHBOARD_KPI,
            org=ctx.org_id,
            days=days,
            start=start_date if isinstance(start_date, str) else None,
            end=end_date if isinstance(end_date, str) else None,
            campaigns=",".join(map(str, sorted(campaign_id_list))) if campaign_id_list else "all"
        )
        cached_result = cache_get(cache_key)
        if cached_result:
            logger.debug(f"KPIs cache hit for key: {cache_key}")
            return cached_result

        # Calculate date ranges
        if start_date and end_date:
            # Custom date range provided
            custom_start = datetime.strptime(start_date, "%Y-%m-%d")
            custom_end = datetime.strptime(end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
            period_days = (custom_end - custom_start).days or 1
            end_date = custom_end
            start_date = custom_start
            prev_end_date = custom_start
            prev_start_date = prev_end_date - timedelta(days=period_days)
        else:
            end_date = datetime.now()
            start_date = end_date - timedelta(days=days)
            prev_end_date = start_date
            prev_start_date = prev_end_date - timedelta(days=days)

        # Helper to build campaign filter
        def add_campaign_filter(query, model):
            if campaign_id_list:
                return query.filter(model.campaign_id.in_(campaign_id_list))
            return query

        # Consolidated CRM query: leads + VOB + admissions in one query (current period)
        # Reduces 6 separate CRM queries to 2 using CASE expressions
        crm_current_query = db.query(
            func.count(CRMEnhancement.id).label('total_leads'),
            func.count(case((CRMEnhancement.vob_verified == True, 1))).label('vob_count'),
            func.count(case((CRMEnhancement.admitted == True, 1))).label('admissions_count'),
        ).filter(
            CRMEnhancement.organization_id == ctx.org_id,
            CRMEnhancement.lead_created_at >= start_date,
            CRMEnhancement.lead_created_at <= end_date
        )
        crm_current_query = add_campaign_filter(crm_current_query, CRMEnhancement)
        crm_current = crm_current_query.first()

        leads_current = crm_current.total_leads or 0
        vob_current = crm_current.vob_count or 0
        admissions_current = crm_current.admissions_count or 0

        # Consolidated CRM query (previous period)
        crm_prev_query = db.query(
            func.count(CRMEnhancement.id).label('total_leads'),
            func.count(case((CRMEnhancement.vob_verified == True, 1))).label('vob_count'),
            func.count(case((CRMEnhancement.admitted == True, 1))).label('admissions_count'),
        ).filter(
            CRMEnhancement.organization_id == ctx.org_id,
            CRMEnhancement.lead_created_at >= prev_start_date,
            CRMEnhancement.lead_created_at < prev_end_date
        )
        crm_prev_query = add_campaign_filter(crm_prev_query, CRMEnhancement)
        crm_prev = crm_prev_query.first()

        leads_prev = crm_prev.total_leads or 0
        vob_prev = crm_prev.vob_count or 0
        admissions_prev = crm_prev.admissions_count or 0

        # Consolidated CampaignPerformance: both periods in one query using CASE
        # CPA = sum(cost_micros)/1e6 / sum(conversions) — never avg(cost_per_conversion).
        camp_both_query = db.query(
            # Current period
            func.sum(case((CampaignPerformance.date >= start_date, CampaignPerformance.cost_micros), else_=0)).label('current_cost_micros'),
            func.sum(case((CampaignPerformance.date >= start_date, CampaignPerformance.conversions), else_=0)).label('current_conversions'),
            func.sum(case((CampaignPerformance.date >= start_date, CampaignPerformance.clicks), else_=0)).label('current_clicks'),
            func.avg(case((CampaignPerformance.date >= start_date, CampaignPerformance.roas))).label('current_roas'),
            # Previous period
            func.sum(case((CampaignPerformance.date < start_date, CampaignPerformance.cost_micros), else_=0)).label('prev_cost_micros'),
            func.sum(case((CampaignPerformance.date < start_date, CampaignPerformance.conversions), else_=0)).label('prev_conversions'),
            func.sum(case((CampaignPerformance.date < start_date, CampaignPerformance.clicks), else_=0)).label('prev_clicks'),
            func.avg(case((CampaignPerformance.date < start_date, CampaignPerformance.roas))).label('prev_roas'),
        ).filter(
            CampaignPerformance.organization_id == ctx.org_id,
            CampaignPerformance.date >= prev_start_date,
            CampaignPerformance.date <= end_date,
        )
        camp_both_query = add_campaign_filter(camp_both_query, CampaignPerformance)
        camp_result = camp_both_query.first()

        # Consolidated AdGroupPerformance: both periods in one query (clicks fallback)
        ads_both_query = db.query(
            func.sum(case((AdGroupPerformance.date >= start_date, AdGroupPerformance.clicks), else_=0)).label('current_clicks'),
            func.sum(case((AdGroupPerformance.date < start_date, AdGroupPerformance.clicks), else_=0)).label('prev_clicks'),
        ).filter(
            AdGroupPerformance.organization_id == ctx.org_id,
            AdGroupPerformance.date >= prev_start_date,
            AdGroupPerformance.date <= end_date,
        )
        ads_both_query = add_campaign_filter(ads_both_query, AdGroupPerformance)
        ads_result = ads_both_query.first()

        # Calculate metrics using correct formula: total_spend / total_conversions
        _spend_current = float(camp_result.current_cost_micros or 0) / 1_000_000 if camp_result else 0.0
        _conv_current = float(camp_result.current_conversions or 0) if camp_result else 0.0
        cost_per_conversion = _spend_current / _conv_current if _conv_current > 0 else 0.0

        _spend_prev = float(camp_result.prev_cost_micros or 0) / 1_000_000 if camp_result else 0.0
        _conv_prev = float(camp_result.prev_conversions or 0) if camp_result else 0.0
        cost_per_conversion_prev = _spend_prev / _conv_prev if _conv_prev > 0 else 0.0

        roas = float(camp_result.current_roas or 0) if camp_result else 0
        roas_prev = float(camp_result.prev_roas or 0) if camp_result else 0

        # Clicks: prefer CampaignPerformance, fall back to AdGroupPerformance
        total_clicks_current = int(camp_result.current_clicks or 0) if camp_result and camp_result.current_clicks else int(ads_result.current_clicks or 0) if ads_result else 0
        click_to_lead_rate_current = (leads_current / total_clicks_current * 100) if total_clicks_current > 0 else 0.0

        total_clicks_prev = int(camp_result.prev_clicks or 0) if camp_result and camp_result.prev_clicks else int(ads_result.prev_clicks or 0) if ads_result else 0
        click_to_lead_rate_prev = (leads_prev / total_clicks_prev * 100) if total_clicks_prev > 0 else 0.0

        # Get trend data (last 7 days) — batch queries instead of N+1 loop
        trend_days = min(days, 7)
        trend_start = end_date - timedelta(days=trend_days)

        # Build date list for consistent output (fill zeros for missing days)
        trend_dates = [
            (trend_start + timedelta(days=i)).date()
            for i in range(trend_days)
        ]

        # Single query: leads + vob + admissions grouped by day
        crm_trend_query = db.query(
            cast(CRMEnhancement.lead_created_at, Date).label('day'),
            func.count(CRMEnhancement.id).label('leads'),
            func.count(case((CRMEnhancement.vob_verified == True, 1))).label('vob'),
            func.count(case((CRMEnhancement.admitted == True, 1))).label('admissions'),
        ).filter(
            CRMEnhancement.organization_id == ctx.org_id,
            CRMEnhancement.lead_created_at >= trend_start,
            CRMEnhancement.lead_created_at < end_date,
        )
        crm_trend_query = add_campaign_filter(crm_trend_query, CRMEnhancement)
        crm_trend_rows = crm_trend_query.group_by(
            cast(CRMEnhancement.lead_created_at, Date)
        ).all()

        # Index by date for O(1) lookup
        crm_by_day = {row.day: row for row in crm_trend_rows}

        trends = {
            'leads': [float(crm_by_day[d].leads) if d in crm_by_day else 0.0 for d in trend_dates],
            'vob': [float(crm_by_day[d].vob) if d in crm_by_day else 0.0 for d in trend_dates],
            'admissions': [float(crm_by_day[d].admissions) if d in crm_by_day else 0.0 for d in trend_dates],
        }

        # Single query: ads metrics grouped by day from CampaignPerformance (has cost_micros)
        camp_trend_query = db.query(
            CampaignPerformance.date.label('day'),
            func.sum(CampaignPerformance.cost_micros).label('total_cost_micros'),
            func.sum(CampaignPerformance.conversions).label('conversions'),
            func.avg(CampaignPerformance.roas).label('roas'),
            func.sum(CampaignPerformance.clicks).label('clicks'),
        ).filter(
            CampaignPerformance.organization_id == ctx.org_id,
            CampaignPerformance.date >= trend_start,
            CampaignPerformance.date < end_date,
        )
        camp_trend_query = add_campaign_filter(camp_trend_query, CampaignPerformance)
        camp_trend_rows = camp_trend_query.group_by(CampaignPerformance.date).all()

        camp_by_day = {row.day: row for row in camp_trend_rows}

        # Also keep AdGroupPerformance trend for clicks fallback
        ads_trend_query = db.query(
            cast(AdGroupPerformance.date, Date).label('day'),
            func.sum(AdGroupPerformance.clicks).label('clicks'),
        ).filter(
            AdGroupPerformance.organization_id == ctx.org_id,
            AdGroupPerformance.date >= trend_start,
            AdGroupPerformance.date < end_date,
        )
        ads_trend_query = add_campaign_filter(ads_trend_query, AdGroupPerformance)
        ads_trend_rows = ads_trend_query.group_by(cast(AdGroupPerformance.date, Date)).all()
        ads_by_day = {row.day: row for row in ads_trend_rows}

        trends['cost_per_conversion'] = []
        for d in trend_dates:
            if d in camp_by_day:
                row = camp_by_day[d]
                spend = float(row.total_cost_micros or 0) / 1_000_000
                conv = float(row.conversions or 0)
                trends['cost_per_conversion'].append(spend / conv if conv > 0 else 0.0)
            else:
                trends['cost_per_conversion'].append(0.0)

        trends['roas'] = [
            float(camp_by_day[d].roas or 0) if d in camp_by_day else 0.0
            for d in trend_dates
        ]

        # Click-to-lead rate: combine CRM leads per day with ads clicks per day
        trends['click_to_lead_rate'] = [
            (
                (crm_by_day[d].leads / float(ads_by_day[d].clicks) * 100)
                if d in crm_by_day and d in ads_by_day and ads_by_day[d].clicks
                else 0.0
            )
            for d in trend_dates
        ]

        # Build response
        response = {
            "leads": {
                "value": float(leads_current),
                "delta": (leads_current - leads_prev) / leads_prev if leads_prev > 0 else 0,
                "trend": trends['leads']
            },
            "vob": {
                "value": float(vob_current),
                "delta": (vob_current - vob_prev) / vob_prev if vob_prev > 0 else 0,
                "trend": trends['vob']
            },
            "admissions": {
                "value": float(admissions_current),
                "delta": (admissions_current - admissions_prev) / admissions_prev if admissions_prev > 0 else 0,
                "trend": trends['admissions']
            },
            "cost_per_conversion": {
                "value": cost_per_conversion,
                "delta": (cost_per_conversion - cost_per_conversion_prev) / cost_per_conversion_prev if cost_per_conversion_prev > 0 else 0,
                "trend": trends['cost_per_conversion']
            },
            "roas": {
                "value": roas,
                "delta": (roas - roas_prev) / roas_prev if roas_prev > 0 else 0,
                "trend": trends['roas']
            },
            "click_to_lead_rate": {
                "value": click_to_lead_rate_current,
                "delta": (click_to_lead_rate_current - click_to_lead_rate_prev) / click_to_lead_rate_prev if click_to_lead_rate_prev > 0 else 0,
                "trend": trends['click_to_lead_rate']
            }
        }

        # Cache the result for 5 minutes
        cache_set(cache_key, response, CacheTTL.DASHBOARD)
        logger.success("Retrieved KPIs successfully (cached)")
        return response

    except Exception as e:
        logger.error(f"Error fetching KPIs: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.get("/campaigns")
async def get_campaigns(
    days: int = Query(default=30, description="Number of days to look back"),
    campaign_ids: Optional[str] = Query(None, description="Comma-separated campaign IDs"),
    start_date: Optional[str] = Query(None, description="Custom start date (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="Custom end date (YYYY-MM-DD)"),
    user: Optional[User] = Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get campaign performance summaries.
    Filtered by user permissions if authenticated via JWT.
    Results are cached for 10 minutes.
    """
    logger.info(f"Fetching campaigns for last {days} days")

    try:
        # Parse campaign IDs
        campaign_id_list = None
        if campaign_ids:
            campaign_id_list = [int(id.strip()) for id in campaign_ids.split(',')]



        # Check cache first
        cache_key = generate_cache_key(
            CachePrefix.ANALYTICS_CAMPAIGNS,
            org=ctx.org_id,
            days=days,
            start=start_date if isinstance(start_date, str) else None,
            end=end_date if isinstance(end_date, str) else None,
            campaigns=",".join(map(str, sorted(campaign_id_list))) if campaign_id_list else "all"
        )
        cached_result = cache_get(cache_key)
        if cached_result:
            logger.debug(f"Campaigns cache hit for key: {cache_key}")
            return cached_result

        # Date range - use full calendar days, not hours
        if start_date and end_date:
            # Custom date range provided
            start_date = datetime.strptime(start_date, "%Y-%m-%d")
            end_date = datetime.strptime(end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59, microsecond=999999)
        elif days > 3650:
            # No date filter for "all time"
            start_date = None
            end_date = None
            logger.info(f"Fetching ALL campaigns (no date filter)")
        else:
            # "Last N days" means the N most recent complete days, excluding today
            end_date = (datetime.now() - timedelta(days=1)).replace(hour=23, minute=59, second=59, microsecond=999999)
            start_date = (end_date - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)

        # Use GoogleAdsCampaign as the base (shows ALL campaigns including
        # zero-activity ones), LEFT JOIN CampaignPerformance for metrics.
        # Build a performance subquery first to aggregate metrics per campaign.
        perf_filters = [
            CampaignPerformance.organization_id == ctx.org_id,
        ]
        if start_date and end_date:
            perf_filters.append(CampaignPerformance.date >= start_date)
            perf_filters.append(CampaignPerformance.date <= end_date)
        if campaign_id_list:
            perf_filters.append(
                CampaignPerformance.campaign_id.in_(campaign_id_list)
            )

        perf_sub = db.query(
            CampaignPerformance.campaign_id.label('perf_campaign_id'),
            func.sum(CampaignPerformance.impressions).label('impressions'),
            func.sum(CampaignPerformance.clicks).label('clicks'),
            func.sum(CampaignPerformance.cost_micros).label('total_cost_micros'),
            func.sum(CampaignPerformance.conversions).label('conversions'),
            func.avg(CampaignPerformance.roas).label('roas'),
        ).filter(
            *perf_filters
        ).group_by(
            CampaignPerformance.campaign_id
        ).subquery()

        # Main query: catalog LEFT JOIN performance
        query = db.query(
            GoogleAdsCampaign.campaign_id,
            GoogleAdsCampaign.campaign_name,
            GoogleAdsCampaign.campaign_status,
            GoogleAdsCampaign.serving_status,
            GoogleAdsCampaign.advertising_channel_type,
            GoogleAdsCampaign.bidding_strategy_type,
            GoogleAdsCampaign.campaign_budget_amount_micros,
            GoogleAdsCampaign.target_roas,
            perf_sub.c.impressions,
            perf_sub.c.clicks,
            perf_sub.c.total_cost_micros,
            perf_sub.c.conversions,
            perf_sub.c.roas,
        ).outerjoin(
            perf_sub,
            GoogleAdsCampaign.campaign_id == perf_sub.c.perf_campaign_id,
        ).filter(
            GoogleAdsCampaign.organization_id == ctx.org_id,
        )

        if campaign_id_list:
            query = query.filter(
                GoogleAdsCampaign.campaign_id.in_(campaign_id_list)
            )

        campaigns = query.all()

        results = []
        for campaign in campaigns:
            conversions = float(campaign.conversions or 0)
            clicks = int(campaign.clicks or 0)
            impressions = int(campaign.impressions or 0)

            # Convert cost from micros to dollars
            cost = float(campaign.total_cost_micros or 0) / 1_000_000.0
            cost_per_conversion = cost / conversions if conversions > 0 else 0.0

            # Calculate accurate CTR from totals (not average of daily CTRs)
            accurate_ctr = (clicks / impressions) if impressions > 0 else 0.0

            # Daily budget from catalog (micros -> dollars)
            daily_budget = (
                float(campaign.campaign_budget_amount_micros) / 1_000_000.0
                if campaign.campaign_budget_amount_micros
                else None
            )

            results.append({
                "campaign_id": campaign.campaign_id,
                "campaign_name": campaign.campaign_name or "Unknown",
                "status": campaign.campaign_status or "UNKNOWN",
                "serving_status": campaign.serving_status,
                "advertising_channel_type": campaign.advertising_channel_type,
                "bidding_strategy_type": campaign.bidding_strategy_type,
                "daily_budget": daily_budget,
                "target_roas": campaign.target_roas,
                "impressions": impressions,
                "clicks": clicks,
                "ctr": accurate_ctr,
                "cost": cost,
                "conversions": conversions,
                "cost_per_conversion": cost_per_conversion,
                "conversion_rate": (conversions / clicks) if clicks > 0 else 0,
                "roas": float(campaign.roas or 0),
            })

        # Cache the result for 10 minutes
        cache_set(cache_key, results, CacheTTL.ANALYTICS)
        logger.success(f"Retrieved {len(results)} campaigns (cached)")
        return results

    except Exception as e:
        logger.error(f"Error fetching campaigns: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.get("/timeseries")
async def get_timeseries(
    days: int = Query(default=30, description="Number of days to look back"),
    campaign_ids: Optional[str] = Query(None, description="Comma-separated campaign IDs"),
    start_date: Optional[str] = Query(None, description="Custom start date (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="Custom end date (YYYY-MM-DD)"),
    user: Optional[User] = Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get time series data for charts.
    Filtered by user permissions if authenticated via JWT.
    Results are cached for 10 minutes.
    """
    logger.info(f"Fetching time series for last {days} days")

    try:
        # Parse campaign IDs
        campaign_id_list = None
        if campaign_ids:
            campaign_id_list = [int(id.strip()) for id in campaign_ids.split(',')]

        # Check cache first (before start_date/end_date are overwritten to datetime)
        cache_key = generate_cache_key(
            CachePrefix.ANALYTICS_TIMESERIES,
            org=ctx.org_id,
            days=days,
            start=start_date if isinstance(start_date, str) else None,
            end=end_date if isinstance(end_date, str) else None,
            campaigns=",".join(map(str, sorted(campaign_id_list))) if campaign_id_list else "all"
        )
        cached_result = cache_get(cache_key)
        if cached_result:
            logger.debug(f"Timeseries cache hit for key: {cache_key}")
            return cached_result

        # Date range - use full calendar days, not hours
        if start_date and end_date:
            # Custom date range provided
            start_date = datetime.strptime(start_date, "%Y-%m-%d")
            end_date = datetime.strptime(end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59, microsecond=999999)
        else:
            end_date = datetime.now().replace(hour=23, minute=59, second=59, microsecond=999999)
            start_date = (end_date - timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)

        # Query aggregated by date
        query = db.query(
            func.date(AdGroupPerformance.date).label('date'),
            func.sum(AdGroupPerformance.clicks).label('clicks'),
            func.sum(AdGroupPerformance.conversions).label('conversions'),
            func.sum(AdGroupPerformance.impressions).label('impressions')
        ).filter(
            AdGroupPerformance.organization_id == ctx.org_id,
            AdGroupPerformance.date >= start_date,
            AdGroupPerformance.date <= end_date
        )

        if campaign_id_list:
            query = query.filter(AdGroupPerformance.campaign_id.in_(campaign_id_list))

        query = query.group_by(func.date(AdGroupPerformance.date)).order_by(func.date(AdGroupPerformance.date))

        results = query.all()

        # Pre-aggregate cost from KeywordPerformance in a single query (not N+1)
        cost_query = db.query(
            func.date(KeywordPerformance.date).label('cost_date'),
            func.sum(KeywordPerformance.cost_micros).label('total_cost_micros')
        ).filter(
            KeywordPerformance.organization_id == ctx.org_id,
            KeywordPerformance.date >= start_date,
            KeywordPerformance.date <= end_date
        )
        if campaign_id_list:
            cost_query = cost_query.filter(KeywordPerformance.campaign_id.in_(campaign_id_list))
        cost_query = cost_query.group_by(func.date(KeywordPerformance.date))
        cost_rows = cost_query.all()

        # Index by date string for O(1) lookup (matches row.date format from AdGroupPerformance query)
        cost_by_date = {}
        for crow in cost_rows:
            key = crow.cost_date.isoformat() if isinstance(crow.cost_date, date) else str(crow.cost_date)
            cost_by_date[key] = float(crow.total_cost_micros or 0) / 1_000_000

        # Merge AdGroupPerformance metrics with KeywordPerformance cost
        timeseries = []
        for row in results:
            date_key = row.date.isoformat() if isinstance(row.date, date) else str(row.date)
            timeseries.append({
                "date": date_key,
                "clicks": int(row.clicks or 0),
                "cost": cost_by_date.get(date_key, 0.0),
                "conversions": float(row.conversions or 0),
                "impressions": int(row.impressions or 0)
            })

        # Cache the result for 10 minutes
        cache_set(cache_key, timeseries, CacheTTL.ANALYTICS)
        logger.success(f"Retrieved {len(timeseries)} data points (cached)")
        return timeseries

    except Exception as e:
        logger.error(f"Error fetching time series: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.get("/campaigns/{campaign_id}/details", response_model=CampaignDetailResponse)
async def get_campaign_details(
    campaign_id: int = Path(..., description="Campaign ID"),
    days: int = Query(default=30, description="Number of days to look back"),
    user: Optional[User] = Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get comprehensive campaign details including keywords, calls, leads, and AI recommendations.
    Filtered by user permissions if authenticated via JWT.
    """
    logger.info(f"Fetching detailed data for campaign {campaign_id} (last {days} days)")

    try:
        # Date range - use full calendar days, not hours
        # If days > 3650 (10 years), treat as "all time" with no date filter
        if days > 3650:
            start_date = None
            end_date = None
            logger.info(f"Fetching ALL data for campaign {campaign_id} (no date filter)")
        else:
            end_date = datetime.now().replace(hour=23, minute=59, second=59, microsecond=999999)
            start_date = (end_date - timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)

        # ============================================
        # 1. CAMPAIGN INFO — prefer catalog, fallback to performance tables
        # ============================================
        catalog_entry = db.query(GoogleAdsCampaign).filter(
            GoogleAdsCampaign.organization_id == ctx.org_id,
            GoogleAdsCampaign.campaign_id == campaign_id,
        ).first()

        if catalog_entry:
            budget_dollars = (
                float(catalog_entry.campaign_budget_amount_micros) / 1_000_000
                if catalog_entry.campaign_budget_amount_micros
                else None
            )
            campaign_info = CampaignInfo(
                campaign_id=campaign_id,
                campaign_name=catalog_entry.campaign_name or "Unknown Campaign",
                status=catalog_entry.campaign_status or "UNKNOWN",
                campaign_type=catalog_entry.advertising_channel_type,
                budget_amount=budget_dollars,
                bid_strategy_type=catalog_entry.bidding_strategy_type,
                start_date=catalog_entry.start_date,
                optimization_score=catalog_entry.optimization_score,
                serving_status=catalog_entry.serving_status,
                advertising_channel_type=catalog_entry.advertising_channel_type,
                target_roas=catalog_entry.target_roas,
            )
        else:
            # Fallback: try performance tables for campaigns not yet in catalog
            campaign_data = db.query(CampaignPerformance).filter(
                CampaignPerformance.organization_id == ctx.org_id,
                CampaignPerformance.campaign_id == campaign_id,
            ).first()

            if not campaign_data:
                campaign_data = db.query(AdGroupPerformance).filter(
                    AdGroupPerformance.organization_id == ctx.org_id,
                    AdGroupPerformance.campaign_id == campaign_id,
                ).first()

            if not campaign_data:
                raise HTTPException(
                    status_code=404,
                    detail=f"Campaign {campaign_id} not found",
                )

            campaign_info = CampaignInfo(
                campaign_id=campaign_id,
                campaign_name=campaign_data.campaign_name or "Unknown Campaign",
                status=getattr(campaign_data, 'campaign_status', 'Active'),
                campaign_type=getattr(campaign_data, 'campaign_type', None),
                budget_amount=getattr(campaign_data, 'campaign_budget_amount', None),
                bid_strategy_type=getattr(campaign_data, 'bidding_strategy_type', None),
                start_date=None,
                optimization_score=getattr(campaign_data, 'optimization_score', None),
            )

        # ============================================
        # 2. CAMPAIGN KPIs
        # ============================================
        # Use CampaignPerformance for metrics (more comprehensive than AdGroupPerformance)
        ads_query = db.query(
            func.sum(CampaignPerformance.impressions).label('impressions'),
            func.sum(CampaignPerformance.clicks).label('clicks'),
            func.avg(CampaignPerformance.click_through_rate).label('ctr'),
            func.sum(CampaignPerformance.conversions).label('conversions'),
            func.avg(CampaignPerformance.roas).label('roas'),
            func.sum(CampaignPerformance.cost_micros).label('total_cost_micros')
        ).filter(
            CampaignPerformance.organization_id == ctx.org_id,
            CampaignPerformance.campaign_id == campaign_id
        )

        if start_date and end_date:
            ads_query = ads_query.filter(
                CampaignPerformance.date >= start_date,
                CampaignPerformance.date <= end_date
            )

        ads_metrics = ads_query.first()

        total_conversions = float(ads_metrics.conversions or 0)
        total_clicks = int(ads_metrics.clicks or 0)
        total_impressions = int(ads_metrics.impressions or 0)
        avg_roas = float(ads_metrics.roas or 0)

        # Calculate spend from cost_micros
        total_spend = float(ads_metrics.total_cost_micros or 0) / 1_000_000

        # Calculate cost per conversion
        avg_cost_per_conversion = total_spend / total_conversions if total_conversions > 0 else 0.0

        logger.info(f"Campaign {campaign_id} metrics - Impressions: {total_impressions}, Clicks: {total_clicks}, Conversions: {total_conversions}, Spend: ${total_spend:.2f}")

        # Calculate avg_cpc from actual spend
        avg_cpc_actual = total_spend / total_clicks if total_clicks > 0 else 0.0

        # Get keyword quality score average
        qs_query = db.query(
            func.avg(KeywordPerformance.quality_score).label('avg_qs')
        ).filter(
            KeywordPerformance.organization_id == ctx.org_id,
            KeywordPerformance.campaign_id == campaign_id,
            KeywordPerformance.quality_score.isnot(None)
        )

        if start_date and end_date:
            qs_query = qs_query.filter(
                KeywordPerformance.date >= start_date,
                KeywordPerformance.date <= end_date
            )

        avg_quality_score_result = qs_query.first()

        avg_quality_score = float(avg_quality_score_result.avg_qs or 0) if avg_quality_score_result else 0.0

        # Get leads from CRM
        leads_query = db.query(func.count(CRMEnhancement.id)).filter(
            CRMEnhancement.organization_id == ctx.org_id,
            CRMEnhancement.campaign_id == campaign_id
        )
        if start_date and end_date:
            leads_query = leads_query.filter(
                CRMEnhancement.lead_created_at >= start_date,
                CRMEnhancement.lead_created_at <= end_date
            )
        leads_count = leads_query.scalar() or 0

        vob_query = db.query(func.count(CRMEnhancement.id)).filter(
            CRMEnhancement.organization_id == ctx.org_id,
            CRMEnhancement.campaign_id == campaign_id,
            CRMEnhancement.vob_verified == True
        )
        if start_date and end_date:
            vob_query = vob_query.filter(
                CRMEnhancement.lead_created_at >= start_date,
                CRMEnhancement.lead_created_at <= end_date
            )
        vob_count = vob_query.scalar() or 0

        admission_query = db.query(func.count(CRMEnhancement.id)).filter(
            CRMEnhancement.organization_id == ctx.org_id,
            CRMEnhancement.campaign_id == campaign_id,
            CRMEnhancement.admitted == True
        )
        if start_date and end_date:
            admission_query = admission_query.filter(
                CRMEnhancement.lead_created_at >= start_date,
                CRMEnhancement.lead_created_at <= end_date
            )
        admission_count = admission_query.scalar() or 0

        # Recalculate cost_per_conversion from actual spend
        actual_cost_per_conversion = total_spend / total_conversions if total_conversions > 0 else 0.0

        # Calculate accurate CTR from totals (not average of daily CTRs)
        # Return as decimal (0-1) for frontend to format consistently
        accurate_ctr = (total_clicks / total_impressions) if total_impressions > 0 else 0.0

        kpis = CampaignKPIs(
            total_spend=total_spend,
            total_conversions=total_conversions,
            total_clicks=total_clicks,
            total_impressions=total_impressions,
            avg_ctr=accurate_ctr,  # Use calculated CTR from total clicks/impressions
            avg_cpc=avg_cpc_actual,  # Use actual CPC from deduplicated keyword performance
            avg_quality_score=avg_quality_score,
            conversion_rate=(total_conversions / total_clicks) if total_clicks > 0 else 0.0,
            cost_per_conversion=actual_cost_per_conversion,  # Use actual cost per conversion
            roas=avg_roas,  # Use ROAS from AdGroupPerformance
            lead_count=leads_count,
            vob_count=vob_count,
            admission_count=admission_count,
            admission_rate=(admission_count / leads_count) if leads_count > 0 else 0.0
        )

        # ============================================
        # 3. KEYWORD ANALYSIS
        # ============================================
        keywords_query = db.query(KeywordPerformance).filter(
            KeywordPerformance.organization_id == ctx.org_id,
            KeywordPerformance.campaign_id == campaign_id
        )
        if start_date and end_date:
            keywords_query = keywords_query.filter(
                KeywordPerformance.date >= start_date,
                KeywordPerformance.date <= end_date
            )
        keywords_data = keywords_query.all()

        # Aggregate keywords by keyword_text
        keyword_aggregates = defaultdict(lambda: {
            'match_type': '',
            'quality_score': None,
            'impressions': 0,
            'clicks': 0,
            'conversions': 0.0,
            'cost_per_conversion': 0.0,
            'status': 'Active',
            'count': 0
        })

        for kw in keywords_data:
            key = kw.keyword_text or 'Unknown'
            agg = keyword_aggregates[key]
            agg['match_type'] = kw.match_type or 'Unknown'
            agg['quality_score'] = kw.quality_score
            agg['impressions'] += kw.impressions or 0
            agg['clicks'] += kw.clicks or 0
            agg['conversions'] += kw.conversions or 0.0
            agg['cost_per_conversion'] = kw.cost_per_conversion or 0.0
            agg['status'] = kw.keyword_status or 'Active'
            agg['count'] += 1

        # Convert to list
        keyword_list = []
        for keyword_text, agg in keyword_aggregates.items():
            clicks = agg['clicks']
            keyword_list.append(KeywordPerformanceDetail(
                keyword_text=keyword_text,
                match_type=agg['match_type'],
                quality_score=agg['quality_score'],
                impressions=agg['impressions'],
                clicks=clicks,
                ctr=(clicks / agg['impressions']) if agg['impressions'] > 0 else 0.0,
                conversions=agg['conversions'],
                cost_per_conversion=agg['cost_per_conversion'],
                status=agg['status']
            ))

        # Sort by clicks DESC for top performers (shows highest traffic keywords)
        top_performers = sorted(keyword_list, key=lambda x: x.clicks, reverse=True)[:10]

        # Low quality keywords (QS < 5)
        low_quality = [kw for kw in keyword_list if kw.quality_score and kw.quality_score < 5][:10]

        # Quality score distribution
        qs_distribution = {}
        for kw in keyword_list:
            if kw.quality_score:
                score = str(kw.quality_score)
                qs_distribution[score] = qs_distribution.get(score, 0) + 1

        # Match type breakdown
        match_type_data = defaultdict(lambda: {
            'keyword_count': 0,
            'total_conversions': 0.0,
            'total_clicks': 0,
            'total_impressions': 0
        })

        for kw in keyword_list:
            mt = kw.match_type
            match_type_data[mt]['keyword_count'] += 1
            match_type_data[mt]['total_conversions'] += kw.conversions
            match_type_data[mt]['total_clicks'] += kw.clicks
            match_type_data[mt]['total_impressions'] += kw.impressions

        match_type_breakdown = {}
        for mt, data in match_type_data.items():
            match_type_breakdown[mt] = MatchTypeMetrics(
                keyword_count=data['keyword_count'],
                total_conversions=data['total_conversions'],
                avg_ctr=(data['total_clicks'] / data['total_impressions']) if data['total_impressions'] > 0 else 0.0,
                avg_cost_per_conversion=(kpis.cost_per_conversion)
            )

        keywords_analysis = KeywordAnalysis(
            total_keywords=len(keyword_list),
            avg_quality_score=avg_quality_score,
            top_performers=top_performers,
            low_quality_keywords=low_quality,
            quality_score_distribution=qs_distribution,
            match_type_breakdown=match_type_breakdown
        )

        # ============================================
        # 3.5 AD GROUP ANALYSIS
        # ============================================
        ad_groups_query = db.query(
            KeywordPerformance.ad_group_id,
            KeywordPerformance.ad_group_name,
            func.sum(KeywordPerformance.clicks).label('total_clicks'),
            func.sum(KeywordPerformance.impressions).label('total_impressions'),
            func.sum(KeywordPerformance.conversions).label('total_conversions'),
            func.sum(KeywordPerformance.cost_micros).label('total_cost_micros'),
            func.sum(KeywordPerformance.conversion_value).label('total_conversion_value')
        ).filter(
            KeywordPerformance.organization_id == ctx.org_id,
            KeywordPerformance.campaign_id == campaign_id,
            KeywordPerformance.ad_group_id.isnot(None)
        )

        if start_date and end_date:
            ad_groups_query = ad_groups_query.filter(
                KeywordPerformance.date >= start_date,
                KeywordPerformance.date <= end_date
            )

        ad_groups_data = ad_groups_query.group_by(
            KeywordPerformance.ad_group_id,
            KeywordPerformance.ad_group_name
        ).all()

        ad_group_list = []
        for ag in ad_groups_data:
            clicks = int(ag.total_clicks or 0)
            impressions = int(ag.total_impressions or 0)
            conversions = float(ag.total_conversions or 0)
            cost = float(ag.total_cost_micros or 0) / 1_000_000
            conversion_value = float(ag.total_conversion_value or 0)

            # Calculate ROAS (Return on Ad Spend)
            roas = conversion_value / cost if cost > 0 else 0.0

            ad_group_list.append(AdGroupPerformanceDetail(
                ad_group_id=int(ag.ad_group_id) if ag.ad_group_id else 0,
                ad_group_name=ag.ad_group_name or 'Unknown Ad Group',
                status='Active',
                impressions=impressions,
                clicks=clicks,
                ctr=(clicks / impressions) if impressions > 0 else 0.0,
                conversions=conversions,
                cost=cost,
                cost_per_conversion=cost / conversions if conversions > 0 else 0.0,
                roas=roas
            ))

        # Sort by clicks (top performers)
        top_ad_groups = sorted(ad_group_list, key=lambda x: x.clicks, reverse=True)[:5]

        # Low performers (high spend, low conversions)
        low_ad_groups = sorted(
            [ag for ag in ad_group_list if ag.conversions == 0],
            key=lambda x: x.cost,
            reverse=True
        )[:5]

        ad_groups_analysis = AdGroupAnalysis(
            total_ad_groups=len(ad_group_list),
            top_performers=top_ad_groups,
            low_performers=low_ad_groups
        )

        # ============================================
        # 4. CALL ANALYSIS
        # ============================================
        # Shared filters for all call analysis queries
        call_filters = [
            CallLevelData.organization_id == ctx.org_id,
            CallLevelData.campaign_id == campaign_id,
        ]
        if start_date and end_date:
            call_filters.extend([
                CallLevelData.call_datetime >= start_date,
                CallLevelData.call_datetime <= end_date,
            ])

        # Totals
        totals = db.query(
            func.count(CallLevelData.call_id).label('total_calls'),
            func.coalesce(func.avg(CallLevelData.call_duration_seconds), 0).label('avg_duration')
        ).filter(*call_filters).first()
        total_calls = totals.total_calls or 0
        avg_duration = float(totals.avg_duration)

        # Outcome breakdown
        outcome_rows = db.query(
            func.coalesce(CallLevelData.call_outcome, 'Unknown').label('outcome'),
            func.count(CallLevelData.call_id).label('cnt')
        ).filter(*call_filters).group_by('outcome').all()
        outcome_breakdown = {row.outcome: row.cnt for row in outcome_rows}

        # Age distribution
        age_rows = db.query(
            case(
                (CallLevelData.caller_age < 25, '18-24'),
                (CallLevelData.caller_age < 35, '25-34'),
                (CallLevelData.caller_age < 45, '35-44'),
                (CallLevelData.caller_age < 55, '45-54'),
                else_='55+'
            ).label('age_range'),
            func.count(CallLevelData.call_id).label('cnt')
        ).filter(*call_filters, CallLevelData.caller_age.isnot(None)).group_by('age_range').all()
        age_distribution = {row.age_range: row.cnt for row in age_rows}

        # Gender distribution
        gender_rows = db.query(
            CallLevelData.caller_gender,
            func.count(CallLevelData.call_id).label('cnt')
        ).filter(*call_filters, CallLevelData.caller_gender.isnot(None)).group_by(CallLevelData.caller_gender).all()
        gender_distribution = {row.caller_gender: row.cnt for row in gender_rows}

        # Top 5 locations
        location_rows = db.query(
            CallLevelData.city,
            CallLevelData.state,
            func.count(CallLevelData.call_id).label('cnt')
        ).filter(
            *call_filters,
            CallLevelData.city.isnot(None),
            CallLevelData.state.isnot(None),
        ).group_by(CallLevelData.city, CallLevelData.state).order_by(
            func.count(CallLevelData.call_id).desc()
        ).limit(5).all()
        top_locations = [LocationMetric(city=row.city, state=row.state, call_count=row.cnt) for row in location_rows]

        # Hourly distribution
        hourly_rows = db.query(
            extract('hour', CallLevelData.call_datetime).label('hour'),
            func.count(CallLevelData.call_id).label('cnt'),
            func.coalesce(func.sum(CallLevelData.call_duration_seconds), 0).label('total_dur')
        ).filter(*call_filters, CallLevelData.call_datetime.isnot(None)).group_by('hour').all()

        hourly_map = {int(row.hour): {'count': row.cnt, 'total_duration': int(row.total_dur)} for row in hourly_rows}
        hourly_distribution = []
        for hour in range(24):
            data = hourly_map.get(hour, {'count': 0, 'total_duration': 0})
            hourly_distribution.append(HourlyCallMetric(
                hour=hour,
                call_count=data['count'],
                avg_duration=(data['total_duration'] / data['count']) if data['count'] > 0 else 0.0
            ))

        # Recent calls (last 5) - only fetch needed columns, truncate transcript in SQL
        recent_rows = db.query(
            CallLevelData.call_id,
            CallLevelData.call_datetime,
            CallLevelData.call_duration_seconds,
            CallLevelData.call_outcome,
            CallLevelData.caller_gender,
            CallLevelData.caller_age,
            func.left(CallLevelData.transcript, 203).label('transcript_preview')
        ).filter(*call_filters, CallLevelData.call_datetime.isnot(None)).order_by(CallLevelData.call_datetime.desc()).limit(5).all()

        recent_calls = []
        for call in recent_rows:
            preview = None
            if call.transcript_preview:
                preview = call.transcript_preview[:200]
                if len(call.transcript_preview) > 200:
                    preview += "..."
            recent_calls.append(CallSummary(
                call_id=call.call_id,
                call_datetime=call.call_datetime.isoformat() if call.call_datetime else "",
                duration_seconds=call.call_duration_seconds or 0,
                outcome=call.call_outcome,
                caller_gender=call.caller_gender,
                caller_age=call.caller_age,
                transcript_preview=preview
            ))

        calls_analysis = CallAnalysis(
            total_calls=total_calls,
            avg_duration_seconds=avg_duration,
            outcome_breakdown=outcome_breakdown,
            demographics=CallDemographics(
                age_distribution=age_distribution,
                gender_distribution=gender_distribution,
                top_locations=top_locations
            ),
            hourly_distribution=hourly_distribution,
            recent_calls=recent_calls
        )

        # ============================================
        # 5. LEAD FUNNEL
        # ============================================
        lead_funnel = LeadFunnelMetrics(
            impressions=total_impressions,
            clicks=total_clicks,
            leads=leads_count,
            vob_verified=vob_count,
            admissions=admission_count,
            impression_to_click_rate=(total_clicks / total_impressions) if total_impressions > 0 else 0.0,
            click_to_lead_rate=(leads_count / total_clicks) if total_clicks > 0 else 0.0,
            lead_to_vob_rate=(vob_count / leads_count) if leads_count > 0 else 0.0,
            vob_to_admission_rate=(admission_count / vob_count) if vob_count > 0 else 0.0,
            overall_conversion_rate=(admission_count / total_impressions) if total_impressions > 0 else 0.0
        )

        # ============================================
        # 6. TIME SERIES (OPTIMIZED)
        # ============================================
        time_series = []

        # Get daily data from AdGroupPerformance
        ads_daily_query = db.query(
            func.date(AdGroupPerformance.date).label('date'),
            func.sum(AdGroupPerformance.impressions).label('impressions'),
            func.sum(AdGroupPerformance.clicks).label('clicks'),
            func.sum(AdGroupPerformance.conversions).label('conversions')
        ).filter(
            AdGroupPerformance.organization_id == ctx.org_id,
            AdGroupPerformance.campaign_id == campaign_id
        )
        if start_date and end_date:
            ads_daily_query = ads_daily_query.filter(
                AdGroupPerformance.date >= start_date,
                AdGroupPerformance.date <= end_date
            )
        ads_daily = ads_daily_query.group_by(func.date(AdGroupPerformance.date)).order_by(func.date(AdGroupPerformance.date)).all()

        # Get accurate cost data from KeywordPerformance grouped by date (deduplicated)
        # First deduplicate by keyword/ad_group/date, then sum by date
        subquery_daily_query = db.query(
            KeywordPerformance.keyword_text,
            KeywordPerformance.ad_group_id,
            func.date(KeywordPerformance.date).label('date'),
            func.max(KeywordPerformance.cost_micros).label('cost_micros')
        ).filter(
            KeywordPerformance.organization_id == ctx.org_id,
            KeywordPerformance.campaign_id == campaign_id
        )
        if start_date and end_date:
            subquery_daily_query = subquery_daily_query.filter(
                KeywordPerformance.date >= start_date,
                KeywordPerformance.date <= end_date
            )
        subquery_daily = subquery_daily_query.group_by(
            KeywordPerformance.keyword_text,
            KeywordPerformance.ad_group_id,
            func.date(KeywordPerformance.date)
        ).subquery()

        cost_daily = db.query(
            subquery_daily.c.date,
            func.sum(subquery_daily.c.cost_micros).label('cost_micros')
        ).group_by(subquery_daily.c.date).all()

        # Get ALL lead data grouped by date in ONE query
        lead_daily_query = db.query(
            func.date(CRMEnhancement.lead_created_at).label('date'),
            func.count(CRMEnhancement.id).label('leads'),
            func.sum(func.cast(CRMEnhancement.vob_verified, Integer)).label('vob'),
            func.sum(func.cast(CRMEnhancement.admitted, Integer)).label('admissions')
        ).filter(
            CRMEnhancement.organization_id == ctx.org_id,
            CRMEnhancement.campaign_id == campaign_id
        )
        if start_date and end_date:
            lead_daily_query = lead_daily_query.filter(
                CRMEnhancement.lead_created_at >= start_date,
                CRMEnhancement.lead_created_at <= end_date
            )
        lead_daily = lead_daily_query.group_by(func.date(CRMEnhancement.lead_created_at)).all()

        # Create dicts for fast lookup
        lead_by_date = {row.date: row for row in lead_daily}
        cost_by_date = {row.date: float(row.cost_micros or 0) / 1_000_000 for row in cost_daily}

        for row in ads_daily:
            day_date = row.date
            lead_data = lead_by_date.get(day_date)

            conversions = float(row.conversions or 0)
            clicks = int(row.clicks or 0)
            cost = cost_by_date.get(day_date, 0.0)  # Get actual deduplicated cost from KeywordPerformance
            cpc = cost / clicks if clicks > 0 else 0.0  # Calculate CPC

            time_series.append(CampaignTimeSeriesPoint(
                date=day_date.isoformat() if isinstance(day_date, date) else str(day_date),
                impressions=int(row.impressions or 0),
                clicks=clicks,
                conversions=conversions,
                cost=cost,
                cpc=cpc,
                leads=int(lead_data.leads or 0) if lead_data else 0,
                vob=int(lead_data.vob or 0) if lead_data else 0,
                admissions=int(lead_data.admissions or 0) if lead_data else 0
            ))

        # ============================================
        # 7. AI RECOMMENDATIONS (Placeholder)
        # ============================================
        recommendations = []

        # Rule-based recommendations for now
        if len(low_quality) > 0:
            recommendations.append(OptimizationRecommendation(
                category="keyword",
                priority="high",
                title="Pause Low-Quality Keywords",
                description=f"{len(low_quality)} keywords have quality scores below 5 and may be wasting budget.",
                expected_impact=f"Potential savings of ${(len(low_quality) * 50):.2f}/month",
                action_items=[
                    f"Review and pause keyword: '{kw.keyword_text}'" for kw in low_quality[:3]
                ] + ["Review remaining low-quality keywords"]
            ))

        if kpis.roas < 2.0:
            recommendations.append(OptimizationRecommendation(
                category="budget",
                priority="high",
                title="Improve Return on Ad Spend",
                description=f"Current ROAS of {kpis.roas:.2f} is below recommended threshold of 2.0.",
                expected_impact="Increase ROAS by 20-30%",
                action_items=[
                    "Review and optimize targeting",
                    "Improve ad copy and landing pages",
                    "Focus budget on high-converting keywords"
                ]
            ))

        if kpis.avg_quality_score < 7.0:
            recommendations.append(OptimizationRecommendation(
                category="quality_score",
                priority="medium",
                title="Improve Quality Score",
                description=f"Average quality score of {kpis.avg_quality_score:.1f} indicates room for improvement.",
                expected_impact="Reduce CPC by 10-15%",
                action_items=[
                    "Improve ad relevance to keywords",
                    "Enhance landing page experience",
                    "Increase expected click-through rate"
                ]
            ))

        logger.success(f"Retrieved comprehensive details for campaign {campaign_id}")

        return CampaignDetailResponse(
            campaign_info=campaign_info,
            kpis=kpis,
            keywords=keywords_analysis,
            ad_groups=ad_groups_analysis,
            calls=calls_analysis,
            lead_funnel=lead_funnel,
            time_series=time_series,
            recommendations=recommendations
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching campaign details: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.get("/keywords/quality-trends", response_model=KeywordQSTrendsResponse)
async def get_keyword_quality_trends(
    days: int = Query(default=30, description="Number of days to look back"),
    campaign_ids: Optional[str] = Query(None, description="Comma-separated campaign IDs"),
    start_date: Optional[str] = Query(None, description="Custom start date (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="Custom end date (YYYY-MM-DD)"),
    min_impressions: int = Query(default=0, description="Minimum impressions to include keyword"),
    user: Optional[User] = Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get quality score trends for keywords over time.
    Returns keywords bucketed as IMPROVING, DECLINING, or STABLE based on
    QS change from first to last data point in the requested date range.
    Cached for 10 minutes.
    """
    logger.info(f"Fetching keyword QS trends for org={ctx.org_id}, days={days}")

    try:
        campaign_id_list = None
        if campaign_ids:
            campaign_id_list = [int(cid.strip()) for cid in campaign_ids.split(",")]

        cache_key = generate_cache_key(
            CachePrefix.ANALYTICS_QS_TRENDS,
            org=ctx.org_id,
            days=days,
            start=start_date if isinstance(start_date, str) else None,
            end=end_date if isinstance(end_date, str) else None,
            campaigns=",".join(map(str, sorted(campaign_id_list))) if campaign_id_list else "all",
            min_imp=min_impressions
        )
        cached = cache_get(cache_key)
        if cached:
            logger.debug(f"QS trends cache hit: {cache_key}")
            return cached

        # Date range — same pattern as /timeseries
        if start_date and end_date:
            start_dt = datetime.strptime(start_date, "%Y-%m-%d")
            end_dt = datetime.strptime(end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
        else:
            end_dt = datetime.now().replace(hour=23, minute=59, second=59, microsecond=999999)
            start_dt = (end_dt - timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)

        # Single query — all rows in range, ordered by date ASC for chronological history
        query = db.query(KeywordPerformance).filter(
            KeywordPerformance.organization_id == ctx.org_id,
            KeywordPerformance.date >= start_dt,
            KeywordPerformance.date <= end_dt,
            KeywordPerformance.quality_score.isnot(None)
        )
        if campaign_id_list:
            query = query.filter(KeywordPerformance.campaign_id.in_(campaign_id_list))
        query = query.order_by(KeywordPerformance.date.asc())
        rows = query.all()

        logger.info(f"  Retrieved {len(rows)} QS rows for trend analysis")

        # Group by (keyword_text, match_type, campaign_id)
        groups: Dict[tuple, dict] = {}
        for row in rows:
            key = (row.keyword_text, row.match_type, row.campaign_id)
            if key not in groups:
                groups[key] = {
                    "keyword_text": row.keyword_text,
                    "match_type": row.match_type,
                    "campaign_name": row.campaign_name or "",
                    "campaign_id": row.campaign_id,
                    "total_impressions": 0,
                    "history": []
                }
            groups[key]["total_impressions"] += row.impressions or 0
            date_str = row.date.date().isoformat() if hasattr(row.date, "date") else str(row.date)[:10]
            groups[key]["history"].append({"date": date_str, "quality_score": row.quality_score})

        improving, declining, stable = [], [], []

        for data in groups.values():
            if min_impressions > 0 and data["total_impressions"] < min_impressions:
                continue

            history = data["history"]

            if len(history) < 2:
                trend_entry = KeywordQSTrend(
                    keyword_text=data["keyword_text"],
                    match_type=data["match_type"],
                    campaign_name=data["campaign_name"],
                    campaign_id=data["campaign_id"],
                    current_qs=history[0]["quality_score"] if history else None,
                    previous_qs=None,
                    qs_change=0,
                    trend="NO_DATA",
                    history=[QSDataPoint(**p) for p in history]
                )
                stable.append(trend_entry)
                continue

            previous_qs = history[0]["quality_score"]
            current_qs = history[-1]["quality_score"]
            qs_change = current_qs - previous_qs

            if qs_change > 0:
                trend = "IMPROVING"
            elif qs_change < 0:
                trend = "DECLINING"
            else:
                trend = "STABLE"

            trend_entry = KeywordQSTrend(
                keyword_text=data["keyword_text"],
                match_type=data["match_type"],
                campaign_name=data["campaign_name"],
                campaign_id=data["campaign_id"],
                current_qs=current_qs,
                previous_qs=previous_qs,
                qs_change=qs_change,
                trend=trend,
                history=[QSDataPoint(**p) for p in history]
            )

            if trend == "IMPROVING":
                improving.append(trend_entry)
            elif trend == "DECLINING":
                declining.append(trend_entry)
            else:
                stable.append(trend_entry)

        # Sort and cap each bucket
        improving.sort(key=lambda x: x.qs_change, reverse=True)
        declining.sort(key=lambda x: x.qs_change)
        stable.sort(key=lambda x: (x.current_qs or 0), reverse=True)

        improving = improving[:20]
        declining = declining[:20]
        stable = stable[:20]

        all_changes = [k.qs_change for k in improving + declining + stable if k.trend != "NO_DATA"]
        avg_qs_change = sum(all_changes) / len(all_changes) if all_changes else 0.0

        total_keywords = len(groups)
        summary = QSTrendsSummary(
            total_keywords=total_keywords,
            improving_count=len(improving),
            declining_count=len(declining),
            stable_count=len(stable),
            avg_qs_change=round(avg_qs_change, 2)
        )

        result = KeywordQSTrendsResponse(
            summary=summary,
            improving=improving,
            declining=declining,
            stable=stable
        )

        cache_set(cache_key, result.model_dump(), CacheTTL.ANALYTICS)
        logger.success(
            f"QS trends: {len(improving)} improving, {len(declining)} declining, "
            f"{len(stable)} stable (of {total_keywords} total keywords)"
        )
        return result

    except Exception as e:
        logger.error(f"Error fetching keyword QS trends: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.get("/dashboard")
async def get_dashboard_batch(
    days: int = Query(default=30, description="Number of days for current period"),
    campaign_ids: Optional[str] = Query(None, description="Comma-separated campaign IDs"),
    start_date: Optional[str] = Query(None, description="Custom start date (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="Custom end date (YYYY-MM-DD)"),
    user: Optional[User] = Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Batch endpoint returning all dashboard data in one response.
    Reduces 4 HTTP round-trips to 1. Each sub-query uses its own cache.
    """
    logger.info(f"Fetching dashboard batch for org={ctx.org_id}, days={days}")

    try:
        kpis_data = await get_kpis(
            days=days, campaign_ids=campaign_ids,
            start_date=start_date, end_date=end_date,
            user=user, db=db, ctx=ctx
        )
        campaigns_data = await get_campaigns(
            days=days, campaign_ids=campaign_ids,
            start_date=start_date, end_date=end_date,
            user=user, db=db, ctx=ctx
        )
        timeseries_data = await get_timeseries(
            days=days, campaign_ids=campaign_ids,
            start_date=start_date, end_date=end_date,
            user=user, db=db, ctx=ctx
        )
        facilities_data = await get_facilities(user=user, db=db, ctx=ctx)

        return {
            "kpis": kpis_data,
            "campaigns": campaigns_data,
            "timeseries": timeseries_data,
            "facilities": facilities_data
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching dashboard batch: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Dashboard batch error: {str(e)}")


@router.get("/landing-pages", response_model=List[LandingPagePerformance])
async def get_landing_pages(
    days: int = Query(default=30, description="Number of days to look back"),
    campaign_ids: Optional[str] = Query(None, description="Comma-separated campaign IDs"),
    start_date: Optional[str] = Query(None, description="Custom start date (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="Custom end date (YYYY-MM-DD)"),
    user: Optional[User] = Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Landing page performance aggregated from call_level_data.
    Groups by landing_page_url and joins crm_enhancement via gclid to surface
    lead funnel metrics (leads, VOB, admissions) per landing page.
    Top 25 by call volume. Cached for 5 minutes.
    """
    logger.info(f"Fetching landing page performance for org={ctx.org_id}, days={days}")

    try:
        campaign_id_list = None
        if campaign_ids:
            campaign_id_list = [int(i.strip()) for i in campaign_ids.split(',')]

        cache_key = generate_cache_key(
            CachePrefix.ANALYTICS_LANDING_PAGES,
            org=ctx.org_id,
            days=days,
            start=start_date,
            end=end_date,
            campaigns=",".join(map(str, sorted(campaign_id_list))) if campaign_id_list else "all"
        )
        cached = cache_get(cache_key)
        if cached:
            return cached

        # Resolve date range
        if start_date and end_date:
            start_dt = datetime.strptime(start_date, "%Y-%m-%d")
            end_dt = datetime.strptime(end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
        else:
            end_dt = datetime.now()
            start_dt = end_dt - timedelta(days=days)

        # Normalize URL: strip query params + fragment so all traffic to the same
        # page path is grouped together regardless of gclid/utm variations.
        base_url_expr = func.split_part(
            func.split_part(CallLevelData.landing_page_url, '?', 1), '#', 1
        )

        # Main query: call_level_data LEFT JOIN crm_enhancement on gclid
        q = (
            db.query(
                base_url_expr.label("base_url"),
                func.count(distinct(CallLevelData.call_id)).label("total_calls"),
                func.count(distinct(CRMEnhancement.id)).label("total_leads"),
                func.count(
                    case((CRMEnhancement.vob_verified == True, CRMEnhancement.id), else_=None)
                ).label("vob_count"),
                func.count(
                    case((CRMEnhancement.admitted == True, CRMEnhancement.id), else_=None)
                ).label("admissions_count"),
                # Avg talk time — only non-zero (unanswered calls skew the avg)
                func.avg(
                    case((CallLevelData.talk_time > 0, CallLevelData.talk_time), else_=None)
                ).label("avg_talk_time"),
                # Most frequent search term that landed on this page
                func.mode().within_group(CallLevelData.search_term).label("top_search_term"),
                # Avg CRM lead score for linked leads
                func.avg(CRMEnhancement.lead_score).label("avg_lead_score"),
            )
            .outerjoin(
                CRMEnhancement,
                and_(
                    CallLevelData.gclid == CRMEnhancement.gclid,
                    CallLevelData.gclid.isnot(None),
                    CRMEnhancement.organization_id == ctx.org_id,
                )
            )
            .filter(
                CallLevelData.organization_id == ctx.org_id,
                CallLevelData.call_datetime >= start_dt,
                CallLevelData.call_datetime <= end_dt,
                CallLevelData.landing_page_url.isnot(None),
                CallLevelData.landing_page_url != "",
            )
        )

        if campaign_id_list:
            q = q.filter(CallLevelData.campaign_id.in_(campaign_id_list))

        rows = (
            q.group_by(base_url_expr)
            .order_by(func.count(distinct(CallLevelData.call_id)).desc())
            .limit(25)
            .all()
        )

        # --- Proportional cost estimation ---
        # Cost lives in campaign_performance (campaign+date level), not per landing page.
        # We apportion it: each landing page gets (its calls on campaign X / total calls on X) * cost_X.

        # Total spend per campaign in the date range
        camp_costs: Dict[int, float] = {
            row.campaign_id: float(row.total_cost or 0) / 1_000_000
            for row in db.query(
                CampaignPerformance.campaign_id,
                func.sum(CampaignPerformance.cost_micros).label("total_cost"),
            )
            .filter(
                CampaignPerformance.organization_id == ctx.org_id,
                CampaignPerformance.date >= start_dt,
                CampaignPerformance.date <= end_dt,
            )
            .group_by(CampaignPerformance.campaign_id)
            .all()
        }

        # Total calls per campaign (denominator for apportionment)
        camp_call_totals: Dict[int, int] = {
            row.campaign_id: int(row.total_calls or 0)
            for row in db.query(
                CallLevelData.campaign_id,
                func.count(distinct(CallLevelData.call_id)).label("total_calls"),
            )
            .filter(
                CallLevelData.organization_id == ctx.org_id,
                CallLevelData.call_datetime >= start_dt,
                CallLevelData.call_datetime <= end_dt,
                CallLevelData.landing_page_url.isnot(None),
                CallLevelData.landing_page_url != "",
            )
            .group_by(CallLevelData.campaign_id)
            .all()
        }

        # Calls per (base_url, campaign_id) for apportionment numerator
        lp_camp_rows = (
            db.query(
                base_url_expr.label("base_url"),
                CallLevelData.campaign_id,
                func.count(distinct(CallLevelData.call_id)).label("calls"),
            )
            .filter(
                CallLevelData.organization_id == ctx.org_id,
                CallLevelData.call_datetime >= start_dt,
                CallLevelData.call_datetime <= end_dt,
                CallLevelData.landing_page_url.isnot(None),
                CallLevelData.landing_page_url != "",
            )
            .group_by(base_url_expr, CallLevelData.campaign_id)
            .all()
        )

        lp_est_cost: Dict[str, float] = {}
        for lp_url, camp_id, lp_calls in lp_camp_rows:
            denom = camp_call_totals.get(camp_id, 0)
            if denom > 0 and camp_id in camp_costs:
                share = lp_calls / denom
                lp_est_cost[lp_url] = lp_est_cost.get(lp_url, 0.0) + share * camp_costs[camp_id]

        # --- Build result ---
        def _display_url(url: str) -> str:
            try:
                p = urlparse(url)
                path = p.path.rstrip("/") or "/"
                return (p.netloc + path) or url
            except Exception:
                return url

        result = []
        for row in rows:
            calls = row.total_calls or 0
            leads = row.total_leads or 0
            vob = row.vob_count or 0
            admits = row.admissions_count or 0
            est_cost = round(lp_est_cost.get(row.base_url, 0.0), 2)
            result.append(LandingPagePerformance(
                landing_page_url=row.base_url,
                display_url=_display_url(row.base_url),
                total_calls=calls,
                total_leads=leads,
                vob_count=vob,
                admissions_count=admits,
                call_to_lead_rate=round(leads / calls * 100, 1) if calls > 0 else 0.0,
                lead_to_vob_rate=round(vob / leads * 100, 1) if leads > 0 else 0.0,
                vob_to_admission_rate=round(admits / vob * 100, 1) if vob > 0 else 0.0,
                avg_talk_time_seconds=round(float(row.avg_talk_time), 1) if row.avg_talk_time else None,
                top_search_term=row.top_search_term or None,
                avg_lead_score=round(float(row.avg_lead_score), 1) if row.avg_lead_score else None,
                est_cost=est_cost if est_cost > 0 else None,
                est_cost_per_lead=round(est_cost / leads, 2) if leads > 0 and est_cost > 0 else None,
            ))

        cache_set(cache_key, [r.model_dump() for r in result], CacheTTL.DASHBOARD)
        logger.success(f"Landing pages: {len(result)} normalized URLs for org={ctx.org_id}")
        return result

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching landing pages: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
