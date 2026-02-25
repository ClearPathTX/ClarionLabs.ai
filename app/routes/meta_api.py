"""
Meta (Facebook/Instagram) Ads API Routes
Provides endpoints for Meta Ads dashboard data
Uses existing tables: meta_ads_campaigns, meta_ads_ads, meta_ads_insights_daily, meta_ads_insights_demographics
"""
from datetime import datetime, timedelta, date
from typing import List, Optional, Dict, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from loguru import logger
from pydantic import BaseModel
from sqlalchemy import func, distinct, case, and_, desc, cast, Date, Integer
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    User,
    MetaAdsAccount,
    MetaAdsCampaign,
    MetaAdsAdSet,
    MetaAdsAd,
    MetaAdsCreative,
    MetaAdsImage,
    MetaAdsInsightsDaily,
    MetaAdsInsightsDemographics
)
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

router = APIRouter(prefix="/meta", tags=["Meta Ads Dashboard"])
security = HTTPBearer(auto_error=False)


# =============================================================================
# Pydantic Response Models
# =============================================================================

class MetaKPIData(BaseModel):
    value: float
    delta: float
    trend: List[float]


class MetaKPIResponse(BaseModel):
    """Dashboard KPI metrics for Meta Ads"""
    spend: MetaKPIData
    leads: MetaKPIData
    cpl: MetaKPIData
    impressions: MetaKPIData
    clicks: MetaKPIData
    ctr: MetaKPIData
    reach: MetaKPIData
    frequency: MetaKPIData


class ConversionFunnel(BaseModel):
    """Conversion funnel data"""
    impressions: int
    clicks: int
    landing_page_views: int
    leads: int
    vob_verified: int
    admitted: int


class MetaCampaignSummary(BaseModel):
    """Campaign performance summary"""
    campaign_id: str
    campaign_name: str
    status: str
    objective: Optional[str]
    spend: float
    impressions: int
    clicks: int
    leads: int
    cpl: float
    ctr: float


class MetaAdSummary(BaseModel):
    """Ad performance summary"""
    ad_id: str
    ad_name: str
    campaign_id: str
    campaign_name: str
    status: str
    spend: float
    leads: int
    cpl: float
    ctr: float
    media_type: Optional[str] = None
    thumbnail_url: Optional[str] = None
    preview_url: Optional[str] = None
    quality_ranking: Optional[str] = None
    engagement_rate_ranking: Optional[str] = None
    conversion_rate_ranking: Optional[str] = None


class MetaAccountResponse(BaseModel):
    """Meta Ads account info"""
    account_id: str
    name: str
    currency: Optional[str] = None
    campaign_count: int = 0
    total_spend: float = 0
    total_leads: int = 0


class DemographicPerformance(BaseModel):
    """Performance by demographic segment"""
    segment: str
    leads: int
    spend: float
    cpl: float
    percentage: float


class AgeGenderHeatmap(BaseModel):
    """Age x Gender CPL heatmap data"""
    age_group: str
    male_cpl: float
    female_cpl: float


class TimeSeriesPoint(BaseModel):
    """Time series data point"""
    date: str
    spend: float
    leads: int
    impressions: int
    clicks: int
    cpl: float


class QualityRankingDistribution(BaseModel):
    """Quality ranking distribution"""
    ranking: str
    ad_count: int
    percentage: float


class CTAPerformance(BaseModel):
    """CTA type performance"""
    cta_type: str
    leads: int
    cpl: float
    ctr: float
    usage_count: int


class LandingPagePerformance(BaseModel):
    """Landing page performance"""
    landing_page: str
    leads: int
    cpl: float
    lpv: int
    conversion_rate: float


# =============================================================================
# Helper Functions
# =============================================================================

def get_date_range(days: int = 30, start_date: Optional[str] = None, end_date: Optional[str] = None):
    """Get date range for queries"""
    if start_date and end_date:
        return datetime.strptime(start_date, "%Y-%m-%d"), datetime.strptime(end_date, "%Y-%m-%d")
    end = datetime.now()
    start = end - timedelta(days=days)
    return start, end


def extract_leads_from_actions(actions) -> int:
    """Extract lead count from actions JSONB field"""
    if not actions:
        return 0
    if isinstance(actions, list):
        for action in actions:
            if action.get('action_type') in ['lead', 'leadgen', 'omni_lead_gen', 'onsite_conversion.lead_grouped']:
                return int(action.get('value', 0))
    return 0


async def get_user_or_none(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    app_db: Session = Depends(get_db)
) -> Optional[User]:
    """Get current user if authenticated, or None for API key auth"""
    if credentials:
        try:
            user = await get_current_user(credentials, app_db)
            return user
        except HTTPException:
            # Token invalid or expired - user not authenticated
            logger.debug("User authentication failed: invalid or expired token")
            return None
        except Exception as e:
            # Unexpected error - log it but don't crash
            logger.warning(f"Unexpected error during user authentication: {e}")
            return None
    return None


# =============================================================================
# API Endpoints
# =============================================================================

@router.get("/accounts", response_model=List[MetaAccountResponse])
async def get_meta_accounts(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get all Meta Ads accounts with summary stats"""
    try:
        # Get accounts with campaign counts and spend
        results = db.query(
            MetaAdsAccount.account_id,
            MetaAdsAccount.name,
            MetaAdsAccount.currency,
            func.count(distinct(MetaAdsCampaign.campaign_id)).label('campaign_count'),
            func.coalesce(func.sum(MetaAdsInsightsDaily.spend), 0).label('total_spend'),
            func.coalesce(
                func.sum(
                    case(
                        (MetaAdsInsightsDaily.actions.isnot(None),
                         func.coalesce(
                             MetaAdsInsightsDaily.actions.op('->')('lead').op('->>')('value').cast(Integer),
                             0
                         )),
                        else_=0
                    )
                ), 0
            ).label('total_leads')
        ).filter(
            MetaAdsAccount.organization_id == ctx.org_id
        ).outerjoin(
            MetaAdsCampaign,
            MetaAdsAccount.account_id == MetaAdsCampaign.account_id
        ).outerjoin(
            MetaAdsInsightsDaily,
            MetaAdsCampaign.campaign_id == MetaAdsInsightsDaily.campaign_id
        ).group_by(
            MetaAdsAccount.account_id,
            MetaAdsAccount.name,
            MetaAdsAccount.currency
        ).order_by(
            desc('total_spend')
        ).all()

        accounts = []
        for row in results:
            accounts.append(MetaAccountResponse(
                account_id=row.account_id,
                name=row.name or f"Account {row.account_id}",
                currency=row.currency,
                campaign_count=row.campaign_count or 0,
                total_spend=float(row.total_spend or 0),
                total_leads=int(row.total_leads or 0)
            ))

        return accounts
    except Exception as e:
        logger.error(f"Error getting Meta accounts: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/kpis", response_model=MetaKPIResponse)
async def get_meta_kpis(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_none),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get Meta Ads KPI metrics with trends"""
    try:
        start, end = get_date_range(days, start_date, end_date)
        prev_start = start - (end - start)

        # Base query filter
        base_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id, MetaAdsInsightsDaily.date.between(start, end)]
        prev_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id, MetaAdsInsightsDaily.date.between(prev_start, start - timedelta(days=1))]

        if account_id:
            base_filter.append(MetaAdsInsightsDaily.account_id == account_id)
            prev_filter.append(MetaAdsInsightsDaily.account_id == account_id)
        if campaign_id:
            base_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)
            prev_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)

        # Single query for current period - get all raw data
        current_data = db.query(
            cast(MetaAdsInsightsDaily.date, Date).label('date'),
            MetaAdsInsightsDaily.spend,
            MetaAdsInsightsDaily.impressions,
            MetaAdsInsightsDaily.clicks,
            MetaAdsInsightsDaily.reach,
            MetaAdsInsightsDaily.frequency,
            MetaAdsInsightsDaily.actions
        ).filter(*base_filter).all()

        # Single query for previous period
        prev_data = db.query(
            MetaAdsInsightsDaily.spend,
            MetaAdsInsightsDaily.impressions,
            MetaAdsInsightsDaily.clicks,
            MetaAdsInsightsDaily.reach,
            MetaAdsInsightsDaily.frequency,
            MetaAdsInsightsDaily.actions
        ).filter(*prev_filter).all()

        # Aggregate current period in Python
        spend = sum(float(r.spend or 0) for r in current_data)
        impressions = sum(int(r.impressions or 0) for r in current_data)
        clicks = sum(int(r.clicks or 0) for r in current_data)
        reach = sum(int(r.reach or 0) for r in current_data)
        # Frequency = impressions / reach (correct mathematical formula)
        frequency = impressions / reach if reach > 0 else 0
        leads = sum(extract_leads_from_actions(r.actions) for r in current_data)

        # Aggregate previous period
        prev_spend = sum(float(r.spend or 0) for r in prev_data)
        prev_impressions = sum(int(r.impressions or 0) for r in prev_data)
        prev_clicks = sum(int(r.clicks or 0) for r in prev_data)
        prev_reach = sum(int(r.reach or 0) for r in prev_data)
        prev_frequency = prev_impressions / prev_reach if prev_reach > 0 else 0
        prev_leads = sum(extract_leads_from_actions(r.actions) for r in prev_data)

        # Build daily aggregates for trends (including reach for proper frequency calculation)
        daily_data = {}
        for row in current_data:
            d = row.date
            if d not in daily_data:
                daily_data[d] = {'spend': 0, 'impressions': 0, 'clicks': 0, 'leads': 0, 'reach': 0}
            daily_data[d]['spend'] += float(row.spend or 0)
            daily_data[d]['impressions'] += int(row.impressions or 0)
            daily_data[d]['clicks'] += int(row.clicks or 0)
            daily_data[d]['leads'] += extract_leads_from_actions(row.actions)
            daily_data[d]['reach'] += int(row.reach or 0)

        # Sort by date and get last 7 days
        sorted_dates = sorted(daily_data.keys())[-7:]

        cpl = spend / leads if leads > 0 else 0
        ctr = (clicks / impressions * 100) if impressions > 0 else 0

        prev_cpl = prev_spend / prev_leads if prev_leads > 0 else 0
        prev_ctr = (prev_clicks / prev_impressions * 100) if prev_impressions > 0 else 0

        # Calculate deltas
        def calc_delta(curr, prev):
            if prev == 0:
                return 100.0 if curr > 0 else 0.0
            return ((curr - prev) / prev) * 100

        # Get last 7 days of trends
        leads_trend = [daily_data[d]['leads'] for d in sorted_dates]
        cpl_trend = [daily_data[d]['spend'] / max(daily_data[d]['leads'], 1) for d in sorted_dates]
        spend_trend = [daily_data[d]['spend'] for d in sorted_dates]
        impressions_trend = [daily_data[d]['impressions'] for d in sorted_dates]
        clicks_trend = [daily_data[d]['clicks'] for d in sorted_dates]
        ctr_trend = [(daily_data[d]['clicks'] / max(daily_data[d]['impressions'], 1) * 100) for d in sorted_dates]
        # Real reach trend from daily data
        reach_trend = [daily_data[d]['reach'] for d in sorted_dates]
        # Real frequency trend: impressions / reach per day
        frequency_trend = [
            daily_data[d]['impressions'] / max(daily_data[d]['reach'], 1)
            for d in sorted_dates
        ]

        return MetaKPIResponse(
            spend=MetaKPIData(
                value=spend,
                delta=calc_delta(spend, prev_spend),
                trend=spend_trend
            ),
            leads=MetaKPIData(
                value=leads,
                delta=calc_delta(leads, prev_leads),
                trend=leads_trend
            ),
            cpl=MetaKPIData(
                value=cpl,
                delta=calc_delta(cpl, prev_cpl) * -1,  # Lower is better
                trend=cpl_trend
            ),
            impressions=MetaKPIData(
                value=impressions,
                delta=calc_delta(impressions, prev_impressions),
                trend=impressions_trend
            ),
            clicks=MetaKPIData(
                value=clicks,
                delta=calc_delta(clicks, prev_clicks),
                trend=clicks_trend
            ),
            ctr=MetaKPIData(
                value=ctr,
                delta=calc_delta(ctr, prev_ctr),
                trend=ctr_trend
            ),
            reach=MetaKPIData(
                value=reach,
                delta=calc_delta(reach, prev_reach),
                trend=reach_trend  # Now using real reach data
            ),
            frequency=MetaKPIData(
                value=frequency,
                delta=calc_delta(frequency, prev_frequency),
                trend=frequency_trend  # Now using real frequency data
            )
        )
    except Exception as e:
        logger.error(f"Error getting Meta KPIs: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/funnel", response_model=ConversionFunnel)
async def get_conversion_funnel(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    app_db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get conversion funnel data"""
    from app.models.sqlalchemy_models import PowerDialerLead

    try:
        start, end = get_date_range(days, start_date, end_date)

        base_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id, MetaAdsInsightsDaily.date.between(start, end)]
        if account_id:
            base_filter.append(MetaAdsInsightsDaily.account_id == account_id)
        if campaign_id:
            base_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)

        insights = db.query(
            func.sum(MetaAdsInsightsDaily.impressions).label('impressions'),
            func.sum(MetaAdsInsightsDaily.clicks).label('clicks'),
            func.sum(MetaAdsInsightsDaily.inline_link_clicks).label('lpv')
        ).filter(*base_filter).first()

        # Get leads from actions
        all_insights = db.query(MetaAdsInsightsDaily.actions).filter(*base_filter).limit(10000).all()
        leads = sum(extract_leads_from_actions(i.actions) for i in all_insights)

        # Get vob_verified and admitted counts from PowerDialerLead table
        # Filter for Meta leads (sheet_name starts with 'meta_') in the date range
        lead_filter = [
            PowerDialerLead.organization_id == ctx.org_id,
            PowerDialerLead.created_at.between(start, end),
            PowerDialerLead.meta_lead_id.isnot(None)
        ]

        lead_counts = app_db.query(
            func.coalesce(func.sum(case((PowerDialerLead.vob_verified == True, 1), else_=0)), 0).label('vob_count'),
            func.coalesce(func.sum(case((PowerDialerLead.admitted == True, 1), else_=0)), 0).label('admitted_count')
        ).filter(*lead_filter).first()

        return ConversionFunnel(
            impressions=int(insights.impressions or 0),
            clicks=int(insights.clicks or 0),
            landing_page_views=int(insights.lpv or 0),
            leads=leads,
            vob_verified=int(lead_counts.vob_count or 0) if lead_counts else 0,
            admitted=int(lead_counts.admitted_count or 0) if lead_counts else 0
        )
    except Exception as e:
        logger.error(f"Error getting funnel: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/timeseries", response_model=List[TimeSeriesPoint])
async def get_timeseries(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    limit: Optional[int] = Query(None, ge=1, le=365, description="Max data points to return"),
    offset: int = Query(0, ge=0, description="Number of data points to skip"),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get time series data for charts with optional pagination"""
    try:
        start, end = get_date_range(days, start_date, end_date)

        base_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id, MetaAdsInsightsDaily.date.between(start, end)]
        if account_id:
            base_filter.append(MetaAdsInsightsDaily.account_id == account_id)
        if campaign_id:
            base_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)

        # Single query to get all data including actions
        all_data = db.query(
            cast(MetaAdsInsightsDaily.date, Date).label('date'),
            MetaAdsInsightsDaily.spend,
            MetaAdsInsightsDaily.impressions,
            MetaAdsInsightsDaily.clicks,
            MetaAdsInsightsDaily.actions
        ).filter(*base_filter).limit(10000).all()

        # Aggregate in Python by date
        daily_data = {}
        for row in all_data:
            d = row.date
            if d not in daily_data:
                daily_data[d] = {'spend': 0, 'impressions': 0, 'clicks': 0, 'leads': 0}
            daily_data[d]['spend'] += float(row.spend or 0)
            daily_data[d]['impressions'] += int(row.impressions or 0)
            daily_data[d]['clicks'] += int(row.clicks or 0)
            daily_data[d]['leads'] += extract_leads_from_actions(row.actions)

        # Build results sorted by date
        sorted_dates = sorted(daily_data.keys())

        # Apply pagination
        if offset:
            sorted_dates = sorted_dates[offset:]
        if limit:
            sorted_dates = sorted_dates[:limit]

        results = []
        for d in sorted_dates:
            data = daily_data[d]
            spend = data['spend']
            leads = data['leads']
            results.append(TimeSeriesPoint(
                date=str(d),
                spend=spend,
                leads=leads,
                impressions=data['impressions'],
                clicks=data['clicks'],
                cpl=spend / leads if leads > 0 else 0
            ))

        return results
    except Exception as e:
        logger.error(f"Error getting timeseries: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/campaigns", response_model=List[MetaCampaignSummary])
async def get_campaigns(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    limit: Optional[int] = Query(None, ge=1, le=500, description="Max campaigns to return"),
    offset: int = Query(0, ge=0, description="Number of campaigns to skip"),
    sort_by: str = Query("spend", description="Sort by: spend, leads, cpl, impressions, clicks"),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get all campaigns with performance metrics, optionally filtered by account"""
    try:
        start, end = get_date_range(days, start_date, end_date)

        # Build base filter for insights
        insight_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id, MetaAdsInsightsDaily.date.between(start, end)]
        if account_id:
            insight_filter.append(MetaAdsInsightsDaily.account_id == account_id)

        # OPTIMIZED: Single query to get all campaign metrics including leads
        # Fetch all insights for the period in one query
        all_insights = db.query(
            MetaAdsInsightsDaily.campaign_id,
            MetaAdsInsightsDaily.spend,
            MetaAdsInsightsDaily.impressions,
            MetaAdsInsightsDaily.clicks,
            MetaAdsInsightsDaily.actions
        ).filter(*insight_filter).all()

        # Aggregate in Python (faster than N+1 queries)
        campaign_metrics = {}
        for row in all_insights:
            cid = row.campaign_id
            if cid not in campaign_metrics:
                campaign_metrics[cid] = {'spend': 0, 'impressions': 0, 'clicks': 0, 'leads': 0}
            campaign_metrics[cid]['spend'] += float(row.spend or 0)
            campaign_metrics[cid]['impressions'] += int(row.impressions or 0)
            campaign_metrics[cid]['clicks'] += int(row.clicks or 0)
            campaign_metrics[cid]['leads'] += extract_leads_from_actions(row.actions)

        # Get campaign metadata
        campaign_query = db.query(
            MetaAdsCampaign.campaign_id,
            MetaAdsCampaign.name,
            MetaAdsCampaign.status,
            MetaAdsCampaign.objective,
            MetaAdsCampaign.account_id
        ).filter(
            MetaAdsCampaign.organization_id == ctx.org_id
        )
        if account_id:
            campaign_query = campaign_query.filter(MetaAdsCampaign.account_id == account_id)
        campaigns = campaign_query.all()

        result = []
        for c in campaigns:
            metrics = campaign_metrics.get(c.campaign_id, {'spend': 0, 'impressions': 0, 'clicks': 0, 'leads': 0})
            spend = metrics['spend']
            impressions = metrics['impressions']
            clicks = metrics['clicks']
            leads = metrics['leads']

            result.append(MetaCampaignSummary(
                campaign_id=c.campaign_id,
                campaign_name=c.name,
                status=c.status,
                objective=c.objective,
                spend=spend,
                impressions=impressions,
                clicks=clicks,
                leads=leads,
                cpl=spend / max(leads, 1),
                ctr=(clicks / max(impressions, 1)) * 100
            ))

        # Apply sorting
        sort_key_map = {
            'spend': lambda x: x.spend,
            'leads': lambda x: x.leads,
            'cpl': lambda x: x.cpl if x.leads > 0 else float('inf'),
            'impressions': lambda x: x.impressions,
            'clicks': lambda x: x.clicks
        }
        sort_key = sort_key_map.get(sort_by.lower(), sort_key_map['spend'])
        result.sort(key=sort_key, reverse=(sort_by.lower() != 'cpl'))

        # Apply pagination
        if offset:
            result = result[offset:]
        if limit:
            result = result[:limit]

        return result
    except Exception as e:
        logger.error(f"Error getting campaigns: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/campaigns/top", response_model=List[MetaCampaignSummary])
async def get_top_campaigns(
    days: int = Query(30, ge=1, le=365),
    limit: int = Query(5, ge=1, le=20),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get top performing campaigns by leads"""
    campaigns = await get_campaigns(days=days, db=db, ctx=ctx)
    return sorted(campaigns, key=lambda c: c.leads, reverse=True)[:limit]


@router.get("/ads/top/leads", response_model=List[MetaAdSummary])
async def get_top_ads_by_leads(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get top ads by lead count with S3 media URLs from creatives"""
    from app.services.s3_meta_media import get_image_url_cached, get_thumbnail_url_cached

    try:
        start, end = get_date_range(days, start_date, end_date)

        base_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id, MetaAdsInsightsDaily.date.between(start, end)]
        if account_id:
            base_filter.append(MetaAdsInsightsDaily.account_id == account_id)
        if campaign_id:
            base_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)

        # OPTIMIZED: Fetch all insights for the period in ONE query
        all_insights = db.query(
            MetaAdsInsightsDaily.ad_id,
            MetaAdsInsightsDaily.spend,
            MetaAdsInsightsDaily.impressions,
            MetaAdsInsightsDaily.clicks,
            MetaAdsInsightsDaily.actions,
            MetaAdsInsightsDaily.quality_ranking,
            MetaAdsInsightsDaily.engagement_rate_ranking,
            MetaAdsInsightsDaily.conversion_rate_ranking,
            MetaAdsInsightsDaily.date
        ).filter(*base_filter).all()

        # Aggregate metrics by ad_id in Python (eliminates N+1)
        ad_metrics = {}
        ad_rankings = {}  # Store latest ranking per ad
        for row in all_insights:
            aid = row.ad_id
            if aid not in ad_metrics:
                ad_metrics[aid] = {'spend': 0, 'impressions': 0, 'clicks': 0, 'leads': 0}
            ad_metrics[aid]['spend'] += float(row.spend or 0)
            ad_metrics[aid]['impressions'] += int(row.impressions or 0)
            ad_metrics[aid]['clicks'] += int(row.clicks or 0)
            ad_metrics[aid]['leads'] += extract_leads_from_actions(row.actions)

            # Track latest ranking (by date)
            if row.quality_ranking and (aid not in ad_rankings or row.date > ad_rankings[aid]['date']):
                ad_rankings[aid] = {
                    'date': row.date,
                    'quality_ranking': row.quality_ranking,
                    'engagement_rate_ranking': row.engagement_rate_ranking,
                    'conversion_rate_ranking': row.conversion_rate_ranking
                }

        # Get top ad IDs by leads
        top_ad_ids = sorted(ad_metrics.keys(), key=lambda x: ad_metrics[x]['leads'], reverse=True)[:limit * 2]

        if not top_ad_ids:
            return []

        # Get ad metadata for top ads only
        ads = db.query(
            MetaAdsAd.ad_id,
            MetaAdsAd.name.label('ad_name'),
            MetaAdsAd.campaign_id,
            MetaAdsAd.account_id,
            MetaAdsCampaign.name.label('campaign_name'),
            MetaAdsAd.status,
            func.coalesce(MetaAdsAd.image_hash, MetaAdsCreative.image_hash).label('image_hash'),
            func.coalesce(MetaAdsAd.video_id, MetaAdsCreative.video_id).label('video_id'),
            func.coalesce(MetaAdsAd.media_type, MetaAdsCreative.creative_type).label('media_type')
        ).join(
            MetaAdsCampaign, MetaAdsAd.campaign_id == MetaAdsCampaign.campaign_id
        ).outerjoin(
            MetaAdsCreative, MetaAdsAd.creative_id == MetaAdsCreative.creative_id
        ).filter(
            MetaAdsAd.ad_id.in_(top_ad_ids)
        ).all()

        result = []
        for a in ads:
            metrics = ad_metrics.get(a.ad_id, {'spend': 0, 'impressions': 0, 'clicks': 0, 'leads': 0})
            ranking = ad_rankings.get(a.ad_id, {})

            # Get S3 media URLs using cached function
            thumbnail_url = None
            preview_url = None
            media_type = a.media_type

            if a.image_hash and a.account_id:
                url = get_image_url_cached(a.account_id, a.image_hash)
                if url:
                    thumbnail_url = url
                    preview_url = url
                    media_type = 'image'

            if a.video_id and a.account_id:
                video_thumb = get_thumbnail_url_cached(a.account_id, a.video_id)
                if video_thumb:
                    thumbnail_url = video_thumb
                    preview_url = video_thumb
                    media_type = 'video'

            result.append(MetaAdSummary(
                ad_id=a.ad_id,
                ad_name=a.ad_name,
                campaign_id=a.campaign_id,
                campaign_name=a.campaign_name,
                status=a.status,
                spend=metrics['spend'],
                leads=metrics['leads'],
                cpl=metrics['spend'] / max(metrics['leads'], 1),
                ctr=(metrics['clicks'] / max(metrics['impressions'], 1)) * 100,
                media_type=media_type,
                thumbnail_url=thumbnail_url,
                preview_url=preview_url,
                quality_ranking=ranking.get('quality_ranking'),
                engagement_rate_ranking=ranking.get('engagement_rate_ranking'),
                conversion_rate_ranking=ranking.get('conversion_rate_ranking')
            ))

        # Sort by leads and return top N
        return sorted(result, key=lambda x: x.leads, reverse=True)[:limit]
    except Exception as e:
        logger.error(f"Error getting top ads: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/ads/top/efficiency", response_model=List[MetaAdSummary])
async def get_top_ads_by_efficiency(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get top ads by CPL efficiency (lowest CPL with minimum leads)"""
    ads = await get_top_ads_by_leads(days, start_date, end_date, account_id, campaign_id, 100, db, ctx)
    efficient_ads = [a for a in ads if a.leads >= 1]
    return sorted(efficient_ads, key=lambda a: a.cpl)[:limit]


@router.get("/ads/gallery/{account_id}")
async def get_ads_gallery(
    account_id: str,
    days: int = Query(30, ge=1, le=365),
    sort_by: str = Query("spend", description="Sort by: spend, leads, cpl, ctr, impressions, clicks"),
    sort_order: str = Query("desc", description="Sort order: asc or desc"),
    status: Optional[str] = Query(None, description="Filter by status: ACTIVE, PAUSED, or all"),
    limit: int = Query(100, ge=1, le=200),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get all ads for an account with their images and performance data.
    Supports sorting by various metrics.
    """
    from app.services.s3_meta_media import get_image_url_cached

    try:
        start, end = get_date_range(days)

        # OPTIMIZED: Fetch all insights for this account in ONE query
        all_insights = db.query(
            MetaAdsInsightsDaily.ad_id,
            MetaAdsInsightsDaily.spend,
            MetaAdsInsightsDaily.impressions,
            MetaAdsInsightsDaily.clicks,
            MetaAdsInsightsDaily.actions
        ).filter(
            MetaAdsInsightsDaily.organization_id == ctx.org_id,
            MetaAdsInsightsDaily.account_id == account_id,
            MetaAdsInsightsDaily.date.between(start, end)
        ).all()

        # Aggregate metrics by ad_id
        ad_metrics = {}
        for row in all_insights:
            aid = row.ad_id
            if aid not in ad_metrics:
                ad_metrics[aid] = {'spend': 0, 'impressions': 0, 'clicks': 0, 'leads': 0}
            ad_metrics[aid]['spend'] += float(row.spend or 0)
            ad_metrics[aid]['impressions'] += int(row.impressions or 0)
            ad_metrics[aid]['clicks'] += int(row.clicks or 0)
            ad_metrics[aid]['leads'] += extract_leads_from_actions(row.actions)

        # Get ad metadata
        ads_query = db.query(
            MetaAdsAd.ad_id,
            MetaAdsAd.name.label('ad_name'),
            MetaAdsAd.campaign_id,
            MetaAdsAd.status,
            MetaAdsCampaign.name.label('campaign_name'),
            MetaAdsCreative.image_hash,
            MetaAdsCreative.headline,
            MetaAdsCreative.cta_type
        ).join(
            MetaAdsCampaign, MetaAdsAd.campaign_id == MetaAdsCampaign.campaign_id
        ).outerjoin(
            MetaAdsCreative, MetaAdsAd.creative_id == MetaAdsCreative.creative_id
        ).filter(
            MetaAdsAd.ad_id.in_(ad_metrics.keys())
        )

        if status and status.upper() != 'ALL':
            ads_query = ads_query.filter(MetaAdsAd.status == status.upper())

        ads = ads_query.all()

        result = []
        for a in ads:
            metrics = ad_metrics.get(a.ad_id, {'spend': 0, 'impressions': 0, 'clicks': 0, 'leads': 0})

            # Get S3 URL using cached function
            image_url = None
            if a.image_hash:
                image_url = get_image_url_cached(account_id, a.image_hash)

            spend = metrics['spend']
            impressions = metrics['impressions']
            clicks = metrics['clicks']
            leads = metrics['leads']
            cpl = spend / max(leads, 1)
            ctr = (clicks / max(impressions, 1)) * 100

            result.append({
                "ad_id": a.ad_id, "ad_name": a.ad_name, "campaign_id": a.campaign_id,
                "campaign_name": a.campaign_name, "status": a.status, "image_hash": a.image_hash,
                "image_url": image_url, "headline": a.headline, "cta_type": a.cta_type,
                "spend": round(spend, 2), "leads": leads, "cpl": round(cpl, 2),
                "ctr": round(ctr, 2), "impressions": impressions, "clicks": clicks
            })

        reverse = sort_order.lower() == 'desc'
        if sort_by.lower() == 'cpl':
            result = sorted(result, key=lambda x: x['cpl'] if x['leads'] > 0 else float('inf'), reverse=not reverse)
        elif sort_by.lower() in ['spend', 'leads', 'ctr', 'impressions', 'clicks']:
            result = sorted(result, key=lambda x: x.get(sort_by.lower(), 0), reverse=reverse)
        else:
            result = sorted(result, key=lambda x: x['spend'], reverse=True)

        return {
            "account_id": account_id,
            "date_range": {"start": start.isoformat(), "end": end.isoformat()},
            "total_ads": len(result),
            "sort_by": sort_by,
            "sort_order": sort_order,
            "ads": result[:limit]
        }

    except Exception as e:
        logger.error(f"Error getting ads gallery: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/demographics/age", response_model=List[DemographicPerformance])
async def get_performance_by_age(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get performance breakdown by age group"""
    try:
        start, end = get_date_range(days, start_date, end_date)

        base_filter = [MetaAdsInsightsDemographics.organization_id == ctx.org_id, MetaAdsInsightsDemographics.date.between(start, end)]
        if campaign_id:
            base_filter.append(MetaAdsInsightsDemographics.campaign_id == campaign_id)

        # OPTIMIZED: Fetch all data including actions in ONE query
        all_data = db.query(
            MetaAdsInsightsDemographics.age,
            MetaAdsInsightsDemographics.spend,
            MetaAdsInsightsDemographics.clicks,
            MetaAdsInsightsDemographics.actions
        ).filter(*base_filter).all()

        # Aggregate in Python to avoid N+1 queries
        age_data = {}
        for row in all_data:
            if not row.age:
                continue
            if row.age not in age_data:
                age_data[row.age] = {'spend': 0, 'clicks': 0, 'leads': 0}
            age_data[row.age]['spend'] += float(row.spend or 0)
            age_data[row.age]['clicks'] += int(row.clicks or 0)
            age_data[row.age]['leads'] += extract_leads_from_actions(row.actions)

        total_leads = sum(d['leads'] for d in age_data.values())

        results = [
            DemographicPerformance(
                segment=age,
                leads=data['leads'],
                spend=round(data['spend'], 2),
                cpl=round(data['spend'] / max(data['leads'], 1), 2),
                percentage=round((data['leads'] / max(total_leads, 1)) * 100, 1)
            )
            for age, data in sorted(age_data.items())
        ]

        return results
    except Exception as e:
        logger.error(f"Error getting age demographics: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/demographics/gender", response_model=List[DemographicPerformance])
async def get_performance_by_gender(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get performance breakdown by gender"""
    try:
        start, end = get_date_range(days, start_date, end_date)

        base_filter = [MetaAdsInsightsDemographics.organization_id == ctx.org_id, MetaAdsInsightsDemographics.date.between(start, end)]
        if campaign_id:
            base_filter.append(MetaAdsInsightsDemographics.campaign_id == campaign_id)

        # OPTIMIZED: Fetch all data including actions in ONE query
        all_data = db.query(
            MetaAdsInsightsDemographics.gender,
            MetaAdsInsightsDemographics.spend,
            MetaAdsInsightsDemographics.clicks,
            MetaAdsInsightsDemographics.actions
        ).filter(*base_filter).all()

        # Aggregate in Python to avoid N+1 queries
        gender_data = {}
        for row in all_data:
            if not row.gender:
                continue
            gender_key = row.gender.capitalize()
            if gender_key not in gender_data:
                gender_data[gender_key] = {'spend': 0, 'clicks': 0, 'leads': 0}
            gender_data[gender_key]['spend'] += float(row.spend or 0)
            gender_data[gender_key]['clicks'] += int(row.clicks or 0)
            gender_data[gender_key]['leads'] += extract_leads_from_actions(row.actions)

        total_leads = sum(d['leads'] for d in gender_data.values())

        results = [
            DemographicPerformance(
                segment=gender,
                leads=data['leads'],
                spend=round(data['spend'], 2),
                cpl=round(data['spend'] / max(data['leads'], 1), 2),
                percentage=round((data['leads'] / max(total_leads, 1)) * 100, 1)
            )
            for gender, data in sorted(gender_data.items())
        ]

        return results
    except Exception as e:
        logger.error(f"Error getting gender demographics: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/demographics/age-gender-heatmap", response_model=List[AgeGenderHeatmap])
async def get_age_gender_heatmap(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get age x gender CPL heatmap data"""
    try:
        start, end = get_date_range(days, start_date, end_date)

        base_filter = [MetaAdsInsightsDemographics.organization_id == ctx.org_id, MetaAdsInsightsDemographics.date.between(start, end)]
        if campaign_id:
            base_filter.append(MetaAdsInsightsDemographics.campaign_id == campaign_id)

        # OPTIMIZED: Fetch all data including actions in ONE query
        all_data = db.query(
            MetaAdsInsightsDemographics.age,
            MetaAdsInsightsDemographics.gender,
            MetaAdsInsightsDemographics.spend,
            MetaAdsInsightsDemographics.actions
        ).filter(*base_filter).all()

        # Aggregate in Python to avoid N+1 queries
        age_groups = {}
        for row in all_data:
            if not row.age:
                continue
            if row.age not in age_groups:
                age_groups[row.age] = {'male': {'spend': 0, 'leads': 0}, 'female': {'spend': 0, 'leads': 0}}

            if row.gender and row.gender.lower() in ['male', 'female']:
                gender_key = row.gender.lower()
                age_groups[row.age][gender_key]['spend'] += float(row.spend or 0)
                age_groups[row.age][gender_key]['leads'] += extract_leads_from_actions(row.actions)

        return [
            AgeGenderHeatmap(
                age_group=age,
                male_cpl=round(data['male']['spend'] / max(data['male']['leads'], 1), 2),
                female_cpl=round(data['female']['spend'] / max(data['female']['leads'], 1), 2)
            )
            for age, data in sorted(age_groups.items())
        ]
    except Exception as e:
        logger.error(f"Error getting age-gender heatmap: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/demographics/interest", response_model=List[DemographicPerformance])
async def get_performance_by_interest(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get performance by interest targeting from adset targeting data"""
    try:
        start, end = get_date_range(days, start_date, end_date)

        # Get all adsets with their targeting
        adsets = db.query(MetaAdsAdSet.adset_id, MetaAdsAdSet.targeting).filter(
            MetaAdsAdSet.organization_id == ctx.org_id,
            MetaAdsAdSet.targeting.isnot(None)
        ).all()

        # Build interest -> adset_ids mapping
        interest_adsets = {}
        for adset in adsets:
            targeting = adset.targeting or {}
            for spec in targeting.get('flexible_spec', []):
                for interest in spec.get('interests', []):
                    name = interest.get('name', 'Unknown')
                    if name not in interest_adsets:
                        interest_adsets[name] = set()
                    interest_adsets[name].add(adset.adset_id)

        # Get performance for each interest by aggregating adset performance
        base_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id, MetaAdsInsightsDaily.date.between(start, end)]
        if account_id:
            base_filter.append(MetaAdsInsightsDaily.account_id == account_id)
        if campaign_id:
            base_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)

        results = []
        total_leads = 0

        for interest_name, adset_ids in interest_adsets.items():
            # Get insights for these adsets
            insights = db.query(
                MetaAdsInsightsDaily.spend,
                MetaAdsInsightsDaily.actions
            ).filter(
                *base_filter,
                MetaAdsInsightsDaily.adset_id.in_(adset_ids)
            ).all()

            spend = sum(float(i.spend or 0) for i in insights)
            leads = sum(extract_leads_from_actions(i.actions) for i in insights)
            total_leads += leads

            if leads > 0 or spend > 100:  # Only show interests with activity
                results.append({
                    'segment': interest_name,
                    'leads': leads,
                    'spend': spend,
                    'cpl': spend / max(leads, 1)
                })

        # Add percentages and sort
        return [
            DemographicPerformance(
                segment=r['segment'],
                leads=r['leads'],
                spend=r['spend'],
                cpl=r['cpl'],
                percentage=round((r['leads'] / max(total_leads, 1)) * 100, 1)
            )
            for r in sorted(results, key=lambda x: x['leads'], reverse=True)[:10]
        ]
    except Exception as e:
        logger.error(f"Error getting interest performance: {e}")
        raise HTTPException(status_code=500, detail=str(e))


class StatePerformance(BaseModel):
    """State-level performance for US map"""
    state_code: str
    state_name: str
    leads: int
    spend: float
    cpl: float
    impressions: int
    percentage: float


class CityPerformance(BaseModel):
    """City-level performance for US map markers"""
    city_name: str
    state: str
    state_code: str
    lat: float
    lng: float
    radius: Optional[int] = None
    leads: int
    spend: float
    cpl: float
    impressions: int


# State name to code mapping
STATE_CODES = {
    'Alabama': 'AL', 'Alaska': 'AK', 'Arizona': 'AZ', 'Arkansas': 'AR', 'California': 'CA',
    'Colorado': 'CO', 'Connecticut': 'CT', 'Delaware': 'DE', 'Florida': 'FL', 'Georgia': 'GA',
    'Hawaii': 'HI', 'Idaho': 'ID', 'Illinois': 'IL', 'Indiana': 'IN', 'Iowa': 'IA',
    'Kansas': 'KS', 'Kentucky': 'KY', 'Louisiana': 'LA', 'Maine': 'ME', 'Maryland': 'MD',
    'Massachusetts': 'MA', 'Michigan': 'MI', 'Minnesota': 'MN', 'Mississippi': 'MS', 'Missouri': 'MO',
    'Montana': 'MT', 'Nebraska': 'NE', 'Nevada': 'NV', 'New Hampshire': 'NH', 'New Jersey': 'NJ',
    'New Mexico': 'NM', 'New York': 'NY', 'North Carolina': 'NC', 'North Dakota': 'ND', 'Ohio': 'OH',
    'Oklahoma': 'OK', 'Oregon': 'OR', 'Pennsylvania': 'PA', 'Rhode Island': 'RI', 'South Carolina': 'SC',
    'South Dakota': 'SD', 'Tennessee': 'TN', 'Texas': 'TX', 'Utah': 'UT', 'Vermont': 'VT',
    'Virginia': 'VA', 'Washington': 'WA', 'West Virginia': 'WV', 'Wisconsin': 'WI', 'Wyoming': 'WY',
    'District of Columbia': 'DC'
}


@router.get("/demographics/location", response_model=List[DemographicPerformance])
async def get_performance_by_location(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get performance by location from adset targeting data"""
    try:
        start, end = get_date_range(days, start_date, end_date)

        # Get all adsets with their targeting
        adsets = db.query(MetaAdsAdSet.adset_id, MetaAdsAdSet.targeting).filter(
            MetaAdsAdSet.organization_id == ctx.org_id,
            MetaAdsAdSet.targeting.isnot(None)
        ).all()

        # Build adset -> locations mapping for proportional distribution
        adset_locations = {}  # adset_id -> list of location names
        for adset in adsets:
            targeting = adset.targeting or {}
            geo = targeting.get('geo_locations', {})

            locations = []
            # Extract regions/states
            for region in geo.get('regions', []):
                name = region.get('name', region.get('key', str(region)))
                if name:
                    locations.append(name)

            # If no regions, use countries
            if not locations:
                for country in geo.get('countries', []):
                    locations.append(country)

            if locations:
                adset_locations[adset.adset_id] = locations

        # Get base insights
        base_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id, MetaAdsInsightsDaily.date.between(start, end)]
        if account_id:
            base_filter.append(MetaAdsInsightsDaily.account_id == account_id)
        if campaign_id:
            base_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)

        # Get all insights for adsets with location targeting
        insights = db.query(
            MetaAdsInsightsDaily.adset_id,
            MetaAdsInsightsDaily.spend,
            MetaAdsInsightsDaily.actions
        ).filter(
            *base_filter,
            MetaAdsInsightsDaily.adset_id.in_(adset_locations.keys())
        ).all()

        # Distribute performance proportionally across locations
        location_data = {}
        for insight in insights:
            locations = adset_locations.get(insight.adset_id, [])
            if not locations:
                continue

            num_locations = len(locations)
            spend_per_loc = float(insight.spend or 0) / num_locations
            leads = extract_leads_from_actions(insight.actions)
            leads_per_loc = leads / num_locations

            for loc in locations:
                if loc not in location_data:
                    location_data[loc] = {'spend': 0, 'leads': 0}
                location_data[loc]['spend'] += spend_per_loc
                location_data[loc]['leads'] += leads_per_loc

        total_leads = sum(d['leads'] for d in location_data.values())

        results = []
        for loc_name, data in location_data.items():
            if data['leads'] > 0 or data['spend'] > 100:
                results.append(DemographicPerformance(
                    segment=loc_name,
                    leads=int(round(data['leads'])),
                    spend=round(data['spend'], 2),
                    cpl=data['spend'] / max(data['leads'], 1),
                    percentage=round((data['leads'] / max(total_leads, 1)) * 100, 1)
                ))

        return sorted(results, key=lambda x: x.leads, reverse=True)[:10]
    except Exception as e:
        logger.error(f"Error getting location performance: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/demographics/states", response_model=List[StatePerformance])
async def get_performance_by_state(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get performance by US state for map visualization.

    If no data exists for the requested date range, falls back to all historical data
    so paused campaigns with state targeting still show on the map.
    """
    try:
        start, end = get_date_range(days, start_date, end_date)

        # Get all adsets with their targeting
        adsets = db.query(MetaAdsAdSet.adset_id, MetaAdsAdSet.targeting).filter(
            MetaAdsAdSet.organization_id == ctx.org_id,
            MetaAdsAdSet.targeting.isnot(None)
        ).all()

        # Build adset -> states mapping (for proportional distribution)
        adset_states = {}  # adset_id -> list of state codes
        for adset in adsets:
            targeting = adset.targeting or {}
            geo = targeting.get('geo_locations', {})
            regions = geo.get('regions', [])

            if regions:
                states = []
                for region in regions:
                    state_name = region.get('name', '')
                    if state_name in STATE_CODES:
                        states.append(STATE_CODES[state_name])
                if states:
                    adset_states[adset.adset_id] = states

        def get_state_insights(use_date_filter: bool = True):
            """Helper to get state insights with optional date filter."""
            base_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id]
            if use_date_filter:
                base_filter.append(MetaAdsInsightsDaily.date.between(start, end))
            if campaign_id:
                base_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)

            query = db.query(
                MetaAdsInsightsDaily.adset_id,
                MetaAdsInsightsDaily.spend,
                MetaAdsInsightsDaily.impressions,
                MetaAdsInsightsDaily.actions
            ).filter(
                MetaAdsInsightsDaily.adset_id.in_(adset_states.keys())
            )

            if base_filter:
                query = query.filter(*base_filter)

            return query.all()

        # First try with the requested date range
        insights = get_state_insights(use_date_filter=True)
        is_historical_fallback = False

        # If no data in requested range, fall back to all historical data
        if not insights:
            logger.info(f"No state data for {start} to {end}, falling back to all historical data")
            insights = get_state_insights(use_date_filter=False)  # No date filter = all time
            is_historical_fallback = True

        # Distribute performance proportionally across states
        state_data = {}
        for insight in insights:
            states = adset_states.get(insight.adset_id, [])
            if not states:
                continue

            # Distribute evenly across targeted states
            num_states = len(states)
            spend_per_state = float(insight.spend or 0) / num_states
            impressions_per_state = int(insight.impressions or 0) / num_states
            leads = extract_leads_from_actions(insight.actions)
            leads_per_state = leads / num_states

            for state_code in states:
                if state_code not in state_data:
                    state_data[state_code] = {'spend': 0, 'impressions': 0, 'leads': 0}
                state_data[state_code]['spend'] += spend_per_state
                state_data[state_code]['impressions'] += impressions_per_state
                state_data[state_code]['leads'] += leads_per_state

        # Build reverse mapping for state names
        code_to_name = {v: k for k, v in STATE_CODES.items()}

        total_leads = sum(d['leads'] for d in state_data.values())

        results = []
        for state_code, data in state_data.items():
            if data['spend'] > 0 or data['leads'] > 0:
                results.append(StatePerformance(
                    state_code=state_code,
                    state_name=code_to_name.get(state_code, state_code),
                    leads=int(round(data['leads'])),
                    spend=round(data['spend'], 2),
                    cpl=data['spend'] / max(data['leads'], 1),
                    impressions=int(round(data['impressions'])),
                    percentage=round((data['leads'] / max(total_leads, 1)) * 100, 1)
                ))

        # Log if we used historical fallback
        if is_historical_fallback and results:
            logger.info(f"Returning {len(results)} states from historical data (paused campaigns)")

        return sorted(results, key=lambda x: x.leads, reverse=True)
    except Exception as e:
        logger.error(f"Error getting state performance: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# City coordinates for map markers (approximate city centers)
CITY_COORDS = {
    'Holmdel': (40.3857, -74.1852),
    'Bakersfield': (35.3733, -119.0187),
    'Rosamond': (34.8642, -118.1654),
    'Victorville': (34.5362, -117.2928),
    'Bentonville': (36.3729, -94.2088),
    'Lowell': (36.2559, -94.1308),
    'Averill': (43.4095, -84.0619),
    'Battle Creek': (42.3212, -85.1797),
    'Laporte': (43.0006, -83.9483),
    'Larkin': (43.9411, -83.3936),
    'Midland': (43.6156, -84.2472),
    'Austin': (43.6666, -92.9746),
    'Laurel': (31.6940, -89.1306),
    'Sidney': (41.1428, -102.9780),
    'Kenilworth': (40.6765, -74.2904),
    'Roseland': (40.8204, -74.3040),
    'Armonk': (41.1265, -73.7140),
    'Purchase': (41.0410, -73.7143),
    'Findlay': (41.0442, -83.6499),
    'Hershey': (40.2857, -76.6505),
    'Hartsville': (34.3740, -80.0737),
    'Dodgeville': (42.9602, -90.1302),
    'Kohler': (43.7394, -87.7818),
}


@router.get("/demographics/cities", response_model=List[CityPerformance])
async def get_performance_by_city(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get performance by city for map markers.

    If no data exists for the requested date range, falls back to all historical data.
    """
    try:
        start, end = get_date_range(days, start_date, end_date)

        # Get all adsets with their targeting
        adsets = db.query(MetaAdsAdSet.adset_id, MetaAdsAdSet.targeting).filter(
            MetaAdsAdSet.organization_id == ctx.org_id,
            MetaAdsAdSet.targeting.isnot(None)
        ).all()

        # Build adset -> cities mapping
        adset_cities = {}  # adset_id -> list of city info
        for adset in adsets:
            targeting = adset.targeting or {}
            geo = targeting.get('geo_locations', {})
            cities = geo.get('cities', [])

            if cities:
                city_list = []
                for city in cities:
                    city_name = city.get('name', '')
                    state = city.get('region', '')
                    radius = city.get('radius')

                    # Get coordinates
                    coords = CITY_COORDS.get(city_name)
                    if coords and state:
                        state_code = STATE_CODES.get(state, '')
                        city_list.append({
                            'name': city_name,
                            'state': state,
                            'state_code': state_code,
                            'lat': coords[0],
                            'lng': coords[1],
                            'radius': radius
                        })
                if city_list:
                    adset_cities[adset.adset_id] = city_list

        if not adset_cities:
            return []

        def get_city_insights(use_date_filter: bool = True):
            """Helper to get city insights with optional date filter."""
            base_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id]
            if use_date_filter:
                base_filter.append(MetaAdsInsightsDaily.date.between(start, end))
            if campaign_id:
                base_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)

            query = db.query(
                MetaAdsInsightsDaily.adset_id,
                MetaAdsInsightsDaily.spend,
                MetaAdsInsightsDaily.impressions,
                MetaAdsInsightsDaily.actions
            ).filter(
                MetaAdsInsightsDaily.adset_id.in_(adset_cities.keys())
            )

            if base_filter:
                query = query.filter(*base_filter)

            return query.all()

        # First try with the requested date range
        insights = get_city_insights(use_date_filter=True)

        # If no data in requested range, fall back to all historical data
        if not insights:
            logger.info(f"No city data for {start} to {end}, falling back to all historical data")
            insights = get_city_insights(use_date_filter=False)

        # Distribute performance proportionally across cities
        city_data = {}  # key: "city_name|state" -> data
        for insight in insights:
            cities = adset_cities.get(insight.adset_id, [])
            if not cities:
                continue

            # Distribute evenly across targeted cities
            num_cities = len(cities)
            spend_per_city = float(insight.spend or 0) / num_cities
            impressions_per_city = int(insight.impressions or 0) / num_cities
            leads = extract_leads_from_actions(insight.actions)
            leads_per_city = leads / num_cities

            for city in cities:
                key = f"{city['name']}|{city['state']}"
                if key not in city_data:
                    city_data[key] = {
                        'city_name': city['name'],
                        'state': city['state'],
                        'state_code': city['state_code'],
                        'lat': city['lat'],
                        'lng': city['lng'],
                        'radius': city['radius'],
                        'spend': 0,
                        'impressions': 0,
                        'leads': 0
                    }
                city_data[key]['spend'] += spend_per_city
                city_data[key]['impressions'] += impressions_per_city
                city_data[key]['leads'] += leads_per_city

        results = []
        for data in city_data.values():
            if data['spend'] > 0 or data['leads'] > 0:
                results.append(CityPerformance(
                    city_name=data['city_name'],
                    state=data['state'],
                    state_code=data['state_code'],
                    lat=data['lat'],
                    lng=data['lng'],
                    radius=data['radius'],
                    leads=int(round(data['leads'])),
                    spend=round(data['spend'], 2),
                    cpl=data['spend'] / max(data['leads'], 1),
                    impressions=int(round(data['impressions']))
                ))

        return sorted(results, key=lambda x: x.leads, reverse=True)
    except Exception as e:
        logger.error(f"Error getting city performance: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# Creative Analysis Endpoints
# =============================================================================

@router.get("/creative/quality-rankings", response_model=List[QualityRankingDistribution])
async def get_quality_rankings(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get quality ranking distribution for ads"""
    try:
        start, end = get_date_range(days, start_date, end_date)

        base_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id, MetaAdsInsightsDaily.date.between(start, end)]
        if account_id:
            base_filter.append(MetaAdsInsightsDaily.account_id == account_id)
        if campaign_id:
            base_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)

        # Get distinct ad_id and their latest quality_ranking
        rankings = db.query(
            MetaAdsInsightsDaily.ad_id,
            MetaAdsInsightsDaily.quality_ranking
        ).filter(
            *base_filter,
            MetaAdsInsightsDaily.quality_ranking.isnot(None)
        ).distinct(MetaAdsInsightsDaily.ad_id).all()

        # Count by ranking
        ranking_counts = {}
        for r in rankings:
            ranking = r.quality_ranking or 'UNKNOWN'
            ranking_counts[ranking] = ranking_counts.get(ranking, 0) + 1

        total = sum(ranking_counts.values())

        # Map ranking names for display
        ranking_display = {
            'ABOVE_AVERAGE': 'Above Average',
            'AVERAGE': 'Average',
            'BELOW_AVERAGE_10': 'Below Average (10%)',
            'BELOW_AVERAGE_20': 'Below Average (20%)',
            'BELOW_AVERAGE_35': 'Below Average (35%)',
            'UNKNOWN': 'Unknown'
        }

        return [
            QualityRankingDistribution(
                ranking=ranking_display.get(ranking, ranking),
                ad_count=count,
                percentage=round((count / max(total, 1)) * 100, 1)
            )
            for ranking, count in sorted(ranking_counts.items(), key=lambda x: x[1], reverse=True)
        ]
    except Exception as e:
        logger.error(f"Error getting quality rankings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/creative/cta-performance", response_model=List[CTAPerformance])
async def get_cta_performance(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get performance by CTA type using meta_ads_creatives table"""
    try:
        start, end = get_date_range(days, start_date, end_date)

        base_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id, MetaAdsInsightsDaily.date.between(start, end)]
        if account_id:
            base_filter.append(MetaAdsInsightsDaily.account_id == account_id)
        if campaign_id:
            base_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)

        # Get CTA distribution per account from creatives
        cta_by_account = db.query(
            MetaAdsCreative.account_id,
            MetaAdsCreative.cta_type,
            func.count(MetaAdsCreative.creative_id).label('creative_count')
        ).filter(
            MetaAdsCreative.organization_id == ctx.org_id,
            MetaAdsCreative.cta_type.isnot(None)
        ).group_by(
            MetaAdsCreative.account_id,
            MetaAdsCreative.cta_type
        ).all()

        # Build account -> dominant CTA mapping (most used CTA for each account)
        account_cta = {}
        for row in cta_by_account:
            if row.account_id not in account_cta or row.creative_count > account_cta[row.account_id][1]:
                account_cta[row.account_id] = (row.cta_type, row.creative_count)

        # Get all CTA types and their total creative counts
        cta_counts = {}
        for row in cta_by_account:
            if row.cta_type not in cta_counts:
                cta_counts[row.cta_type] = 0
            cta_counts[row.cta_type] += row.creative_count

        # Get performance per account
        account_performance = db.query(
            MetaAdsInsightsDaily.account_id,
            func.sum(MetaAdsInsightsDaily.spend).label('spend'),
            func.sum(MetaAdsInsightsDaily.clicks).label('clicks'),
            func.sum(MetaAdsInsightsDaily.impressions).label('impressions')
        ).filter(*base_filter).group_by(MetaAdsInsightsDaily.account_id).all()

        # Get leads per account
        account_insights = db.query(
            MetaAdsInsightsDaily.account_id,
            MetaAdsInsightsDaily.actions
        ).filter(*base_filter).all()

        account_leads = {}
        for row in account_insights:
            if row.account_id not in account_leads:
                account_leads[row.account_id] = 0
            account_leads[row.account_id] += extract_leads_from_actions(row.actions)

        # Aggregate by CTA type based on account's dominant CTA
        cta_results = {}
        for perf in account_performance:
            if perf.account_id not in account_cta:
                continue
            cta_type = account_cta[perf.account_id][0]
            if cta_type not in cta_results:
                cta_results[cta_type] = {'spend': 0, 'clicks': 0, 'impressions': 0, 'leads': 0}
            cta_results[cta_type]['spend'] += float(perf.spend or 0)
            cta_results[cta_type]['clicks'] += int(perf.clicks or 0)
            cta_results[cta_type]['impressions'] += int(perf.impressions or 0)
            cta_results[cta_type]['leads'] += account_leads.get(perf.account_id, 0)

        results = []
        for cta_type, data in cta_results.items():
            if data['leads'] > 0 or data['spend'] > 100:
                display_name = cta_type.replace('_', ' ').title()
                results.append(CTAPerformance(
                    cta_type=display_name,
                    leads=data['leads'],
                    cpl=data['spend'] / max(data['leads'], 1),
                    ctr=(data['clicks'] / max(data['impressions'], 1)) * 100,
                    usage_count=cta_counts.get(cta_type, 0)
                ))

        return sorted(results, key=lambda x: x.leads, reverse=True)
    except Exception as e:
        logger.error(f"Error getting CTA performance: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/creative/landing-page-performance", response_model=List[LandingPagePerformance])
async def get_landing_page_performance(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get performance by landing page - link_url data not yet synced from Meta API"""
    # Check if we have any landing page data
    has_urls = db.query(MetaAdsCreative.link_url).filter(
        MetaAdsCreative.organization_id == ctx.org_id,
        MetaAdsCreative.link_url.isnot(None)
    ).first()

    if not has_urls:
        # No landing page data available
        logger.info("Landing page performance: No link_url data in meta_ads_creatives")
        return []

    # If we have data, implement the aggregation (similar to CTA)
    # For now, this remains a stub until link_url is synced
    return []


# =============================================================================
# S3 Media Endpoints
# =============================================================================

@router.get("/media/status")
async def get_s3_status():
    """Check S3 bucket connectivity and permissions"""
    from app.services.s3_meta_media import check_bucket_access
    return check_bucket_access()


@router.get("/media/list/{account_id}")
async def list_account_media(
    account_id: str,
    media_type: str = Query("images", regex="^(images|videos|thumbnails)$")
):
    """List all media files for an account"""
    from app.services.s3_meta_media import list_account_media as list_media
    return list_media(account_id, media_type)


@router.get("/media/ad/{ad_id}")
async def get_ad_media(
    ad_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get media URLs for a specific ad"""
    from app.services.s3_meta_media import get_ad_media_urls

    # Get ad info from database
    ad = db.query(MetaAdsAd).filter(
        MetaAdsAd.organization_id == ctx.org_id,
        MetaAdsAd.ad_id == ad_id
    ).first()
    if not ad:
        raise HTTPException(status_code=404, detail="Ad not found")

    # Get account_id from campaign
    campaign = db.query(MetaAdsCampaign).filter(
        MetaAdsCampaign.campaign_id == ad.campaign_id
    ).first()

    account_id = campaign.account_id if campaign else ad.account_id

    # Try to get media URLs
    # The creative_id might contain image hash or video ID info
    media_urls = get_ad_media_urls(
        account_id=account_id,
        creative_id=ad.creative_id,
        image_hash=ad.creative_id,  # Try using creative_id as image hash
        video_id=ad.creative_id     # Also try as video ID
    )

    return {
        "ad_id": ad_id,
        "ad_name": ad.name,
        "account_id": account_id,
        **media_urls
    }


@router.get("/media/gallery/{account_id}")
async def get_media_gallery(
    account_id: str,
    limit: int = Query(50, ge=1, le=200)
):
    """Get presigned URLs for all images in an account's S3 folder"""
    from app.services.s3_meta_media import list_account_media, get_image_url

    # List all images
    images = list_account_media(account_id, "images")

    # Generate presigned URLs for each image
    gallery = []
    for img in images[:limit]:
        # Extract hash from filename (e.g., "abc123.jpg" -> "abc123")
        filename = img['filename']
        image_hash = filename.rsplit('.', 1)[0]
        extension = filename.rsplit('.', 1)[1] if '.' in filename else 'jpg'

        url = get_image_url(account_id, image_hash, extension)
        if url:
            gallery.append({
                "image_hash": image_hash,
                "url": url,
                "size": img['size'],
                "last_modified": img['last_modified']
            })

    return {
        "account_id": account_id,
        "total_images": len(images),
        "images": gallery
    }


@router.get("/creatives/performance/{account_id}")
async def get_creative_performance(
    account_id: str,
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get ad creatives with their S3 images and performance data.
    Links images → creatives → and aggregates performance metrics.
    """
    from app.services.s3_meta_media import get_image_url

    try:
        start, end = get_date_range(days, start_date, end_date)

        # Query images with their creative data and aggregate insights
        # Since ads.creative_id is not populated, we aggregate by image_hash
        # through creatives that share the same image
        results = db.query(
            MetaAdsImage.image_hash,
            MetaAdsImage.name.label('image_name'),
            MetaAdsImage.width,
            MetaAdsImage.height,
            func.count(distinct(MetaAdsCreative.creative_id)).label('creative_count'),
            func.string_agg(distinct(MetaAdsCreative.name), ', ').label('creative_names')
        ).outerjoin(
            MetaAdsCreative, MetaAdsCreative.image_hash == MetaAdsImage.image_hash
        ).filter(
            MetaAdsImage.organization_id == ctx.org_id,
            MetaAdsImage.account_id == account_id,
            MetaAdsImage.download_status == 'success'
        ).group_by(
            MetaAdsImage.image_hash,
            MetaAdsImage.name,
            MetaAdsImage.width,
            MetaAdsImage.height
        ).order_by(
            desc(func.count(distinct(MetaAdsCreative.creative_id)))
        ).limit(limit).all()

        creatives = []
        for r in results:
            # Generate presigned URL
            url = None
            for ext in ['jpg', 'png', 'gif']:
                url = get_image_url(account_id, r.image_hash, ext)
                if url:
                    break

            creatives.append({
                "image_hash": r.image_hash,
                "image_name": r.image_name,
                "image_url": url,
                "width": r.width,
                "height": r.height,
                "creative_count": r.creative_count or 0,
                "creative_names": r.creative_names,
                # Performance data would go here once we can link ads to creatives
                "spend": None,
                "impressions": None,
                "clicks": None,
                "leads": None,
                "cpl": None
            })

        return {
            "account_id": account_id,
            "date_range": {"start": start.isoformat(), "end": end.isoformat()},
            "total": len(creatives),
            "creatives": creatives,
            "note": "Performance metrics require ads.creative_id to be populated from Meta API sync"
        }

    except Exception as e:
        logger.error(f"Error getting creative performance: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/image/performance/{account_id}/{image_hash}")
async def get_image_performance(
    account_id: str,
    image_hash: str,
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get performance data for a specific image.

    Shows:
    1. Image details and presigned URL
    2. Creatives using this image with their metadata
    3. Account-level performance context
    4. Direct ad performance if linkage exists

    Note: Ads may not be directly linkable to images if creative_id wasn't
    synced from Meta. In that case, we provide account-level context.
    """
    from app.services.s3_meta_media import get_image_url

    try:
        start, end = get_date_range(days, start_date, end_date)

        # Get image info
        image = db.query(MetaAdsImage).filter(
            MetaAdsImage.organization_id == ctx.org_id,
            MetaAdsImage.image_hash == image_hash,
            MetaAdsImage.account_id == account_id
        ).first()

        if not image:
            raise HTTPException(status_code=404, detail=f"Image {image_hash} not found")

        # Get presigned URL
        image_url = None
        for ext in ['jpg', 'png', 'gif']:
            image_url = get_image_url(account_id, image_hash, ext)
            if image_url:
                break

        # Find creatives that use this image
        creatives = db.query(MetaAdsCreative).filter(
            MetaAdsCreative.organization_id == ctx.org_id,
            MetaAdsCreative.image_hash == image_hash,
            MetaAdsCreative.account_id == account_id
        ).all()

        creative_ids = [c.creative_id for c in creatives]

        # Build creative details
        creative_details = []
        for c in creatives[:10]:  # Limit to 10 creatives
            creative_details.append({
                "creative_id": c.creative_id,
                "name": c.name,
                "headline": c.headline,
                "body": c.body[:100] + "..." if c.body and len(c.body) > 100 else c.body,
                "cta_type": c.cta_type,
                "link_url": c.link_url
            })

        # Try to find ads by creative_id
        ads_by_creative = db.query(MetaAdsAd).filter(
            MetaAdsAd.organization_id == ctx.org_id,
            MetaAdsAd.creative_id.in_(creative_ids),
            MetaAdsAd.account_id == account_id
        ).all() if creative_ids else []

        ad_ids = [a.ad_id for a in ads_by_creative]

        # Get performance metrics for linked ads
        total_spend = 0.0
        total_impressions = 0
        total_clicks = 0
        total_leads = 0
        has_direct_performance = False

        if ad_ids:
            metrics = db.query(
                func.sum(MetaAdsInsightsDaily.spend).label('spend'),
                func.sum(MetaAdsInsightsDaily.impressions).label('impressions'),
                func.sum(MetaAdsInsightsDaily.clicks).label('clicks')
            ).filter(
                MetaAdsInsightsDaily.organization_id == ctx.org_id,
                MetaAdsInsightsDaily.ad_id.in_(ad_ids),
                MetaAdsInsightsDaily.date.between(start, end)
            ).first()

            if metrics and metrics.spend:
                total_spend = float(metrics.spend or 0)
                total_impressions = int(metrics.impressions or 0)
                total_clicks = int(metrics.clicks or 0)
                has_direct_performance = True

            insights = db.query(MetaAdsInsightsDaily.actions).filter(
                MetaAdsInsightsDaily.organization_id == ctx.org_id,
                MetaAdsInsightsDaily.ad_id.in_(ad_ids),
                MetaAdsInsightsDaily.date.between(start, end)
            ).all()
            total_leads = sum(extract_leads_from_actions(i.actions) for i in insights)

        # Get account-level performance for context
        account_metrics = db.query(
            func.sum(MetaAdsInsightsDaily.spend).label('spend'),
            func.sum(MetaAdsInsightsDaily.impressions).label('impressions'),
            func.sum(MetaAdsInsightsDaily.clicks).label('clicks'),
            func.count(distinct(MetaAdsInsightsDaily.ad_id)).label('ad_count')
        ).filter(
            MetaAdsInsightsDaily.organization_id == ctx.org_id,
            MetaAdsInsightsDaily.account_id == account_id,
            MetaAdsInsightsDaily.date.between(start, end)
        ).first()

        account_insights = db.query(MetaAdsInsightsDaily.actions).filter(
            MetaAdsInsightsDaily.organization_id == ctx.org_id,
            MetaAdsInsightsDaily.account_id == account_id,
            MetaAdsInsightsDaily.date.between(start, end)
        ).all()
        account_leads = sum(extract_leads_from_actions(i.actions) for i in account_insights)

        account_context = {
            "total_spend": round(float(account_metrics.spend or 0), 2),
            "total_impressions": int(account_metrics.impressions or 0),
            "total_clicks": int(account_metrics.clicks or 0),
            "total_leads": account_leads,
            "total_ads": int(account_metrics.ad_count or 0),
            "avg_cpl": round(float(account_metrics.spend or 0) / max(account_leads, 1), 2),
            "avg_ctr": round((int(account_metrics.clicks or 0) / max(int(account_metrics.impressions or 0), 1)) * 100, 2)
        }

        # Count total images in account for context
        total_images = db.query(func.count(MetaAdsImage.image_hash)).filter(
            MetaAdsImage.organization_id == ctx.org_id,
            MetaAdsImage.account_id == account_id
        ).scalar()

        # Calculate derived metrics
        cpl = total_spend / max(total_leads, 1) if has_direct_performance else 0
        ctr = (total_clicks / max(total_impressions, 1)) * 100 if has_direct_performance else 0

        return {
            "image_hash": image_hash,
            "image_name": image.name,
            "image_url": image_url,
            "width": image.width,
            "height": image.height,
            "downloaded_at": image.downloaded_at.isoformat() if image.downloaded_at else None,
            "account_id": account_id,
            "date_range": {"start": start.isoformat(), "end": end.isoformat()},
            "creatives": {
                "count": len(creatives),
                "details": creative_details
            },
            "ads_linked": len(ad_ids),
            "performance": {
                "spend": round(total_spend, 2),
                "impressions": total_impressions,
                "clicks": total_clicks,
                "leads": total_leads,
                "cpl": round(cpl, 2),
                "ctr": round(ctr, 2)
            },
            "has_direct_performance": has_direct_performance,
            "account_context": account_context,
            "account_image_count": total_images,
            "data_note": "Direct performance shown if ads are linked via creative_id. Otherwise, account context is provided for reference." if not has_direct_performance else None
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting image performance: {e}")
        raise HTTPException(status_code=500, detail=str(e))
