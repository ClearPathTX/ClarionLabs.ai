"""
Meta Ads Dashboard Extensions

New endpoints layered onto the existing /meta namespace to surface under-used
data: video retention curves, headline/body copy A/B, demographics over time,
object story spec decomposition, and lead-form analytics.

All data is sourced from existing tables — no schema changes.
"""
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any

from fastapi import APIRouter, Depends, Query
from loguru import logger
from pydantic import BaseModel
from sqlalchemy import func, desc
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.tenant import TenantContext, get_tenant_context
from app.core.facility_context import FacilityContext, get_facility_context
from app.services.facility_resolver import FacilityResolver, get_facility_resolver
from app.services.facility_derivation import (
    derive_meta_insights_facility,
    derive_meta_demographics_facility,
    derive_meta_ad_facility,
    derive_meta_leads_facility,
)
from app.routes.meta_api import _strip_act
from app.models.sqlalchemy_models import (
    MetaAdsInsightsDaily,
    MetaAdsInsightsDemographics,
    MetaAdsAd,
    MetaAdsCreative,
    OrganizationMetaPage,
    OrganizationMetaLead,
)

router = APIRouter(prefix="/meta", tags=["Meta Ads Extensions"])


# =============================================================================
# Helpers
# =============================================================================

def _date_range(
    days: Optional[int],
    start_date: Optional[str],
    end_date: Optional[str],
) -> tuple[datetime, datetime]:
    """Returns naive datetimes interpreted as UTC — matches how the source
    tables store their `date` column. Local tz would drift by hours near
    day boundaries.
    """
    if start_date and end_date:
        return (
            datetime.strptime(start_date, "%Y-%m-%d"),
            datetime.strptime(end_date, "%Y-%m-%d"),
        )
    end = datetime.utcnow()
    start = end - timedelta(days=days or 30)
    return start, end


def _jsonb_sum(jsonb_list: Optional[List[Dict[str, Any]]], action_type: Optional[str] = None) -> float:
    """
    Meta's video/action JSONB columns are lists of {action_type, value}.
    Sum the `value` (optionally filtered by `action_type`).
    """
    if not jsonb_list:
        return 0.0
    total = 0.0
    for item in jsonb_list:
        if action_type and item.get("action_type") != action_type:
            continue
        v = item.get("value")
        try:
            total += float(v or 0)
        except (TypeError, ValueError):
            pass
    return total


# =============================================================================
# Response models
# =============================================================================

class VideoRetentionPoint(BaseModel):
    stage: str
    count: float
    retention_pct: float  # pct of impressions


class VideoRetentionResponse(BaseModel):
    ad_id: Optional[str]
    impressions: int
    three_second_views: float
    hook_rate: float  # 3-sec / impressions
    hold_rate: float  # thruplay / 3-sec
    thruplay_rate: float  # thruplay / impressions
    curve: List[VideoRetentionPoint]


class CopyPerformanceRow(BaseModel):
    headline: Optional[str]
    body: Optional[str]
    ad_count: int
    impressions: int
    clicks: int
    spend: float
    leads: float
    ctr: float
    cpl: float


class ObjectStoryRow(BaseModel):
    cta_type: Optional[str]
    link_domain: Optional[str]
    ad_count: int
    impressions: int
    leads: float
    cpl: float


class DemoTimeSeriesPoint(BaseModel):
    date: str
    age: str
    gender: str
    spend: float
    impressions: int
    leads: float


class LeadFormSummary(BaseModel):
    form_id: str
    form_name: Optional[str]
    ad_id: Optional[str]
    page_id: Optional[str]
    lead_count: int
    last_lead_at: Optional[datetime]
    status_counts: Dict[str, int]


class FormResponseAnalysis(BaseModel):
    question: str
    answer_distribution: Dict[str, int]
    total_responses: int


class PageSummary(BaseModel):
    page_id: str
    page_name: Optional[str]
    is_active: bool
    is_subscribed: bool
    subscription_error: Optional[str]
    leads_count: int
    last_lead_received_at: Optional[datetime]


# =============================================================================
# Video retention
# =============================================================================

@router.get("/creative/video-retention", response_model=VideoRetentionResponse)
async def video_retention(
    ad_id: Optional[str] = Query(None, description="Specific ad_id, or aggregate across filter"),
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """
    Parse meta_ads_insights_daily JSONB video columns into a drop-off curve.
    video_play_actions contains {action_type: 'video_view', value: N} for 3-sec views.
    """
    account_id = _strip_act(account_id)
    start, end = _date_range(days, start_date, end_date)
    q = db.query(MetaAdsInsightsDaily).filter(
        MetaAdsInsightsDaily.organization_id == tenant.org_id,
        MetaAdsInsightsDaily.date >= start,
        MetaAdsInsightsDaily.date <= end,
    )
    if ad_id:
        q = q.filter(MetaAdsInsightsDaily.ad_id == ad_id)
    if account_id:
        q = q.filter(MetaAdsInsightsDaily.account_id == account_id)
    if campaign_id:
        q = q.filter(MetaAdsInsightsDaily.campaign_id == campaign_id)
    q = derive_meta_insights_facility(q, fctx.facility_id, resolver)

    impressions = 0
    three_sec = 0.0
    p25 = 0.0
    p50 = 0.0
    p75 = 0.0
    p100 = 0.0
    thruplay = 0.0

    for r in q.all():
        impressions += int(r.impressions or 0)
        three_sec += _jsonb_sum(r.video_play_actions, "video_view")
        p25 += _jsonb_sum(r.video_p25_watched)
        p50 += _jsonb_sum(r.video_p50_watched)
        p75 += _jsonb_sum(r.video_p75_watched)
        p100 += _jsonb_sum(r.video_p100_watched)
        thruplay += _jsonb_sum(r.video_thruplay)

    def pct(n: float) -> float:
        return (n / impressions * 100.0) if impressions else 0.0

    hook_rate = (three_sec / impressions) if impressions else 0.0
    hold_rate = (thruplay / three_sec) if three_sec else 0.0
    thruplay_rate = (thruplay / impressions) if impressions else 0.0

    return VideoRetentionResponse(
        ad_id=ad_id,
        impressions=impressions,
        three_second_views=three_sec,
        hook_rate=hook_rate * 100.0,
        hold_rate=hold_rate * 100.0,
        thruplay_rate=thruplay_rate * 100.0,
        curve=[
            VideoRetentionPoint(stage="3-second", count=three_sec, retention_pct=pct(three_sec)),
            VideoRetentionPoint(stage="25%", count=p25, retention_pct=pct(p25)),
            VideoRetentionPoint(stage="50%", count=p50, retention_pct=pct(p50)),
            VideoRetentionPoint(stage="75%", count=p75, retention_pct=pct(p75)),
            VideoRetentionPoint(stage="100%", count=p100, retention_pct=pct(p100)),
            VideoRetentionPoint(stage="Thruplay", count=thruplay, retention_pct=pct(thruplay)),
        ],
    )


# =============================================================================
# Copy performance (headline/body A/B)
# =============================================================================

@router.get("/creative/copy-performance", response_model=List[CopyPerformanceRow])
async def copy_performance(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    group_by: str = Query("headline", description="headline | body | combined"),
    limit: int = Query(100),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """
    Aggregate performance by unique headline / body across creatives.
    Joins meta_ads_creatives → meta_ads_ads → meta_ads_insights_daily.
    """
    account_id = _strip_act(account_id)
    start, end = _date_range(days, start_date, end_date)

    if group_by not in ("headline", "body", "combined"):
        group_by = "headline"

    # Build subquery: ad_id → creative_id → headline/body
    ad_to_creative = (
        db.query(MetaAdsAd.ad_id, MetaAdsAd.creative_id)
        .filter(MetaAdsAd.organization_id == tenant.org_id)
        .filter(MetaAdsAd.creative_id.isnot(None))
    )
    if account_id:
        ad_to_creative = ad_to_creative.filter(MetaAdsAd.account_id == account_id)
    if campaign_id:
        ad_to_creative = ad_to_creative.filter(MetaAdsAd.campaign_id == campaign_id)
    ad_to_creative = derive_meta_ad_facility(ad_to_creative, fctx.facility_id, resolver)
    ad_creative_map = {row.ad_id: row.creative_id for row in ad_to_creative.all()}

    creative_rows = (
        db.query(MetaAdsCreative.creative_id, MetaAdsCreative.headline, MetaAdsCreative.body)
        .filter(MetaAdsCreative.organization_id == tenant.org_id)
        .all()
    )
    creative_map = {row.creative_id: (row.headline, row.body) for row in creative_rows}

    # Aggregate insights per ad
    insights_q = db.query(
        MetaAdsInsightsDaily.ad_id,
        func.coalesce(func.sum(MetaAdsInsightsDaily.impressions), 0).label("impressions"),
        func.coalesce(func.sum(MetaAdsInsightsDaily.clicks), 0).label("clicks"),
        func.coalesce(func.sum(MetaAdsInsightsDaily.spend), 0).label("spend"),
        func.array_agg(MetaAdsInsightsDaily.actions).label("actions_array"),
    ).filter(
        MetaAdsInsightsDaily.organization_id == tenant.org_id,
        MetaAdsInsightsDaily.date >= start,
        MetaAdsInsightsDaily.date <= end,
    ).group_by(MetaAdsInsightsDaily.ad_id)
    if account_id:
        insights_q = insights_q.filter(MetaAdsInsightsDaily.account_id == account_id)
    if campaign_id:
        insights_q = insights_q.filter(MetaAdsInsightsDaily.campaign_id == campaign_id)
    insights_q = derive_meta_insights_facility(insights_q, fctx.facility_id, resolver)

    # Bucket into {key: agg}
    buckets: Dict[tuple, Dict[str, float]] = {}
    for r in insights_q.all():
        creative_id = ad_creative_map.get(r.ad_id)
        if not creative_id:
            continue
        headline, body = creative_map.get(creative_id, (None, None))
        if group_by == "headline":
            key = (headline, None)
        elif group_by == "body":
            key = (None, body)
        else:
            key = (headline, body)

        b = buckets.setdefault(
            key,
            {"ad_ids": set(), "impressions": 0.0, "clicks": 0.0, "spend": 0.0, "leads": 0.0},
        )
        b["ad_ids"].add(r.ad_id)
        b["impressions"] += float(r.impressions or 0)
        b["clicks"] += float(r.clicks or 0)
        b["spend"] += float(r.spend or 0)
        # Leads from actions JSONB
        actions_array = r.actions_array or []
        for actions in actions_array:
            b["leads"] += _jsonb_sum(actions, "lead")

    rows: List[CopyPerformanceRow] = []
    for (headline, body), b in buckets.items():
        impressions = b["impressions"]
        clicks = b["clicks"]
        spend = b["spend"]
        leads = b["leads"]
        rows.append(
            CopyPerformanceRow(
                headline=headline,
                body=body,
                ad_count=len(b["ad_ids"]),
                impressions=int(impressions),
                clicks=int(clicks),
                spend=spend,
                leads=leads,
                ctr=(clicks / impressions * 100.0) if impressions else 0.0,
                cpl=(spend / leads) if leads else 0.0,
            )
        )
    rows.sort(key=lambda x: x.spend, reverse=True)
    return rows[:limit]


# =============================================================================
# Object story spec decomposition
# =============================================================================

@router.get("/creative/object-story", response_model=List[ObjectStoryRow])
async def object_story_decomposition(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """
    Parse meta_ads_creatives.object_story_spec JSONB and aggregate performance
    by (cta_type, link_domain).
    """
    account_id = _strip_act(account_id)
    start, end = _date_range(days, start_date, end_date)

    ads_q = db.query(MetaAdsAd.ad_id, MetaAdsAd.creative_id).filter(
        MetaAdsAd.organization_id == tenant.org_id,
        MetaAdsAd.creative_id.isnot(None),
    )
    if account_id:
        ads_q = ads_q.filter(MetaAdsAd.account_id == account_id)
    ads_q = derive_meta_ad_facility(ads_q, fctx.facility_id, resolver)
    ad_creative = {row.ad_id: row.creative_id for row in ads_q.all()}

    creatives = (
        db.query(
            MetaAdsCreative.creative_id,
            MetaAdsCreative.cta_type,
            MetaAdsCreative.link_url,
            MetaAdsCreative.object_story_spec,
        )
        .filter(MetaAdsCreative.organization_id == tenant.org_id)
        .all()
    )

    def extract_domain(url: Optional[str]) -> Optional[str]:
        if not url:
            return None
        try:
            from urllib.parse import urlparse
            return urlparse(url).netloc or None
        except Exception:
            return None

    creative_info: Dict[str, tuple[Optional[str], Optional[str]]] = {}
    for c in creatives:
        cta = c.cta_type
        link = c.link_url
        # Fall back to object_story_spec for CTA/link when top-level columns are null
        spec = c.object_story_spec or {}
        if not cta:
            try:
                cta = (
                    spec.get("link_data", {}).get("call_to_action", {}).get("type")
                    or spec.get("video_data", {}).get("call_to_action", {}).get("type")
                )
            except Exception:
                pass
        if not link:
            try:
                link = spec.get("link_data", {}).get("link") or spec.get("video_data", {}).get("call_to_action", {}).get("value", {}).get("link")
            except Exception:
                pass
        creative_info[c.creative_id] = (cta, extract_domain(link))

    insights = db.query(
        MetaAdsInsightsDaily.ad_id,
        func.coalesce(func.sum(MetaAdsInsightsDaily.impressions), 0).label("impressions"),
        func.coalesce(func.sum(MetaAdsInsightsDaily.spend), 0).label("spend"),
        func.array_agg(MetaAdsInsightsDaily.actions).label("actions_array"),
    ).filter(
        MetaAdsInsightsDaily.organization_id == tenant.org_id,
        MetaAdsInsightsDaily.date >= start,
        MetaAdsInsightsDaily.date <= end,
    ).group_by(MetaAdsInsightsDaily.ad_id)
    if account_id:
        insights = insights.filter(MetaAdsInsightsDaily.account_id == account_id)
    insights = derive_meta_insights_facility(insights, fctx.facility_id, resolver)

    buckets: Dict[tuple, Dict[str, Any]] = {}
    for r in insights.all():
        creative_id = ad_creative.get(r.ad_id)
        if not creative_id:
            continue
        cta, domain = creative_info.get(creative_id, (None, None))
        key = (cta, domain)
        b = buckets.setdefault(key, {"ad_ids": set(), "impressions": 0.0, "spend": 0.0, "leads": 0.0})
        b["ad_ids"].add(r.ad_id)
        b["impressions"] += float(r.impressions or 0)
        b["spend"] += float(r.spend or 0)
        for actions in (r.actions_array or []):
            b["leads"] += _jsonb_sum(actions, "lead")

    result = []
    for (cta, domain), b in buckets.items():
        result.append(
            ObjectStoryRow(
                cta_type=cta,
                link_domain=domain,
                ad_count=len(b["ad_ids"]),
                impressions=int(b["impressions"]),
                leads=b["leads"],
                cpl=(b["spend"] / b["leads"]) if b["leads"] else 0.0,
            )
        )
    result.sort(key=lambda x: x.impressions, reverse=True)
    return result


# =============================================================================
# Demographics time series
# =============================================================================

@router.get("/demographics/time-series", response_model=List[DemoTimeSeriesPoint])
async def demographics_time_series(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    account_id = _strip_act(account_id)
    start, end = _date_range(days, start_date, end_date)
    q = (
        db.query(
            func.date(MetaAdsInsightsDemographics.date).label("d"),
            MetaAdsInsightsDemographics.age,
            MetaAdsInsightsDemographics.gender,
            func.coalesce(func.sum(MetaAdsInsightsDemographics.impressions), 0).label("impressions"),
            func.coalesce(func.sum(MetaAdsInsightsDemographics.spend), 0).label("spend"),
            func.array_agg(MetaAdsInsightsDemographics.actions).label("actions_array"),
        )
        .filter(
            MetaAdsInsightsDemographics.organization_id == tenant.org_id,
            MetaAdsInsightsDemographics.date >= start,
            MetaAdsInsightsDemographics.date <= end,
        )
        .group_by(
            func.date(MetaAdsInsightsDemographics.date),
            MetaAdsInsightsDemographics.age,
            MetaAdsInsightsDemographics.gender,
        )
        .order_by(func.date(MetaAdsInsightsDemographics.date))
    )
    if account_id:
        q = q.filter(MetaAdsInsightsDemographics.account_id == account_id)
    if campaign_id:
        q = q.filter(MetaAdsInsightsDemographics.campaign_id == campaign_id)
    q = derive_meta_demographics_facility(q, fctx.facility_id, resolver)

    out: List[DemoTimeSeriesPoint] = []
    for r in q.all():
        leads = sum(_jsonb_sum(a, "lead") for a in (r.actions_array or []))
        out.append(
            DemoTimeSeriesPoint(
                date=r.d.isoformat() if hasattr(r.d, "isoformat") else str(r.d),
                age=r.age or "unknown",
                gender=r.gender or "unknown",
                spend=float(r.spend or 0),
                impressions=int(r.impressions or 0),
                leads=leads,
            )
        )
    return out


# =============================================================================
# Lead forms
# =============================================================================

@router.get("/lead-forms", response_model=List[LeadFormSummary])
async def lead_forms_summary(
    days: Optional[int] = Query(90),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    page_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Per-form aggregates: lead count, last-seen, status mix."""
    start, end = _date_range(days, start_date, end_date)
    q = (
        db.query(
            OrganizationMetaLead.form_id,
            OrganizationMetaLead.form_name,
            OrganizationMetaLead.ad_id,
            OrganizationMetaLead.page_id,
            OrganizationMetaLead.status,
            func.count(OrganizationMetaLead.id).label("lead_count"),
            func.max(OrganizationMetaLead.created_time).label("last_lead_at"),
        )
        .filter(
            OrganizationMetaLead.organization_id == tenant.org_id,
            OrganizationMetaLead.created_at >= start,
            OrganizationMetaLead.created_at <= end,
        )
        .group_by(
            OrganizationMetaLead.form_id,
            OrganizationMetaLead.form_name,
            OrganizationMetaLead.ad_id,
            OrganizationMetaLead.page_id,
            OrganizationMetaLead.status,
        )
    )
    if page_id:
        q = q.filter(OrganizationMetaLead.page_id == page_id)
    q = derive_meta_leads_facility(q, fctx.facility_id, resolver)

    # Bucket by form_id and accumulate status counts
    forms: Dict[str, Dict[str, Any]] = {}
    for r in q.all():
        if not r.form_id:
            continue
        entry = forms.setdefault(
            r.form_id,
            {
                "form_id": r.form_id,
                "form_name": r.form_name,
                "ad_id": r.ad_id,
                "page_id": r.page_id,
                "lead_count": 0,
                "last_lead_at": None,
                "status_counts": {},
            },
        )
        entry["lead_count"] += int(r.lead_count or 0)
        entry["status_counts"][r.status or "unknown"] = (
            entry["status_counts"].get(r.status or "unknown", 0) + int(r.lead_count or 0)
        )
        if r.last_lead_at and (
            entry["last_lead_at"] is None or r.last_lead_at > entry["last_lead_at"]
        ):
            entry["last_lead_at"] = r.last_lead_at

    return [LeadFormSummary(**v) for v in forms.values()]


@router.get("/lead-forms/{form_id}/responses", response_model=List[FormResponseAnalysis])
async def form_response_analysis(
    form_id: str,
    days: Optional[int] = Query(90),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Parse form_responses JSONB into per-question answer distribution."""
    start, end = _date_range(days, start_date, end_date)
    leads_q = (
        db.query(OrganizationMetaLead.form_responses)
        .filter(
            OrganizationMetaLead.organization_id == tenant.org_id,
            OrganizationMetaLead.form_id == form_id,
            OrganizationMetaLead.created_at >= start,
            OrganizationMetaLead.created_at <= end,
        )
    )
    leads_q = derive_meta_leads_facility(leads_q, fctx.facility_id, resolver)
    leads = leads_q.all()
    # form_responses is typically a list of {name, values: [v1, v2]} or {question, answer}
    by_question: Dict[str, Dict[str, int]] = {}
    for row in leads:
        fr = row.form_responses or []
        if isinstance(fr, dict):
            fr = [fr]
        if not isinstance(fr, list):
            continue
        for item in fr:
            if not isinstance(item, dict):
                continue
            q = item.get("name") or item.get("question") or item.get("key") or "unknown"
            val = item.get("values")
            if isinstance(val, list):
                for v in val:
                    sv = str(v) if v is not None else ""
                    by_question.setdefault(q, {})[sv] = by_question.get(q, {}).get(sv, 0) + 1
            else:
                v = item.get("answer") or item.get("value") or ""
                sv = str(v)
                by_question.setdefault(q, {})[sv] = by_question.get(q, {}).get(sv, 0) + 1

    return [
        FormResponseAnalysis(
            question=q,
            answer_distribution=dist,
            total_responses=sum(dist.values()),
        )
        for q, dist in by_question.items()
    ]


@router.get("/lead-forms/pages", response_model=List[PageSummary])
async def lead_form_pages(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Connected Facebook Pages with subscription health."""
    rows = (
        db.query(OrganizationMetaPage)
        .filter(OrganizationMetaPage.organization_id == tenant.org_id)
        .order_by(desc(OrganizationMetaPage.leads_count))
        .all()
    )
    return [
        PageSummary(
            page_id=p.page_id,
            page_name=p.page_name,
            is_active=bool(p.is_active),
            is_subscribed=bool(p.is_subscribed),
            subscription_error=p.subscription_error,
            leads_count=int(p.leads_count or 0),
            last_lead_received_at=p.last_lead_received_at,
        )
        for p in rows
    ]


@router.get("/lead-forms/volume-trend")
async def lead_form_volume_trend(
    form_id: Optional[str] = Query(None),
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Daily lead counts for a form (or all)."""
    start, end = _date_range(days, start_date, end_date)
    q = (
        db.query(
            func.date(OrganizationMetaLead.created_at).label("d"),
            func.count(OrganizationMetaLead.id).label("count"),
        )
        .filter(
            OrganizationMetaLead.organization_id == tenant.org_id,
            OrganizationMetaLead.created_at >= start,
            OrganizationMetaLead.created_at <= end,
        )
        .group_by(func.date(OrganizationMetaLead.created_at))
        .order_by(func.date(OrganizationMetaLead.created_at))
    )
    if form_id:
        q = q.filter(OrganizationMetaLead.form_id == form_id)
    q = derive_meta_leads_facility(q, fctx.facility_id, resolver)
    return [
        {"date": r.d.isoformat() if hasattr(r.d, "isoformat") else str(r.d), "count": int(r.count or 0)}
        for r in q.all()
    ]


# =============================================================================
# Extended KPIs (hook rate, thruplay rate, cost per LPV)
# =============================================================================

@router.get("/kpis/extended")
async def extended_kpis(
    days: Optional[int] = Query(30),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """
    Hook rate, hold rate, thruplay rate, cost/LPV, quality-ranking portfolio rollup.
    """
    account_id = _strip_act(account_id)
    start, end = _date_range(days, start_date, end_date)
    q = db.query(
        MetaAdsInsightsDaily.impressions,
        MetaAdsInsightsDaily.spend,
        MetaAdsInsightsDaily.video_play_actions,
        MetaAdsInsightsDaily.video_thruplay,
        MetaAdsInsightsDaily.actions,
        MetaAdsInsightsDaily.quality_ranking,
    ).filter(
        MetaAdsInsightsDaily.organization_id == tenant.org_id,
        MetaAdsInsightsDaily.date >= start,
        MetaAdsInsightsDaily.date <= end,
    )
    if account_id:
        q = q.filter(MetaAdsInsightsDaily.account_id == account_id)
    if campaign_id:
        q = q.filter(MetaAdsInsightsDaily.campaign_id == campaign_id)
    q = derive_meta_insights_facility(q, fctx.facility_id, resolver)

    impressions = 0
    spend = 0.0
    three_sec = 0.0
    thruplay = 0.0
    lpvs = 0.0
    quality_counts: Dict[str, int] = {}

    for r in q.all():
        impressions += int(r.impressions or 0)
        spend += float(r.spend or 0)
        three_sec += _jsonb_sum(r.video_play_actions, "video_view")
        thruplay += _jsonb_sum(r.video_thruplay)
        lpvs += _jsonb_sum(r.actions, "landing_page_view")
        qr = r.quality_ranking or "UNKNOWN"
        quality_counts[qr] = quality_counts.get(qr, 0) + 1

    hook_rate = (three_sec / impressions * 100.0) if impressions else 0.0
    hold_rate = (thruplay / three_sec * 100.0) if three_sec else 0.0
    thruplay_rate = (thruplay / impressions * 100.0) if impressions else 0.0
    cost_per_lpv = (spend / lpvs) if lpvs else 0.0

    # Epic 12 — benchmarks. Org-level KPI bands for the extended Meta tiles.
    # Best-effort: a resolver failure must not break the KPI response. This
    # endpoint is org-scoped (no facility header), so resolve at org level.
    bands: dict = {}
    try:
        from app.llm.kpi_baselines import band_for, build_baseline_resolver
        _bench = build_baseline_resolver(db, tenant.org_id, None)
        bands = {
            "hook_rate": band_for("meta_ads", "hook_rate", hook_rate, _bench),
            "hold_rate": band_for("meta_ads", "hold_rate", hold_rate, _bench),
            "thruplay_rate": band_for("meta_ads", "thruplay_rate", thruplay_rate, _bench),
            "cost_per_lpv": band_for("meta_ads", "cost_per_lpv", cost_per_lpv, _bench),
        }
    except Exception:  # noqa: BLE001
        bands = {}

    return {
        "hook_rate": hook_rate,
        "hold_rate": hold_rate,
        "thruplay_rate": thruplay_rate,
        "cost_per_lpv": cost_per_lpv,
        "landing_page_views": int(lpvs),
        "quality_ranking_distribution": quality_counts,
        "bands": bands,
    }
