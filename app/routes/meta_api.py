"""
Meta (Facebook/Instagram) Ads API Routes
Provides endpoints for Meta Ads dashboard data
Uses existing tables: meta_ads_campaigns, meta_ads_ads, meta_ads_insights_daily, meta_ads_insights_demographics
"""
from datetime import datetime, timedelta, date
from typing import List, Optional, Dict, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from loguru import logger
from pydantic import BaseModel
from sqlalchemy import func, distinct, case, and_, desc, cast, Date, Integer
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    User,
    OrganizationMetaAdsAccount,
    MetaAdsCampaign,
    MetaAdsAdSet,
    MetaAdsAd,
    MetaAdsCreative,
    MetaAdsImage,
    MetaAdsInsightsDaily,
    MetaAdsInsightsDemographics
)
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.core.facility_context import FacilityContext, get_facility_context
from app.services.facility_resolver import FacilityResolver, get_facility_resolver
from app.schemas.meta_jsonb import extract_leads_from_actions
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

router = APIRouter(prefix="/meta", tags=["Meta Ads Dashboard"])
security = HTTPBearer(auto_error=False)


def _strip_act(account_id: Optional[str]) -> Optional[str]:
    """Normalize a Meta ad-account id to the bare numeric form.

    `OrganizationMetaAdsAccount.account_id` is written WITH the `act_` prefix
    (the form Meta's Graph API returns), but `meta_ads_campaigns.account_id`
    and `meta_ads_insights_daily.account_id` are written WITHOUT the prefix
    by the Meta Ads Pipeline. Filters that compare to the insights/campaigns
    tables must strip first or they will match zero rows.
    """
    if account_id and account_id.startswith("act_"):
        return account_id[4:]
    return account_id


def _facility_meta_scope(
    db: Session,
    org_id: str,
    facility_id: Optional[str],
    resolver: Optional[FacilityResolver] = None,
) -> tuple[Optional[List[str]], List[str]]:
    """Resolve Meta ad-account ids (bare, no `act_`) for the current facility.

    Epic 12 Phase 3.9 — mirrors `_facility_customer_scope` in
    google_ads_dashboard_api.py. Returns
    (account_ids_without_prefix, override_campaign_ids).

    `facility_id is None` (all-facilities mode) → (None, []) meaning "no
    extra filter". A facility with no Meta accounts attached returns
    ([], []) — callers should apply the empty filter so the query
    short-circuits to zero rows.
    """
    if facility_id is None:
        return None, []
    if resolver is None:
        resolver = FacilityResolver(db, org_id, prewarmed=False)
    account_ids, override_campaigns = resolver.get_facility_campaign_scope(
        facility_id, "meta"
    )
    # Resolver stores account_ids with the prefix on Meta — strip to match
    # how meta_ads_insights_daily / meta_ads_campaigns store them.
    bare_accounts = [_strip_act(a) for a in account_ids if a]
    bare_accounts = [a for a in bare_accounts if a]
    return bare_accounts, list(override_campaigns)


def _account_in_facility_scope(
    account_id: str,
    facility_accounts: Optional[List[str]],
    override_campaigns: List[str],
    *,
    allow_override: bool = True,
) -> bool:
    """Whether a single ad account is visible under the current facility scope.

    Epic 12 Phase A — guard for `{account_id}`-path endpoints. A facility user
    could otherwise pass any account_id in the URL and read another facility's
    data. `facility_accounts is None` is the all-facilities sentinel (always
    visible). When scoped, the account is visible if it is one of the facility's
    own accounts. `account_id` is matched after stripping the `act_` prefix to
    align with how the insights/ads tables store it.

    `allow_override` controls the shared-account case. When True (the default),
    a facility that owns campaign overrides on a *shared* account is also
    admitted — but ONLY safe when the caller then applies
    `_apply_meta_facility_scope` to narrow the row-level query to the facility's
    campaigns. Endpoints backed by `MetaAdsImage` or the raw S3 folder have no
    `campaign_id` to narrow on, so they MUST pass `allow_override=False`:
    otherwise an override-only facility on a shared account would see the whole
    account's media (a cross-facility leak — caught in Phase A review).
    """
    if facility_accounts is None:
        return True
    bare = _strip_act(account_id)
    if bare in facility_accounts:
        return True
    # Shared-account case: facility owns specific campaigns on some account.
    # Only grant when the caller can narrow rows by campaign afterward.
    return bool(override_campaigns) and allow_override


def _apply_meta_facility_scope(filters: list, model, account_ids: Optional[List[str]], override_campaigns: List[str]) -> list:
    """Append a (account_id IN ... OR campaign_id IN ...) clause to `filters`.

    Mirrors the Google Ads version but operates on the list of clauses
    that meta_api builds before calling `.filter(*base_filter)`. Returns
    the same list (mutated in-place plus returned for chaining).
    """
    if account_ids is None:
        return filters
    from sqlalchemy import or_ as _or, false as _false, and_ as _and
    clauses = []
    if account_ids and hasattr(model, "account_id"):
        clauses.append(model.account_id.in_(account_ids))
    if override_campaigns and hasattr(model, "campaign_id"):
        clauses.append(model.campaign_id.in_(override_campaigns))
    if not clauses:
        filters.append(_false())
    elif len(clauses) == 1:
        filters.append(clauses[0])
    else:
        filters.append(_or(*clauses))
    return filters


# =============================================================================
# Pydantic Response Models
# =============================================================================

class MetaKPIData(BaseModel):
    value: float
    delta: float
    trend: List[float]
    # Epic 12 — benchmarks. Resolved good/bad band (excellent|good|review|
    # action) for this value against the org/facility's KPI thresholds, or
    # None for metrics with no baseline. Drives dashboard tile coloring.
    band: Optional[str] = None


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
    # creative_id is the lookup token for the "View ads using this creative"
    # reverse-link. Optional because legacy ads in the DB may have a NULL
    # creative_id; the FE just hides the link in that case.
    creative_id: Optional[str] = None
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


class CampaignPacingData(BaseModel):
    """Budget pacing for a single campaign"""
    campaign_id: str
    campaign_name: str
    status: str
    account_id: str
    account_name: Optional[str] = None
    budget_type: str            # 'daily' | 'lifetime' | 'none'
    budget_amount: float        # USD (converted from cents)
    # Where the budget value came from. CBO = read directly off the campaign;
    # ABO = summed from the campaign's ad sets (Meta's default optimization
    # mode for campaigns created via Ads Manager UI). Lets the FE label the
    # pacing donut accurately. 'none' when neither has a budget on file.
    budget_level: str = "none"  # 'cbo' | 'abo' | 'none'
    today_spend: float          # actual spend on data_date
    pacing_pct: float           # today_spend / budget * 100
    expected_pct: float         # hours_elapsed / 24 * 100 (daily only)
    delivery_rate: float        # pacing_pct / expected_pct * 100 (daily only, else 0)
    pacing_status: str          # 'on_track' | 'underpacing' | 'overpacing' | 'no_budget' | 'paused'
    data_date: str              # ISO date of the spend data (may be yesterday if pipeline lags)
    data_label: str             # 'Today' | 'Yesterday' | 'Mar 12' etc.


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


class DayOfWeekHeatmapRow(BaseModel):
    """Day-of-week x creative type CPL heatmap row"""
    day: str          # Mon, Tue, Wed, Thu, Fri, Sat, Sun
    dow: int          # 0=Sun … 6=Sat
    creative_type: str
    spend: float
    leads: int
    cpl: float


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




async def get_user_or_none(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    app_db: Session = Depends(get_db)
) -> Optional[User]:
    """Get current user if authenticated, or None for API key auth"""
    if credentials:
        try:
            user = await get_current_user(request=request, credentials=credentials, db=app_db)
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
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
):
    """Get all Meta Ads accounts with summary stats.

    Epic 12 Phase 3.9 — when a facility is selected, only accounts whose
    `facility_id` matches (or whose campaign-level overrides route to
    this facility) are returned. Org admins viewing "all facilities"
    (X-Facility-Id: all) see every account.
    """
    try:
        # Get accounts with campaign counts and spend
        base_filters = [
            OrganizationMetaAdsAccount.organization_id == ctx.org_id,
            OrganizationMetaAdsAccount.is_active == True,
        ]
        if fctx.facility_id is not None:
            base_filters.append(OrganizationMetaAdsAccount.facility_id == fctx.facility_id)
        results = db.query(
            OrganizationMetaAdsAccount.account_id,
            OrganizationMetaAdsAccount.account_name,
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
            *base_filters
        ).outerjoin(
            # OrganizationMetaAdsAccount.account_id is stored WITH the `act_`
            # prefix; MetaAdsCampaign.account_id is stored WITHOUT it.
            # Compare the stripped form so the join actually matches —
            # otherwise total_spend / total_leads come back zero for every
            # account and the dropdown sorts arbitrarily.
            MetaAdsCampaign, and_(
                func.replace(OrganizationMetaAdsAccount.account_id, 'act_', '') == MetaAdsCampaign.account_id,
                MetaAdsCampaign.organization_id == OrganizationMetaAdsAccount.organization_id,
            )
        ).outerjoin(
            MetaAdsInsightsDaily, and_(
                MetaAdsCampaign.campaign_id == MetaAdsInsightsDaily.campaign_id,
                MetaAdsInsightsDaily.organization_id == MetaAdsCampaign.organization_id,
            )
        ).group_by(
            OrganizationMetaAdsAccount.account_id,
            OrganizationMetaAdsAccount.account_name,
        ).order_by(
            desc('total_spend')
        ).all()

        accounts = []
        for row in results:
            accounts.append(MetaAccountResponse(
                account_id=row.account_id,
                name=row.account_name or f"Account {row.account_id}",
                currency=None,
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
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get Meta Ads KPI metrics with trends"""
    try:
        account_id = _strip_act(account_id)
        start, end = get_date_range(days, start_date, end_date)
        prev_start = start - (end - start)

        # Epic 12 — benchmarks. Resolve the org/facility KPI bands once so each
        # KPI value can carry its good/bad band for dashboard tile coloring.
        # Best-effort: a resolver failure must not break the KPI response.
        try:
            from app.llm.kpi_baselines import band_for, build_baseline_resolver
            _bench = build_baseline_resolver(db, ctx.org_id, fctx.facility_id)
        except Exception:  # noqa: BLE001
            _bench = None
            band_for = lambda *a, **k: None  # noqa: E731

        # Base query filter
        base_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id, MetaAdsInsightsDaily.date.between(start, end)]
        prev_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id, MetaAdsInsightsDaily.date.between(prev_start, start - timedelta(days=1))]

        if account_id:
            base_filter.append(MetaAdsInsightsDaily.account_id == account_id)
            prev_filter.append(MetaAdsInsightsDaily.account_id == account_id)
        if campaign_id:
            base_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)
            prev_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)

        # Epic 12 Phase 3.9 — facility scope. Both windows get the same
        # (account_id IN ... OR campaign_id IN ...) clause.
        facility_accounts, override_campaigns = _facility_meta_scope(
            db, ctx.org_id, fctx.facility_id, resolver=resolver
        )
        _apply_meta_facility_scope(base_filter, MetaAdsInsightsDaily, facility_accounts, override_campaigns)
        _apply_meta_facility_scope(prev_filter, MetaAdsInsightsDaily, facility_accounts, override_campaigns)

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
                trend=cpl_trend,
                band=band_for("meta_ads", "cpl", cpl, _bench),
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
                trend=ctr_trend,
                band=band_for("meta_ads", "ctr", ctr, _bench),
            ),
            reach=MetaKPIData(
                value=reach,
                delta=calc_delta(reach, prev_reach),
                trend=reach_trend  # Now using real reach data
            ),
            frequency=MetaKPIData(
                value=frequency,
                delta=calc_delta(frequency, prev_frequency),
                trend=frequency_trend,  # Now using real frequency data
                band=band_for("meta_ads", "frequency", frequency, _bench),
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
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get conversion funnel data.

    Lead-stage counts come from `organization_meta_leads`, the canonical
    Meta-leads CRM table. The dialer-specific PowerDialerLead table is
    intentionally not consulted here — those are two separate pipelines and
    the dashboard surfaces the CRM view.

    Status mapping (OrganizationMetaLead.status → funnel field):
      - 'qualified' or 'promoted' → vob_verified  (qualified-or-better count)
      - 'promoted'                → admitted      (advanced past qualified)

    The funnel response keeps the legacy field names (`vob_verified`,
    `admitted`) for FE compatibility.
    """
    from app.models.sqlalchemy_models import OrganizationMetaLead

    try:
        account_id = _strip_act(account_id)
        start, end = get_date_range(days, start_date, end_date)

        base_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id, MetaAdsInsightsDaily.date.between(start, end)]
        if account_id:
            base_filter.append(MetaAdsInsightsDaily.account_id == account_id)
        if campaign_id:
            base_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)

        # Epic 12 Phase 3.9 — facility scope.
        facility_accounts, override_campaigns = _facility_meta_scope(
            db, ctx.org_id, fctx.facility_id, resolver=resolver
        )
        _apply_meta_facility_scope(base_filter, MetaAdsInsightsDaily, facility_accounts, override_campaigns)

        insights = db.query(
            func.sum(MetaAdsInsightsDaily.impressions).label('impressions'),
            func.sum(MetaAdsInsightsDaily.clicks).label('clicks'),
            func.sum(MetaAdsInsightsDaily.inline_link_clicks).label('lpv')
        ).filter(*base_filter).first()

        # Get leads from actions
        all_insights = db.query(MetaAdsInsightsDaily.actions).filter(*base_filter).limit(10000).all()
        leads = sum(extract_leads_from_actions(i.actions) for i in all_insights)

        # Stage counts from OrganizationMetaLead — single SQL aggregation.
        # campaign_id filter passes through; OML stores `campaign_id` per lead
        # (set when the webhook arrives) so the filter applies cleanly. Note
        # OML doesn't store account_id, so account-scoped funnel filtering
        # only takes effect when a campaign_id is also provided.
        lead_filter = [
            OrganizationMetaLead.organization_id == ctx.org_id,
            OrganizationMetaLead.created_at.between(start, end),
        ]
        if campaign_id:
            lead_filter.append(OrganizationMetaLead.campaign_id == campaign_id)

        lead_counts = db.query(
            func.coalesce(
                func.sum(
                    case(
                        (OrganizationMetaLead.status.in_(['qualified', 'promoted']), 1),
                        else_=0,
                    )
                ),
                0,
            ).label('qualified_count'),
            func.coalesce(
                func.sum(
                    case(
                        (OrganizationMetaLead.status == 'promoted', 1),
                        else_=0,
                    )
                ),
                0,
            ).label('promoted_count'),
        ).filter(*lead_filter).first()

        return ConversionFunnel(
            impressions=int(insights.impressions or 0),
            clicks=int(insights.clicks or 0),
            landing_page_views=int(insights.lpv or 0),
            leads=leads,
            vob_verified=int(lead_counts.qualified_count or 0) if lead_counts else 0,
            admitted=int(lead_counts.promoted_count or 0) if lead_counts else 0,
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
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get time series data for charts with optional pagination"""
    try:
        account_id = _strip_act(account_id)
        start, end = get_date_range(days, start_date, end_date)

        base_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id, MetaAdsInsightsDaily.date.between(start, end)]
        if account_id:
            base_filter.append(MetaAdsInsightsDaily.account_id == account_id)
        if campaign_id:
            base_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)

        # Epic 12 Phase 3.9 — facility scope.
        facility_accounts, override_campaigns = _facility_meta_scope(
            db, ctx.org_id, fctx.facility_id, resolver=resolver
        )
        _apply_meta_facility_scope(base_filter, MetaAdsInsightsDaily, facility_accounts, override_campaigns)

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
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get all campaigns with performance metrics, optionally filtered by account"""
    try:
        account_id = _strip_act(account_id)
        start, end = get_date_range(days, start_date, end_date)

        # Epic 12 — facility scope for both the insights and metadata queries.
        facility_accounts, override_campaigns = _facility_meta_scope(
            db, ctx.org_id, fctx.facility_id, resolver=resolver
        )

        # Build base filter for insights
        insight_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id, MetaAdsInsightsDaily.date.between(start, end)]
        if account_id:
            insight_filter.append(MetaAdsInsightsDaily.account_id == account_id)
        _apply_meta_facility_scope(insight_filter, MetaAdsInsightsDaily, facility_accounts, override_campaigns)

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
        campaign_filters = [MetaAdsCampaign.organization_id == ctx.org_id]
        if account_id:
            campaign_filters.append(MetaAdsCampaign.account_id == account_id)
        _apply_meta_facility_scope(campaign_filters, MetaAdsCampaign, facility_accounts, override_campaigns)
        campaign_query = db.query(
            MetaAdsCampaign.campaign_id,
            MetaAdsCampaign.name,
            MetaAdsCampaign.status,
            MetaAdsCampaign.objective,
            MetaAdsCampaign.account_id
        ).filter(*campaign_filters)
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


@router.get("/campaigns/pacing", response_model=List[CampaignPacingData])
async def get_campaign_pacing(
    account_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """
    Budget pacing for all campaigns — shows most recent day's spend vs daily/lifetime budget.
    Falls back to latest available date if today's data hasn't synced yet (pipeline lag).
    """
    try:
        account_id = _strip_act(account_id)
        now = datetime.utcnow()

        # Strip act_ prefix — DB stores bare numeric account IDs
        if account_id and account_id.startswith("act_"):
            account_id = account_id[4:]

        # Find most recent date with data for this org/account
        latest_date_q = db.query(func.max(MetaAdsInsightsDaily.date)).filter(
            MetaAdsInsightsDaily.organization_id == ctx.org_id
        )
        if account_id:
            latest_date_q = latest_date_q.filter(MetaAdsInsightsDaily.account_id == account_id)
        latest_date = latest_date_q.scalar()

        if not latest_date:
            return []

        data_date = latest_date.date() if hasattr(latest_date, 'date') else latest_date
        today = now.date()
        yesterday = today - timedelta(days=1)
        if data_date == today:
            data_label = "Today"
            hours_elapsed = now.hour + now.minute / 60.0
        elif data_date == yesterday:
            data_label = "Yesterday"
            hours_elapsed = 24.0  # full day
        else:
            data_label = data_date.strftime("%b %-d")
            hours_elapsed = 24.0

        day_start = datetime(data_date.year, data_date.month, data_date.day)
        day_end = day_start + timedelta(days=1)

        # Build account name lookup
        account_name_map = {
            a.account_id: a.account_name
            for a in db.query(
                OrganizationMetaAdsAccount.account_id,
                OrganizationMetaAdsAccount.account_name,
            ).filter(OrganizationMetaAdsAccount.organization_id == ctx.org_id).all()
        }

        # Fetch all campaigns with budget fields
        facility_accounts, override_campaigns = _facility_meta_scope(
            db, ctx.org_id, fctx.facility_id, resolver=resolver
        )
        campaign_filters = [MetaAdsCampaign.organization_id == ctx.org_id]
        if account_id:
            campaign_filters.append(MetaAdsCampaign.account_id == account_id)
        _apply_meta_facility_scope(campaign_filters, MetaAdsCampaign, facility_accounts, override_campaigns)
        campaign_query = db.query(
            MetaAdsCampaign.campaign_id,
            MetaAdsCampaign.name,
            MetaAdsCampaign.status,
            MetaAdsCampaign.account_id,
            MetaAdsCampaign.daily_budget,
            MetaAdsCampaign.lifetime_budget,
        ).filter(*campaign_filters)
        campaigns = campaign_query.all()

        # ABO fallback: sum ad-set budgets per campaign so campaigns using
        # Ad-set Budget Optimization (Meta's default — budget lives on each
        # ad set, not the campaign) report a real pacing number. Only ad
        # sets in a non-paused state contribute, so paused ad-sets don't
        # inflate the denominator. (See ClickUp 86e17zmb2.)
        #
        # Wrapped in try/except: the migration that adds these columns
        # (alembic 161_adset_budget_columns) may not have run yet on a
        # given environment. Until it has, fall through with empty data
        # so the pacing endpoint stays up — CBO campaigns still pace
        # correctly off the campaign-level budget.
        adset_budget_by_campaign: dict[str, tuple[int, int]] = {}
        try:
            adset_budget_query = db.query(
                MetaAdsAdSet.campaign_id,
                func.coalesce(
                    func.sum(
                        func.coalesce(MetaAdsAdSet.daily_budget, 0)
                    ),
                    0,
                ).label("daily_sum"),
                func.coalesce(
                    func.sum(
                        func.coalesce(MetaAdsAdSet.lifetime_budget, 0)
                    ),
                    0,
                ).label("lifetime_sum"),
            ).filter(
                MetaAdsAdSet.organization_id == ctx.org_id,
                # Exclude paused / archived ad sets so they don't drag the sum.
                MetaAdsAdSet.status.in_(("ACTIVE", "active")),
            )
            if account_id:
                adset_budget_query = adset_budget_query.filter(
                    MetaAdsAdSet.account_id == account_id
                )
            adset_budget_by_campaign = {
                row.campaign_id: (int(row.daily_sum or 0), int(row.lifetime_sum or 0))
                for row in adset_budget_query.group_by(MetaAdsAdSet.campaign_id).all()
            }
        except Exception as e:
            # Pre-migration: meta_ads_ad_sets.daily_budget / lifetime_budget
            # may not exist yet. Roll back the failed transaction so the
            # rest of the handler can keep using the session.
            logger.warning(f"ABO budget fallback unavailable (migration 161 pending?): {e}")
            db.rollback()

        # Fetch spend for the most recent available date
        spend_q = db.query(
            MetaAdsInsightsDaily.campaign_id,
            func.sum(MetaAdsInsightsDaily.spend).label("today_spend")
        ).filter(
            MetaAdsInsightsDaily.organization_id == ctx.org_id,
            MetaAdsInsightsDaily.date >= day_start,
            MetaAdsInsightsDaily.date < day_end,
        )
        if account_id:
            spend_q = spend_q.filter(MetaAdsInsightsDaily.account_id == account_id)
        today_spend_by_campaign = {
            row.campaign_id: float(row.today_spend or 0)
            for row in spend_q.group_by(MetaAdsInsightsDaily.campaign_id).all()
        }

        result = []
        for c in campaigns:
            today_spend = today_spend_by_campaign.get(c.campaign_id, 0.0)
            adset_daily, adset_lifetime = adset_budget_by_campaign.get(
                c.campaign_id, (0, 0)
            )

            # Resolve the effective budget. CBO (campaign-level) wins when set.
            # ABO (sum of active ad-set budgets) is the fallback. Both stored
            # in cents; convert to USD.
            if c.daily_budget:
                budget_type = "daily"
                budget_amount = c.daily_budget / 100.0
                budget_level = "cbo"
            elif c.lifetime_budget:
                budget_type = "lifetime"
                budget_amount = c.lifetime_budget / 100.0
                budget_level = "cbo"
            elif adset_daily > 0:
                budget_type = "daily"
                budget_amount = adset_daily / 100.0
                budget_level = "abo"
            elif adset_lifetime > 0:
                budget_type = "lifetime"
                budget_amount = adset_lifetime / 100.0
                budget_level = "abo"
            else:
                budget_type = "none"
                budget_amount = 0.0
                budget_level = "none"

            # Compute pacing metrics
            if c.status not in ("ACTIVE", "active"):
                pacing_status = "paused"
                pacing_pct = (today_spend / budget_amount * 100) if budget_amount else 0.0
                expected_pct = 0.0
                delivery_rate = 0.0
            elif budget_type == "none":
                pacing_status = "no_budget"
                pacing_pct = 0.0
                expected_pct = 0.0
                delivery_rate = 0.0
            elif budget_type == "daily":
                pacing_pct = (today_spend / budget_amount * 100) if budget_amount else 0.0
                expected_pct = (hours_elapsed / 24.0) * 100.0
                delivery_rate = (pacing_pct / expected_pct * 100) if expected_pct > 0 else 0.0
                if delivery_rate >= 110:
                    pacing_status = "overpacing"
                elif delivery_rate >= 80:
                    pacing_status = "on_track"
                else:
                    pacing_status = "underpacing"
            else:
                # Lifetime: show raw burn % — no time-of-day expected
                pacing_pct = (today_spend / budget_amount * 100) if budget_amount else 0.0
                expected_pct = 0.0
                delivery_rate = 0.0
                pacing_status = "on_track"  # can't determine without start/end dates

            result.append(CampaignPacingData(
                campaign_id=c.campaign_id,
                campaign_name=c.name,
                status=c.status,
                account_id=c.account_id,
                account_name=account_name_map.get(c.account_id),
                budget_type=budget_type,
                budget_amount=budget_amount,
                budget_level=budget_level,
                today_spend=today_spend,
                pacing_pct=round(pacing_pct, 1),
                expected_pct=round(expected_pct, 1),
                delivery_rate=round(delivery_rate, 1),
                pacing_status=pacing_status,
                data_date=data_date.isoformat(),
                data_label=data_label,
            ))

        # Sort: active with spend first, then by pacing status severity
        status_order = {"overpacing": 0, "underpacing": 1, "on_track": 2, "no_budget": 3, "paused": 4}
        result.sort(key=lambda x: (status_order.get(x.pacing_status, 5), -x.today_spend))
        return result
    except Exception as e:
        logger.error(f"Error getting campaign pacing: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/campaigns/top", response_model=List[MetaCampaignSummary])
async def get_top_campaigns(
    days: int = Query(30, ge=1, le=365),
    limit: int = Query(5, ge=1, le=20),
    account_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get top performing campaigns by leads.

    Explicitly pass None for the Query-defaulted args on `get_campaigns` — calling
    a FastAPI handler function directly bypasses dep resolution, so defaults stay
    as `Query(...)` sentinels and blow up downstream (e.g. strptime on Query).
    Facility deps (fctx/resolver) must be threaded through for the same reason.
    """
    account_id = _strip_act(account_id)
    campaigns = await get_campaigns(
        days=days,
        start_date=None,
        end_date=None,
        account_id=account_id,
        limit=None,
        offset=0,
        sort_by="spend",
        db=db,
        ctx=ctx,
        fctx=fctx,
        resolver=resolver,
    )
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
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get top ads by lead count with S3 media URLs from creatives"""
    from app.services.s3_meta_media import (
        get_creative_thumbnail_url_cached,
        get_image_url_cached,
        get_thumbnail_url_cached,
    )

    try:
        account_id = _strip_act(account_id)
        start, end = get_date_range(days, start_date, end_date)

        base_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id, MetaAdsInsightsDaily.date.between(start, end)]
        if account_id:
            base_filter.append(MetaAdsInsightsDaily.account_id == account_id)
        if campaign_id:
            base_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)
        facility_accounts, override_campaigns = _facility_meta_scope(
            db, ctx.org_id, fctx.facility_id, resolver=resolver
        )
        _apply_meta_facility_scope(base_filter, MetaAdsInsightsDaily, facility_accounts, override_campaigns)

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

        # Get ad metadata for top ads only — pull all the columns the
        # thumbnail-resolution chain needs (see comments below). Mirrors
        # the synth-report pattern in synth_report_api.py:2448.
        ads = db.query(
            MetaAdsAd.ad_id,
            MetaAdsAd.name.label('ad_name'),
            MetaAdsAd.campaign_id,
            MetaAdsAd.creative_id,
            MetaAdsAd.account_id,
            MetaAdsCampaign.name.label('campaign_name'),
            MetaAdsAd.status,
            func.coalesce(MetaAdsAd.image_hash, MetaAdsCreative.image_hash).label('image_hash'),
            func.coalesce(MetaAdsAd.video_id, MetaAdsCreative.video_id).label('video_id'),
            func.coalesce(MetaAdsAd.media_type, MetaAdsCreative.creative_type).label('media_type'),
            MetaAdsCreative.thumbnail_s3_path.label('creative_thumbnail_s3_path'),
            MetaAdsCreative.thumbnail_url.label('creative_thumbnail_url'),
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

            # Thumbnail resolution chain (most-preferred first):
            #   1. image_hash → S3                (image creatives)
            #   2. video_id   → S3 poster frame   (video creatives)
            #   3. creative.thumbnail_s3_path → S3 (Pipeline-mirrored fallback,
            #      permanent — see alembic 166)
            #   4. creative.thumbnail_url → Meta CDN (signed, expires; only
            #      used as last resort if S3 mirror hasn't run yet)
            thumbnail_url = None
            preview_url = None
            media_type = a.media_type

            if a.image_hash and a.account_id:
                url = get_image_url_cached(a.account_id, a.image_hash)
                if url:
                    thumbnail_url = url
                    preview_url = url
                    media_type = 'image'

            if not thumbnail_url and a.video_id and a.account_id:
                video_thumb = get_thumbnail_url_cached(a.account_id, a.video_id)
                if video_thumb:
                    thumbnail_url = video_thumb
                    preview_url = video_thumb
                    media_type = 'video'

            if not thumbnail_url and a.creative_thumbnail_s3_path:
                mirrored = get_creative_thumbnail_url_cached(a.creative_thumbnail_s3_path)
                if mirrored:
                    thumbnail_url = mirrored
                    preview_url = mirrored

            # Last-resort fallback: the Meta-hosted thumbnail URL. These
            # tokens expire, so they're only good if the S3 mirror job
            # hasn't run yet for this creative.
            if not thumbnail_url and a.creative_thumbnail_url:
                thumbnail_url = a.creative_thumbnail_url
                preview_url = a.creative_thumbnail_url

            result.append(MetaAdSummary(
                ad_id=a.ad_id,
                ad_name=a.ad_name,
                campaign_id=a.campaign_id,
                campaign_name=a.campaign_name,
                creative_id=a.creative_id,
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
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get top ads by CPL efficiency (lowest CPL with minimum leads)"""
    account_id = _strip_act(account_id)
    ads = await get_top_ads_by_leads(days, start_date, end_date, account_id, campaign_id, 100, db, ctx, fctx, resolver)
    efficient_ads = [a for a in ads if a.leads >= 1]
    return sorted(efficient_ads, key=lambda a: a.cpl)[:limit]


@router.get("/creative/{creative_id}/ads", response_model=List[MetaAdSummary])
async def get_ads_by_creative(
    creative_id: str,
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """All ads (across the org) that share a single creative.

    Powers the "View ads using this creative" drawer in the Ads tab. Returns
    every ad whose `creative_id` matches the path parameter, scoped to the
    requesting tenant, with the same MetaAdSummary shape /ads/top/leads
    returns so the FE can drop in unchanged.

    Thumbnail resolution mirrors get_top_ads_by_leads:
        image_hash → S3 → video_id poster → S3 → creative.thumbnail_s3_path
        (Pipeline-mirrored, permanent) → creative.thumbnail_url (Meta CDN,
        expires; last-resort).
    """
    from app.services.s3_meta_media import (
        get_creative_thumbnail_url_cached,
        get_image_url_cached,
        get_thumbnail_url_cached,
    )

    try:
        account_id = _strip_act(account_id)
        start, end = get_date_range(days, start_date, end_date)

        # Verify the creative belongs to this org. 404 if not — both lets
        # callers tell missing-creative apart from no-ads, and avoids a
        # cross-tenant existence probe.
        creative = (
            db.query(MetaAdsCreative)
            .filter(
                MetaAdsCreative.creative_id == creative_id,
                MetaAdsCreative.organization_id == ctx.org_id,
            )
            .first()
        )
        if not creative:
            raise HTTPException(status_code=404, detail="Creative not found")

        # All ads referencing this creative for this org.
        ad_query = db.query(
            MetaAdsAd.ad_id,
            MetaAdsAd.name.label('ad_name'),
            MetaAdsAd.campaign_id,
            MetaAdsAd.account_id,
            MetaAdsCampaign.name.label('campaign_name'),
            MetaAdsAd.status,
            func.coalesce(MetaAdsAd.image_hash, MetaAdsCreative.image_hash).label('image_hash'),
            func.coalesce(MetaAdsAd.video_id, MetaAdsCreative.video_id).label('video_id'),
            func.coalesce(MetaAdsAd.media_type, MetaAdsCreative.creative_type).label('media_type'),
            MetaAdsCreative.thumbnail_s3_path.label('creative_thumbnail_s3_path'),
            MetaAdsCreative.thumbnail_url.label('creative_thumbnail_url'),
        ).join(
            MetaAdsCampaign, MetaAdsAd.campaign_id == MetaAdsCampaign.campaign_id
        ).outerjoin(
            MetaAdsCreative, MetaAdsAd.creative_id == MetaAdsCreative.creative_id
        ).filter(
            MetaAdsAd.organization_id == ctx.org_id,
            MetaAdsAd.creative_id == creative_id,
        )
        if account_id:
            ad_query = ad_query.filter(MetaAdsAd.account_id == account_id)
        # Epic 12 — restrict to the facility's ad accounts/campaigns.
        _fac_accounts, _fac_overrides = _facility_meta_scope(
            db, ctx.org_id, fctx.facility_id, resolver=resolver
        )
        _ad_scope_filters: list = []
        _apply_meta_facility_scope(_ad_scope_filters, MetaAdsAd, _fac_accounts, _fac_overrides)
        if _ad_scope_filters:
            ad_query = ad_query.filter(*_ad_scope_filters)
        ads = ad_query.all()

        if not ads:
            return []

        ad_ids = [a.ad_id for a in ads]

        # Aggregate insights for the window across the matched ads.
        insights_filter = [
            MetaAdsInsightsDaily.organization_id == ctx.org_id,
            MetaAdsInsightsDaily.date.between(start, end),
            MetaAdsInsightsDaily.ad_id.in_(ad_ids),
        ]
        all_insights = db.query(
            MetaAdsInsightsDaily.ad_id,
            MetaAdsInsightsDaily.spend,
            MetaAdsInsightsDaily.impressions,
            MetaAdsInsightsDaily.clicks,
            MetaAdsInsightsDaily.actions,
            MetaAdsInsightsDaily.quality_ranking,
            MetaAdsInsightsDaily.engagement_rate_ranking,
            MetaAdsInsightsDaily.conversion_rate_ranking,
            MetaAdsInsightsDaily.date,
        ).filter(*insights_filter).all()

        ad_metrics: dict = {}
        ad_rankings: dict = {}
        for row in all_insights:
            aid = row.ad_id
            if aid not in ad_metrics:
                ad_metrics[aid] = {'spend': 0, 'impressions': 0, 'clicks': 0, 'leads': 0}
            ad_metrics[aid]['spend'] += float(row.spend or 0)
            ad_metrics[aid]['impressions'] += int(row.impressions or 0)
            ad_metrics[aid]['clicks'] += int(row.clicks or 0)
            ad_metrics[aid]['leads'] += extract_leads_from_actions(row.actions)

            if row.quality_ranking and (aid not in ad_rankings or row.date > ad_rankings[aid]['date']):
                ad_rankings[aid] = {
                    'date': row.date,
                    'quality_ranking': row.quality_ranking,
                    'engagement_rate_ranking': row.engagement_rate_ranking,
                    'conversion_rate_ranking': row.conversion_rate_ranking,
                }

        result: List[MetaAdSummary] = []
        for a in ads:
            metrics = ad_metrics.get(a.ad_id, {'spend': 0, 'impressions': 0, 'clicks': 0, 'leads': 0})
            ranking = ad_rankings.get(a.ad_id, {})

            thumbnail_url: Optional[str] = None
            preview_url: Optional[str] = None
            media_type = a.media_type

            if a.image_hash and a.account_id:
                url = get_image_url_cached(a.account_id, a.image_hash)
                if url:
                    thumbnail_url = url
                    preview_url = url
                    media_type = 'image'

            if not thumbnail_url and a.video_id and a.account_id:
                video_thumb = get_thumbnail_url_cached(a.account_id, a.video_id)
                if video_thumb:
                    thumbnail_url = video_thumb
                    preview_url = video_thumb
                    media_type = 'video'

            if not thumbnail_url and a.creative_thumbnail_s3_path:
                mirrored = get_creative_thumbnail_url_cached(a.creative_thumbnail_s3_path)
                if mirrored:
                    thumbnail_url = mirrored
                    preview_url = mirrored

            if not thumbnail_url and a.creative_thumbnail_url:
                thumbnail_url = a.creative_thumbnail_url
                preview_url = a.creative_thumbnail_url

            result.append(MetaAdSummary(
                ad_id=a.ad_id,
                ad_name=a.ad_name,
                campaign_id=a.campaign_id,
                campaign_name=a.campaign_name,
                creative_id=a.creative_id,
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
                conversion_rate_ranking=ranking.get('conversion_rate_ranking'),
            ))

        # Sort by spend desc — most-active uses of this creative come first.
        result.sort(key=lambda x: x.spend, reverse=True)
        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting ads for creative {creative_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/ads/gallery/{account_id}")
async def get_ads_gallery(
    account_id: str,
    days: int = Query(30, ge=1, le=365),
    sort_by: str = Query("spend", description="Sort by: spend, leads, cpl, ctr, impressions, clicks"),
    sort_order: str = Query("desc", description="Sort order: asc or desc"),
    status: Optional[str] = Query(None, description="Filter by status: ACTIVE, PAUSED, or all"),
    limit: int = Query(100, ge=1, le=200),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """
    Get all ads for an account with their images and performance data.
    Supports sorting by various metrics.
    """
    from app.services.s3_meta_media import get_image_url_cached

    try:
        start, end = get_date_range(days)

        # Epic 12 Phase A — facility scope. Guard the account against the
        # facility scope, then scope the row-level insights query so a shared
        # account doesn't leak other facilities' campaigns.
        facility_accounts, override_campaigns = _facility_meta_scope(
            db, ctx.org_id, fctx.facility_id, resolver=resolver
        )
        if not _account_in_facility_scope(account_id, facility_accounts, override_campaigns):
            return {
                "account_id": account_id,
                "date_range": {"start": start.isoformat(), "end": end.isoformat()},
                "total_ads": 0, "sort_by": sort_by, "sort_order": sort_order, "ads": [],
            }

        # OPTIMIZED: Fetch all insights for this account in ONE query
        insights_filters = [
            MetaAdsInsightsDaily.organization_id == ctx.org_id,
            MetaAdsInsightsDaily.account_id == account_id,
            MetaAdsInsightsDaily.date.between(start, end),
        ]
        _apply_meta_facility_scope(insights_filters, MetaAdsInsightsDaily, facility_accounts, override_campaigns)
        all_insights = db.query(
            MetaAdsInsightsDaily.ad_id,
            MetaAdsInsightsDaily.spend,
            MetaAdsInsightsDaily.impressions,
            MetaAdsInsightsDaily.clicks,
            MetaAdsInsightsDaily.actions
        ).filter(*insights_filters).all()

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
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get performance breakdown by age group"""
    try:
        account_id = _strip_act(account_id)
        start, end = get_date_range(days, start_date, end_date)

        base_filter = [MetaAdsInsightsDemographics.organization_id == ctx.org_id, MetaAdsInsightsDemographics.date.between(start, end)]
        _fac_accounts, _fac_overrides = _facility_meta_scope(db, ctx.org_id, fctx.facility_id, resolver=resolver)
        _apply_meta_facility_scope(base_filter, MetaAdsInsightsDemographics, _fac_accounts, _fac_overrides)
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
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get performance breakdown by gender"""
    try:
        account_id = _strip_act(account_id)
        start, end = get_date_range(days, start_date, end_date)

        base_filter = [MetaAdsInsightsDemographics.organization_id == ctx.org_id, MetaAdsInsightsDemographics.date.between(start, end)]
        _fac_accounts, _fac_overrides = _facility_meta_scope(db, ctx.org_id, fctx.facility_id, resolver=resolver)
        _apply_meta_facility_scope(base_filter, MetaAdsInsightsDemographics, _fac_accounts, _fac_overrides)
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
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get age x gender CPL heatmap data"""
    try:
        account_id = _strip_act(account_id)
        start, end = get_date_range(days, start_date, end_date)

        base_filter = [MetaAdsInsightsDemographics.organization_id == ctx.org_id, MetaAdsInsightsDemographics.date.between(start, end)]
        _fac_accounts, _fac_overrides = _facility_meta_scope(db, ctx.org_id, fctx.facility_id, resolver=resolver)
        _apply_meta_facility_scope(base_filter, MetaAdsInsightsDemographics, _fac_accounts, _fac_overrides)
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


@router.get("/demographics/platform", response_model=List[DemographicPerformance])
async def get_performance_by_platform(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get performance breakdown by publisher platform (Facebook vs Instagram) derived from adset targeting config"""
    try:
        account_id = _strip_act(account_id)
        start, end = get_date_range(days, start_date, end_date)

        base_filter = [MetaAdsInsightsDemographics.organization_id == ctx.org_id, MetaAdsInsightsDemographics.date.between(start, end)]
        _fac_accounts, _fac_overrides = _facility_meta_scope(db, ctx.org_id, fctx.facility_id, resolver=resolver)
        _apply_meta_facility_scope(base_filter, MetaAdsInsightsDemographics, _fac_accounts, _fac_overrides)
        if campaign_id:
            base_filter.append(MetaAdsInsightsDemographics.campaign_id == campaign_id)

        all_data = db.query(
            MetaAdsInsightsDemographics.spend,
            MetaAdsInsightsDemographics.clicks,
            MetaAdsInsightsDemographics.actions,
            MetaAdsAdSet.targeting
        ).outerjoin(
            MetaAdsAdSet,
            MetaAdsInsightsDemographics.adset_id == MetaAdsAdSet.adset_id
        ).filter(*base_filter).all()

        def _platform_label(targeting) -> str:
            if not targeting:
                return "All Platforms (Auto)"
            platforms = targeting.get("publisher_platforms", []) if isinstance(targeting, dict) else []
            if not platforms:
                return "All Platforms (Auto)"
            s = set(p.lower() for p in platforms)
            if s == {"facebook"}:
                return "Facebook"
            if s == {"instagram"}:
                return "Instagram"
            if "facebook" in s and "instagram" in s:
                return "Facebook + Instagram"
            return " + ".join(p.capitalize() for p in sorted(s))

        platform_data: dict = {}
        for row in all_data:
            label = _platform_label(row.targeting)
            if label not in platform_data:
                platform_data[label] = {"spend": 0.0, "clicks": 0, "leads": 0}
            platform_data[label]["spend"] += float(row.spend or 0)
            platform_data[label]["clicks"] += int(row.clicks or 0)
            platform_data[label]["leads"] += extract_leads_from_actions(row.actions)

        total_leads = sum(d["leads"] for d in platform_data.values())

        return [
            DemographicPerformance(
                segment=platform,
                leads=data["leads"],
                spend=round(data["spend"], 2),
                cpl=round(data["spend"] / max(data["leads"], 1), 2),
                percentage=round((data["leads"] / max(total_leads, 1)) * 100, 1)
            )
            for platform, data in sorted(platform_data.items(), key=lambda x: -x[1]["spend"])
        ]
    except Exception as e:
        logger.error(f"Error getting platform demographics: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/creative/day-of-week-heatmap", response_model=List[DayOfWeekHeatmapRow])
async def get_day_of_week_heatmap(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Day-of-week x creative type CPL heatmap derived from daily insights + ad creative join.
    No schema changes required — DOW is extracted from existing date column.
    """
    try:
        account_id = _strip_act(account_id)
        start, end = get_date_range(days, start_date, end_date)

        base_filter = [
            MetaAdsInsightsDaily.organization_id == ctx.org_id,
            MetaAdsInsightsDaily.date.between(start, end),
            MetaAdsInsightsDaily.spend > 0,
        ]
        if account_id:
            base_filter.append(MetaAdsInsightsDaily.account_id == account_id)
        if campaign_id:
            base_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)
        _fac_accounts, _fac_overrides = _facility_meta_scope(db, ctx.org_id, fctx.facility_id, resolver=resolver)
        _apply_meta_facility_scope(base_filter, MetaAdsInsightsDaily, _fac_accounts, _fac_overrides)

        rows = (
            db.query(
                MetaAdsInsightsDaily.date,
                MetaAdsInsightsDaily.spend,
                MetaAdsInsightsDaily.actions,
                MetaAdsAd.media_type,
                MetaAdsCreative.creative_type,
            )
            .outerjoin(MetaAdsAd, MetaAdsInsightsDaily.ad_id == MetaAdsAd.ad_id)
            .outerjoin(MetaAdsCreative, MetaAdsAd.creative_id == MetaAdsCreative.creative_id)
            .filter(*base_filter)
            .all()
        )

        # Aggregate in Python: (dow, creative_type) → {spend, leads}
        DOW_LABELS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
        agg: dict = {}
        for row in rows:
            dow = row.date.weekday()  # Python: Mon=0…Sun=6
            # Remap to Sun=0…Sat=6 to match JS/Postgres convention
            dow_sun_first = (dow + 1) % 7
            label = DOW_LABELS[dow_sun_first]
            ctype = row.creative_type or row.media_type or "unknown"
            key = (dow_sun_first, label, ctype)
            if key not in agg:
                agg[key] = {"spend": 0.0, "leads": 0}
            agg[key]["spend"] += float(row.spend or 0)
            agg[key]["leads"] += extract_leads_from_actions(row.actions)

        result = []
        for (dow_val, day_label, ctype), v in sorted(agg.items(), key=lambda x: (x[0][0], x[0][2])):
            leads = v["leads"]
            spend = v["spend"]
            result.append(DayOfWeekHeatmapRow(
                day=day_label,
                dow=dow_val,
                creative_type=ctype,
                spend=round(spend, 2),
                leads=leads,
                cpl=round(spend / leads, 2) if leads > 0 else 0.0,
            ))
        return result
    except Exception as e:
        logger.error(f"Error getting day-of-week heatmap: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/demographics/interest", response_model=List[DemographicPerformance])
async def get_performance_by_interest(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get performance by interest targeting from adset targeting data.

    Splits leads/spend proportionally across co-targeted interests so that
    an adset targeting 5 interests gives each interest 1/5 of its performance,
    preventing inflated totals from double-counting.
    """
    try:
        account_id = _strip_act(account_id)
        start, end = get_date_range(days, start_date, end_date)

        # Get all adsets with their targeting
        adsets = db.query(MetaAdsAdSet.adset_id, MetaAdsAdSet.targeting).filter(
            MetaAdsAdSet.organization_id == ctx.org_id,
            MetaAdsAdSet.targeting.isnot(None)
        ).all()

        # Build adset_id -> list of interest names mapping
        adset_interests = {}  # adset_id -> [interest_name, ...]
        all_interest_names = set()
        for adset in adsets:
            targeting = adset.targeting or {}
            interests_for_adset = []
            for spec in targeting.get('flexible_spec', []):
                for interest in spec.get('interests', []):
                    name = interest.get('name', 'Unknown')
                    interests_for_adset.append(name)
                    all_interest_names.add(name)
            if interests_for_adset:
                adset_interests[adset.adset_id] = interests_for_adset

        if not adset_interests:
            return []

        # Get insights for all interest-targeting adsets in one query
        base_filter = [
            MetaAdsInsightsDaily.organization_id == ctx.org_id,
            MetaAdsInsightsDaily.date.between(start, end),
            MetaAdsInsightsDaily.adset_id.in_(adset_interests.keys())
        ]
        if account_id:
            base_filter.append(MetaAdsInsightsDaily.account_id == account_id)
        if campaign_id:
            base_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)
        _fac_accounts, _fac_overrides = _facility_meta_scope(db, ctx.org_id, fctx.facility_id, resolver=resolver)
        _apply_meta_facility_scope(base_filter, MetaAdsInsightsDaily, _fac_accounts, _fac_overrides)

        insights = db.query(
            MetaAdsInsightsDaily.adset_id,
            MetaAdsInsightsDaily.spend,
            MetaAdsInsightsDaily.actions
        ).filter(*base_filter).all()

        # Distribute each insight row's performance proportionally across its interests
        interest_data = {name: {'leads': 0.0, 'spend': 0.0} for name in all_interest_names}

        for insight in insights:
            interests_list = adset_interests.get(insight.adset_id, [])
            if not interests_list:
                continue

            num_interests = len(interests_list)
            leads = extract_leads_from_actions(insight.actions)
            spend = float(insight.spend or 0)

            for interest_name in interests_list:
                interest_data[interest_name]['leads'] += leads / num_interests
                interest_data[interest_name]['spend'] += spend / num_interests

        # Build results
        results = []
        total_leads = sum(d['leads'] for d in interest_data.values())

        for name, data in interest_data.items():
            if data['leads'] > 0 or data['spend'] > 100:
                results.append({
                    'segment': name,
                    'leads': round(data['leads']),
                    'spend': round(data['spend'], 2),
                    'cpl': data['spend'] / max(data['leads'], 1)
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


class RadiusBandPerformance(BaseModel):
    """Performance grouped by targeting radius band"""
    band: str
    band_min: int
    city_count: int
    leads: int
    spend: float
    cpl: float
    impressions: int
    percentage: float


class DMAPerformance(BaseModel):
    """Estimated performance by Designated Market Area"""
    dma_name: str
    dma_code: int
    city_count: int
    leads: int
    spend: float
    cpl: float
    impressions: int
    percentage: float
    is_estimated: bool = True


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
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get performance by location from adset targeting data"""
    try:
        account_id = _strip_act(account_id)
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
        _fac_accounts, _fac_overrides = _facility_meta_scope(db, ctx.org_id, fctx.facility_id, resolver=resolver)
        _apply_meta_facility_scope(base_filter, MetaAdsInsightsDaily, _fac_accounts, _fac_overrides)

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
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get performance by US state for map visualization.

    If no data exists for the requested date range, falls back to all historical data
    so paused campaigns with state targeting still show on the map.
    """
    try:
        account_id = _strip_act(account_id)
        start, end = get_date_range(days, start_date, end_date)

        # Get all adsets with their targeting
        adsets = db.query(MetaAdsAdSet.adset_id, MetaAdsAdSet.targeting).filter(
            MetaAdsAdSet.organization_id == ctx.org_id,
            MetaAdsAdSet.targeting.isnot(None)
        ).all()

        # Build adset -> states mapping from BOTH region and city targeting
        adset_states = {}  # adset_id -> list of state codes
        for adset in adsets:
            targeting = adset.targeting or {}
            geo = targeting.get('geo_locations', {})
            regions = geo.get('regions', [])
            cities = geo.get('cities', [])

            state_codes_for_adset = set()

            # From region targeting
            for region in regions:
                state_name = region.get('name', '')
                if state_name in STATE_CODES:
                    state_codes_for_adset.add(STATE_CODES[state_name])

            # From city targeting — map each city's region to a state code
            for city in cities:
                region_name = city.get('region', '')
                if region_name and region_name in STATE_CODES:
                    state_codes_for_adset.add(STATE_CODES[region_name])

            if state_codes_for_adset:
                adset_states[adset.adset_id] = list(state_codes_for_adset)

        def get_state_insights(use_date_filter: bool = True):
            """Helper to get state insights with optional date filter."""
            base_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id]
            if use_date_filter:
                base_filter.append(MetaAdsInsightsDaily.date.between(start, end))
            if campaign_id:
                base_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)
            _fac_accounts, _fac_overrides = _facility_meta_scope(db, ctx.org_id, fctx.facility_id, resolver=resolver)
            _apply_meta_facility_scope(base_filter, MetaAdsInsightsDaily, _fac_accounts, _fac_overrides)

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
                # Use raw fractional values for CPL and percentage before rounding leads
                raw_leads = data['leads']
                results.append(StatePerformance(
                    state_code=state_code,
                    state_name=code_to_name.get(state_code, state_code),
                    leads=round(raw_leads),
                    spend=round(data['spend'], 2),
                    cpl=round(data['spend'] / max(raw_leads, 0.1), 2),
                    impressions=round(data['impressions']),
                    percentage=round((raw_leads / max(total_leads, 1)) * 100, 1)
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

# City/State → Nielsen DMA mapping for approximate DMA analysis
# Format: "CityName|StateCode" → (dma_code, "DMA Name")
# Covers the 23 cities in CITY_COORDS plus major US metro cities
CITY_STATE_TO_DMA = {
    # New Jersey / New York metro
    'Holmdel|NJ': (501, 'New York'),
    'Kenilworth|NJ': (501, 'New York'),
    'Roseland|NJ': (501, 'New York'),
    'Armonk|NY': (501, 'New York'),
    'Purchase|NY': (501, 'New York'),
    'New York|NY': (501, 'New York'),
    'Newark|NJ': (501, 'New York'),
    'Jersey City|NJ': (501, 'New York'),
    'Stamford|CT': (501, 'New York'),
    # California
    'Bakersfield|CA': (800, 'Bakersfield'),
    'Rosamond|CA': (803, 'Los Angeles'),
    'Victorville|CA': (803, 'Los Angeles'),
    'Los Angeles|CA': (803, 'Los Angeles'),
    'San Diego|CA': (825, 'San Diego'),
    'San Francisco|CA': (807, 'San Francisco-Oakland-San Jose'),
    'San Jose|CA': (807, 'San Francisco-Oakland-San Jose'),
    'Sacramento|CA': (862, 'Sacramento-Stockton-Modesto'),
    'Fresno|CA': (866, 'Fresno-Visalia'),
    'Riverside|CA': (803, 'Los Angeles'),
    'Anaheim|CA': (803, 'Los Angeles'),
    'Long Beach|CA': (803, 'Los Angeles'),
    'Santa Monica|CA': (803, 'Los Angeles'),
    'Pasadena|CA': (803, 'Los Angeles'),
    # Arkansas
    'Bentonville|AR': (670, 'Fort Smith-Fayetteville-Springdale-Rogers'),
    'Lowell|AR': (670, 'Fort Smith-Fayetteville-Springdale-Rogers'),
    'Fayetteville|AR': (670, 'Fort Smith-Fayetteville-Springdale-Rogers'),
    # Michigan
    'Averill|MI': (513, 'Flint-Saginaw-Bay City'),
    'Battle Creek|MI': (563, 'Grand Rapids-Kalamazoo-Battle Creek'),
    'Laporte|MI': (513, 'Flint-Saginaw-Bay City'),
    'Larkin|MI': (513, 'Flint-Saginaw-Bay City'),
    'Midland|MI': (513, 'Flint-Saginaw-Bay City'),
    'Detroit|MI': (505, 'Detroit'),
    'Grand Rapids|MI': (563, 'Grand Rapids-Kalamazoo-Battle Creek'),
    # Minnesota
    'Austin|MN': (611, 'Rochester-Mason City-Austin'),
    'Minneapolis|MN': (613, 'Minneapolis-St. Paul'),
    'St. Paul|MN': (613, 'Minneapolis-St. Paul'),
    # Mississippi
    'Laurel|MS': (710, 'Hattiesburg-Laurel'),
    'Jackson|MS': (718, 'Jackson'),
    # Nebraska
    'Sidney|NE': (751, 'Denver'),
    'Omaha|NE': (652, 'Omaha'),
    # Ohio
    'Findlay|OH': (547, 'Toledo'),
    'Columbus|OH': (535, 'Columbus'),
    'Cleveland|OH': (510, 'Cleveland-Akron'),
    'Cincinnati|OH': (515, 'Cincinnati'),
    'Toledo|OH': (547, 'Toledo'),
    # Pennsylvania
    'Hershey|PA': (566, 'Harrisburg-Lancaster-Lebanon-York'),
    'Philadelphia|PA': (504, 'Philadelphia'),
    'Pittsburgh|PA': (508, 'Pittsburgh'),
    'Harrisburg|PA': (566, 'Harrisburg-Lancaster-Lebanon-York'),
    # South Carolina
    'Hartsville|SC': (570, 'Florence-Myrtle Beach'),
    'Charleston|SC': (519, 'Charleston'),
    'Columbia|SC': (546, 'Columbia'),
    # Wisconsin
    'Dodgeville|WI': (669, 'Madison'),
    'Kohler|WI': (658, 'Green Bay-Appleton'),
    'Milwaukee|WI': (617, 'Milwaukee'),
    'Madison|WI': (669, 'Madison'),
    # Florida
    'Miami|FL': (528, 'Miami-Fort Lauderdale'),
    'Fort Lauderdale|FL': (528, 'Miami-Fort Lauderdale'),
    'West Palm Beach|FL': (548, 'West Palm Beach-Fort Pierce'),
    'Orlando|FL': (534, 'Orlando-Daytona Beach-Melbourne'),
    'Tampa|FL': (539, 'Tampa-St. Petersburg'),
    'Jacksonville|FL': (561, 'Jacksonville'),
    'Delray Beach|FL': (548, 'West Palm Beach-Fort Pierce'),
    'Boca Raton|FL': (548, 'West Palm Beach-Fort Pierce'),
    'Boynton Beach|FL': (548, 'West Palm Beach-Fort Pierce'),
    'Palm Beach|FL': (548, 'West Palm Beach-Fort Pierce'),
    'Lake Worth|FL': (548, 'West Palm Beach-Fort Pierce'),
    'Stuart|FL': (548, 'West Palm Beach-Fort Pierce'),
    'Port St. Lucie|FL': (548, 'West Palm Beach-Fort Pierce'),
    'Jupiter|FL': (548, 'West Palm Beach-Fort Pierce'),
    # Texas
    'Houston|TX': (618, 'Houston'),
    'Dallas|TX': (623, 'Dallas-Fort Worth'),
    'San Antonio|TX': (641, 'San Antonio'),
    'Austin|TX': (635, 'Austin'),
    'Fort Worth|TX': (623, 'Dallas-Fort Worth'),
    # Illinois
    'Chicago|IL': (602, 'Chicago'),
    'Springfield|IL': (648, 'Champaign-Springfield-Decatur'),
    # Georgia
    'Atlanta|GA': (524, 'Atlanta'),
    # Massachusetts
    'Boston|MA': (506, 'Boston'),
    # Colorado
    'Denver|CO': (751, 'Denver'),
    # Arizona
    'Phoenix|AZ': (753, 'Phoenix'),
    'Scottsdale|AZ': (753, 'Phoenix'),
    'Tucson|AZ': (789, 'Tucson'),
    # Washington
    'Seattle|WA': (819, 'Seattle-Tacoma'),
    # Oregon
    'Portland|OR': (820, 'Portland'),
    # Tennessee
    'Nashville|TN': (659, 'Nashville'),
    'Memphis|TN': (640, 'Memphis'),
    # North Carolina
    'Charlotte|NC': (517, 'Charlotte'),
    'Raleigh|NC': (560, 'Raleigh-Durham'),
    # Virginia
    'Richmond|VA': (556, 'Richmond-Petersburg'),
    # Maryland
    'Baltimore|MD': (512, 'Baltimore'),
    # Louisiana
    'New Orleans|LA': (622, 'New Orleans'),
    # Indiana
    'Indianapolis|IN': (527, 'Indianapolis'),
    # Missouri
    'St. Louis|MO': (609, 'St. Louis'),
    'Kansas City|MO': (616, 'Kansas City'),
    # Kentucky
    'Louisville|KY': (529, 'Louisville'),
    # Nevada
    'Las Vegas|NV': (839, 'Las Vegas'),
}


def _get_city_targeting_with_insights(
    db: Session,
    ctx,
    start,
    end,
    campaign_id: Optional[str],
    require_coords: bool = False,
    fctx: Optional[FacilityContext] = None,
    resolver: Optional[FacilityResolver] = None,
) -> Dict[str, dict]:
    """
    Shared helper: extract city targeting from adsets, join with daily insights,
    and proportionally distribute spend/leads/impressions.

    Args:
        require_coords: If True, only include cities with entries in CITY_COORDS
                        (needed for map rendering). If False, include ALL cities.

    Returns:
        Dict keyed by "city_name|state" with aggregated metrics and city metadata.
    """
    adsets = db.query(MetaAdsAdSet.adset_id, MetaAdsAdSet.targeting).filter(
        MetaAdsAdSet.organization_id == ctx.org_id,
        MetaAdsAdSet.targeting.isnot(None)
    ).all()

    adset_cities = {}
    for adset in adsets:
        targeting = adset.targeting or {}
        geo = targeting.get('geo_locations', {})
        cities = geo.get('cities', [])

        if cities:
            city_list = []
            for city in cities:
                city_name = city.get('name', '')
                state = city.get('region', '')
                if not state:
                    continue
                radius = city.get('radius')
                state_code = STATE_CODES.get(state, '')

                if require_coords:
                    coords = CITY_COORDS.get(city_name)
                    if not coords:
                        continue
                    city_list.append({
                        'name': city_name,
                        'state': state,
                        'state_code': state_code,
                        'lat': coords[0],
                        'lng': coords[1],
                        'radius': radius
                    })
                else:
                    city_list.append({
                        'name': city_name,
                        'state': state,
                        'state_code': state_code,
                        'lat': None,
                        'lng': None,
                        'radius': radius
                    })
            if city_list:
                adset_cities[adset.adset_id] = city_list

    if not adset_cities:
        return {}

    def query_insights(use_date_filter: bool = True):
        base_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id]
        if use_date_filter:
            base_filter.append(MetaAdsInsightsDaily.date.between(start, end))
        if campaign_id:
            base_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)
        if fctx is not None:
            _fac_accounts, _fac_overrides = _facility_meta_scope(
                db, ctx.org_id, fctx.facility_id, resolver=resolver
            )
            _apply_meta_facility_scope(base_filter, MetaAdsInsightsDaily, _fac_accounts, _fac_overrides)

        q = db.query(
            MetaAdsInsightsDaily.adset_id,
            MetaAdsInsightsDaily.spend,
            MetaAdsInsightsDaily.impressions,
            MetaAdsInsightsDaily.actions
        ).filter(
            MetaAdsInsightsDaily.adset_id.in_(adset_cities.keys())
        )
        if base_filter:
            q = q.filter(*base_filter)
        return q.all()

    insights = query_insights(use_date_filter=True)
    if not insights:
        logger.info(f"No city data for {start} to {end}, falling back to all historical data")
        insights = query_insights(use_date_filter=False)

    city_data = {}
    for insight in insights:
        cities = adset_cities.get(insight.adset_id, [])
        if not cities:
            continue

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

    return city_data


@router.get("/demographics/cities", response_model=List[CityPerformance])
async def get_performance_by_city(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get performance by city for map markers.

    If no data exists for the requested date range, falls back to all historical data.
    """
    try:
        account_id = _strip_act(account_id)
        start, end = get_date_range(days, start_date, end_date)
        city_data = _get_city_targeting_with_insights(
            db, ctx, start, end, campaign_id, require_coords=True, fctx=fctx, resolver=resolver
        )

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


RADIUS_BANDS = [
    (0, 0, "Exact (0 mi)"),
    (1, 10, "1–10 mi"),
    (11, 25, "11–25 mi"),
    (26, 50, "26–50 mi"),
    (51, 99999, "50+ mi"),
]


@router.get("/demographics/cities-by-radius", response_model=List[RadiusBandPerformance])
async def get_performance_by_radius_band(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get performance grouped by targeting radius band.

    Groups all city-targeted performance into radius bands (Exact, 1-10mi, etc.).
    Includes ALL cities from targeting, not just those with map coordinates.
    """
    try:
        account_id = _strip_act(account_id)
        start, end = get_date_range(days, start_date, end_date)
        city_data = _get_city_targeting_with_insights(
            db, ctx, start, end, campaign_id, require_coords=False, fctx=fctx, resolver=resolver
        )

        if not city_data:
            return []

        # Group by radius band
        band_data = {}
        for band_min, band_max, band_label in RADIUS_BANDS:
            band_data[band_label] = {
                'band': band_label,
                'band_min': band_min,
                'cities': set(),
                'leads': 0,
                'spend': 0.0,
                'impressions': 0,
            }

        for data in city_data.values():
            if data['spend'] <= 0 and data['leads'] <= 0:
                continue

            radius = data['radius']
            r = radius if radius and radius > 0 else 0

            matched_band = "Exact (0 mi)"
            for band_min, band_max, band_label in RADIUS_BANDS:
                if band_min <= r <= band_max:
                    matched_band = band_label
                    break

            band_data[matched_band]['cities'].add(data['city_name'])
            band_data[matched_band]['leads'] += data['leads']
            band_data[matched_band]['spend'] += data['spend']
            band_data[matched_band]['impressions'] += data['impressions']

        total_leads = sum(b['leads'] for b in band_data.values())

        results = []
        for bd in band_data.values():
            if bd['leads'] > 0 or bd['spend'] > 0:
                leads = int(round(bd['leads']))
                results.append(RadiusBandPerformance(
                    band=bd['band'],
                    band_min=bd['band_min'],
                    city_count=len(bd['cities']),
                    leads=leads,
                    spend=round(bd['spend'], 2),
                    cpl=round(bd['spend'] / max(leads, 1), 2),
                    impressions=int(round(bd['impressions'])),
                    percentage=round(bd['leads'] / max(total_leads, 1) * 100, 1)
                ))

        return sorted(results, key=lambda x: x.band_min)
    except Exception as e:
        logger.error(f"Error getting radius band performance: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/demographics/dma", response_model=List[DMAPerformance])
async def get_performance_by_dma(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get estimated performance by Designated Market Area (DMA).

    Maps city targeting to Nielsen DMAs using a static lookup.
    Results are labeled as estimated since Meta does not provide DMA-level data directly.
    """
    try:
        account_id = _strip_act(account_id)
        start, end = get_date_range(days, start_date, end_date)
        city_data = _get_city_targeting_with_insights(
            db, ctx, start, end, campaign_id, require_coords=False, fctx=fctx, resolver=resolver
        )

        if not city_data:
            return []

        # Group by DMA
        dma_data = {}
        for data in city_data.values():
            if data['spend'] <= 0 and data['leads'] <= 0:
                continue

            lookup_key = f"{data['city_name']}|{data['state_code']}"
            dma_code, dma_name = CITY_STATE_TO_DMA.get(lookup_key, (0, 'Other / Unmapped'))

            if dma_code not in dma_data:
                dma_data[dma_code] = {
                    'dma_name': dma_name,
                    'dma_code': dma_code,
                    'cities': set(),
                    'leads': 0,
                    'spend': 0.0,
                    'impressions': 0,
                }

            dma_data[dma_code]['cities'].add(data['city_name'])
            dma_data[dma_code]['leads'] += data['leads']
            dma_data[dma_code]['spend'] += data['spend']
            dma_data[dma_code]['impressions'] += data['impressions']

        total_leads = sum(d['leads'] for d in dma_data.values())

        results = []
        for dd in dma_data.values():
            leads = int(round(dd['leads']))
            results.append(DMAPerformance(
                dma_name=dd['dma_name'],
                dma_code=dd['dma_code'],
                city_count=len(dd['cities']),
                leads=leads,
                spend=round(dd['spend'], 2),
                cpl=round(dd['spend'] / max(leads, 1), 2),
                impressions=int(round(dd['impressions'])),
                percentage=round(dd['leads'] / max(total_leads, 1) * 100, 1),
                is_estimated=True
            ))

        # Sort by leads desc, but push "Other / Unmapped" to the end
        results.sort(key=lambda x: (x.dma_code == 0, -x.leads))
        return results[:20]
    except Exception as e:
        logger.error(f"Error getting DMA performance: {e}")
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
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get quality ranking distribution for ads"""
    try:
        account_id = _strip_act(account_id)
        start, end = get_date_range(days, start_date, end_date)

        base_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id, MetaAdsInsightsDaily.date.between(start, end)]
        if account_id:
            base_filter.append(MetaAdsInsightsDaily.account_id == account_id)
        if campaign_id:
            base_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)
        _fac_accounts, _fac_overrides = _facility_meta_scope(db, ctx.org_id, fctx.facility_id, resolver=resolver)
        _apply_meta_facility_scope(base_filter, MetaAdsInsightsDaily, _fac_accounts, _fac_overrides)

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
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get performance by CTA type using meta_ads_creatives table"""
    try:
        account_id = _strip_act(account_id)
        start, end = get_date_range(days, start_date, end_date)

        base_filter = [MetaAdsInsightsDaily.organization_id == ctx.org_id, MetaAdsInsightsDaily.date.between(start, end)]
        if account_id:
            base_filter.append(MetaAdsInsightsDaily.account_id == account_id)
        if campaign_id:
            base_filter.append(MetaAdsInsightsDaily.campaign_id == campaign_id)
        _fac_accounts, _fac_overrides = _facility_meta_scope(db, ctx.org_id, fctx.facility_id, resolver=resolver)
        _apply_meta_facility_scope(base_filter, MetaAdsInsightsDaily, _fac_accounts, _fac_overrides)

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
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get performance by landing page - link_url data not yet synced from Meta API"""
    account_id = _strip_act(account_id)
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
    media_type: str = Query("images", regex="^(images|videos|thumbnails)$"),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """List all media files for an account"""
    account = db.query(OrganizationMetaAdsAccount).filter(
        OrganizationMetaAdsAccount.account_id == account_id,
        OrganizationMetaAdsAccount.organization_id == ctx.org_id,
        OrganizationMetaAdsAccount.is_active == True,
    ).first()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    # Epic 12 Phase A — facility scope guard. S3 folder listing has no
    # campaign-level narrowing, so override-only facilities must not be
    # admitted to a shared account (allow_override=False).
    facility_accounts, override_campaigns = _facility_meta_scope(
        db, ctx.org_id, fctx.facility_id, resolver=resolver
    )
    if not _account_in_facility_scope(
        account_id, facility_accounts, override_campaigns, allow_override=False
    ):
        raise HTTPException(status_code=404, detail="Account not found")
    from app.services.s3_meta_media import list_account_media as list_media
    return list_media(account_id, media_type)


@router.get("/media/ad/{ad_id}")
async def get_ad_media(
    ad_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get media URLs for a specific ad"""
    from app.services.s3_meta_media import get_ad_media_urls

    # Get ad info from database, scoped to the facility (Epic 12 Phase A) so a
    # facility user can't read an ad belonging to another facility by id.
    ad_filters = [
        MetaAdsAd.organization_id == ctx.org_id,
        MetaAdsAd.ad_id == ad_id,
    ]
    facility_accounts, override_campaigns = _facility_meta_scope(
        db, ctx.org_id, fctx.facility_id, resolver=resolver
    )
    _apply_meta_facility_scope(ad_filters, MetaAdsAd, facility_accounts, override_campaigns)
    ad = db.query(MetaAdsAd).filter(*ad_filters).first()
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
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get presigned URLs for all images in an account's S3 folder"""
    account = db.query(OrganizationMetaAdsAccount).filter(
        OrganizationMetaAdsAccount.account_id == account_id,
        OrganizationMetaAdsAccount.organization_id == ctx.org_id,
        OrganizationMetaAdsAccount.is_active == True,
    ).first()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    # Epic 12 Phase A — facility scope guard. S3 folder gallery has no
    # campaign-level narrowing → allow_override=False.
    facility_accounts, override_campaigns = _facility_meta_scope(
        db, ctx.org_id, fctx.facility_id, resolver=resolver
    )
    if not _account_in_facility_scope(
        account_id, facility_accounts, override_campaigns, allow_override=False
    ):
        raise HTTPException(status_code=404, detail="Account not found")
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
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """
    Get ad creatives with their S3 images and performance data.
    Links images → creatives → and aggregates performance metrics.
    """
    from app.services.s3_meta_media import get_image_url

    try:
        start, end = get_date_range(days, start_date, end_date)

        # Epic 12 Phase A — guard the account against the facility scope.
        # MetaAdsImage has account_id but no campaign_id, so there is no
        # row-level campaign narrowing available: an override-only facility
        # must NOT be admitted to a shared account here (allow_override=False).
        facility_accounts, override_campaigns = _facility_meta_scope(
            db, ctx.org_id, fctx.facility_id, resolver=resolver
        )
        if not _account_in_facility_scope(
            account_id, facility_accounts, override_campaigns, allow_override=False
        ):
            raise HTTPException(status_code=404, detail="Account not found")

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
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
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

        # Epic 12 Phase A — guard the account against the facility scope so a
        # facility user can't read another facility's image by account_id.
        # No campaign-level narrowing on MetaAdsImage → allow_override=False.
        facility_accounts, override_campaigns = _facility_meta_scope(
            db, ctx.org_id, fctx.facility_id, resolver=resolver
        )
        if not _account_in_facility_scope(
            account_id, facility_accounts, override_campaigns, allow_override=False
        ):
            raise HTTPException(status_code=404, detail=f"Image {image_hash} not found")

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

        # Path 1: find ads via creative_id bridge
        ads_by_creative = db.query(MetaAdsAd).filter(
            MetaAdsAd.organization_id == ctx.org_id,
            MetaAdsAd.creative_id.in_(creative_ids),
            MetaAdsAd.account_id == account_id
        ).all() if creative_ids else []

        ad_ids_from_creative = {a.ad_id for a in ads_by_creative}

        # Path 2: fallback — ads that store image_hash directly on the ad row.
        # Meta Pipeline populates MetaAdsAd.image_hash even when MetaAdsCreative.image_hash is null.
        ads_by_direct_hash = db.query(MetaAdsAd).filter(
            MetaAdsAd.organization_id == ctx.org_id,
            MetaAdsAd.image_hash == image_hash,
            MetaAdsAd.account_id == account_id
        ).all()

        ad_ids_from_direct = {a.ad_id for a in ads_by_direct_hash}

        if ad_ids_from_creative and ad_ids_from_direct:
            link_method = "both"
        elif ad_ids_from_creative:
            link_method = "creative"
        elif ad_ids_from_direct:
            link_method = "direct"
        else:
            link_method = "none"

        ad_ids = list(ad_ids_from_creative | ad_ids_from_direct)

        # Get performance metrics for linked ads
        total_spend = 0.0
        total_impressions = 0
        total_clicks = 0
        total_leads = 0
        # True when at least one ad references this image — paused/zero-spend is NOT "orphaned"
        has_direct_performance = len(ad_ids) > 0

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

            if metrics:
                total_spend = float(metrics.spend or 0)
                total_impressions = int(metrics.impressions or 0)
                total_clicks = int(metrics.clicks or 0)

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
            "link_method": link_method,
            "account_context": account_context,
            "account_image_count": total_images,
            "data_note": "No ads reference this image in the database. Account-level context is provided for reference." if not has_direct_performance else None
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting image performance: {e}")
        raise HTTPException(status_code=500, detail=str(e))
