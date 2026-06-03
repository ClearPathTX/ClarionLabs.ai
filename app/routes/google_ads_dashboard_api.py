"""
Google Ads Performance Dashboard API

Serves the Google Ads dashboard at /google-ads-dashboard on the frontend.
Exposes KPIs, campaign/ad group/ad rollups, keyword + search-term analysis,
conversion action breakdowns, and GA4-enriched landing page insights.

GA4 data is queried via raw SQL (no ORM models exist for the 19 ga4_*_daily
tables). Every GA4 endpoint degrades gracefully when GA4 is not connected.
"""
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from loguru import logger
from pydantic import BaseModel
from sqlalchemy import func, and_, desc, text, case
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.tenant import TenantContext, get_tenant_context
from app.core.facility_context import FacilityContext, get_facility_context
from app.services.facility_resolver import FacilityResolver, get_facility_resolver
from app.services.facility_derivation import (
    derive_keyword_perf_facility,
    derive_search_term_perf_facility,
    derive_conv_action_facility,
)
from app.models.sqlalchemy_models import (
    GoogleAdsCampaign,
    CampaignPerformance,
    KeywordPerformance,
    SearchTermPerformance,
    AdGroupPerformance,
    AdsPerformance,
    ConversionAction,
    OrganizationGA4Account,
    OrganizationGoogleAdsAccount,
    SearchTermKeywordRecommendation,
    SearchTermNegativeKeywordRecommendation,
)

router = APIRouter(prefix="/google-ads-dashboard", tags=["Google Ads Dashboard"])


# =============================================================================
# Helpers
# =============================================================================

def micros_to_dollars(micros: Optional[int]) -> float:
    """Convert cost_micros to USD. One helper for the whole router."""
    if micros is None:
        return 0.0
    return float(micros) / 1_000_000.0


def resolve_date_range(
    days: Optional[int],
    start_date: Optional[str],
    end_date: Optional[str],
) -> tuple[datetime, datetime]:
    """Resolve the (start, end) date range. Defaults to last 30 days.

    Returns naive datetimes interpreted as UTC — matches how the source tables
    store their `date` column (created_at uses datetime.utcnow). Passing a local
    tz here would drift by hours near day boundaries.
    """
    if start_date and end_date:
        return (
            datetime.strptime(start_date, "%Y-%m-%d"),
            datetime.strptime(end_date, "%Y-%m-%d"),
        )
    end = datetime.utcnow()
    start = end - timedelta(days=days or 30)
    return start, end


def _apply_optional_filters(
    query,
    model,
    *,
    customer_id: Optional[int] = None,
    campaign_id: Optional[int] = None,
    ad_group_id: Optional[int] = None,
    ad_id: Optional[int] = None,
):
    """Apply customer/campaign/ad_group/ad filters to a query.

    Only filters on columns the model actually has, so callers can pass the
    full drill scope uniformly without worrying about which table they're on.
    """
    if customer_id is not None and hasattr(model, "customer_id"):
        query = query.filter(model.customer_id == customer_id)
    if campaign_id is not None and hasattr(model, "campaign_id"):
        query = query.filter(model.campaign_id == campaign_id)
    if ad_group_id is not None and hasattr(model, "ad_group_id"):
        query = query.filter(model.ad_group_id == ad_group_id)
    if ad_id is not None and hasattr(model, "ad_id"):
        query = query.filter(model.ad_id == ad_id)
    return query


def _resolve_kpi_source(ad_id: Optional[int], ad_group_id: Optional[int]):
    """Pick the lowest-grain performance table that matches the drill scope.

    /kpis and /time-series aggregate spend/clicks/conversions. When the user
    drills into an ad or ad group, we switch to the corresponding performance
    table so the aggregates actually scope.
    """
    if ad_id is not None:
        return AdsPerformance
    if ad_group_id is not None:
        return AdGroupPerformance
    return CampaignPerformance


def _pct_delta(curr: float, prev: float) -> float:
    """WoW percent delta. Returns 0 if prev is 0."""
    if not prev:
        return 0.0
    return ((curr - prev) / prev) * 100.0


def _facility_customer_scope(
    db: Session,
    org_id: str,
    facility_id: Optional[str],
    resolver: Optional[FacilityResolver] = None,
) -> tuple[Optional[List[int]], List[str]]:
    """Resolve the Google Ads customer_id set for the current facility.

    Epic 12 Phase 3.9 — single helper used by every dashboard endpoint to
    splice a `customer_id IN (...) OR campaign_id IN (...)` clause. The
    resolver provides default account_ids (rows in
    organization_google_ads_accounts where facility_id matches) plus
    campaign_id overrides for the shared-account case.

    Returns (customer_ids, override_campaign_ids):
      - customer_ids: int list of Google Ads customer IDs scoped to the
        facility, or None for all-facilities mode (no filter).
      - override_campaign_ids: campaign IDs (strings) from
        facility_campaign_overrides that route to this facility despite
        living on a different account.

    For all-facilities mode (facility_id is None) returns (None, []).
    For unknown facilities or facilities with no accounts attached, returns
    ([], []) — the caller should treat as "no data" and short-circuit.
    """
    if facility_id is None:
        return None, []
    if resolver is None:
        resolver = FacilityResolver(db, org_id, prewarmed=False)
    account_ids, override_campaigns = resolver.get_facility_campaign_scope(
        facility_id, "google"
    )
    # The resolver returns strings; CampaignPerformance.customer_id is BigInteger.
    int_account_ids = []
    for cid in account_ids:
        try:
            int_account_ids.append(int(cid))
        except (TypeError, ValueError):
            continue
    return int_account_ids, override_campaigns


def _apply_facility_scope(
    query,
    model,
    facility_customer_ids: Optional[List[int]],
    override_campaign_ids: List[str],
):
    """Splice the (customer_id IN ... OR campaign_id IN ...) filter.

    `facility_customer_ids=None` is the all-facilities sentinel; the
    query is returned unchanged. An empty list means "facility has no
    accounts attached" — we still apply the filter so the query
    short-circuits to zero rows (otherwise the dashboard would silently
    leak data from other facilities).
    """
    if facility_customer_ids is None:
        return query
    clauses = []
    if facility_customer_ids and hasattr(model, "customer_id"):
        clauses.append(model.customer_id.in_(facility_customer_ids))
    if override_campaign_ids and hasattr(model, "campaign_id"):
        # campaign_id columns on CampaignPerformance / GoogleAdsCampaign are
        # BigInteger — coerce the resolver's string IDs.
        coerced = []
        for cid in override_campaign_ids:
            try:
                coerced.append(int(cid))
            except (TypeError, ValueError):
                continue
        if coerced:
            clauses.append(model.campaign_id.in_(coerced))
    if not clauses:
        # Facility has no accounts and no override campaigns — return zero rows.
        return query.filter(False)
    if len(clauses) == 1:
        return query.filter(clauses[0])
    from sqlalchemy import or_ as _or
    return query.filter(_or(*clauses))


def _facility_campaign_ids(
    db: Session,
    org_id: str,
    facility_id: Optional[str],
    resolver: Optional[FacilityResolver] = None,
) -> Optional[List[int]]:
    """Resolve the set of Google campaign IDs (ints) owned by a facility.

    For tables that carry `campaign_id` but no `customer_id` (e.g. the
    search-term ML recommendation tables), the standard
    `_apply_facility_scope` can't filter by account — so we expand the
    facility's account set into its campaign ids via GoogleAdsCampaign and
    union the override campaigns.

    Returns:
      - None  → all-facilities mode (caller applies no filter)
      - [...] → the facility's campaign id list (possibly empty → caller
                should yield zero rows)
    """
    facility_customer_ids, override_campaigns = _facility_customer_scope(
        db, org_id, facility_id, resolver=resolver
    )
    if facility_customer_ids is None:
        return None
    ids: set[int] = set()
    if facility_customer_ids:
        rows = (
            db.query(GoogleAdsCampaign.campaign_id)
            .filter(
                GoogleAdsCampaign.organization_id == org_id,
                GoogleAdsCampaign.customer_id.in_(facility_customer_ids),
            )
            .all()
        )
        for (cid,) in rows:
            try:
                ids.add(int(cid))
            except (TypeError, ValueError):
                continue
    for cid in override_campaigns or []:
        try:
            ids.add(int(cid))
        except (TypeError, ValueError):
            continue
    return list(ids)


def _ga4_facility_sql(
    fctx: Optional[FacilityContext],
    resolver: Optional[FacilityResolver],
    *,
    column: str = "property_mapping_id",
    param: str = "ga4_mapping_ids",
) -> tuple[str, dict]:
    """Build the GA4 facility WHERE fragment for raw-SQL /ga4/* endpoints.

    Epic 12 Phase F — GA4 daily tables key off `property_mapping_id` (FK to
    ga4_property_mapping.id). A facility owns a set of those ids (resolved via
    organization_ga4_accounts.facility_id → ga4_property_mapping by GA4
    property id). Returns:
      - ("", {})                          for all-facilities mode (no scope).
      - (" AND <col> = ANY(:param)", {..}) when the facility owns properties.
      - (" AND <col> = ANY(:param)", {param: [-1]}) when it owns none — an
        impossible id so the query returns zero rows instead of org-wide data.
    `column` is the qualified column (e.g. "lp.property_mapping_id") for
    aliased queries.
    """
    facility_id = fctx.facility_id if fctx else None
    if facility_id is None or resolver is None:
        return "", {}
    ids = resolver.get_facility_ga4_property_mapping_ids(facility_id)
    if not ids:
        ids = [-1]  # zero-rows sentinel — facility has no GA4 property mapped
    return f" AND {column} = ANY(:{param})", {param: ids}


def _ga4_connected(db: Session, org_id: str) -> tuple[bool, List[str]]:
    """Check if the org has at least one active GA4 property connected."""
    rows = (
        db.query(OrganizationGA4Account)
        .filter(
            OrganizationGA4Account.organization_id == org_id,
            OrganizationGA4Account.is_active == True,  # noqa: E712
        )
        .all()
    )
    return len(rows) > 0, [r.property_id for r in rows]


# =============================================================================
# Response models
# =============================================================================

class KPIMetric(BaseModel):
    value: float
    delta: float  # WoW percent change
    prev_value: float = 0.0
    # Epic 12 — benchmarks. Resolved good/bad band for dashboard tile coloring,
    # or None for metrics with no baseline.
    band: Optional[str] = None


class KPIResponse(BaseModel):
    spend: KPIMetric
    clicks: KPIMetric
    impressions: KPIMetric
    ctr: KPIMetric
    cpc: KPIMetric
    conversions: KPIMetric
    cost_per_conversion: KPIMetric
    roas: KPIMetric


class AccountSummary(BaseModel):
    customer_id: str
    campaign_count: int
    total_spend: float


class CampaignOption(BaseModel):
    campaign_id: str
    campaign_name: str
    status: Optional[str] = None
    channel_type: Optional[str] = None


class GA4Status(BaseModel):
    connected: bool
    property_ids: List[str]
    last_sync: Optional[datetime] = None


class TimeSeriesPoint(BaseModel):
    date: str
    spend: float
    clicks: int
    impressions: int
    conversions: float
    conversion_value: float


class FunnelStage(BaseModel):
    stage: str
    count: float
    conversion_rate: float  # pct of prior stage


class ImpressionShareGauge(BaseModel):
    search_impression_share: float
    search_top_impression_share: float
    search_absolute_top_impression_share: float
    lost_is_budget_estimate: float  # 1 - top_IS (approximation, since lost-is columns not stored at campaign level)
    lost_is_rank_estimate: float


class CampaignRow(BaseModel):
    campaign_id: str
    campaign_name: str
    status: Optional[str]
    channel_type: Optional[str]
    bidding_strategy: Optional[str]
    budget_amount: float
    target_roas: Optional[float]
    spend: float
    clicks: int
    impressions: int
    conversions: float
    cost_per_conversion: float
    roas: float
    ctr: float
    cpc: float
    optimization_score: Optional[float]
    pacing_pct: float  # spend / expected_spend * 100 for the range
    is_shared_budget: bool


class AdGroupRow(BaseModel):
    ad_group_id: str
    ad_group_name: str
    campaign_id: str
    campaign_name: str
    status: Optional[str]
    spend: float
    clicks: int
    impressions: int
    conversions: float
    cost_per_conversion: float
    ctr: float


class AdRow(BaseModel):
    ad_id: str
    ad_type: Optional[str]
    ad_status: Optional[str]
    ad_strength: Optional[str]
    campaign_id: Optional[str] = None
    campaign_name: Optional[str]
    ad_group_id: Optional[str] = None
    ad_group_name: Optional[str]
    headline: Optional[str]
    description_1: Optional[str]
    description_2: Optional[str]
    spend: float
    clicks: int
    impressions: int
    conversions: float
    cost_per_conversion: float
    ctr: float
    device: Optional[str]


class AdDeviceRow(BaseModel):
    device: Optional[str]
    spend: float
    clicks: int
    impressions: int
    conversions: float


class AdDetailResponse(BaseModel):
    ad_id: str
    ad_type: Optional[str]
    ad_status: Optional[str]
    ad_strength: Optional[str]
    campaign_id: str
    campaign_name: Optional[str]
    ad_group_id: str
    ad_group_name: Optional[str]
    headline: Optional[str]
    description_1: Optional[str]
    description_2: Optional[str]
    # Windowed metrics for the requested date range
    spend: float
    clicks: int
    impressions: int
    conversions: float
    conversion_value: float
    ctr: float
    cpc: float
    cost_per_conversion: float
    roas: float
    # Breakdown by device (ads_performance stores per-device rows)
    devices: List[AdDeviceRow] = []


class KeywordRow(BaseModel):
    keyword_text: str
    match_type: Optional[str]
    campaign_name: Optional[str]
    ad_group_name: Optional[str]
    quality_score: Optional[int]
    clicks: int
    impressions: int
    cost: float
    conversions: float
    cost_per_conversion: float
    ctr: float
    cpc: float


class SearchTermRow(BaseModel):
    search_term: str
    matched_keyword: Optional[str]
    campaign_name: Optional[str]
    impressions: int
    clicks: int
    cost: float
    conversions: float
    cost_per_conversion: float
    ctr: float
    is_wasted: bool  # high spend, 0 conversions
    ad_network_type: Optional[str]


class ConversionActionRow(BaseModel):
    conversion_action_id: str
    conversion_action_name: str
    category: Optional[str]
    action_type: Optional[str]
    primary_for_goal: bool
    all_conversions: float
    all_conversions_value: float


class LandingPageRow(BaseModel):
    landing_page: str
    sessions: int
    active_users: int
    engaged_sessions: int
    bounce_rate: float
    avg_session_duration: float
    conversions: float


class GA4GeoRow(BaseModel):
    country: Optional[str]
    region: Optional[str]
    sessions: int
    conversions: float


class ScrollDepthRow(BaseModel):
    page_path: str
    percent_scrolled: int
    event_count: int


class HourlyRow(BaseModel):
    hour: int
    day_of_week: Optional[str]
    sessions: int


class SiteSearchRow(BaseModel):
    search_term: str
    event_count: int
    users: int


class AdStrengthBucket(BaseModel):
    ad_strength: str
    ad_count: int


class QualityScoreBucket(BaseModel):
    quality_score: int
    keyword_count: int


# =============================================================================
# Account + filter dropdowns
# =============================================================================

@router.get("/accounts", response_model=List[AccountSummary])
async def list_accounts(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """All Google Ads customers visible to this org, with campaign count + spend.

    Single grouped query — each customer's campaign count comes from
    `google_ads_campaigns`, lifetime spend from a pre-aggregated
    `campaign_performance` subquery. Avoids the N+1 that ran one spend
    query per customer on every dashboard mount.

    Epic 12 Phase 3.9 — when a facility is selected the result is scoped
    to that facility's customer_id list (plus any campaign-override
    accounts). "All accounts" is only visible to org admins via
    X-Facility-Id: all.
    """
    facility_customer_ids, override_campaigns = _facility_customer_scope(
        db, tenant.org_id, fctx.facility_id, resolver=resolver
    )
    spend_subq_q = (
        db.query(
            CampaignPerformance.customer_id.label("customer_id"),
            func.coalesce(func.sum(CampaignPerformance.cost_micros), 0).label("cost_micros"),
        )
        .filter(CampaignPerformance.organization_id == tenant.org_id)
    )
    spend_subq_q = _apply_facility_scope(
        spend_subq_q, CampaignPerformance, facility_customer_ids, override_campaigns
    )
    spend_subq = spend_subq_q.group_by(CampaignPerformance.customer_id).subquery()

    rows_q = (
        db.query(
            GoogleAdsCampaign.customer_id.label("customer_id"),
            func.count(func.distinct(GoogleAdsCampaign.campaign_id)).label("campaign_count"),
            func.coalesce(spend_subq.c.cost_micros, 0).label("cost_micros"),
        )
        .outerjoin(spend_subq, spend_subq.c.customer_id == GoogleAdsCampaign.customer_id)
        .filter(GoogleAdsCampaign.organization_id == tenant.org_id)
    )
    rows_q = _apply_facility_scope(
        rows_q, GoogleAdsCampaign, facility_customer_ids, override_campaigns
    )
    rows = rows_q.group_by(GoogleAdsCampaign.customer_id, spend_subq.c.cost_micros).all()
    return [
        AccountSummary(
            customer_id=str(r.customer_id),
            campaign_count=int(r.campaign_count or 0),
            total_spend=micros_to_dollars(r.cost_micros),
        )
        for r in rows
    ]


@router.get("/campaigns", response_model=List[CampaignOption])
async def list_campaigns(
    customer_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Campaign options for the filter dropdown.

    Epic 12 Phase 3.9 — scoped to the facility's accounts + override
    campaigns; an explicit `customer_id` query param must be one the
    facility owns or the response is empty.

    Sourced from CampaignPerformance (the fact table), NOT GoogleAdsCampaign
    (metadata): the two tables can disagree on organization_id in cloned /
    partially-synced environments, which left the dropdown empty even though
    the campaigns table (also CampaignPerformance-backed) showed rows. Using
    the same source guarantees the dropdown always matches the data on screen.
    `campaign_name`/`status`/`type` are denormalized onto CampaignPerformance.
    """
    facility_customer_ids, override_campaigns = _facility_customer_scope(
        db, tenant.org_id, fctx.facility_id, resolver=resolver
    )
    q = (
        db.query(
            CampaignPerformance.campaign_id,
            func.max(CampaignPerformance.campaign_name).label("campaign_name"),
            func.max(CampaignPerformance.campaign_status).label("campaign_status"),
            func.max(CampaignPerformance.campaign_type).label("campaign_type"),
        )
        .filter(CampaignPerformance.organization_id == tenant.org_id)
    )
    q = _apply_facility_scope(q, CampaignPerformance, facility_customer_ids, override_campaigns)
    if customer_id is not None:
        q = q.filter(CampaignPerformance.customer_id == customer_id)
    q = q.group_by(CampaignPerformance.campaign_id).order_by(func.max(CampaignPerformance.campaign_name))
    return [
        CampaignOption(
            campaign_id=str(r.campaign_id),
            campaign_name=r.campaign_name or f"Campaign {r.campaign_id}",
            status=r.campaign_status,
            channel_type=r.campaign_type,
        )
        for r in q.all()
    ]


@router.get("/ga4-status", response_model=GA4Status)
async def ga4_status(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
):
    q = (
        db.query(OrganizationGA4Account)
        .filter(
            OrganizationGA4Account.organization_id == tenant.org_id,
            OrganizationGA4Account.is_active == True,  # noqa: E712
        )
    )
    # Epic 12 — when a facility is selected, only report its own GA4 properties
    # so the "connected" state + property list match the scoped data endpoints.
    if fctx.facility_id is not None:
        q = q.filter(OrganizationGA4Account.facility_id == fctx.facility_id)
    rows = q.all()
    last_sync = max((r.last_sync_at for r in rows if r.last_sync_at), default=None)
    return GA4Status(
        connected=len(rows) > 0,
        property_ids=[r.property_id for r in rows],
        last_sync=last_sync,
    )


# =============================================================================
# Executive Summary
# =============================================================================

@router.get("/kpis", response_model=KPIResponse)
async def get_kpis(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    campaign_id: Optional[int] = Query(None),
    ad_group_id: Optional[int] = Query(None),
    ad_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Eight KPI cards with WoW delta (current range vs. prior range of equal length).

    Uses conditional aggregation (`SUM(CASE WHEN date IN current_range ...)`)
    to compute current and prior totals in a single round-trip. The prior
    version ran two separate aggregate queries — same index path but double
    the network + planning cost.
    """
    curr_start, curr_end = resolve_date_range(days, start_date, end_date)
    range_days = max(1, (curr_end - curr_start).days)
    prev_end = curr_start
    prev_start = prev_end - timedelta(days=range_days)
    Source = _resolve_kpi_source(ad_id, ad_group_id)

    def _curr_sum(col):
        return func.coalesce(
            func.sum(case((and_(Source.date >= curr_start, Source.date <= curr_end), col), else_=0)),
            0,
        )

    def _prev_sum(col):
        return func.coalesce(
            func.sum(case((and_(Source.date >= prev_start, Source.date <= prev_end), col), else_=0)),
            0,
        )

    q = db.query(
        _curr_sum(Source.cost_micros).label("c_cost_micros"),
        _curr_sum(Source.clicks).label("c_clicks"),
        _curr_sum(Source.impressions).label("c_impressions"),
        _curr_sum(Source.conversions).label("c_conversions"),
        _curr_sum(Source.conversion_value).label("c_conversion_value"),
        _prev_sum(Source.cost_micros).label("p_cost_micros"),
        _prev_sum(Source.clicks).label("p_clicks"),
        _prev_sum(Source.impressions).label("p_impressions"),
        _prev_sum(Source.conversions).label("p_conversions"),
        _prev_sum(Source.conversion_value).label("p_conversion_value"),
    ).filter(
        Source.organization_id == tenant.org_id,
        # Single date-range filter covers both windows so the planner uses
        # the (org_id, date) index once.
        Source.date >= prev_start,
        Source.date <= curr_end,
    )
    q = _apply_optional_filters(
        q, Source,
        customer_id=customer_id,
        campaign_id=campaign_id,
        ad_group_id=ad_group_id,
        ad_id=ad_id,
    )
    # Epic 12 Phase 3.9 — restrict to current facility's customer_id set.
    facility_customer_ids, override_campaigns = _facility_customer_scope(
        db, tenant.org_id, fctx.facility_id, resolver=resolver
    )
    q = _apply_facility_scope(q, Source, facility_customer_ids, override_campaigns)
    r = q.one()

    def _derived(prefix: str) -> Dict[str, float]:
        spend = micros_to_dollars(getattr(r, f"{prefix}_cost_micros"))
        clicks = float(getattr(r, f"{prefix}_clicks") or 0)
        impressions = float(getattr(r, f"{prefix}_impressions") or 0)
        conv = float(getattr(r, f"{prefix}_conversions") or 0)
        conv_val = float(getattr(r, f"{prefix}_conversion_value") or 0)
        return {
            "spend": spend,
            "clicks": clicks,
            "impressions": impressions,
            "ctr": (clicks / impressions * 100.0) if impressions else 0.0,
            "cpc": (spend / clicks) if clicks else 0.0,
            "conversions": conv,
            "cost_per_conversion": (spend / conv) if conv else 0.0,
            "roas": (conv_val / spend) if spend else 0.0,
        }

    curr = _derived("c")
    prev = _derived("p")

    # Epic 12 — benchmarks. Resolve org/facility KPI bands once; metrics with a
    # baseline carry their good/bad band for dashboard tile coloring. Best-
    # effort — a resolver failure must not break the KPI response.
    try:
        from app.llm.kpi_baselines import band_for, build_baseline_resolver
        _bench = build_baseline_resolver(db, tenant.org_id, fctx.facility_id)
    except Exception:  # noqa: BLE001
        _bench = None
        band_for = lambda *a, **k: None  # noqa: E731

    def _k(key: str, baseline_metric: Optional[str] = None) -> KPIMetric:
        return KPIMetric(
            value=curr[key],
            delta=_pct_delta(curr[key], prev[key]),
            prev_value=prev[key],
            band=band_for("google_ads", baseline_metric, curr[key], _bench)
            if baseline_metric
            else None,
        )

    return KPIResponse(
        spend=_k("spend"),
        clicks=_k("clicks"),
        impressions=_k("impressions"),
        ctr=_k("ctr", "ctr_search"),
        cpc=_k("cpc", "cpc"),
        conversions=_k("conversions"),
        cost_per_conversion=_k("cost_per_conversion", "cpa"),
        roas=_k("roas", "roas"),
    )


@router.get("/time-series", response_model=List[TimeSeriesPoint])
async def get_time_series(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    campaign_id: Optional[int] = Query(None),
    ad_group_id: Optional[int] = Query(None),
    ad_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    start, end = resolve_date_range(days, start_date, end_date)
    Source = _resolve_kpi_source(ad_id, ad_group_id)
    q = (
        db.query(
            func.date(Source.date).label("d"),
            func.coalesce(func.sum(Source.cost_micros), 0).label("cost_micros"),
            func.coalesce(func.sum(Source.clicks), 0).label("clicks"),
            func.coalesce(func.sum(Source.impressions), 0).label("impressions"),
            func.coalesce(func.sum(Source.conversions), 0).label("conversions"),
            func.coalesce(func.sum(Source.conversion_value), 0).label("conversion_value"),
        )
        .filter(
            Source.organization_id == tenant.org_id,
            Source.date >= start,
            Source.date <= end,
        )
        .group_by(func.date(Source.date))
        .order_by(func.date(Source.date))
    )
    q = _apply_optional_filters(
        q, Source,
        customer_id=customer_id,
        campaign_id=campaign_id,
        ad_group_id=ad_group_id,
        ad_id=ad_id,
    )
    # Epic 12 Phase 3.9 — facility scope.
    facility_customer_ids, override_campaigns = _facility_customer_scope(
        db, tenant.org_id, fctx.facility_id, resolver=resolver
    )
    q = _apply_facility_scope(q, Source, facility_customer_ids, override_campaigns)

    return [
        TimeSeriesPoint(
            date=r.d.isoformat() if hasattr(r.d, "isoformat") else str(r.d),
            spend=micros_to_dollars(r.cost_micros),
            clicks=int(r.clicks or 0),
            impressions=int(r.impressions or 0),
            conversions=float(r.conversions or 0),
            conversion_value=float(r.conversion_value or 0),
        )
        for r in q.all()
    ]


@router.get("/funnel", response_model=List[FunnelStage])
async def get_funnel(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    campaign_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Impressions -> Clicks -> Conversions (Google Ads native funnel)."""
    start, end = resolve_date_range(days, start_date, end_date)
    q = db.query(
        func.coalesce(func.sum(CampaignPerformance.impressions), 0).label("impressions"),
        func.coalesce(func.sum(CampaignPerformance.clicks), 0).label("clicks"),
        func.coalesce(func.sum(CampaignPerformance.conversions), 0).label("conversions"),
    ).filter(
        CampaignPerformance.organization_id == tenant.org_id,
        CampaignPerformance.date >= start,
        CampaignPerformance.date <= end,
    )
    if customer_id is not None:
        q = q.filter(CampaignPerformance.customer_id == customer_id)
    if campaign_id is not None:
        q = q.filter(CampaignPerformance.campaign_id == campaign_id)
    # Epic 12 Phase 3.9 — facility scope.
    facility_customer_ids, override_campaigns = _facility_customer_scope(
        db, tenant.org_id, fctx.facility_id, resolver=resolver
    )
    q = _apply_facility_scope(q, CampaignPerformance, facility_customer_ids, override_campaigns)
    r = q.one()
    impressions = float(r.impressions or 0)
    clicks = float(r.clicks or 0)
    conversions = float(r.conversions or 0)
    return [
        FunnelStage(stage="Impressions", count=impressions, conversion_rate=100.0),
        FunnelStage(
            stage="Clicks",
            count=clicks,
            conversion_rate=(clicks / impressions * 100.0) if impressions else 0.0,
        ),
        FunnelStage(
            stage="Conversions",
            count=conversions,
            conversion_rate=(conversions / clicks * 100.0) if clicks else 0.0,
        ),
    ]


@router.get("/impression-share", response_model=ImpressionShareGauge)
async def get_impression_share(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    campaign_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Impression-weighted IS across the filter scope."""
    start, end = resolve_date_range(days, start_date, end_date)
    q = db.query(
        func.sum(CampaignPerformance.impressions * CampaignPerformance.search_impression_share).label("is_num"),
        func.sum(CampaignPerformance.impressions * CampaignPerformance.search_top_impression_share).label("top_num"),
        func.sum(CampaignPerformance.impressions * CampaignPerformance.search_absolute_top_impression_share).label("abs_top_num"),
        func.sum(CampaignPerformance.impressions).label("imp_denom"),
    ).filter(
        CampaignPerformance.organization_id == tenant.org_id,
        CampaignPerformance.date >= start,
        CampaignPerformance.date <= end,
        CampaignPerformance.search_impression_share.isnot(None),
    )
    if customer_id is not None:
        q = q.filter(CampaignPerformance.customer_id == customer_id)
    if campaign_id is not None:
        q = q.filter(CampaignPerformance.campaign_id == campaign_id)
    # Epic 12 Phase 3.9 — facility scope.
    facility_customer_ids, override_campaigns = _facility_customer_scope(
        db, tenant.org_id, fctx.facility_id, resolver=resolver
    )
    q = _apply_facility_scope(q, CampaignPerformance, facility_customer_ids, override_campaigns)
    r = q.one()
    denom = float(r.imp_denom or 0)
    if not denom:
        return ImpressionShareGauge(
            search_impression_share=0.0,
            search_top_impression_share=0.0,
            search_absolute_top_impression_share=0.0,
            lost_is_budget_estimate=0.0,
            lost_is_rank_estimate=0.0,
        )
    search_is = float(r.is_num or 0) / denom
    top_is = float(r.top_num or 0) / denom
    abs_top_is = float(r.abs_top_num or 0) / denom
    # Without explicit lost-IS columns on CampaignPerformance we approximate:
    # lost-IS (total) = 1 - search_is; we show it un-split since we cannot
    # distinguish budget vs. rank here. Front-end labels accordingly.
    lost_is = max(0.0, 1.0 - search_is)
    return ImpressionShareGauge(
        search_impression_share=search_is * 100.0,
        search_top_impression_share=top_is * 100.0,
        search_absolute_top_impression_share=abs_top_is * 100.0,
        lost_is_budget_estimate=lost_is * 50.0,  # split 50/50 as a placeholder
        lost_is_rank_estimate=lost_is * 50.0,
    )


@router.get("/optimization-score")
async def get_optimization_score(
    customer_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Spend-weighted optimization score across active campaigns.

    Single query: campaigns LEFT JOIN their last-30-days spend, then a
    weighted average computed in Python from a small result set. Replaces
    a previous N+1 that ran one COALESCE(SUM(cost_micros)) query per
    campaign — measured at ~6 s on the largest org (124 campaigns), now
    around 1 s.
    """
    end = datetime.now()
    start = end - timedelta(days=30)

    # Epic 12 Phase A — facility scope (both the spend subquery and the
    # campaign query must be scoped, or a facility user sees org-wide scores).
    facility_customer_ids, override_campaigns = _facility_customer_scope(
        db, tenant.org_id, fctx.facility_id, resolver=resolver
    )

    spend_q = (
        db.query(
            CampaignPerformance.campaign_id.label("campaign_id"),
            func.coalesce(func.sum(CampaignPerformance.cost_micros), 0).label("cost_micros"),
        )
        .filter(
            CampaignPerformance.organization_id == tenant.org_id,
            CampaignPerformance.date >= start,
            CampaignPerformance.date <= end,
        )
        .group_by(CampaignPerformance.campaign_id)
    )
    spend_q = _apply_facility_scope(spend_q, CampaignPerformance, facility_customer_ids, override_campaigns)
    spend_subq = spend_q.subquery()
    q = (
        db.query(
            GoogleAdsCampaign.optimization_score,
            func.coalesce(spend_subq.c.cost_micros, 0).label("cost_micros"),
        )
        .outerjoin(spend_subq, spend_subq.c.campaign_id == GoogleAdsCampaign.campaign_id)
        .filter(
            GoogleAdsCampaign.organization_id == tenant.org_id,
            GoogleAdsCampaign.optimization_score.isnot(None),
        )
    )
    q = _apply_facility_scope(q, GoogleAdsCampaign, facility_customer_ids, override_campaigns)
    if customer_id is not None:
        q = q.filter(GoogleAdsCampaign.customer_id == customer_id)
    rows = q.all()
    if not rows:
        return {"optimization_score": 0.0, "campaign_count": 0}

    numerator = 0.0
    denom = 0.0
    for r in rows:
        spend = micros_to_dollars(r.cost_micros)
        score = float(r.optimization_score or 0)
        numerator += score * spend
        denom += spend
    weighted = numerator / denom if denom else 0.0
    return {
        "optimization_score": weighted * 100.0,  # stored as 0-1 fraction
        "campaign_count": len(rows),
    }


@router.get("/top-campaigns", response_model=List[CampaignRow])
async def get_top_campaigns(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    limit: int = Query(5),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    facility_customer_ids, override_campaigns = _facility_customer_scope(
        db, tenant.org_id, fctx.facility_id, resolver=resolver
    )
    return _campaigns_table(
        db, tenant, days, start_date, end_date, customer_id, None, limit, sort="spend",
        facility_customer_ids=facility_customer_ids, override_campaigns=override_campaigns,
    )


# =============================================================================
# Campaigns / Ad Groups / Ads
# =============================================================================

def _campaigns_table(
    db: Session,
    tenant: TenantContext,
    days: Optional[int],
    start_date: Optional[str],
    end_date: Optional[str],
    customer_id: Optional[int],
    campaign_id: Optional[int],
    limit: Optional[int],
    sort: str = "spend",
    facility_customer_ids: Optional[List[int]] = None,
    override_campaigns: Optional[List[str]] = None,
) -> List[CampaignRow]:
    start, end = resolve_date_range(days, start_date, end_date)
    range_days = max(1, (end - start).days)

    perf = (
        db.query(
            CampaignPerformance.campaign_id.label("campaign_id"),
            CampaignPerformance.campaign_name.label("campaign_name"),
            CampaignPerformance.campaign_status.label("status"),
            CampaignPerformance.campaign_type.label("channel_type"),
            CampaignPerformance.bidding_strategy_type.label("bidding_strategy"),
            CampaignPerformance.campaign_budget_amount.label("budget_amount"),
            CampaignPerformance.campaign_budget_type.label("budget_type"),
            CampaignPerformance.optimization_score.label("optimization_score"),
            func.coalesce(func.sum(CampaignPerformance.cost_micros), 0).label("cost_micros"),
            func.coalesce(func.sum(CampaignPerformance.clicks), 0).label("clicks"),
            func.coalesce(func.sum(CampaignPerformance.impressions), 0).label("impressions"),
            func.coalesce(func.sum(CampaignPerformance.conversions), 0).label("conversions"),
            func.coalesce(func.sum(CampaignPerformance.conversion_value), 0).label("conversion_value"),
        )
        .filter(
            CampaignPerformance.organization_id == tenant.org_id,
            CampaignPerformance.date >= start,
            CampaignPerformance.date <= end,
        )
        .group_by(
            CampaignPerformance.campaign_id,
            CampaignPerformance.campaign_name,
            CampaignPerformance.campaign_status,
            CampaignPerformance.campaign_type,
            CampaignPerformance.bidding_strategy_type,
            CampaignPerformance.campaign_budget_amount,
            CampaignPerformance.campaign_budget_type,
            CampaignPerformance.optimization_score,
        )
    )
    if customer_id is not None:
        perf = perf.filter(CampaignPerformance.customer_id == customer_id)
    if campaign_id is not None:
        perf = perf.filter(CampaignPerformance.campaign_id == campaign_id)
    # Epic 12 — restrict to the current facility's customer/campaign scope.
    perf = _apply_facility_scope(
        perf, CampaignPerformance, facility_customer_ids, override_campaigns or []
    )

    # target_roas lives on GoogleAdsCampaign
    target_roas_map = {
        c.campaign_id: c.target_roas
        for c in db.query(GoogleAdsCampaign.campaign_id, GoogleAdsCampaign.target_roas)
        .filter(GoogleAdsCampaign.organization_id == tenant.org_id)
        .all()
    }

    rows = perf.all()
    if sort == "spend":
        rows.sort(key=lambda r: r.cost_micros or 0, reverse=True)
    if limit is not None:
        rows = rows[:limit]

    result: List[CampaignRow] = []
    for r in rows:
        spend = micros_to_dollars(r.cost_micros)
        clicks = int(r.clicks or 0)
        impressions = int(r.impressions or 0)
        conv = float(r.conversions or 0)
        conv_val = float(r.conversion_value or 0)
        budget = float(r.budget_amount or 0)
        # Budget is daily in dollars (cents stored as int). Expected spend over the range.
        expected_spend = budget * range_days if budget else 0.0
        pacing_pct = (spend / expected_spend * 100.0) if expected_spend else 0.0
        is_shared = (r.budget_type or "").upper() == "SHARED"
        result.append(
            CampaignRow(
                campaign_id=str(r.campaign_id),
                campaign_name=r.campaign_name or f"Campaign {r.campaign_id}",
                status=r.status,
                channel_type=r.channel_type,
                bidding_strategy=r.bidding_strategy,
                budget_amount=budget,
                target_roas=target_roas_map.get(r.campaign_id),
                spend=spend,
                clicks=clicks,
                impressions=impressions,
                conversions=conv,
                cost_per_conversion=(spend / conv) if conv else 0.0,
                roas=(conv_val / spend) if spend else 0.0,
                ctr=(clicks / impressions * 100.0) if impressions else 0.0,
                cpc=(spend / clicks) if clicks else 0.0,
                optimization_score=float(r.optimization_score) if r.optimization_score is not None else None,
                pacing_pct=pacing_pct,
                is_shared_budget=is_shared,
            )
        )
    return result


@router.get("/campaigns-table", response_model=List[CampaignRow])
async def get_campaigns_table(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    campaign_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    facility_customer_ids, override_campaigns = _facility_customer_scope(
        db, tenant.org_id, fctx.facility_id, resolver=resolver
    )
    return _campaigns_table(
        db, tenant, days, start_date, end_date, customer_id, campaign_id, None,
        facility_customer_ids=facility_customer_ids, override_campaigns=override_campaigns,
    )


@router.get("/ad-groups", response_model=List[AdGroupRow])
async def get_ad_groups(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    campaign_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    start, end = resolve_date_range(days, start_date, end_date)
    facility_customer_ids, override_campaigns = _facility_customer_scope(
        db, tenant.org_id, fctx.facility_id, resolver=resolver
    )
    q = (
        db.query(
            AdGroupPerformance.ad_group_id,
            AdGroupPerformance.ad_group_name,
            AdGroupPerformance.campaign_id,
            AdGroupPerformance.campaign_name,
            AdGroupPerformance.ad_group_status,
            func.coalesce(func.sum(AdGroupPerformance.cost_micros), 0).label("cost_micros"),
            func.coalesce(func.sum(AdGroupPerformance.clicks), 0).label("clicks"),
            func.coalesce(func.sum(AdGroupPerformance.impressions), 0).label("impressions"),
            func.coalesce(func.sum(AdGroupPerformance.conversions), 0).label("conversions"),
        )
        .filter(
            AdGroupPerformance.organization_id == tenant.org_id,
            AdGroupPerformance.date >= start,
            AdGroupPerformance.date <= end,
        )
        .group_by(
            AdGroupPerformance.ad_group_id,
            AdGroupPerformance.ad_group_name,
            AdGroupPerformance.campaign_id,
            AdGroupPerformance.campaign_name,
            AdGroupPerformance.ad_group_status,
        )
        .order_by(desc("cost_micros"))
    )
    if customer_id is not None:
        q = q.filter(AdGroupPerformance.customer_id == customer_id)
    if campaign_id is not None:
        q = q.filter(AdGroupPerformance.campaign_id == campaign_id)
    q = _apply_facility_scope(q, AdGroupPerformance, facility_customer_ids, override_campaigns)

    result = []
    for r in q.all():
        spend = micros_to_dollars(r.cost_micros)
        clicks = int(r.clicks or 0)
        impressions = int(r.impressions or 0)
        conv = float(r.conversions or 0)
        result.append(
            AdGroupRow(
                ad_group_id=str(r.ad_group_id),
                ad_group_name=r.ad_group_name or f"Ad Group {r.ad_group_id}",
                campaign_id=str(r.campaign_id),
                campaign_name=r.campaign_name or "",
                status=r.ad_group_status,
                spend=spend,
                clicks=clicks,
                impressions=impressions,
                conversions=conv,
                cost_per_conversion=(spend / conv) if conv else 0.0,
                ctr=(clicks / impressions * 100.0) if impressions else 0.0,
            )
        )
    return result


@router.get("/ads", response_model=List[AdRow])
async def get_ads(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    campaign_id: Optional[int] = Query(None),
    ad_group_id: Optional[int] = Query(None),
    limit: int = Query(100),
    problem_only: bool = Query(False, description="Only return ads with >$X spend and 0 conversions"),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    start, end = resolve_date_range(days, start_date, end_date)
    facility_customer_ids, override_campaigns = _facility_customer_scope(
        db, tenant.org_id, fctx.facility_id, resolver=resolver
    )
    q = (
        db.query(
            AdsPerformance.ad_id,
            AdsPerformance.ad_type,
            AdsPerformance.ad_status,
            AdsPerformance.ad_strength,
            AdsPerformance.campaign_id,
            AdsPerformance.campaign_name,
            AdsPerformance.ad_group_id,
            AdsPerformance.ad_group_name,
            AdsPerformance.text_ad_headline,
            AdsPerformance.text_ad_description_1,
            AdsPerformance.text_ad_description_2,
            AdsPerformance.device,
            func.coalesce(func.sum(AdsPerformance.cost_micros), 0).label("cost_micros"),
            func.coalesce(func.sum(AdsPerformance.clicks), 0).label("clicks"),
            func.coalesce(func.sum(AdsPerformance.impressions), 0).label("impressions"),
            func.coalesce(func.sum(AdsPerformance.conversions), 0).label("conversions"),
        )
        .filter(
            AdsPerformance.organization_id == tenant.org_id,
            AdsPerformance.date >= start,
            AdsPerformance.date <= end,
        )
        .group_by(
            AdsPerformance.ad_id,
            AdsPerformance.ad_type,
            AdsPerformance.ad_status,
            AdsPerformance.ad_strength,
            AdsPerformance.campaign_id,
            AdsPerformance.campaign_name,
            AdsPerformance.ad_group_id,
            AdsPerformance.ad_group_name,
            AdsPerformance.text_ad_headline,
            AdsPerformance.text_ad_description_1,
            AdsPerformance.text_ad_description_2,
            AdsPerformance.device,
        )
    )
    # Filters before order_by/limit (SQLAlchemy 2.x rule).
    q = _apply_optional_filters(
        q, AdsPerformance,
        customer_id=customer_id,
        campaign_id=campaign_id,
        ad_group_id=ad_group_id,
    )
    q = _apply_facility_scope(q, AdsPerformance, facility_customer_ids, override_campaigns)
    q = q.order_by(desc("cost_micros")).limit(limit)

    result = []
    for r in q.all():
        spend = micros_to_dollars(r.cost_micros)
        conv = float(r.conversions or 0)
        if problem_only and not (spend > 50 and conv == 0):
            continue
        clicks = int(r.clicks or 0)
        impressions = int(r.impressions or 0)
        result.append(
            AdRow(
                ad_id=str(r.ad_id),
                ad_type=r.ad_type,
                ad_status=r.ad_status,
                ad_strength=r.ad_strength,
                campaign_id=str(r.campaign_id) if r.campaign_id is not None else None,
                campaign_name=r.campaign_name,
                ad_group_id=str(r.ad_group_id) if r.ad_group_id is not None else None,
                ad_group_name=r.ad_group_name,
                headline=r.text_ad_headline,
                description_1=r.text_ad_description_1,
                description_2=r.text_ad_description_2,
                spend=spend,
                clicks=clicks,
                impressions=impressions,
                conversions=conv,
                cost_per_conversion=(spend / conv) if conv else 0.0,
                ctr=(clicks / impressions * 100.0) if impressions else 0.0,
                device=r.device,
            )
        )
    return result


@router.get("/ads/{ad_id}/detail", response_model=AdDetailResponse)
async def get_ad_detail(
    ad_id: int,
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Single ad: creative metadata + windowed aggregates + per-device breakdown."""
    start, end = resolve_date_range(days, start_date, end_date)
    facility_customer_ids, override_campaigns = _facility_customer_scope(
        db, tenant.org_id, fctx.facility_id, resolver=resolver
    )

    # Identity (latest known creative + hierarchy for this ad_id). Ads rarely
    # change creative; we take the most recent row as source-of-truth.
    identity = (
        db.query(AdsPerformance)
        .filter(
            AdsPerformance.organization_id == tenant.org_id,
            AdsPerformance.ad_id == ad_id,
        )
        .order_by(desc(AdsPerformance.date))
        .first()
    )
    if identity is None:
        raise HTTPException(status_code=404, detail="Ad not found")
    if customer_id is not None and identity.customer_id != customer_id:
        raise HTTPException(status_code=404, detail="Ad not found")
    # Epic 12 — a facility-scoped request must not read another facility's ad.
    # Reject when the ad's customer isn't in the facility's account set (unless
    # an override campaign routes it here).
    if facility_customer_ids is not None:
        _ok = identity.customer_id in facility_customer_ids or (
            override_campaigns and str(identity.campaign_id) in override_campaigns
        )
        if not _ok:
            raise HTTPException(status_code=404, detail="Ad not found")

    # Windowed aggregate metrics
    agg_q = db.query(
        func.coalesce(func.sum(AdsPerformance.cost_micros), 0).label("cost_micros"),
        func.coalesce(func.sum(AdsPerformance.clicks), 0).label("clicks"),
        func.coalesce(func.sum(AdsPerformance.impressions), 0).label("impressions"),
        func.coalesce(func.sum(AdsPerformance.conversions), 0).label("conversions"),
        func.coalesce(func.sum(AdsPerformance.conversion_value), 0).label("conversion_value"),
    ).filter(
        AdsPerformance.organization_id == tenant.org_id,
        AdsPerformance.ad_id == ad_id,
        AdsPerformance.date >= start,
        AdsPerformance.date <= end,
    )
    agg_q = _apply_optional_filters(agg_q, AdsPerformance, customer_id=customer_id)
    agg = agg_q.one()

    spend = micros_to_dollars(agg.cost_micros)
    clicks = int(agg.clicks or 0)
    impressions = int(agg.impressions or 0)
    conv = float(agg.conversions or 0)
    conv_val = float(agg.conversion_value or 0)

    # Per-device breakdown
    dev_q = (
        db.query(
            AdsPerformance.device,
            func.coalesce(func.sum(AdsPerformance.cost_micros), 0).label("cost_micros"),
            func.coalesce(func.sum(AdsPerformance.clicks), 0).label("clicks"),
            func.coalesce(func.sum(AdsPerformance.impressions), 0).label("impressions"),
            func.coalesce(func.sum(AdsPerformance.conversions), 0).label("conversions"),
        )
        .filter(
            AdsPerformance.organization_id == tenant.org_id,
            AdsPerformance.ad_id == ad_id,
            AdsPerformance.date >= start,
            AdsPerformance.date <= end,
        )
        .group_by(AdsPerformance.device)
        .order_by(desc("cost_micros"))
    )
    dev_q = _apply_optional_filters(dev_q, AdsPerformance, customer_id=customer_id)
    devices = [
        AdDeviceRow(
            device=r.device,
            spend=micros_to_dollars(r.cost_micros),
            clicks=int(r.clicks or 0),
            impressions=int(r.impressions or 0),
            conversions=float(r.conversions or 0),
        )
        for r in dev_q.all()
    ]

    return AdDetailResponse(
        ad_id=str(identity.ad_id),
        ad_type=identity.ad_type,
        ad_status=identity.ad_status,
        ad_strength=identity.ad_strength,
        campaign_id=str(identity.campaign_id),
        campaign_name=identity.campaign_name,
        ad_group_id=str(identity.ad_group_id),
        ad_group_name=identity.ad_group_name,
        headline=identity.text_ad_headline,
        description_1=identity.text_ad_description_1,
        description_2=identity.text_ad_description_2,
        spend=spend,
        clicks=clicks,
        impressions=impressions,
        conversions=conv,
        conversion_value=conv_val,
        ctr=(clicks / impressions * 100.0) if impressions else 0.0,
        cpc=(spend / clicks) if clicks else 0.0,
        cost_per_conversion=(spend / conv) if conv else 0.0,
        roas=(conv_val / spend) if spend else 0.0,
        devices=devices,
    )


@router.get("/ad-strength-distribution", response_model=List[AdStrengthBucket])
async def get_ad_strength_distribution(
    customer_id: Optional[int] = Query(None),
    campaign_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    facility_customer_ids, override_campaigns = _facility_customer_scope(
        db, tenant.org_id, fctx.facility_id, resolver=resolver
    )
    q = (
        db.query(
            AdsPerformance.ad_strength,
            func.count(func.distinct(AdsPerformance.ad_id)).label("ad_count"),
        )
        .filter(
            AdsPerformance.organization_id == tenant.org_id,
            AdsPerformance.ad_strength.isnot(None),
        )
        .group_by(AdsPerformance.ad_strength)
    )
    if customer_id is not None:
        q = q.filter(AdsPerformance.customer_id == customer_id)
    if campaign_id is not None:
        q = q.filter(AdsPerformance.campaign_id == campaign_id)
    q = _apply_facility_scope(q, AdsPerformance, facility_customer_ids, override_campaigns)
    return [
        AdStrengthBucket(ad_strength=r.ad_strength or "UNKNOWN", ad_count=int(r.ad_count or 0))
        for r in q.all()
    ]


# =============================================================================
# Keywords + Search Terms
# =============================================================================

@router.get("/keywords", response_model=List[KeywordRow])
async def get_keywords(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    campaign_id: Optional[int] = Query(None),
    ad_group_id: Optional[int] = Query(None),
    limit: int = Query(200),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    start, end = resolve_date_range(days, start_date, end_date)
    q = (
        db.query(
            KeywordPerformance.keyword_text,
            KeywordPerformance.match_type,
            KeywordPerformance.campaign_name,
            KeywordPerformance.ad_group_name,
            func.max(KeywordPerformance.quality_score).label("quality_score"),
            func.coalesce(func.sum(KeywordPerformance.cost_micros), 0).label("cost_micros"),
            func.coalesce(func.sum(KeywordPerformance.clicks), 0).label("clicks"),
            func.coalesce(func.sum(KeywordPerformance.impressions), 0).label("impressions"),
            func.coalesce(func.sum(KeywordPerformance.conversions), 0).label("conversions"),
        )
        .filter(
            KeywordPerformance.organization_id == tenant.org_id,
            KeywordPerformance.date >= start,
            KeywordPerformance.date <= end,
        )
        .group_by(
            KeywordPerformance.keyword_text,
            KeywordPerformance.match_type,
            KeywordPerformance.campaign_name,
            KeywordPerformance.ad_group_name,
        )
    )
    # Filters before order_by/limit (SQLAlchemy 2.x rule).
    if customer_id is not None:
        q = q.filter(KeywordPerformance.customer_id == str(customer_id))
    q = _apply_optional_filters(
        q, KeywordPerformance,
        campaign_id=campaign_id,
        ad_group_id=ad_group_id,
    )
    # Epic 12 — KeywordPerformance.customer_id is String; use the keyword-aware
    # derive helper (the int-coercing _apply_facility_scope would zero-match).
    q = derive_keyword_perf_facility(q, fctx.facility_id, resolver)
    q = q.order_by(desc("cost_micros")).limit(limit)

    out: List[KeywordRow] = []
    for r in q.all():
        spend = micros_to_dollars(r.cost_micros)
        clicks = int(r.clicks or 0)
        impressions = int(r.impressions or 0)
        conv = float(r.conversions or 0)
        out.append(
            KeywordRow(
                keyword_text=r.keyword_text or "",
                match_type=r.match_type,
                campaign_name=r.campaign_name,
                ad_group_name=r.ad_group_name,
                quality_score=int(r.quality_score) if r.quality_score is not None else None,
                clicks=clicks,
                impressions=impressions,
                cost=spend,
                conversions=conv,
                cost_per_conversion=(spend / conv) if conv else 0.0,
                ctr=(clicks / impressions * 100.0) if impressions else 0.0,
                cpc=(spend / clicks) if clicks else 0.0,
            )
        )
    return out


@router.get("/quality-score-distribution", response_model=List[QualityScoreBucket])
async def get_quality_score_distribution(
    customer_id: Optional[int] = Query(None),
    campaign_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    q = (
        db.query(
            KeywordPerformance.quality_score,
            func.count(func.distinct(KeywordPerformance.keyword_text)).label("kw_count"),
        )
        .filter(
            KeywordPerformance.organization_id == tenant.org_id,
            KeywordPerformance.quality_score.isnot(None),
        )
        .group_by(KeywordPerformance.quality_score)
        .order_by(KeywordPerformance.quality_score)
    )
    if customer_id is not None:
        q = q.filter(KeywordPerformance.customer_id == str(customer_id))
    if campaign_id is not None:
        q = q.filter(KeywordPerformance.campaign_id == campaign_id)
    q = derive_keyword_perf_facility(q, fctx.facility_id, resolver)
    return [
        QualityScoreBucket(quality_score=int(r.quality_score), keyword_count=int(r.kw_count or 0))
        for r in q.all()
    ]


@router.get("/search-terms", response_model=List[SearchTermRow])
async def get_search_terms(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    campaign_id: Optional[int] = Query(None),
    ad_group_id: Optional[int] = Query(None),
    ad_id: Optional[int] = Query(
        None,
        description=(
            "Accepted for uniform drill-scope passthrough but IGNORED — "
            "Google Ads does not attribute search terms to specific ads; "
            "pass ad_group_id to scope search terms to an ad's owning group."
        ),
    ),
    wasted_threshold: float = Query(20.0, description="Min spend in $ to flag 'wasted' (0-conv)"),
    network: str = Query("SEARCH", description="SEARCH | SEARCH_PARTNERS | ALL"),
    limit: int = Query(200),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    if ad_id is not None:
        logger.debug(
            "/search-terms called with ad_id={} — ignored; search terms are "
            "reported at ad_group grain.",
            ad_id,
        )
    start, end = resolve_date_range(days, start_date, end_date)
    q = (
        db.query(
            SearchTermPerformance.search_term,
            SearchTermPerformance.keyword_text,
            SearchTermPerformance.campaign_name,
            SearchTermPerformance.ad_network_type,
            func.coalesce(func.sum(SearchTermPerformance.cost_micros), 0).label("cost_micros"),
            func.coalesce(func.sum(SearchTermPerformance.clicks), 0).label("clicks"),
            func.coalesce(func.sum(SearchTermPerformance.impressions), 0).label("impressions"),
            func.coalesce(func.sum(SearchTermPerformance.conversions), 0).label("conversions"),
        )
        .filter(
            SearchTermPerformance.organization_id == tenant.org_id,
            SearchTermPerformance.date >= start,
            SearchTermPerformance.date <= end,
        )
        .group_by(
            SearchTermPerformance.search_term,
            SearchTermPerformance.keyword_text,
            SearchTermPerformance.campaign_name,
            SearchTermPerformance.ad_network_type,
        )
    )
    # Filters before order_by/limit (SQLAlchemy 2.x rule).
    q = _apply_optional_filters(
        q, SearchTermPerformance,
        customer_id=customer_id,
        campaign_id=campaign_id,
        ad_group_id=ad_group_id,
    )
    # Epic 12 — SearchTermPerformance.customer_id is String; use the dedicated
    # derive helper (int-coercing _apply_facility_scope would zero-match).
    q = derive_search_term_perf_facility(q, fctx.facility_id, resolver)
    if network.upper() != "ALL":
        q = q.filter(SearchTermPerformance.ad_network_type == network.upper())
    q = q.order_by(desc("cost_micros")).limit(limit)

    out: List[SearchTermRow] = []
    for r in q.all():
        spend = micros_to_dollars(r.cost_micros)
        clicks = int(r.clicks or 0)
        impressions = int(r.impressions or 0)
        conv = float(r.conversions or 0)
        out.append(
            SearchTermRow(
                search_term=r.search_term or "",
                matched_keyword=r.keyword_text,
                campaign_name=r.campaign_name,
                impressions=impressions,
                clicks=clicks,
                cost=spend,
                conversions=conv,
                cost_per_conversion=(spend / conv) if conv else 0.0,
                ctr=(clicks / impressions * 100.0) if impressions else 0.0,
                is_wasted=(spend >= wasted_threshold and conv == 0),
                ad_network_type=r.ad_network_type,
            )
        )
    return out


@router.get("/search-terms-converting", response_model=List[SearchTermRow])
async def get_search_terms_converting(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    campaign_id: Optional[int] = Query(None),
    limit: int = Query(50),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """
    Hero widget: top search terms by conversions (Google Ads' own conversion
    tracking). Answers 'which user queries actually convert?'.
    """
    start, end = resolve_date_range(days, start_date, end_date)
    q = (
        db.query(
            SearchTermPerformance.search_term,
            SearchTermPerformance.keyword_text,
            SearchTermPerformance.campaign_name,
            SearchTermPerformance.ad_network_type,
            func.coalesce(func.sum(SearchTermPerformance.cost_micros), 0).label("cost_micros"),
            func.coalesce(func.sum(SearchTermPerformance.clicks), 0).label("clicks"),
            func.coalesce(func.sum(SearchTermPerformance.impressions), 0).label("impressions"),
            func.coalesce(func.sum(SearchTermPerformance.conversions), 0).label("conversions"),
        )
        .filter(
            SearchTermPerformance.organization_id == tenant.org_id,
            SearchTermPerformance.date >= start,
            SearchTermPerformance.date <= end,
        )
        .group_by(
            SearchTermPerformance.search_term,
            SearchTermPerformance.keyword_text,
            SearchTermPerformance.campaign_name,
            SearchTermPerformance.ad_network_type,
        )
        .having(func.sum(SearchTermPerformance.conversions) > 0)
    )
    # Filters before order_by/limit (SQLAlchemy 2.x rule).
    if customer_id is not None:
        q = q.filter(SearchTermPerformance.customer_id == customer_id)
    if campaign_id is not None:
        q = q.filter(SearchTermPerformance.campaign_id == campaign_id)
    q = derive_search_term_perf_facility(q, fctx.facility_id, resolver)
    q = q.order_by(desc(func.sum(SearchTermPerformance.conversions))).limit(limit)

    out: List[SearchTermRow] = []
    for r in q.all():
        spend = micros_to_dollars(r.cost_micros)
        clicks = int(r.clicks or 0)
        impressions = int(r.impressions or 0)
        conv = float(r.conversions or 0)
        out.append(
            SearchTermRow(
                search_term=r.search_term or "",
                matched_keyword=r.keyword_text,
                campaign_name=r.campaign_name,
                impressions=impressions,
                clicks=clicks,
                cost=spend,
                conversions=conv,
                cost_per_conversion=(spend / conv) if conv else 0.0,
                ctr=(clicks / impressions * 100.0) if impressions else 0.0,
                is_wasted=False,
                ad_network_type=r.ad_network_type,
            )
        )
    return out


@router.get("/match-type-performance")
async def get_match_type_performance(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    campaign_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    start, end = resolve_date_range(days, start_date, end_date)
    q = (
        db.query(
            KeywordPerformance.match_type,
            func.coalesce(func.sum(KeywordPerformance.cost_micros), 0).label("cost_micros"),
            func.coalesce(func.sum(KeywordPerformance.clicks), 0).label("clicks"),
            func.coalesce(func.sum(KeywordPerformance.impressions), 0).label("impressions"),
            func.coalesce(func.sum(KeywordPerformance.conversions), 0).label("conversions"),
        )
        .filter(
            KeywordPerformance.organization_id == tenant.org_id,
            KeywordPerformance.date >= start,
            KeywordPerformance.date <= end,
        )
        .group_by(KeywordPerformance.match_type)
    )
    # Epic 12 Phase A — facility scope. KeywordPerformance.customer_id is a
    # String column, so use the type-aware shared helper rather than the
    # int-coercing _apply_facility_scope used for BigInteger tables.
    q = derive_keyword_perf_facility(q, fctx.facility_id, resolver)
    if customer_id is not None:
        q = q.filter(KeywordPerformance.customer_id == str(customer_id))
    if campaign_id is not None:
        q = q.filter(KeywordPerformance.campaign_id == campaign_id)
    out = []
    for r in q.all():
        spend = micros_to_dollars(r.cost_micros)
        conv = float(r.conversions or 0)
        clicks = int(r.clicks or 0)
        impressions = int(r.impressions or 0)
        out.append({
            "match_type": r.match_type or "UNKNOWN",
            "spend": spend,
            "clicks": clicks,
            "impressions": impressions,
            "conversions": conv,
            "cost_per_conversion": (spend / conv) if conv else 0.0,
            "ctr": (clicks / impressions * 100.0) if impressions else 0.0,
        })
    return out


# =============================================================================
# Conversions tab
# =============================================================================

@router.get("/conversion-actions", response_model=List[ConversionActionRow])
async def get_conversion_actions(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    campaign_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    start, end = resolve_date_range(days, start_date, end_date)
    q = (
        db.query(
            ConversionAction.conversion_action_id,
            func.max(ConversionAction.conversion_action_name).label("name"),
            func.max(ConversionAction.conversion_action_category).label("category"),
            func.max(ConversionAction.conversion_action_type).label("action_type"),
            func.bool_or(ConversionAction.primary_for_goal).label("primary_for_goal"),
            func.coalesce(func.sum(ConversionAction.all_conversions), 0).label("all_conversions"),
            func.coalesce(func.sum(ConversionAction.all_conversions_value), 0).label("all_conversions_value"),
        )
        .filter(
            ConversionAction.organization_id == tenant.org_id,
            ConversionAction.date >= start,
            ConversionAction.date <= end,
        )
        .group_by(ConversionAction.conversion_action_id)
        .order_by(desc("all_conversions"))
    )
    if customer_id is not None:
        q = q.filter(ConversionAction.customer_id == customer_id)
    if campaign_id is not None:
        q = q.filter(ConversionAction.campaign_id == campaign_id)
    q = derive_conv_action_facility(q, fctx.facility_id, resolver)

    return [
        ConversionActionRow(
            conversion_action_id=str(r.conversion_action_id),
            conversion_action_name=r.name or "",
            category=r.category,
            action_type=r.action_type,
            primary_for_goal=bool(r.primary_for_goal),
            all_conversions=float(r.all_conversions or 0),
            all_conversions_value=float(r.all_conversions_value or 0),
        )
        for r in q.all()
    ]


@router.get("/conversion-value-by-channel")
async def get_conversion_value_by_channel(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    start, end = resolve_date_range(days, start_date, end_date)
    q = (
        db.query(
            CampaignPerformance.campaign_type,
            func.coalesce(func.sum(CampaignPerformance.cost_micros), 0).label("cost_micros"),
            func.coalesce(func.sum(CampaignPerformance.conversions), 0).label("conversions"),
            func.coalesce(func.sum(CampaignPerformance.conversion_value), 0).label("conversion_value"),
        )
        .filter(
            CampaignPerformance.organization_id == tenant.org_id,
            CampaignPerformance.date >= start,
            CampaignPerformance.date <= end,
        )
        .group_by(CampaignPerformance.campaign_type)
    )
    # Epic 12 Phase A — facility scope.
    facility_customer_ids, override_campaigns = _facility_customer_scope(
        db, tenant.org_id, fctx.facility_id, resolver=resolver
    )
    q = _apply_facility_scope(q, CampaignPerformance, facility_customer_ids, override_campaigns)
    if customer_id is not None:
        q = q.filter(CampaignPerformance.customer_id == customer_id)
    out = []
    for r in q.all():
        spend = micros_to_dollars(r.cost_micros)
        val = float(r.conversion_value or 0)
        out.append({
            "channel_type": r.campaign_type or "UNKNOWN",
            "spend": spend,
            "conversions": float(r.conversions or 0),
            "conversion_value": val,
            "roas": (val / spend) if spend else 0.0,
        })
    return out


@router.get("/lost-budget-estimator")
async def get_lost_budget_estimator(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """
    For each campaign estimate revenue lost to budget constraint:
    (1 - search_impression_share) * avg_cvr * avg_conversion_value * impressions.
    """
    start, end = resolve_date_range(days, start_date, end_date)
    q = (
        db.query(
            CampaignPerformance.campaign_id,
            CampaignPerformance.campaign_name,
            func.avg(CampaignPerformance.search_impression_share).label("avg_is"),
            func.sum(CampaignPerformance.impressions).label("impressions"),
            func.sum(CampaignPerformance.clicks).label("clicks"),
            func.sum(CampaignPerformance.conversions).label("conversions"),
            func.sum(CampaignPerformance.conversion_value).label("conversion_value"),
            func.sum(CampaignPerformance.cost_micros).label("cost_micros"),
        )
        .filter(
            CampaignPerformance.organization_id == tenant.org_id,
            CampaignPerformance.date >= start,
            CampaignPerformance.date <= end,
            CampaignPerformance.search_impression_share.isnot(None),
        )
        .group_by(CampaignPerformance.campaign_id, CampaignPerformance.campaign_name)
    )
    # Epic 12 Phase A — facility scope.
    facility_customer_ids, override_campaigns = _facility_customer_scope(
        db, tenant.org_id, fctx.facility_id, resolver=resolver
    )
    q = _apply_facility_scope(q, CampaignPerformance, facility_customer_ids, override_campaigns)
    if customer_id is not None:
        q = q.filter(CampaignPerformance.customer_id == customer_id)
    out = []
    for r in q.all():
        impressions = float(r.impressions or 0)
        clicks = float(r.clicks or 0)
        conv = float(r.conversions or 0)
        val = float(r.conversion_value or 0)
        avg_is = float(r.avg_is or 0)
        cvr = (conv / clicks) if clicks else 0.0
        avg_val = (val / conv) if conv else 0.0
        lost_is = max(0.0, 1.0 - avg_is)
        # Estimated lost clicks = impressions * lost_is * ctr
        ctr = (clicks / impressions) if impressions else 0.0
        lost_clicks = impressions * lost_is * ctr
        lost_conversions = lost_clicks * cvr
        lost_revenue = lost_conversions * avg_val
        out.append({
            "campaign_id": str(r.campaign_id),
            "campaign_name": r.campaign_name or "",
            "spend": micros_to_dollars(r.cost_micros),
            "current_conversions": conv,
            "current_revenue": val,
            "avg_impression_share": avg_is * 100.0,
            "lost_clicks_estimate": lost_clicks,
            "lost_conversions_estimate": lost_conversions,
            "lost_revenue_estimate": lost_revenue,
        })
    out.sort(key=lambda x: x["lost_revenue_estimate"], reverse=True)
    return out


# =============================================================================
# GA4 (degrades gracefully)
# =============================================================================

def _ga4_unavailable_response():
    return {"ga4_connected": False, "data": []}


@router.get("/ga4/landing-pages")
async def ga4_landing_pages(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    limit: int = Query(50),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    connected, _ = _ga4_connected(db, tenant.org_id)
    if not connected:
        return _ga4_unavailable_response()
    start, end = resolve_date_range(days, start_date, end_date)
    # Epic 12 Phase F — scope to the facility's GA4 properties.
    ga4_sql, ga4_params = _ga4_facility_sql(fctx, resolver, column="lp.property_mapping_id")
    try:
        rows = db.execute(
            text(
                f"""
                SELECT lp.landing_page,
                       SUM(lp.sessions) AS sessions,
                       SUM(lp.active_users) AS active_users,
                       SUM(lp.engaged_sessions) AS engaged_sessions,
                       AVG(lp.bounce_rate) AS bounce_rate,
                       AVG(lp.avg_session_duration) AS avg_session_duration,
                       SUM(lp.conversions) AS conversions
                FROM ga4_landing_pages_extended_daily lp
                WHERE lp.date >= :start AND lp.date <= :end
                  AND lp.organization_id = :org_id
                  {ga4_sql}
                GROUP BY lp.landing_page
                ORDER BY SUM(lp.sessions) DESC
                LIMIT :limit
                """
            ),
            {"start": start, "end": end, "org_id": tenant.org_id, "limit": limit, **ga4_params},
        ).fetchall()
        return {
            "ga4_connected": True,
            "data": [
                {
                    "landing_page": r.landing_page,
                    "sessions": int(r.sessions or 0),
                    "active_users": int(r.active_users or 0),
                    "engaged_sessions": int(r.engaged_sessions or 0),
                    "bounce_rate": float(r.bounce_rate or 0),
                    "avg_session_duration": float(r.avg_session_duration or 0),
                    "conversions": float(r.conversions or 0),
                }
                for r in rows
            ],
        }
    except Exception as e:
        logger.warning(f"GA4 landing-pages query failed: {e}")
        return _ga4_unavailable_response()


@router.get("/ga4/geo-sessions")
async def ga4_geo_sessions(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    connected, _ = _ga4_connected(db, tenant.org_id)
    if not connected:
        return _ga4_unavailable_response()
    start, end = resolve_date_range(days, start_date, end_date)
    ga4_sql, ga4_params = _ga4_facility_sql(fctx, resolver)  # Phase F
    try:
        rows = db.execute(
            text(
                f"""
                SELECT region AS state,
                       SUM(sessions) AS sessions,
                       SUM(conversions) AS conversions
                FROM ga4_geo_daily
                WHERE date >= :start AND date <= :end
                  AND organization_id = :org_id
                  AND country = 'United States'
                  {ga4_sql}
                GROUP BY region
                ORDER BY SUM(sessions) DESC
                """
            ),
            {"start": start, "end": end, "org_id": tenant.org_id, **ga4_params},
        ).fetchall()
        return {
            "ga4_connected": True,
            "data": [
                {
                    "state": r.state,
                    "sessions": int(r.sessions or 0),
                    "conversions": float(r.conversions or 0),
                }
                for r in rows
            ],
        }
    except Exception as e:
        logger.warning(f"GA4 geo-sessions query failed: {e}")
        return _ga4_unavailable_response()


@router.get("/ga4/scroll-depth")
async def ga4_scroll_depth(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    connected, _ = _ga4_connected(db, tenant.org_id)
    if not connected:
        return _ga4_unavailable_response()
    start, end = resolve_date_range(days, start_date, end_date)
    ga4_sql, ga4_params = _ga4_facility_sql(fctx, resolver)  # Phase F
    try:
        rows = db.execute(
            text(
                f"""
                SELECT page_path, percent_scrolled,
                       SUM(event_count) AS events
                FROM ga4_scroll_depth_daily
                WHERE date >= :start AND date <= :end
                  AND organization_id = :org_id
                  {ga4_sql}
                GROUP BY page_path, percent_scrolled
                ORDER BY SUM(event_count) DESC
                LIMIT 200
                """
            ),
            {"start": start, "end": end, "org_id": tenant.org_id, **ga4_params},
        ).fetchall()
        return {
            "ga4_connected": True,
            "data": [
                {
                    "page_path": r.page_path,
                    "percent_scrolled": int(r.percent_scrolled or 0),
                    "event_count": int(r.events or 0),
                }
                for r in rows
            ],
        }
    except Exception as e:
        logger.warning(f"GA4 scroll-depth query failed: {e}")
        return _ga4_unavailable_response()


@router.get("/ga4/hourly")
async def ga4_hourly(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    connected, _ = _ga4_connected(db, tenant.org_id)
    if not connected:
        return _ga4_unavailable_response()
    start, end = resolve_date_range(days, start_date, end_date)
    ga4_sql, ga4_params = _ga4_facility_sql(fctx, resolver)  # Phase F
    try:
        rows = db.execute(
            text(
                f"""
                SELECT hour, day_of_week_name,
                       SUM(sessions) AS sessions,
                       SUM(conversions) AS conversions
                FROM ga4_hourly_patterns_daily
                WHERE date >= :start AND date <= :end
                  AND organization_id = :org_id
                  {ga4_sql}
                GROUP BY hour, day_of_week_name
                ORDER BY hour
                """
            ),
            {"start": start, "end": end, "org_id": tenant.org_id, **ga4_params},
        ).fetchall()
        return {
            "ga4_connected": True,
            "data": [
                {
                    "hour": int(r.hour or 0),
                    "day_of_week": r.day_of_week_name,
                    "sessions": int(r.sessions or 0),
                    "conversions": float(r.conversions or 0),
                }
                for r in rows
            ],
        }
    except Exception as e:
        logger.warning(f"GA4 hourly query failed: {e}")
        return _ga4_unavailable_response()


@router.get("/ga4/site-search")
async def ga4_site_search(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    limit: int = Query(50),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    connected, _ = _ga4_connected(db, tenant.org_id)
    if not connected:
        return _ga4_unavailable_response()
    start, end = resolve_date_range(days, start_date, end_date)
    ga4_sql, ga4_params = _ga4_facility_sql(fctx, resolver)  # Phase F
    try:
        rows = db.execute(
            text(
                f"""
                SELECT search_term,
                       SUM(event_count) AS events,
                       SUM(total_users) AS users
                FROM ga4_site_search_daily
                WHERE date >= :start AND date <= :end
                  AND organization_id = :org_id
                  {ga4_sql}
                GROUP BY search_term
                ORDER BY SUM(event_count) DESC
                LIMIT :limit
                """
            ),
            {"start": start, "end": end, "org_id": tenant.org_id, "limit": limit, **ga4_params},
        ).fetchall()
        return {
            "ga4_connected": True,
            "data": [
                {
                    "search_term": r.search_term,
                    "event_count": int(r.events or 0),
                    "users": int(r.users or 0),
                }
                for r in rows
            ],
        }
    except Exception as e:
        logger.warning(f"GA4 site-search query failed: {e}")
        return _ga4_unavailable_response()


@router.get("/ga4/sessions-vs-clicks")
async def ga4_sessions_vs_clicks(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """
    Tracking-health widget. Compares GA4 sessions (from Google Ads CPC traffic)
    against Google Ads clicks on the same date. Large gaps = tracking problems.
    """
    connected, _ = _ga4_connected(db, tenant.org_id)
    if not connected:
        return _ga4_unavailable_response()
    start, end = resolve_date_range(days, start_date, end_date)
    # Epic 12 Phase F — the GA4 half is now facility-scoped too (via the
    # property→facility mapping), so the match_rate is exact per facility.
    ga4_sql, ga4_params = _ga4_facility_sql(fctx, resolver, column="g.property_mapping_id")
    try:
        rows = db.execute(
            text(
                f"""
                SELECT g.date,
                       SUM(g.sessions) AS ga4_sessions,
                       SUM(g.google_ads_clicks) AS ga4_reported_clicks
                FROM ga4_google_ads_daily g
                WHERE g.date >= :start AND g.date <= :end
                  AND g.organization_id = :org_id
                  {ga4_sql}
                GROUP BY g.date
                ORDER BY g.date
                """
            ),
            {"start": start, "end": end, "org_id": tenant.org_id, **ga4_params},
        ).fetchall()
        ga4_map = {r.date: (int(r.ga4_sessions or 0), int(r.ga4_reported_clicks or 0)) for r in rows}

        cp_q = db.query(
            func.date(CampaignPerformance.date).label("d"),
            func.sum(CampaignPerformance.clicks).label("clicks"),
        ).filter(
            CampaignPerformance.organization_id == tenant.org_id,
            CampaignPerformance.date >= start,
            CampaignPerformance.date <= end,
        ).group_by(func.date(CampaignPerformance.date))
        # Epic 12 Phase A — facility scope on the Google Ads clicks half.
        facility_customer_ids, override_campaigns = _facility_customer_scope(
            db, tenant.org_id, fctx.facility_id, resolver=resolver
        )
        cp_q = _apply_facility_scope(cp_q, CampaignPerformance, facility_customer_ids, override_campaigns)
        if customer_id is not None:
            cp_q = cp_q.filter(CampaignPerformance.customer_id == customer_id)

        out = []
        for cp in cp_q.all():
            ga4_sess, ga4_rep = ga4_map.get(cp.d, (0, 0))
            out.append({
                "date": cp.d.isoformat() if hasattr(cp.d, "isoformat") else str(cp.d),
                "google_ads_clicks": int(cp.clicks or 0),
                "ga4_sessions": ga4_sess,
                "match_rate": (ga4_sess / cp.clicks * 100.0) if cp.clicks else 0.0,
            })
        return {"ga4_connected": True, "data": out}
    except Exception as e:
        logger.warning(f"GA4 sessions-vs-clicks query failed: {e}")
        return _ga4_unavailable_response()


# =============================================================================
# Drill-down endpoints (V2)
# =============================================================================

class DayHourCell(BaseModel):
    day_of_week: str
    device: Optional[str]
    impressions: int
    clicks: int
    cost: float
    conversions: float


@router.get("/day-device-breakdown", response_model=List[DayHourCell])
async def day_device_breakdown(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    campaign_id: Optional[int] = Query(None),
    ad_group_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Day-of-week × device performance breakdown.

    AdGroupPerformance is the lowest-grain table that carries both `device`
    and `day_of_week`. Hour-of-day is not available on Google Ads tables —
    use the GA4 hourly endpoint for that.
    """
    start, end = resolve_date_range(days, start_date, end_date)
    facility_customer_ids, override_campaigns = _facility_customer_scope(
        db, tenant.org_id, fctx.facility_id, resolver=resolver
    )
    q = (
        db.query(
            AdGroupPerformance.day_of_week,
            AdGroupPerformance.device,
            func.coalesce(func.sum(AdGroupPerformance.impressions), 0).label("impressions"),
            func.coalesce(func.sum(AdGroupPerformance.clicks), 0).label("clicks"),
            func.coalesce(func.sum(AdGroupPerformance.cost_micros), 0).label("cost_micros"),
            func.coalesce(func.sum(AdGroupPerformance.conversions), 0).label("conversions"),
        )
        .filter(
            AdGroupPerformance.organization_id == tenant.org_id,
            AdGroupPerformance.date >= start,
            AdGroupPerformance.date <= end,
        )
        .group_by(AdGroupPerformance.day_of_week, AdGroupPerformance.device)
    )
    q = _apply_optional_filters(
        q, AdGroupPerformance,
        customer_id=customer_id,
        campaign_id=campaign_id,
        ad_group_id=ad_group_id,
    )
    q = _apply_facility_scope(q, AdGroupPerformance, facility_customer_ids, override_campaigns)
    return [
        DayHourCell(
            day_of_week=r.day_of_week or "UNKNOWN",
            device=r.device,
            impressions=int(r.impressions or 0),
            clicks=int(r.clicks or 0),
            cost=micros_to_dollars(r.cost_micros),
            conversions=float(r.conversions or 0),
        )
        for r in q.all()
    ]


class QualityScoreTrendPoint(BaseModel):
    date: str
    avg_quality_score: float
    keyword_count: int


@router.get("/keywords/quality-score-trend", response_model=List[QualityScoreTrendPoint])
async def keyword_quality_score_trend(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    campaign_id: Optional[int] = Query(None),
    ad_group_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Average keyword quality score over time. Useful for spotting drift."""
    start, end = resolve_date_range(days, start_date, end_date)
    q = (
        db.query(
            func.date(KeywordPerformance.date).label("d"),
            func.avg(KeywordPerformance.quality_score).label("avg_qs"),
            func.count(func.distinct(KeywordPerformance.keyword_text)).label("kw_count"),
        )
        .filter(
            KeywordPerformance.organization_id == tenant.org_id,
            KeywordPerformance.date >= start,
            KeywordPerformance.date <= end,
            KeywordPerformance.quality_score.isnot(None),
        )
        .group_by(func.date(KeywordPerformance.date))
        .order_by(func.date(KeywordPerformance.date))
    )
    if customer_id is not None:
        q = q.filter(KeywordPerformance.customer_id == str(customer_id))
    if campaign_id is not None:
        q = q.filter(KeywordPerformance.campaign_id == campaign_id)
    if ad_group_id is not None:
        q = q.filter(KeywordPerformance.ad_group_id == ad_group_id)
    q = derive_keyword_perf_facility(q, fctx.facility_id, resolver)
    return [
        QualityScoreTrendPoint(
            date=r.d.isoformat() if hasattr(r.d, "isoformat") else str(r.d),
            avg_quality_score=float(r.avg_qs or 0),
            keyword_count=int(r.kw_count or 0),
        )
        for r in q.all()
    ]


class KeywordRecommendation(BaseModel):
    id: int
    search_term: str
    campaign_id: str
    campaign_name: str
    opportunity_score: float
    confidence: float
    conversions: int
    cost: float
    ctr: float
    cpa: float
    volume: int
    recommended_match_type: Optional[str]
    estimated_monthly_impact: float
    status: str
    created_at: datetime


class NegativeKeywordRecommendation(BaseModel):
    id: int
    search_term: str
    campaign_id: str
    campaign_name: str
    risk_score: float
    confidence: float
    clicks: int
    cost: float
    conversions: int
    reason: Optional[str]
    recommended_match_type: Optional[str]
    estimated_monthly_savings: float
    status: str
    created_at: datetime


@router.get("/search-term-recommendations", response_model=List[KeywordRecommendation])
async def search_term_recommendations(
    campaign_id: Optional[int] = Query(None),
    status: str = Query("pending"),
    limit: int = Query(50),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Search terms that should be promoted to keywords. Sorted by opportunity score."""
    q = db.query(SearchTermKeywordRecommendation).filter(
        SearchTermKeywordRecommendation.organization_id == tenant.org_id,
        SearchTermKeywordRecommendation.status == status,
    )
    if campaign_id is not None:
        q = q.filter(SearchTermKeywordRecommendation.campaign_id == campaign_id)
    # Epic 12 — this table has campaign_id but no customer_id, so scope by the
    # facility's campaign id set.
    _fac_campaigns = _facility_campaign_ids(db, tenant.org_id, fctx.facility_id, resolver)
    if _fac_campaigns is not None:
        q = q.filter(SearchTermKeywordRecommendation.campaign_id.in_(_fac_campaigns or [-1]))
    q = q.order_by(desc(SearchTermKeywordRecommendation.opportunity_score)).limit(limit)
    return [
        KeywordRecommendation(
            id=r.id,
            search_term=r.search_term,
            campaign_id=str(r.campaign_id),
            campaign_name=r.campaign_name,
            opportunity_score=float(r.opportunity_score),
            confidence=float(r.confidence),
            conversions=int(r.conversions or 0),
            cost=float(r.cost or 0),
            ctr=float(r.ctr or 0),
            cpa=float(r.cpa or 0),
            volume=int(r.volume or 0),
            recommended_match_type=r.recommended_match_type,
            estimated_monthly_impact=float(r.estimated_monthly_impact or 0),
            status=r.status,
            created_at=r.created_at,
        )
        for r in q.all()
    ]


@router.get(
    "/search-term-recommendations/negatives",
    response_model=List[NegativeKeywordRecommendation],
)
async def search_term_negative_recommendations(
    campaign_id: Optional[int] = Query(None),
    status: str = Query("pending"),
    limit: int = Query(50),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Search terms that should become negative keywords. Sorted by risk score."""
    q = db.query(SearchTermNegativeKeywordRecommendation).filter(
        SearchTermNegativeKeywordRecommendation.organization_id == tenant.org_id,
        SearchTermNegativeKeywordRecommendation.status == status,
    )
    if campaign_id is not None:
        q = q.filter(SearchTermNegativeKeywordRecommendation.campaign_id == campaign_id)
    _fac_campaigns = _facility_campaign_ids(db, tenant.org_id, fctx.facility_id, resolver)
    if _fac_campaigns is not None:
        q = q.filter(SearchTermNegativeKeywordRecommendation.campaign_id.in_(_fac_campaigns or [-1]))
    q = q.order_by(desc(SearchTermNegativeKeywordRecommendation.risk_score)).limit(limit)
    return [
        NegativeKeywordRecommendation(
            id=r.id,
            search_term=r.search_term,
            campaign_id=str(r.campaign_id),
            campaign_name=r.campaign_name,
            risk_score=float(r.risk_score),
            confidence=float(r.confidence),
            clicks=int(r.clicks or 0),
            cost=float(r.cost or 0),
            conversions=int(r.conversions or 0),
            reason=r.reason,
            recommended_match_type=r.recommended_match_type,
            estimated_monthly_savings=float(r.estimated_monthly_savings or 0),
            status=r.status,
            created_at=r.created_at,
        )
        for r in q.all()
    ]


# =============================================================================
# Search-term recommendation lifecycle — dismiss + restore
# =============================================================================
# These power the panel's per-row action buttons in
# KeywordRecommendationsPanel.tsx. Both endpoints are idempotent: dismissing
# an already-archived rec or restoring an already-pending rec is a no-op 200.
# Tenant scope is `organization_id == tenant.org_id` — a 404 is returned (not
# 403) when a rec belongs to another org so cross-org IDs don't leak existence.


def _patch_keyword_rec_status(
    db: Session, tenant: TenantContext, rec_id: int, new_status: str,
    facility_campaign_ids: Optional[List[int]] = None,
) -> SearchTermKeywordRecommendation:
    row = (
        db.query(SearchTermKeywordRecommendation)
        .filter(
            SearchTermKeywordRecommendation.id == rec_id,
            SearchTermKeywordRecommendation.organization_id == tenant.org_id,
        )
        .one_or_none()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    # Epic 12 — a facility-scoped user may only mutate recs for their own
    # campaigns. None = all-facilities (no restriction). 404 (not 403) so the
    # response doesn't reveal the rec exists under another facility.
    if facility_campaign_ids is not None and row.campaign_id not in facility_campaign_ids:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    if row.status != new_status:
        row.status = new_status
        db.commit()
        db.refresh(row)
    return row


def _patch_negative_rec_status(
    db: Session, tenant: TenantContext, rec_id: int, new_status: str,
    facility_campaign_ids: Optional[List[int]] = None,
) -> SearchTermNegativeKeywordRecommendation:
    row = (
        db.query(SearchTermNegativeKeywordRecommendation)
        .filter(
            SearchTermNegativeKeywordRecommendation.id == rec_id,
            SearchTermNegativeKeywordRecommendation.organization_id == tenant.org_id,
        )
        .one_or_none()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    if facility_campaign_ids is not None and row.campaign_id not in facility_campaign_ids:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    if row.status != new_status:
        row.status = new_status
        db.commit()
        db.refresh(row)
    return row


def _serialize_keyword_rec(r: SearchTermKeywordRecommendation) -> KeywordRecommendation:
    return KeywordRecommendation(
        id=r.id,
        search_term=r.search_term,
        campaign_id=str(r.campaign_id),
        campaign_name=r.campaign_name,
        opportunity_score=float(r.opportunity_score),
        confidence=float(r.confidence),
        conversions=int(r.conversions or 0),
        cost=float(r.cost or 0),
        ctr=float(r.ctr or 0),
        cpa=float(r.cpa or 0),
        volume=int(r.volume or 0),
        recommended_match_type=r.recommended_match_type,
        estimated_monthly_impact=float(r.estimated_monthly_impact or 0),
        status=r.status,
        created_at=r.created_at,
    )


def _serialize_negative_rec(
    r: SearchTermNegativeKeywordRecommendation,
) -> NegativeKeywordRecommendation:
    return NegativeKeywordRecommendation(
        id=r.id,
        search_term=r.search_term,
        campaign_id=str(r.campaign_id),
        campaign_name=r.campaign_name,
        risk_score=float(r.risk_score),
        confidence=float(r.confidence),
        clicks=int(r.clicks or 0),
        cost=float(r.cost or 0),
        conversions=int(r.conversions or 0),
        reason=r.reason,
        recommended_match_type=r.recommended_match_type,
        estimated_monthly_savings=float(r.estimated_monthly_savings or 0),
        status=r.status,
        created_at=r.created_at,
    )


@router.patch(
    "/search-term-recommendations/{rec_id}/dismiss",
    response_model=KeywordRecommendation,
)
async def dismiss_keyword_recommendation(
    rec_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Archive a keyword (positive) recommendation. Idempotent."""
    fac = _facility_campaign_ids(db, tenant.org_id, fctx.facility_id, resolver)
    row = _patch_keyword_rec_status(db, tenant, rec_id, "archived", facility_campaign_ids=fac)
    return _serialize_keyword_rec(row)


@router.patch(
    "/search-term-recommendations/{rec_id}/restore",
    response_model=KeywordRecommendation,
)
async def restore_keyword_recommendation(
    rec_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Move a previously-dismissed keyword rec back to `pending`. Idempotent."""
    fac = _facility_campaign_ids(db, tenant.org_id, fctx.facility_id, resolver)
    row = _patch_keyword_rec_status(db, tenant, rec_id, "pending", facility_campaign_ids=fac)
    return _serialize_keyword_rec(row)


@router.patch(
    "/search-term-recommendations/negatives/{rec_id}/dismiss",
    response_model=NegativeKeywordRecommendation,
)
async def dismiss_negative_recommendation(
    rec_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Archive a negative-keyword recommendation. Idempotent."""
    fac = _facility_campaign_ids(db, tenant.org_id, fctx.facility_id, resolver)
    row = _patch_negative_rec_status(db, tenant, rec_id, "archived", facility_campaign_ids=fac)
    return _serialize_negative_rec(row)


@router.patch(
    "/search-term-recommendations/negatives/{rec_id}/restore",
    response_model=NegativeKeywordRecommendation,
)
async def restore_negative_recommendation(
    rec_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Move a previously-dismissed negative rec back to `pending`. Idempotent."""
    fac = _facility_campaign_ids(db, tenant.org_id, fctx.facility_id, resolver)
    row = _patch_negative_rec_status(db, tenant, rec_id, "pending", facility_campaign_ids=fac)
    return _serialize_negative_rec(row)


# =============================================================================
# Drill detail endpoints (Phase 2 — keyword/search-term/conv-action/landing-page)
# =============================================================================

class TriggeringSearchTermRow(BaseModel):
    search_term: str
    campaign_name: Optional[str]
    ad_network_type: Optional[str]
    impressions: int
    clicks: int
    cost: float
    conversions: float
    cost_per_conversion: float
    ctr: float


@router.get("/keywords/triggering-search-terms", response_model=List[TriggeringSearchTermRow])
async def keyword_triggering_search_terms(
    keyword_text: str = Query(..., description="The keyword text to look up"),
    match_type: Optional[str] = Query(None),
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    campaign_id: Optional[int] = Query(None),
    ad_group_id: Optional[int] = Query(None),
    limit: int = Query(50),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Search terms that fired for a specific keyword bid."""
    start, end = resolve_date_range(days, start_date, end_date)
    q = (
        db.query(
            SearchTermPerformance.search_term,
            SearchTermPerformance.campaign_name,
            SearchTermPerformance.ad_network_type,
            func.coalesce(func.sum(SearchTermPerformance.cost_micros), 0).label("cost_micros"),
            func.coalesce(func.sum(SearchTermPerformance.clicks), 0).label("clicks"),
            func.coalesce(func.sum(SearchTermPerformance.impressions), 0).label("impressions"),
            func.coalesce(func.sum(SearchTermPerformance.conversions), 0).label("conversions"),
        )
        .filter(
            SearchTermPerformance.organization_id == tenant.org_id,
            SearchTermPerformance.date >= start,
            SearchTermPerformance.date <= end,
            SearchTermPerformance.keyword_text == keyword_text,
        )
        .group_by(
            SearchTermPerformance.search_term,
            SearchTermPerformance.campaign_name,
            SearchTermPerformance.ad_network_type,
        )
    )
    if match_type:
        q = q.filter(SearchTermPerformance.keyword_match_type == match_type)
    q = _apply_optional_filters(
        q, SearchTermPerformance,
        customer_id=customer_id,
        campaign_id=campaign_id,
        ad_group_id=ad_group_id,
    )
    q = derive_search_term_perf_facility(q, fctx.facility_id, resolver)
    q = q.order_by(desc("impressions")).limit(limit)
    out: List[TriggeringSearchTermRow] = []
    for r in q.all():
        spend = micros_to_dollars(r.cost_micros)
        clicks = int(r.clicks or 0)
        impressions = int(r.impressions or 0)
        conv = float(r.conversions or 0)
        out.append(
            TriggeringSearchTermRow(
                search_term=r.search_term or "",
                campaign_name=r.campaign_name,
                ad_network_type=r.ad_network_type,
                impressions=impressions,
                clicks=clicks,
                cost=spend,
                conversions=conv,
                cost_per_conversion=(spend / conv) if conv else 0.0,
                ctr=(clicks / impressions * 100.0) if impressions else 0.0,
            )
        )
    return out


class MatchedKeywordRow(BaseModel):
    keyword_text: str
    match_type: Optional[str]
    keyword_criterion_id: Optional[str]
    campaign_name: Optional[str]
    ad_group_name: Optional[str]
    impressions: int
    clicks: int
    cost: float
    conversions: float


@router.get("/search-terms/matched-keywords", response_model=List[MatchedKeywordRow])
async def search_term_matched_keywords(
    search_term: str = Query(..., description="The search term to look up"),
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    campaign_id: Optional[int] = Query(None),
    ad_group_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Keywords that matched a given search term, with aggregate metrics."""
    start, end = resolve_date_range(days, start_date, end_date)
    q = (
        db.query(
            SearchTermPerformance.keyword_text,
            SearchTermPerformance.keyword_match_type,
            SearchTermPerformance.keyword_criterion_id,
            SearchTermPerformance.campaign_name,
            SearchTermPerformance.ad_group_name,
            func.coalesce(func.sum(SearchTermPerformance.cost_micros), 0).label("cost_micros"),
            func.coalesce(func.sum(SearchTermPerformance.clicks), 0).label("clicks"),
            func.coalesce(func.sum(SearchTermPerformance.impressions), 0).label("impressions"),
            func.coalesce(func.sum(SearchTermPerformance.conversions), 0).label("conversions"),
        )
        .filter(
            SearchTermPerformance.organization_id == tenant.org_id,
            SearchTermPerformance.date >= start,
            SearchTermPerformance.date <= end,
            SearchTermPerformance.search_term == search_term,
        )
        .group_by(
            SearchTermPerformance.keyword_text,
            SearchTermPerformance.keyword_match_type,
            SearchTermPerformance.keyword_criterion_id,
            SearchTermPerformance.campaign_name,
            SearchTermPerformance.ad_group_name,
        )
    )
    q = _apply_optional_filters(
        q, SearchTermPerformance,
        customer_id=customer_id,
        campaign_id=campaign_id,
        ad_group_id=ad_group_id,
    )
    q = derive_search_term_perf_facility(q, fctx.facility_id, resolver)
    q = q.order_by(desc("impressions"))
    return [
        MatchedKeywordRow(
            keyword_text=r.keyword_text or "",
            match_type=r.keyword_match_type,
            keyword_criterion_id=str(r.keyword_criterion_id) if r.keyword_criterion_id else None,
            campaign_name=r.campaign_name,
            ad_group_name=r.ad_group_name,
            impressions=int(r.impressions or 0),
            clicks=int(r.clicks or 0),
            cost=micros_to_dollars(r.cost_micros),
            conversions=float(r.conversions or 0),
        )
        for r in q.all()
    ]


class ConversionActionTrendPoint(BaseModel):
    date: str
    conversions: float
    conversion_value: float


class ConversionActionMeta(BaseModel):
    conversion_action_id: str
    conversion_action_name: str
    category: Optional[str]
    action_type: Optional[str]
    origin: Optional[str]
    primary_for_goal: bool
    counting_type: Optional[str]
    attribution_model: Optional[str]


class ConversionActionDetailResponse(BaseModel):
    meta: ConversionActionMeta
    trend: List[ConversionActionTrendPoint]


@router.get("/conversion-actions/{action_id}/detail", response_model=ConversionActionDetailResponse)
async def conversion_action_detail(
    action_id: int,
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Action metadata + per-day conversion trend for a single conversion action."""
    start, end = resolve_date_range(days, start_date, end_date)
    meta_q = (
        db.query(ConversionAction)
        .filter(
            ConversionAction.organization_id == tenant.org_id,
            ConversionAction.conversion_action_id == action_id,
        )
        .order_by(desc(ConversionAction.date))
    )
    if customer_id is not None:
        meta_q = meta_q.filter(ConversionAction.customer_id == customer_id)
    meta_q = derive_conv_action_facility(meta_q, fctx.facility_id, resolver)
    meta_row = meta_q.first()
    if meta_row is None:
        raise HTTPException(status_code=404, detail="Conversion action not found")

    trend_q = (
        db.query(
            func.date(ConversionAction.date).label("d"),
            func.coalesce(func.sum(ConversionAction.all_conversions), 0).label("conversions"),
            func.coalesce(func.sum(ConversionAction.all_conversions_value), 0).label("value"),
        )
        .filter(
            ConversionAction.organization_id == tenant.org_id,
            ConversionAction.conversion_action_id == action_id,
            ConversionAction.date >= start,
            ConversionAction.date <= end,
        )
        .group_by(func.date(ConversionAction.date))
        .order_by(func.date(ConversionAction.date))
    )
    if customer_id is not None:
        trend_q = trend_q.filter(ConversionAction.customer_id == customer_id)
    trend_q = derive_conv_action_facility(trend_q, fctx.facility_id, resolver)

    trend = [
        ConversionActionTrendPoint(
            date=r.d.isoformat() if hasattr(r.d, "isoformat") else str(r.d),
            conversions=float(r.conversions or 0),
            conversion_value=float(r.value or 0),
        )
        for r in trend_q.all()
    ]

    return ConversionActionDetailResponse(
        meta=ConversionActionMeta(
            conversion_action_id=str(meta_row.conversion_action_id),
            conversion_action_name=meta_row.conversion_action_name or "",
            category=meta_row.conversion_action_category,
            action_type=meta_row.conversion_action_type,
            origin=meta_row.conversion_action_origin,
            primary_for_goal=bool(meta_row.primary_for_goal),
            counting_type=meta_row.counting_type,
            attribution_model=meta_row.attribution_model,
        ),
        trend=trend,
    )


class ConversionActionByCampaignRow(BaseModel):
    campaign_id: str
    campaign_name: Optional[str]
    conversions: float
    conversion_value: float


@router.get(
    "/conversion-actions/{action_id}/by-campaign",
    response_model=List[ConversionActionByCampaignRow],
)
async def conversion_action_by_campaign(
    action_id: int,
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Per-campaign attribution for a single conversion action."""
    start, end = resolve_date_range(days, start_date, end_date)
    q = (
        db.query(
            ConversionAction.campaign_id,
            func.max(GoogleAdsCampaign.campaign_name).label("campaign_name"),
            func.coalesce(func.sum(ConversionAction.all_conversions), 0).label("conversions"),
            func.coalesce(func.sum(ConversionAction.all_conversions_value), 0).label("value"),
        )
        .outerjoin(
            GoogleAdsCampaign,
            and_(
                GoogleAdsCampaign.campaign_id == ConversionAction.campaign_id,
                GoogleAdsCampaign.organization_id == ConversionAction.organization_id,
            ),
        )
        .filter(
            ConversionAction.organization_id == tenant.org_id,
            ConversionAction.conversion_action_id == action_id,
            ConversionAction.date >= start,
            ConversionAction.date <= end,
            ConversionAction.campaign_id.isnot(None),
        )
        .group_by(ConversionAction.campaign_id)
        .order_by(desc("conversions"))
    )
    if customer_id is not None:
        q = q.filter(ConversionAction.customer_id == customer_id)
    q = derive_conv_action_facility(q, fctx.facility_id, resolver)

    return [
        ConversionActionByCampaignRow(
            campaign_id=str(r.campaign_id),
            campaign_name=r.campaign_name,
            conversions=float(r.conversions or 0),
            conversion_value=float(r.value or 0),
        )
        for r in q.all()
    ]


@router.get("/ga4/landing-pages/detail")
async def ga4_landing_page_detail(
    landing_page: str = Query(..., description="The exact landing_page URL"),
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Per-URL landing page detail: trend + scroll buckets + hourly pattern."""
    connected, _ = _ga4_connected(db, tenant.org_id)
    if not connected:
        return {
            "ga4_connected": False,
            "trend": [],
            "scroll_buckets": [],
            "hourly": {"data": [], "landing_page_specific": False},
        }
    start, end = resolve_date_range(days, start_date, end_date)
    ga4_sql, ga4_params = _ga4_facility_sql(fctx, resolver)  # Phase F
    try:
        trend_rows = db.execute(
            text(
                f"""
                SELECT date,
                       SUM(sessions) AS sessions,
                       SUM(active_users) AS active_users,
                       SUM(engaged_sessions) AS engaged_sessions,
                       AVG(bounce_rate) AS bounce_rate,
                       AVG(avg_session_duration) AS avg_session_duration,
                       SUM(conversions) AS conversions
                FROM ga4_landing_pages_extended_daily
                WHERE date >= :start AND date <= :end
                  AND organization_id = :org_id
                  AND landing_page = :lp
                  {ga4_sql}
                GROUP BY date
                ORDER BY date
                """
            ),
            {"start": start, "end": end, "org_id": tenant.org_id, "lp": landing_page, **ga4_params},
        ).fetchall()
        trend = [
            {
                "date": r.date.isoformat() if hasattr(r.date, "isoformat") else str(r.date),
                "sessions": int(r.sessions or 0),
                "active_users": int(r.active_users or 0),
                "engaged_sessions": int(r.engaged_sessions or 0),
                "bounce_rate": float(r.bounce_rate or 0),
                "avg_session_duration": float(r.avg_session_duration or 0),
                "conversions": float(r.conversions or 0),
            }
            for r in trend_rows
        ]

        scroll_rows = db.execute(
            text(
                f"""
                SELECT percent_scrolled, SUM(event_count) AS events
                FROM ga4_scroll_depth_daily
                WHERE date >= :start AND date <= :end
                  AND organization_id = :org_id
                  AND (page_path = :lp OR page_path = :lp_alt)
                  {ga4_sql}
                GROUP BY percent_scrolled
                ORDER BY percent_scrolled
                """
            ),
            {
                "start": start,
                "end": end,
                "org_id": tenant.org_id,
                "lp": landing_page,
                "lp_alt": landing_page.lstrip("/") if landing_page.startswith("/") else f"/{landing_page}",
                **ga4_params,
            },
        ).fetchall()
        scroll_buckets = [
            {"percent_scrolled": int(r.percent_scrolled or 0), "event_count": int(r.events or 0)}
            for r in scroll_rows
        ]

        hourly_rows = db.execute(
            text(
                f"""
                SELECT hour,
                       SUM(sessions) AS sessions,
                       SUM(conversions) AS conversions
                FROM ga4_hourly_patterns_daily
                WHERE date >= :start AND date <= :end
                  AND organization_id = :org_id
                  {ga4_sql}
                GROUP BY hour
                ORDER BY hour
                """
            ),
            {"start": start, "end": end, "org_id": tenant.org_id, **ga4_params},
        ).fetchall()
        hourly = [
            {
                "hour": int(r.hour or 0),
                "sessions": int(r.sessions or 0),
                "conversions": float(r.conversions or 0),
            }
            for r in hourly_rows
        ]

        return {
            "ga4_connected": True,
            "trend": trend,
            "scroll_buckets": scroll_buckets,
            "hourly": {"data": hourly, "landing_page_specific": False},
        }
    except Exception as e:
        logger.warning(f"GA4 landing-page detail query failed: {e}")
        return {
            "ga4_connected": False,
            "trend": [],
            "scroll_buckets": [],
            "hourly": {"data": [], "landing_page_specific": False},
        }


@router.get("/ga4/landing-pages/attribution")
async def ga4_landing_page_attribution_endpoint(
    landing_page: str = Query(..., description="The landing_page URL to look up"),
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Attributed leads/admits for one landing page (mirrors ga4_fetcher SQL)."""
    connected, _ = _ga4_connected(db, tenant.org_id)
    if not connected:
        return _ga4_unavailable_response()
    start, end = resolve_date_range(days, start_date, end_date)
    # Epic 12 Phase F — scope BOTH halves to the facility: the GA4 CTE by the
    # facility's property mappings, and the call_level_data CTE by the
    # facility's CTM tracking numbers (the same key derive_call_facility uses).
    ga4_sql, ga4_params = _ga4_facility_sql(fctx, resolver, column="lp.property_mapping_id")
    cld_sql, cld_params = "", {}
    if fctx and fctx.facility_id is not None:
        numbers = resolver.get_facility_tracking_numbers(fctx.facility_id)
        cld_sql = " AND cld.tracking_number = ANY(:cld_numbers)"
        cld_params = {"cld_numbers": numbers or ["__no_ctm__"]}
    try:
        row = db.execute(
            text(
                f"""
                WITH ga4_page AS (
                    SELECT
                        SUM(lp.sessions) AS sessions,
                        AVG(lp.bounce_rate) AS avg_bounce_rate,
                        AVG(lp.engagement_rate) AS avg_engagement_rate,
                        AVG(lp.avg_session_duration) AS avg_session_duration,
                        SUM(lp.conversions) AS ga4_conversions
                    FROM ga4_landing_pages_extended_daily lp
                    WHERE lp.date >= :start
                      AND lp.date <= :end
                      AND lp.organization_id = :org_id
                      AND lp.landing_page = :lp
                      {ga4_sql}
                ),
                page_leads AS (
                    SELECT
                        COUNT(DISTINCT cld.gclid) AS total_leads,
                        COUNT(DISTINCT CASE WHEN ce.vob_verified = true THEN cld.gclid END) AS vob_leads,
                        COUNT(DISTINCT CASE WHEN ce.admitted = true THEN cld.gclid END) AS admits
                    FROM call_level_data cld
                    INNER JOIN crm_enhancement ce ON ce.gclid = cld.gclid
                    WHERE cld.call_datetime >= :start
                      AND cld.call_datetime <= :end
                      AND cld.organization_id = :org_id
                      AND ce.organization_id = :org_id
                      AND cld.gclid IS NOT NULL
                      AND cld.landing_page_url ILIKE '%%' || :lp || '%%'
                      {cld_sql}
                )
                SELECT
                    gp.sessions,
                    gp.avg_bounce_rate,
                    gp.avg_engagement_rate,
                    gp.avg_session_duration,
                    gp.ga4_conversions,
                    COALESCE(pl.total_leads, 0) AS total_leads,
                    COALESCE(pl.vob_leads, 0) AS vob_leads,
                    COALESCE(pl.admits, 0) AS admits
                FROM ga4_page gp, page_leads pl
                """
            ),
            {"start": start, "end": end, "org_id": tenant.org_id, "lp": landing_page, **ga4_params, **cld_params},
        ).fetchone()

        if row is None:
            return {
                "ga4_connected": True,
                "data": {
                    "sessions": 0,
                    "avg_bounce_rate": 0,
                    "avg_engagement_rate": 0,
                    "avg_session_duration": 0,
                    "ga4_conversions": 0,
                    "total_leads": 0,
                    "vob_leads": 0,
                    "admits": 0,
                    "session_to_lead_rate": 0,
                    "lead_to_admit_rate": 0,
                },
            }

        sessions = int(row.sessions or 0)
        leads = int(row.total_leads or 0)
        admits = int(row.admits or 0)
        return {
            "ga4_connected": True,
            "data": {
                "sessions": sessions,
                "avg_bounce_rate": round(float(row.avg_bounce_rate or 0) * 100, 1),
                "avg_engagement_rate": round(float(row.avg_engagement_rate or 0) * 100, 1),
                "avg_session_duration": round(float(row.avg_session_duration or 0), 1),
                "ga4_conversions": float(row.ga4_conversions or 0),
                "total_leads": leads,
                "vob_leads": int(row.vob_leads or 0),
                "admits": admits,
                "session_to_lead_rate": round(leads / sessions * 100, 2) if sessions else 0,
                "lead_to_admit_rate": round(admits / leads * 100, 1) if leads else 0,
            },
        }
    except Exception as e:
        logger.warning(f"GA4 landing-page attribution query failed: {e}")
        return _ga4_unavailable_response()
