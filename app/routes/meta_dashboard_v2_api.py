"""
Meta Ads Dashboard V2 API

New endpoints backing the redesigned dashboard. All compose over existing
Meta Ads tables (MetaAdsCampaign, MetaAdsAdSet, MetaAdsInsightsDaily) via
heuristics — none are native Meta Marketing API metrics.

Scope
- /meta/dashboard/health                 → composite health score + top issues
- /meta/dashboard/insights               → rule-based action cards
- /meta/dashboard/ad-sets/summary        → active count, avg freq, est reach
- /meta/dashboard/ad-sets                → ad-set performance list
- /meta/dashboard/ad-sets/fatigue        → fatigue watchlist (freq + CTR slope)
- /meta/dashboard/ad-sets/frequency-heatmap → top ad sets × recent days freq
- /meta/dashboard/ads/format-mix         → spend / CPL grouped by media_type
- /meta/dashboard/ads/rotation-health    → fresh / stable / fatigued buckets
- /meta/dashboard/leads/summary          → new/qualified/admitted/total counts
- /meta/dashboard/leads/source-attribution → per-campaign leads→qualified→admitted

Heuristics are documented inline so consumers can reason about the score.
"""
from datetime import datetime, timedelta
from statistics import median
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import cast, Date, func, Integer
from sqlalchemy.orm import Session

from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    MetaAdsAd,
    MetaAdsAdSet,
    MetaAdsCampaign,
    MetaAdsInsightsDaily,
)
from app.routes.meta_api import _strip_act, _facility_meta_scope, _apply_meta_facility_scope
from app.core.facility_context import FacilityContext, get_facility_context
from app.services.facility_resolver import FacilityResolver, get_facility_resolver
from app.services.facility_derivation import derive_meta_leads_facility

router = APIRouter(prefix="/meta/dashboard", tags=["Meta Ads Dashboard V2"])


# =============================================================================
# Response models
# =============================================================================

class HealthIssue(BaseModel):
    scope: str  # e.g. "Family Program · Reels"
    description: str
    weekly_impact_usd: float
    severity: str  # 'critical' | 'warn'


class HealthResponse(BaseModel):
    score: int  # 0-100
    score_label: str  # 'Excellent' | 'Good' | 'At risk' | 'Critical'
    critical_count: int
    warn_count: int
    total_weekly_cost_at_risk_usd: float
    top_issue: Optional[HealthIssue] = None
    # Components (for tooltip / explanation UIs)
    pacing_score: int
    cpl_score: int
    frequency_score: int
    roas_score: int


class InsightCard(BaseModel):
    kind: str  # 'alert' | 'warn' | 'win' | 'info'
    icon: str  # lucide icon name
    title: str
    description: str
    tags: List[str]
    cta_label: Optional[str] = None  # None → no action button (e.g. info-only notes)
    cta_action: Optional[str] = None  # free-form route/action hint


# =============================================================================
# Helpers
# =============================================================================

def _date_range(
    days: int,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> tuple[datetime, datetime]:
    """Resolve the query window. An explicit start_date+end_date (YYYY-MM-DD)
    wins over the rolling `days` lookback — lets the dashboard's "Custom range"
    and "All time" selections reach these endpoints (Epic 12 date-range follow-up).
    """
    if start_date and end_date:
        return (
            datetime.strptime(start_date, "%Y-%m-%d"),
            datetime.strptime(end_date, "%Y-%m-%d"),
        )
    end = datetime.utcnow()
    start = end - timedelta(days=days)
    return start, end


def _score_label(score: int) -> str:
    if score >= 85:
        return "Excellent"
    if score >= 70:
        return "Good"
    if score >= 50:
        return "At risk"
    return "Critical"


def _campaign_metrics(
    db: Session,
    org_id: str,
    account_id: Optional[str],
    days: int,
    facility_accounts: Optional[list] = None,
    override_campaigns: Optional[list] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> list[dict]:
    """Aggregate spend / leads / impressions / freq per campaign for the window.

    Returns one dict per campaign with the raw numbers plus the MetaAdsCampaign's
    daily_budget so we can compute pacing in the caller.

    Epic 12 — `facility_accounts`/`override_campaigns` (from `_facility_meta_scope`)
    narrow the rows to the current facility. None = all-facilities (no filter).
    `start_date`/`end_date` override the rolling `days` window when supplied.
    """
    start, end = _date_range(days, start_date, end_date)

    filters = [
        MetaAdsInsightsDaily.organization_id == org_id,
        MetaAdsInsightsDaily.date.between(start, end),
    ]
    if account_id:
        filters.append(MetaAdsInsightsDaily.account_id == account_id)
    _apply_meta_facility_scope(filters, MetaAdsInsightsDaily, facility_accounts, override_campaigns or [])

    rows = (
        db.query(
            MetaAdsInsightsDaily.campaign_id,
            func.sum(MetaAdsInsightsDaily.spend).label("spend"),
            func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
            func.sum(MetaAdsInsightsDaily.reach).label("reach"),
            func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
            # lead count from actions JSONB — same pattern as /meta/kpis
            func.sum(
                func.coalesce(
                    MetaAdsInsightsDaily.actions.op("->")("lead").op("->>")("value").cast(Integer),
                    0,
                )
            ).label("leads"),
        )
        .filter(*filters)
        .group_by(MetaAdsInsightsDaily.campaign_id)
        .all()
    )

    # Join to MetaAdsCampaign for name, status, budget
    campaign_ids = [r.campaign_id for r in rows if r.campaign_id]
    campaigns = {}
    if campaign_ids:
        cq = db.query(
            MetaAdsCampaign.campaign_id,
            MetaAdsCampaign.name,
            MetaAdsCampaign.status,
            MetaAdsCampaign.effective_status,
            MetaAdsCampaign.daily_budget,
            MetaAdsCampaign.lifetime_budget,
        ).filter(
            MetaAdsCampaign.organization_id == org_id,
            MetaAdsCampaign.campaign_id.in_(campaign_ids),
        )
        for c in cq.all():
            campaigns[c.campaign_id] = c

    # ABO fallback: sum active ad-set daily budgets per campaign so the
    # Account Health pacing sub-score reflects real numbers for accounts
    # using Meta's default Ad-set Budget Optimization. Same pattern as the
    # /meta/campaigns/pacing handler. (See ClickUp 86e17zmb2.)
    #
    # Try/except so a pre-migration env (alembic 161 not yet applied) keeps
    # working — Account Health still computes off campaign-level budgets.
    adset_daily_by_campaign: dict[str, int] = {}
    if campaign_ids:
        try:
            adset_filters = [
                MetaAdsAdSet.organization_id == org_id,
                MetaAdsAdSet.status.in_(("ACTIVE", "active")),
                MetaAdsAdSet.campaign_id.in_(campaign_ids),
            ]
            if account_id:
                adset_filters.append(MetaAdsAdSet.account_id == account_id)
            for asr in (
                db.query(
                    MetaAdsAdSet.campaign_id,
                    func.coalesce(
                        func.sum(func.coalesce(MetaAdsAdSet.daily_budget, 0)),
                        0,
                    ).label("daily_sum"),
                )
                .filter(*adset_filters)
                .group_by(MetaAdsAdSet.campaign_id)
                .all()
            ):
                adset_daily_by_campaign[asr.campaign_id] = int(asr.daily_sum or 0)
        except Exception as e:
            from loguru import logger
            logger.warning(f"ABO budget fallback unavailable (migration 161 pending?): {e}")
            db.rollback()

    out: list[dict] = []
    for r in rows:
        c = campaigns.get(r.campaign_id)
        if c is None:
            continue
        impressions = int(r.impressions or 0)
        reach = int(r.reach or 0)
        leads = int(r.leads or 0)
        spend = float(r.spend or 0)
        # daily_budget in MetaAdsCampaign is stored as cents (Meta convention).
        # Convert to dollars. Falls back to the SUM of active ad-set daily
        # budgets when the campaign-level value is NULL (ABO).
        raw_daily = float(c.daily_budget or 0)
        if raw_daily <= 0:
            raw_daily = float(adset_daily_by_campaign.get(r.campaign_id, 0))
        daily_budget = raw_daily / 100.0 if raw_daily > 1000 else raw_daily
        expected_spend = daily_budget * days if daily_budget > 0 else 0.0
        pacing_pct = (spend / expected_spend * 100.0) if expected_spend > 0 else 0.0
        out.append(
            {
                "campaign_id": r.campaign_id,
                "name": c.name or f"Campaign {r.campaign_id}",
                "status": c.status,
                "effective_status": c.effective_status,
                "spend": spend,
                "impressions": impressions,
                "reach": reach,
                "clicks": int(r.clicks or 0),
                "leads": leads,
                "cpl": (spend / leads) if leads else 0.0,
                "ctr": (int(r.clicks or 0) / impressions * 100.0) if impressions else 0.0,
                "frequency": (impressions / reach) if reach else 0.0,
                "daily_budget_usd": daily_budget,
                "expected_spend_usd": expected_spend,
                "pacing_pct": pacing_pct,
            }
        )
    return out


# =============================================================================
# /meta/dashboard/health
# =============================================================================

@router.get("/health", response_model=HealthResponse)
async def get_account_health(
    days: int = Query(30, ge=7, le=365),
    account_id: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Composite account health score (0-100).

    Score = 0.3·pacing + 0.3·cpl + 0.2·frequency + 0.2·roas-consistency.

    - **Pacing**: mean delivery rate across active campaigns (100 if on/over pace).
    - **CPL**: 100 - outlier %; penalises campaigns whose CPL is >2× account median.
    - **Frequency**: 100 - max(0, (avg_freq - 3) × 15); degrades above 3.0.
    - **ROAS consistency**: 100 - coefficient of variation × 100 of per-campaign CPL.
    """
    account_id = _strip_act(account_id)
    _fac_accounts, _fac_overrides = _facility_meta_scope(db, tenant.org_id, fctx.facility_id, resolver=resolver)
    campaigns = _campaign_metrics(db, tenant.org_id, account_id, days, _fac_accounts, _fac_overrides, start_date, end_date)

    if not campaigns:
        return HealthResponse(
            score=0,
            score_label="No data",
            critical_count=0,
            warn_count=0,
            total_weekly_cost_at_risk_usd=0.0,
            top_issue=None,
            pacing_score=0,
            cpl_score=0,
            frequency_score=0,
            roas_score=0,
        )

    # Active campaigns contribute to pacing / ROAS variance. Paused ones are
    # ignored so a 'paused' campaign doesn't drag the score.
    active = [c for c in campaigns if (c["effective_status"] or c["status"] or "").upper() in ("ACTIVE", "LIMITED", "LEARNING")]
    pool = active or campaigns

    # Pacing score (only campaigns with a budget)
    with_budget = [c for c in pool if c["expected_spend_usd"] > 0]
    if with_budget:
        delivery_rates = [min(c["pacing_pct"], 110.0) for c in with_budget]
        pacing_score = int(sum(delivery_rates) / len(delivery_rates))
        pacing_score = max(0, min(100, pacing_score))
    else:
        pacing_score = 100  # no budgets configured → can't fail this axis

    # CPL score — count campaigns above 2× median
    cpls = [c["cpl"] for c in pool if c["cpl"] > 0]
    if cpls:
        med_cpl = median(cpls)
        outliers = [c for c in pool if c["cpl"] > 2 * med_cpl and c["cpl"] > 0]
        cpl_score = int(100 - (len(outliers) / len(pool)) * 100)
    else:
        cpl_score = 100

    # Frequency score
    freqs = [c["frequency"] for c in pool if c["frequency"] > 0]
    if freqs:
        avg_freq = sum(freqs) / len(freqs)
        freq_penalty = max(0, (avg_freq - 3.0) * 15)
        frequency_score = int(max(0, min(100, 100 - freq_penalty)))
    else:
        frequency_score = 100

    # ROAS consistency — coefficient of variation (CV) of CPL.
    # Low CV → consistent performance → high score. We don't have ROAS without
    # conversion_value, so CPL-CV is the honest proxy.
    if len(cpls) >= 2:
        mean_cpl = sum(cpls) / len(cpls)
        if mean_cpl > 0:
            variance = sum((c - mean_cpl) ** 2 for c in cpls) / len(cpls)
            stdev = variance ** 0.5
            cv = stdev / mean_cpl
            roas_score = int(max(0, min(100, 100 - cv * 100)))
        else:
            roas_score = 100
    else:
        roas_score = 100

    score = int(pacing_score * 0.3 + cpl_score * 0.3 + frequency_score * 0.2 + roas_score * 0.2)
    score = max(0, min(100, score))

    # Identify issues to count + headline
    critical_count = 0
    warn_count = 0
    total_at_risk = 0.0
    top_issue: Optional[HealthIssue] = None
    top_impact = 0.0

    for c in pool:
        if c["expected_spend_usd"] > 0 and c["pacing_pct"] < 70:
            # Under-delivery — estimate weekly dollars left on the table
            shortfall = max(0, c["expected_spend_usd"] - c["spend"])
            weekly_impact = shortfall * (7.0 / days) if days > 0 else 0
            total_at_risk += weekly_impact
            severity = "critical" if c["pacing_pct"] < 50 else "warn"
            if severity == "critical":
                critical_count += 1
            else:
                warn_count += 1
            if weekly_impact > top_impact:
                top_impact = weekly_impact
                top_issue = HealthIssue(
                    scope=c["name"],
                    description=f"under-delivering {int(100 - c['pacing_pct'])}% below pacing",
                    weekly_impact_usd=round(weekly_impact, 0),
                    severity=severity,
                )

    return HealthResponse(
        score=score,
        score_label=_score_label(score),
        critical_count=critical_count,
        warn_count=warn_count,
        total_weekly_cost_at_risk_usd=round(total_at_risk, 0),
        top_issue=top_issue,
        pacing_score=pacing_score,
        cpl_score=cpl_score,
        frequency_score=frequency_score,
        roas_score=roas_score,
    )


# =============================================================================
# /meta/dashboard/insights
# =============================================================================

@router.get("/insights", response_model=List[InsightCard])
async def get_dashboard_insights(
    days: int = Query(30, ge=7, le=365),
    account_id: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    limit: int = Query(6, ge=1, le=20),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Rule-based action cards ranked by financial impact.

    Rules:
    - **under_pacing** (alert/warn): campaign spending <70% of expected.
    - **high_frequency** (warn): ad set with avg frequency >3.5 in window.
    - **high_cpl** (warn): campaign CPL >2× account median (with minimum leads).
    - **winning_creative** (win): ad with CPL <50% of median AND >=5 leads.
    - **no_recent_data** (info): account has no insights in the last 3 days.
    """
    account_id = _strip_act(account_id)
    _fac_accounts, _fac_overrides = _facility_meta_scope(db, tenant.org_id, fctx.facility_id, resolver=resolver)
    campaigns = _campaign_metrics(db, tenant.org_id, account_id, days, _fac_accounts, _fac_overrides, start_date, end_date)
    insights: List[InsightCard] = []

    if not campaigns:
        return insights

    # 1) Under-pacing campaigns
    for c in campaigns:
        if c["expected_spend_usd"] > 0 and c["pacing_pct"] < 70:
            shortfall = max(0, c["expected_spend_usd"] - c["spend"])
            weekly_impact = shortfall * (7.0 / days) if days > 0 else 0
            under_by = int(100 - c["pacing_pct"])
            kind = "alert" if c["pacing_pct"] < 50 else "warn"
            cpl_line = f" CPL ${c['cpl']:.0f}." if c["cpl"] > 0 else ""
            insights.append(
                InsightCard(
                    kind=kind,
                    icon="alert-triangle",
                    title=f"{c['name']} under-delivering {under_by}% below pacing",
                    description=f"Est. ${weekly_impact:.0f}/wk leaving the table.{cpl_line} Likely creative fatigue or audience saturation.",
                    tags=["Campaign", f"${weekly_impact:.0f}/wk impact"],
                    cta_label="Review",
                    cta_action=f"campaign:{c['campaign_id']}",
                )
            )

    # 2) High-frequency ad sets
    start, end = _date_range(days, start_date, end_date)
    freq_rows = (
        db.query(
            MetaAdsInsightsDaily.adset_id,
            func.sum(MetaAdsInsightsDaily.impressions).label("impr"),
            func.sum(MetaAdsInsightsDaily.reach).label("reach"),
        )
        .filter(
            MetaAdsInsightsDaily.organization_id == tenant.org_id,
            MetaAdsInsightsDaily.date.between(start, end),
            *([MetaAdsInsightsDaily.account_id == account_id] if account_id else []),
        )
        .group_by(MetaAdsInsightsDaily.adset_id)
        .all()
    )
    adset_ids = [r.adset_id for r in freq_rows if r.adset_id]
    adset_names = {}
    if adset_ids:
        for a in db.query(MetaAdsAdSet.adset_id, MetaAdsAdSet.name).filter(
            MetaAdsAdSet.organization_id == tenant.org_id,
            MetaAdsAdSet.adset_id.in_(adset_ids),
        ).all():
            adset_names[a.adset_id] = a.name or f"Ad Set {a.adset_id}"

    for r in freq_rows:
        impr = int(r.impr or 0)
        reach = int(r.reach or 0)
        freq = (impr / reach) if reach else 0.0
        if freq >= 3.5 and reach >= 1000:
            insights.append(
                InsightCard(
                    kind="warn",
                    icon="repeat",
                    title=f"{adset_names.get(r.adset_id, f'Ad Set {r.adset_id}')} saturating · frequency {freq:.1f}",
                    description="Frequency crossed the safe threshold. Refresh the audience or expand the target to avoid creative fatigue.",
                    tags=["Ad set", "Medium risk"],
                    cta_label="Refresh",
                    cta_action=f"adset:{r.adset_id}",
                )
            )

    # 3) High-CPL campaigns (> 2× account median, with minimum scale)
    cpls = [c["cpl"] for c in campaigns if c["cpl"] > 0 and c["leads"] >= 5]
    if cpls:
        med_cpl = median(cpls)
        for c in campaigns:
            if c["cpl"] > 2 * med_cpl and c["leads"] >= 5:
                insights.append(
                    InsightCard(
                        kind="warn",
                        icon="trending-down",
                        title=f"{c['name']} · CPL ${c['cpl']:.0f} is {c['cpl'] / med_cpl:.1f}× account median",
                        description=f"Median CPL is ${med_cpl:.0f}. Investigate audience / creative / landing page for this campaign.",
                        tags=["Campaign", "High CPL"],
                        cta_label="Investigate",
                        cta_action=f"campaign:{c['campaign_id']}",
                    )
                )

    # 4) Winning creatives (ad-level CPL <50% of median, with scale)
    ad_rows = (
        db.query(
            MetaAdsInsightsDaily.ad_id,
            func.sum(MetaAdsInsightsDaily.spend).label("spend"),
            func.sum(
                func.coalesce(
                    MetaAdsInsightsDaily.actions.op("->")("lead").op("->>")("value").cast(Integer),
                    0,
                )
            ).label("leads"),
        )
        .filter(
            MetaAdsInsightsDaily.organization_id == tenant.org_id,
            MetaAdsInsightsDaily.date.between(start, end),
            *([MetaAdsInsightsDaily.account_id == account_id] if account_id else []),
        )
        .group_by(MetaAdsInsightsDaily.ad_id)
        .all()
    )
    ad_cpls = []
    for r in ad_rows:
        leads = int(r.leads or 0)
        if leads >= 5:
            ad_cpls.append((r.ad_id, float(r.spend or 0) / leads, leads))
    if ad_cpls:
        med_ad_cpl = median(c for _, c, _ in ad_cpls)
        winners = [(aid, cpl, ld) for aid, cpl, ld in ad_cpls if cpl < 0.5 * med_ad_cpl]
        winners.sort(key=lambda t: t[1])
        if winners:
            top = winners[0]
            ad_name_row = (
                db.query(MetaAdsAd.name)
                .filter(
                    MetaAdsAd.organization_id == tenant.org_id,
                    MetaAdsAd.ad_id == top[0],
                )
                .first()
            )
            ad_name = (ad_name_row[0] if ad_name_row else None) or f"Ad {top[0]}"
            insights.append(
                InsightCard(
                    kind="win",
                    icon="sparkles",
                    title=f"{ad_name} beating every other ad · CPL ${top[1]:.0f}",
                    description=f"{int((1 - top[1] / med_ad_cpl) * 100)}% below the account median. Consider scaling budget into ad sets running this creative.",
                    tags=["Creative", f"{top[2]} leads"],
                    cta_label="Scale",
                    cta_action=f"ad:{top[0]}",
                )
            )

    # 5) Stale data signal
    latest = (
        db.query(func.max(MetaAdsInsightsDaily.date))
        .filter(
            MetaAdsInsightsDaily.organization_id == tenant.org_id,
            *([MetaAdsInsightsDaily.account_id == account_id] if account_id else []),
        )
        .scalar()
    )
    if latest is None:
        insights.append(
            InsightCard(
                kind="alert",
                icon="flag-triangle-right",
                title="No Meta Ads insights synced for this account",
                description="The Meta Ads sync hasn't delivered any daily insights. Check the OAuth connection and the Meta Ads Pipeline worker.",
                tags=["Sync", "Critical"],
                cta_label="Investigate",
                cta_action="connection:meta",
            )
        )
    else:
        stale_days = (datetime.utcnow() - latest).days if isinstance(latest, datetime) else (datetime.utcnow().date() - latest).days
        # Only surface a data-freshness note when the lag is large enough to
        # actually affect decisions (≥7d). Keep the copy user-facing — describe
        # impact, not internal pipeline/worker/OAuth mechanics, which are an
        # ops concern the end user can't act on. (Was nagging every account on
        # the cloned/stale dev DB with "verify the worker is running".)
        if stale_days >= 7:
            last_str = latest.strftime("%b %-d") if hasattr(latest, "strftime") else str(latest)
            insights.append(
                InsightCard(
                    kind="info",
                    icon="flag-triangle-right",
                    title="Recent data may be incomplete",
                    description=(
                        f"The latest Meta Ads data is from {last_str}. Figures for the "
                        "most recent days may be incomplete while reporting catches up."
                    ),
                    tags=["Data freshness", f"through {last_str}"],
                    cta_label=None,
                    cta_action=None,
                )
            )

    # Rank: alerts first, then wins, then warns, then info — trimmed to limit.
    def sort_key(i: InsightCard) -> tuple[int, str]:
        order = {"alert": 0, "warn": 1, "win": 2, "info": 3}
        return (order.get(i.kind, 4), i.title)

    insights.sort(key=sort_key)
    return insights[:limit]


# =============================================================================
# Ad Sets
# =============================================================================

# Meta `effective_status` values we map to a learning-pipeline label.
LEARNING_DONE = {"ACTIVE"}
LEARNING_IN_PROGRESS = {"IN_PROCESS", "LEARNING"}
LEARNING_LIMITED = {"LEARNING_LIMITED"}


def _learning_label(effective_status: Optional[str], status: Optional[str]) -> str:
    """Collapse Meta's raw statuses into done/active/limited/paused."""
    es = (effective_status or status or "").upper()
    if es in LEARNING_DONE:
        return "done"
    if es in LEARNING_IN_PROGRESS:
        return "active"
    if es in LEARNING_LIMITED:
        return "limited"
    return "paused"


class AdSetSummaryResponse(BaseModel):
    total_ad_sets: int
    active_count: int
    learning_count: int
    limited_count: int
    paused_count: int
    avg_frequency: float
    total_reach: int
    freq_target: float = 3.0
    # ABO budget aggregates (86e17zmb2). For CBO-only accounts, all three
    # collapse to is_cbo_only=True so the frontend renders the dimmed state.
    total_daily_budget_cents: Optional[int] = None
    abo_adset_count: int = 0
    is_cbo_only: bool = False


class AdSetRow(BaseModel):
    adset_id: str
    adset_name: str
    campaign_id: Optional[str]
    campaign_name: Optional[str]
    learning_label: str  # 'done' | 'active' | 'limited' | 'paused'
    audience_size: Optional[int]  # None if targeting isn't populated
    impressions: int
    reach: int
    frequency: float
    spend: float
    clicks: int
    ctr: float
    leads: int
    cpl: float
    # ABO budget fields (86e17zmb2). All Optional so CBO ad sets and
    # pre-migration environments serialize cleanly with nulls.
    daily_budget: Optional[int] = None       # cents
    lifetime_budget: Optional[int] = None    # cents
    budget_level: str = "none"               # 'adset' | 'campaign' | 'none'
    pacing_pct: Optional[float] = None       # actual / expected × 100
    pacing_status: str = "na"                # 'ok' | 'warn' | 'crit' | 'na'
    lifetime_runway_days: Optional[float] = None  # days at trailing-7d burn


class BudgetPacingRow(BaseModel):
    adset_id: str
    adset_name: str
    campaign_id: Optional[str]
    campaign_name: Optional[str]
    daily_budget: Optional[int]       # cents
    lifetime_budget: Optional[int]    # cents
    budget_type: str                  # 'daily' | 'lifetime'
    spend_window: float               # USD spent in window
    avg_daily_spend: float            # USD/day, trailing 7d
    pacing_pct: Optional[float]       # actual / expected × 100
    lifetime_runway_days: Optional[float]
    risk: str                         # 'critical' | 'warning' | 'info' | 'ok'
    spend_spark: List[float]          # last 10 daily spends (for sparkline)


class FatigueRow(BaseModel):
    adset_id: str
    adset_name: str
    campaign_name: Optional[str]
    frequency: float
    ctr_delta_pct: float  # last 7d vs prior 7d; negative = CTR dropping
    cpl: float
    days_running: int
    risk: str  # 'high' | 'med' | 'low'
    ctr_spark: List[float]  # 10 most recent daily CTRs


class FrequencyHeatmap(BaseModel):
    audiences: List[str]
    days: List[str]  # ISO dates for each column
    matrix: List[List[float]]  # [audience_idx][day_idx] → frequency


def _adset_metrics(
    db: Session,
    org_id: str,
    account_id: Optional[str],
    days: int,
    facility_accounts: Optional[list] = None,
    override_campaigns: Optional[list] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> list[dict]:
    """Aggregate per-ad-set metrics for the window, joined to MetaAdsAdSet.

    Returns a list of dicts sorted by spend desc.
    Epic 12 — facility scope via `_apply_meta_facility_scope` (None = all).
    `start_date`/`end_date` override the rolling `days` window when supplied.
    """
    start, end = _date_range(days, start_date, end_date)
    filters = [
        MetaAdsInsightsDaily.organization_id == org_id,
        MetaAdsInsightsDaily.date.between(start, end),
    ]
    if account_id:
        filters.append(MetaAdsInsightsDaily.account_id == account_id)
    _apply_meta_facility_scope(filters, MetaAdsInsightsDaily, facility_accounts, override_campaigns or [])

    rows = (
        db.query(
            MetaAdsInsightsDaily.adset_id,
            MetaAdsInsightsDaily.campaign_id,
            func.sum(MetaAdsInsightsDaily.spend).label("spend"),
            func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
            func.sum(MetaAdsInsightsDaily.reach).label("reach"),
            func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
            func.sum(
                func.coalesce(
                    MetaAdsInsightsDaily.actions.op("->")("lead").op("->>")("value").cast(Integer),
                    0,
                )
            ).label("leads"),
        )
        .filter(*filters)
        .group_by(MetaAdsInsightsDaily.adset_id, MetaAdsInsightsDaily.campaign_id)
        .all()
    )

    adset_ids = [r.adset_id for r in rows if r.adset_id]
    adset_meta: dict[str, dict] = {}
    if adset_ids:
        # Budget columns may not exist pre-migration 161, so try the wider
        # query first and fall back to the legacy column set if it fails.
        try:
            adset_query = db.query(
                MetaAdsAdSet.adset_id,
                MetaAdsAdSet.name,
                MetaAdsAdSet.status,
                MetaAdsAdSet.effective_status,
                MetaAdsAdSet.targeting,
                MetaAdsAdSet.daily_budget,
                MetaAdsAdSet.lifetime_budget,
            ).filter(
                MetaAdsAdSet.organization_id == org_id,
                MetaAdsAdSet.adset_id.in_(adset_ids),
            )
            adset_records = adset_query.all()
            has_budget_columns = True
        except Exception:
            db.rollback()
            adset_records = db.query(
                MetaAdsAdSet.adset_id,
                MetaAdsAdSet.name,
                MetaAdsAdSet.status,
                MetaAdsAdSet.effective_status,
                MetaAdsAdSet.targeting,
            ).filter(
                MetaAdsAdSet.organization_id == org_id,
                MetaAdsAdSet.adset_id.in_(adset_ids),
            ).all()
            has_budget_columns = False

        for a in adset_records:
            size = None
            t = a.targeting or {}
            # Meta returns an estimated size as int or in a `size` field;
            # tolerate either shape. Skip if we can't find it.
            try:
                if isinstance(t, dict):
                    cand = t.get("estimated_size") or t.get("audience_size")
                    if cand is not None:
                        size = int(cand)
            except (TypeError, ValueError):
                size = None
            adset_meta[a.adset_id] = {
                "name": a.name or f"Ad Set {a.adset_id}",
                "status": a.status,
                "effective_status": a.effective_status,
                "audience_size": size,
                "daily_budget": getattr(a, "daily_budget", None) if has_budget_columns else None,
                "lifetime_budget": getattr(a, "lifetime_budget", None) if has_budget_columns else None,
            }

    campaign_ids = [r.campaign_id for r in rows if r.campaign_id]
    campaign_names: dict[str, str] = {}
    campaign_has_budget: dict[str, bool] = {}
    if campaign_ids:
        for c in db.query(
            MetaAdsCampaign.campaign_id,
            MetaAdsCampaign.name,
            MetaAdsCampaign.daily_budget,
            MetaAdsCampaign.lifetime_budget,
        ).filter(
            MetaAdsCampaign.organization_id == org_id,
            MetaAdsCampaign.campaign_id.in_(campaign_ids),
        ).all():
            campaign_names[c.campaign_id] = c.name or f"Campaign {c.campaign_id}"
            campaign_has_budget[c.campaign_id] = bool(c.daily_budget or c.lifetime_budget)

    # Trailing 7-day spend per ad set for runway calculation.
    now_dt = datetime.utcnow()
    seven_d_start = now_dt - timedelta(days=7)
    avg_spend_filters = [
        MetaAdsInsightsDaily.organization_id == org_id,
        MetaAdsInsightsDaily.date.between(seven_d_start, now_dt),
    ]
    if account_id:
        avg_spend_filters.append(MetaAdsInsightsDaily.account_id == account_id)
    if adset_ids:
        avg_spend_filters.append(MetaAdsInsightsDaily.adset_id.in_(adset_ids))
    avg_spend_map: dict[str, float] = {}
    if adset_ids:
        for r in db.query(
            MetaAdsInsightsDaily.adset_id,
            func.sum(MetaAdsInsightsDaily.spend).label("s"),
        ).filter(*avg_spend_filters).group_by(MetaAdsInsightsDaily.adset_id).all():
            avg_spend_map[r.adset_id] = float(r.s or 0) / 7.0

    out: list[dict] = []
    for r in rows:
        meta = adset_meta.get(r.adset_id)
        if meta is None:
            continue
        impr = int(r.impressions or 0)
        reach = int(r.reach or 0)
        spend = float(r.spend or 0)
        clicks = int(r.clicks or 0)
        leads = int(r.leads or 0)

        daily_budget_cents = meta.get("daily_budget")
        lifetime_budget_cents = meta.get("lifetime_budget")

        # Resolve budget level. ABO wins when set; else fall back to parent
        # campaign-level budget (CBO); else 'none'.
        if daily_budget_cents or lifetime_budget_cents:
            budget_level = "adset"
        elif campaign_has_budget.get(r.campaign_id):
            budget_level = "campaign"
        else:
            budget_level = "none"

        # Pacing % at the ad-set level (only meaningful when ABO).
        # For daily: spend in window vs (daily_budget × days_in_window).
        # For lifetime: spend vs lifetime budget directly.
        pacing_pct: Optional[float] = None
        pacing_status = "na"
        if budget_level == "adset":
            if daily_budget_cents:
                expected = (daily_budget_cents / 100.0) * float(days)
                if expected > 0:
                    pacing_pct = (spend / expected) * 100.0
            elif lifetime_budget_cents:
                expected = lifetime_budget_cents / 100.0
                if expected > 0:
                    pacing_pct = (spend / expected) * 100.0
            if pacing_pct is not None:
                if 90.0 <= pacing_pct <= 110.0:
                    pacing_status = "ok"
                elif (70.0 <= pacing_pct < 90.0) or (110.0 < pacing_pct <= 125.0):
                    pacing_status = "warn"
                else:
                    pacing_status = "crit"

        # Lifetime runway: only for lifetime-budget ad sets.
        runway_days: Optional[float] = None
        if lifetime_budget_cents and budget_level == "adset":
            avg_daily = avg_spend_map.get(r.adset_id, 0.0)
            if avg_daily > 0:
                remaining = (lifetime_budget_cents / 100.0) - spend
                if remaining > 0:
                    runway_days = remaining / avg_daily

        out.append(
            {
                "adset_id": r.adset_id,
                "adset_name": meta["name"],
                "campaign_id": r.campaign_id,
                "campaign_name": campaign_names.get(r.campaign_id),
                "status": meta["status"],
                "effective_status": meta["effective_status"],
                "audience_size": meta["audience_size"],
                "impressions": impr,
                "reach": reach,
                "frequency": (impr / reach) if reach else 0.0,
                "spend": spend,
                "clicks": clicks,
                "leads": leads,
                "ctr": (clicks / impr * 100.0) if impr else 0.0,
                "cpl": (spend / leads) if leads else 0.0,
                "daily_budget": int(daily_budget_cents) if daily_budget_cents else None,
                "lifetime_budget": int(lifetime_budget_cents) if lifetime_budget_cents else None,
                "budget_level": budget_level,
                "pacing_pct": round(pacing_pct, 1) if pacing_pct is not None else None,
                "pacing_status": pacing_status,
                "lifetime_runway_days": round(runway_days, 1) if runway_days is not None else None,
                "avg_daily_spend": round(avg_spend_map.get(r.adset_id, 0.0), 2),
            }
        )
    out.sort(key=lambda d: d["spend"], reverse=True)
    return out


@router.get("/ad-sets/summary", response_model=AdSetSummaryResponse)
async def get_ad_set_summary(
    days: int = Query(30, ge=7, le=365),
    account_id: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    account_id = _strip_act(account_id)
    _fac_accounts, _fac_overrides = _facility_meta_scope(db, tenant.org_id, fctx.facility_id, resolver=resolver)
    rows = _adset_metrics(db, tenant.org_id, account_id, days, _fac_accounts, _fac_overrides, start_date, end_date)

    done = active = limited = paused = 0
    for r in rows:
        label = _learning_label(r["effective_status"], r["status"])
        if label == "done":
            done += 1
        elif label == "active":
            active += 1
        elif label == "limited":
            limited += 1
        else:
            paused += 1

    freqs = [r["frequency"] for r in rows if r["frequency"] > 0]
    avg_freq = (sum(freqs) / len(freqs)) if freqs else 0.0
    total_reach = sum(int(r["reach"] or 0) for r in rows)

    # Budget allocation tile: sum daily budgets across active ABO ad sets in
    # the window. Lifetime-only ad sets are counted in abo_adset_count but
    # don't contribute to the daily total. is_cbo_only flips when no ABO
    # budgets are set anywhere — frontend renders the dimmed CBO state.
    abo_rows = [
        r for r in rows
        if r["budget_level"] == "adset"
        and (r["effective_status"] in ("ACTIVE",) or (r["status"] or "").upper() == "ACTIVE")
    ]
    total_daily_cents = sum(int(r["daily_budget"] or 0) for r in abo_rows)
    abo_count = len(abo_rows)
    is_cbo_only = abo_count == 0 and any(
        r["budget_level"] == "campaign" for r in rows
    )

    return AdSetSummaryResponse(
        total_ad_sets=len(rows),
        active_count=done,
        learning_count=active,
        limited_count=limited,
        paused_count=paused,
        avg_frequency=round(avg_freq, 2),
        total_reach=total_reach,
        total_daily_budget_cents=total_daily_cents if abo_count else None,
        abo_adset_count=abo_count,
        is_cbo_only=is_cbo_only,
    )


@router.get("/ad-sets", response_model=List[AdSetRow])
async def get_ad_sets(
    days: int = Query(30, ge=7, le=365),
    account_id: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    account_id = _strip_act(account_id)
    _fac_accounts, _fac_overrides = _facility_meta_scope(db, tenant.org_id, fctx.facility_id, resolver=resolver)
    rows = _adset_metrics(db, tenant.org_id, account_id, days, _fac_accounts, _fac_overrides, start_date, end_date)
    if campaign_id:
        rows = [r for r in rows if r["campaign_id"] == campaign_id]
    return [
        AdSetRow(
            adset_id=r["adset_id"],
            adset_name=r["adset_name"],
            campaign_id=r["campaign_id"],
            campaign_name=r["campaign_name"],
            learning_label=_learning_label(r["effective_status"], r["status"]),
            audience_size=r["audience_size"],
            impressions=r["impressions"],
            reach=r["reach"],
            frequency=round(r["frequency"], 2),
            spend=round(r["spend"], 2),
            clicks=r["clicks"],
            ctr=round(r["ctr"], 2),
            leads=r["leads"],
            cpl=round(r["cpl"], 2),
            daily_budget=r["daily_budget"],
            lifetime_budget=r["lifetime_budget"],
            budget_level=r["budget_level"],
            pacing_pct=r["pacing_pct"],
            pacing_status=r["pacing_status"],
            lifetime_runway_days=r["lifetime_runway_days"],
        )
        for r in rows[:limit]
    ]


@router.get("/ad-sets/fatigue", response_model=List[FatigueRow])
async def get_ad_set_fatigue(
    days: int = Query(30, ge=14, le=365),
    account_id: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    limit: int = Query(10, ge=1, le=40),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Ad sets most at risk of saturation.

    Risk ranking:
    - Compute frequency over `days`.
    - Compute CTR for last 7 days vs the 7 before that — the delta is the slope
      signal. Negative CTR delta + high frequency → fatigue.
    - risk = high if freq>=4 AND ctr_delta <= -10%
             med  if freq>=3 OR  ctr_delta <= -5%
             low  otherwise
    """
    account_id = _strip_act(account_id)
    _fac_accounts, _fac_overrides = _facility_meta_scope(db, tenant.org_id, fctx.facility_id, resolver=resolver)
    base = _adset_metrics(db, tenant.org_id, account_id, days, _fac_accounts, _fac_overrides, start_date, end_date)
    if not base:
        return []

    now = datetime.utcnow()
    recent_start = now - timedelta(days=7)
    prior_start = now - timedelta(days=14)

    # Per-adset CTR in the two 7-day windows
    filters_recent = [
        MetaAdsInsightsDaily.organization_id == tenant.org_id,
        MetaAdsInsightsDaily.date.between(recent_start, now),
    ]
    filters_prior = [
        MetaAdsInsightsDaily.organization_id == tenant.org_id,
        MetaAdsInsightsDaily.date.between(prior_start, recent_start - timedelta(days=1)),
    ]
    if account_id:
        filters_recent.append(MetaAdsInsightsDaily.account_id == account_id)
        filters_prior.append(MetaAdsInsightsDaily.account_id == account_id)

    def _ctr_map(filters):
        rows = db.query(
            MetaAdsInsightsDaily.adset_id,
            func.sum(MetaAdsInsightsDaily.impressions).label("impr"),
            func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
        ).filter(*filters).group_by(MetaAdsInsightsDaily.adset_id).all()
        out = {}
        for r in rows:
            impr = int(r.impr or 0)
            clicks = int(r.clicks or 0)
            if impr:
                out[r.adset_id] = (clicks / impr) * 100.0
        return out

    ctr_recent = _ctr_map(filters_recent)
    ctr_prior = _ctr_map(filters_prior)

    # Daily CTR for sparkline (last 10 days)
    spark_start = now - timedelta(days=10)
    spark_filters = [
        MetaAdsInsightsDaily.organization_id == tenant.org_id,
        MetaAdsInsightsDaily.date.between(spark_start, now),
    ]
    if account_id:
        spark_filters.append(MetaAdsInsightsDaily.account_id == account_id)
    spark_rows = db.query(
        MetaAdsInsightsDaily.adset_id,
        cast(MetaAdsInsightsDaily.date, Date).label("d"),
        func.sum(MetaAdsInsightsDaily.impressions).label("impr"),
        func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
    ).filter(*spark_filters).group_by(
        MetaAdsInsightsDaily.adset_id,
        cast(MetaAdsInsightsDaily.date, Date),
    ).all()
    spark_by_adset: dict[str, dict] = {}
    for r in spark_rows:
        impr = int(r.impr or 0)
        clicks = int(r.clicks or 0)
        ctr = (clicks / impr * 100.0) if impr else 0.0
        spark_by_adset.setdefault(r.adset_id, {})[r.d.isoformat()] = ctr

    # Days running = days since first insight in window
    first_date_rows = db.query(
        MetaAdsInsightsDaily.adset_id,
        func.min(MetaAdsInsightsDaily.date).label("first_date"),
    ).filter(
        MetaAdsInsightsDaily.organization_id == tenant.org_id,
        *([MetaAdsInsightsDaily.account_id == account_id] if account_id else []),
    ).group_by(MetaAdsInsightsDaily.adset_id).all()
    days_running_map = {
        r.adset_id: (now - r.first_date).days if r.first_date else 0 for r in first_date_rows
    }

    out: list[FatigueRow] = []
    for r in base:
        freq = r["frequency"]
        if freq < 2.5:
            continue  # ignore low-frequency ad sets
        recent = ctr_recent.get(r["adset_id"], 0.0)
        prior = ctr_prior.get(r["adset_id"], 0.0)
        delta = ((recent - prior) / prior * 100.0) if prior else 0.0
        # Risk tier
        if freq >= 4 and delta <= -10:
            risk = "high"
        elif freq >= 3 or delta <= -5:
            risk = "med"
        else:
            risk = "low"

        # Sparkline: last 10 daily CTRs, filling gaps with 0
        spark: List[float] = []
        adset_spark = spark_by_adset.get(r["adset_id"], {})
        for i in range(10, 0, -1):
            d = (now - timedelta(days=i)).date().isoformat()
            spark.append(round(adset_spark.get(d, 0.0), 2))

        out.append(
            FatigueRow(
                adset_id=r["adset_id"],
                adset_name=r["adset_name"],
                campaign_name=r["campaign_name"],
                frequency=round(freq, 2),
                ctr_delta_pct=round(delta, 1),
                cpl=round(r["cpl"], 2),
                days_running=days_running_map.get(r["adset_id"], 0),
                risk=risk,
                ctr_spark=spark,
            )
        )

    # Rank: high risk first, then largest |delta|, then frequency
    risk_order = {"high": 0, "med": 1, "low": 2}
    out.sort(key=lambda f: (risk_order.get(f.risk, 3), f.ctr_delta_pct, -f.frequency))
    return out[:limit]


@router.get("/ad-sets/budget-pacing", response_model=List[BudgetPacingRow])
async def get_ad_set_budget_pacing(
    days: int = Query(30, ge=7, le=365),
    account_id: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    limit: int = Query(8, ge=1, le=40),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """ABO ad sets ranked by budget pacing risk.

    Risk tiers (see ClickUp 86e17zmb2):
    - critical: pacing >125% with >50% of window remaining, OR lifetime
                runway <3 days at trailing-7d burn.
    - warning:  pacing <70% with >50% of window remaining, OR lifetime
                runway 3–7 days.
    - info:     pacing 111–125% or 70–89% (mild drift).
    - ok:       90–110% pacing, no runway concern.

    Excludes CBO-only ad sets (budget_level != 'adset'); for CBO accounts
    the panel hides itself frontend-side.
    """
    account_id = _strip_act(account_id)
    _fac_accounts, _fac_overrides = _facility_meta_scope(db, tenant.org_id, fctx.facility_id, resolver=resolver)
    base = _adset_metrics(db, tenant.org_id, account_id, days, _fac_accounts, _fac_overrides, start_date, end_date)
    if not base:
        return []

    abo_only = [r for r in base if r["budget_level"] == "adset"]
    if not abo_only:
        return []

    # Daily spend sparkline for last 10 days
    now = datetime.utcnow()
    spark_start = now - timedelta(days=10)
    spark_filters = [
        MetaAdsInsightsDaily.organization_id == tenant.org_id,
        MetaAdsInsightsDaily.date.between(spark_start, now),
    ]
    if account_id:
        spark_filters.append(MetaAdsInsightsDaily.account_id == account_id)
    spark_rows = db.query(
        MetaAdsInsightsDaily.adset_id,
        cast(MetaAdsInsightsDaily.date, Date).label("d"),
        func.sum(MetaAdsInsightsDaily.spend).label("s"),
    ).filter(*spark_filters).group_by(
        MetaAdsInsightsDaily.adset_id,
        cast(MetaAdsInsightsDaily.date, Date),
    ).all()
    spark_by_adset: dict[str, dict] = {}
    for r in spark_rows:
        spark_by_adset.setdefault(r.adset_id, {})[r.d.isoformat()] = float(r.s or 0)

    # Window-remaining heuristic: assume the window is rolling, so we treat
    # >50% remaining as "early days" — use first 7 days as proxy threshold.
    # For lifetime-budget ad sets we have a real runway metric, which is
    # always more authoritative than this heuristic.
    out: list[BudgetPacingRow] = []
    for r in abo_only:
        pacing = r["pacing_pct"]
        runway = r["lifetime_runway_days"]
        budget_type = "lifetime" if r["lifetime_budget"] else "daily"

        risk = "ok"
        # Lifetime runway dominates classification when present.
        if runway is not None:
            if runway < 3:
                risk = "critical"
            elif runway < 7:
                risk = "warning"
        # Pacing-based fallback / overlay.
        if pacing is not None:
            if pacing > 125 or pacing < 70:
                risk = "critical" if risk != "critical" else risk
            elif pacing > 110 or pacing < 90:
                if risk == "ok":
                    risk = "info"

        # Build sparkline (oldest → newest, fill gaps with 0)
        spark: List[float] = []
        adset_spark = spark_by_adset.get(r["adset_id"], {})
        for i in range(10, 0, -1):
            d = (now - timedelta(days=i)).date().isoformat()
            spark.append(round(adset_spark.get(d, 0.0), 2))

        out.append(
            BudgetPacingRow(
                adset_id=r["adset_id"],
                adset_name=r["adset_name"],
                campaign_id=r["campaign_id"],
                campaign_name=r["campaign_name"],
                daily_budget=r["daily_budget"],
                lifetime_budget=r["lifetime_budget"],
                budget_type=budget_type,
                spend_window=round(r["spend"], 2),
                avg_daily_spend=r["avg_daily_spend"],
                pacing_pct=pacing,
                lifetime_runway_days=runway,
                risk=risk,
                spend_spark=spark,
            )
        )

    # Sort: critical → warning → info → ok, then largest spend.
    risk_order = {"critical": 0, "warning": 1, "info": 2, "ok": 3}
    out.sort(key=lambda f: (risk_order.get(f.risk, 4), -f.spend_window))
    # Drop 'ok' tier from the watchlist (panel surfaces risky rows only).
    risky = [r for r in out if r.risk != "ok"]
    return risky[:limit]


@router.get("/ad-sets/frequency-heatmap", response_model=FrequencyHeatmap)
async def get_frequency_heatmap(
    account_id: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    top_n: int = Query(7, ge=3, le=15),
    days: int = Query(10, ge=5, le=30),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Top N ad sets × last `days` days frequency heatmap.

    Row = ad set (top by recent spend), column = day. Cell = frequency
    (impressions/reach) for that ad set on that day. Proxy for the mockup's
    'audience × day' heatmap since Meta doesn't expose per-audience-segment
    daily breakdowns in our pipeline.
    """
    account_id = _strip_act(account_id)
    now = datetime.utcnow()
    start = now - timedelta(days=days)

    filters = [
        MetaAdsInsightsDaily.organization_id == tenant.org_id,
        MetaAdsInsightsDaily.date.between(start, now),
    ]
    if account_id:
        filters.append(MetaAdsInsightsDaily.account_id == account_id)
    _fac_accounts, _fac_overrides = _facility_meta_scope(db, tenant.org_id, fctx.facility_id, resolver=resolver)
    _apply_meta_facility_scope(filters, MetaAdsInsightsDaily, _fac_accounts, _fac_overrides)

    # Rank ad sets by total spend in window to pick the top N
    ranked = db.query(
        MetaAdsInsightsDaily.adset_id,
        func.sum(MetaAdsInsightsDaily.spend).label("spend"),
    ).filter(*filters).group_by(MetaAdsInsightsDaily.adset_id).order_by(
        func.sum(MetaAdsInsightsDaily.spend).desc()
    ).limit(top_n).all()
    top_ids = [r.adset_id for r in ranked if r.adset_id]
    if not top_ids:
        return FrequencyHeatmap(audiences=[], days=[], matrix=[])

    # Ad-set names
    name_map = {
        a.adset_id: a.name or f"Ad Set {a.adset_id}"
        for a in db.query(MetaAdsAdSet.adset_id, MetaAdsAdSet.name)
        .filter(
            MetaAdsAdSet.organization_id == tenant.org_id,
            MetaAdsAdSet.adset_id.in_(top_ids),
        )
        .all()
    }

    # Daily freq per top ad set
    daily = db.query(
        MetaAdsInsightsDaily.adset_id,
        cast(MetaAdsInsightsDaily.date, Date).label("d"),
        func.sum(MetaAdsInsightsDaily.impressions).label("impr"),
        func.sum(MetaAdsInsightsDaily.reach).label("reach"),
    ).filter(
        *filters, MetaAdsInsightsDaily.adset_id.in_(top_ids),
    ).group_by(
        MetaAdsInsightsDaily.adset_id,
        cast(MetaAdsInsightsDaily.date, Date),
    ).all()

    # Build day list (oldest → newest)
    day_list: List[str] = []
    for i in range(days, 0, -1):
        day_list.append((now - timedelta(days=i - 1)).date().isoformat())

    # Populate matrix
    freq_map: dict[str, dict[str, float]] = {aid: {} for aid in top_ids}
    for r in daily:
        impr = int(r.impr or 0)
        reach = int(r.reach or 0)
        if reach:
            freq_map[r.adset_id][r.d.isoformat()] = impr / reach

    matrix: List[List[float]] = []
    audiences: List[str] = []
    for aid in top_ids:
        audiences.append(name_map.get(aid, f"Ad Set {aid}"))
        row = [round(freq_map[aid].get(day, 0.0), 2) for day in day_list]
        matrix.append(row)

    return FrequencyHeatmap(audiences=audiences, days=day_list, matrix=matrix)


# =============================================================================
# Ads
# =============================================================================

class FormatMixRow(BaseModel):
    format: str  # normalised media_type (video / image / carousel / unknown)
    spend: float
    spend_pct: float  # share of total spend
    ads: int         # number of distinct ads in this bucket
    cpl: float       # weighted avg CPL
    ctr: float       # weighted avg CTR


class BestFormat(BaseModel):
    format: str
    cpl: float
    cpl_vs_avg_pct: float  # negative = cheaper than average


class RotationBucket(BaseModel):
    bucket: str  # 'fresh' | 'stable' | 'fatigued'
    count: int
    threshold_days: str  # display hint


class RotationHealth(BaseModel):
    total_ads: int
    fatigued_count: int
    buckets: List[RotationBucket]


@router.get("/ads/format-mix", response_model=List[FormatMixRow])
async def get_ads_format_mix(
    days: int = Query(30, ge=7, le=365),
    account_id: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Spend / CPL / CTR grouped by ad media_type.

    Joins insights → ads → creatives to get media_type. 'carousel' is detected
    from the object_story_spec structure when media_type is missing.
    """
    account_id = _strip_act(account_id)
    start, end = _date_range(days, start_date, end_date)

    filters = [
        MetaAdsInsightsDaily.organization_id == tenant.org_id,
        MetaAdsInsightsDaily.date.between(start, end),
    ]
    if account_id:
        filters.append(MetaAdsInsightsDaily.account_id == account_id)
    _fac_accounts, _fac_overrides = _facility_meta_scope(db, tenant.org_id, fctx.facility_id, resolver=resolver)
    _apply_meta_facility_scope(filters, MetaAdsInsightsDaily, _fac_accounts, _fac_overrides)

    rows = (
        db.query(
            MetaAdsInsightsDaily.ad_id,
            func.sum(MetaAdsInsightsDaily.spend).label("spend"),
            func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
            func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
            func.sum(
                func.coalesce(
                    MetaAdsInsightsDaily.actions.op("->")("lead").op("->>")("value").cast(Integer),
                    0,
                )
            ).label("leads"),
        )
        .filter(*filters)
        .group_by(MetaAdsInsightsDaily.ad_id)
        .all()
    )

    ad_ids = [r.ad_id for r in rows if r.ad_id]
    media_by_ad: dict[str, str] = {}
    if ad_ids:
        # Pipeline often leaves MetaAdsAd.media_type NULL even when the
        # creative knows the type. Coalesce with MetaAdsCreative.creative_type
        # via the creative_id FK so we don't bucket everything as 'unknown'.
        from app.models.sqlalchemy_models import MetaAdsCreative
        for a in db.query(
            MetaAdsAd.ad_id,
            func.coalesce(MetaAdsAd.media_type, MetaAdsCreative.creative_type).label('media_type'),
        ).outerjoin(
            MetaAdsCreative, MetaAdsAd.creative_id == MetaAdsCreative.creative_id,
        ).filter(
            MetaAdsAd.organization_id == tenant.org_id,
            MetaAdsAd.ad_id.in_(ad_ids),
        ).all():
            mt = (a.media_type or "unknown").lower()
            media_by_ad[a.ad_id] = mt

    # Bucket by format
    buckets: dict[str, dict[str, float]] = {}
    for r in rows:
        fmt = media_by_ad.get(r.ad_id, "unknown")
        b = buckets.setdefault(fmt, {"spend": 0.0, "impr": 0, "clicks": 0, "leads": 0, "ads": set()})
        b["spend"] += float(r.spend or 0)
        b["impr"] += int(r.impressions or 0)
        b["clicks"] += int(r.clicks or 0)
        b["leads"] += int(r.leads or 0)
        b["ads"].add(r.ad_id)

    total_spend = sum(b["spend"] for b in buckets.values())
    out: List[FormatMixRow] = []
    for fmt, b in buckets.items():
        out.append(
            FormatMixRow(
                format=fmt,
                spend=round(b["spend"], 2),
                spend_pct=round((b["spend"] / total_spend * 100.0) if total_spend else 0.0, 1),
                ads=len(b["ads"]),
                cpl=round((b["spend"] / b["leads"]) if b["leads"] else 0.0, 2),
                ctr=round((b["clicks"] / b["impr"] * 100.0) if b["impr"] else 0.0, 2),
            )
        )
    out.sort(key=lambda r: r.spend, reverse=True)
    return out


@router.get("/ads/rotation-health", response_model=RotationHealth)
async def get_ads_rotation_health(
    days: int = Query(30, ge=14, le=365),
    account_id: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Classify ads by creative age.

    - fresh   → first insight within last 7 days
    - stable  → 7-21 days running
    - fatigued → >21 days running AND last-7-day CTR dropped ≥5% vs the
      preceding 7 days
    """
    account_id = _strip_act(account_id)
    start, end = _date_range(days, start_date, end_date)
    now = end

    filters = [
        MetaAdsInsightsDaily.organization_id == tenant.org_id,
        MetaAdsInsightsDaily.date.between(start, end),
    ]
    if account_id:
        filters.append(MetaAdsInsightsDaily.account_id == account_id)
    _fac_accounts, _fac_overrides = _facility_meta_scope(db, tenant.org_id, fctx.facility_id, resolver=resolver)
    _apply_meta_facility_scope(filters, MetaAdsInsightsDaily, _fac_accounts, _fac_overrides)

    # First-insight date per ad
    first_rows = db.query(
        MetaAdsInsightsDaily.ad_id,
        func.min(MetaAdsInsightsDaily.date).label("first_date"),
    ).filter(*filters).group_by(MetaAdsInsightsDaily.ad_id).all()

    # Recent & prior 7-day CTR per ad (for fatigue classification)
    recent_start = now - timedelta(days=7)
    prior_start = now - timedelta(days=14)

    def _ctr_map(start_d: datetime, end_d: datetime) -> dict[str, float]:
        rows = db.query(
            MetaAdsInsightsDaily.ad_id,
            func.sum(MetaAdsInsightsDaily.impressions).label("impr"),
            func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
        ).filter(
            MetaAdsInsightsDaily.organization_id == tenant.org_id,
            MetaAdsInsightsDaily.date.between(start_d, end_d),
            *([MetaAdsInsightsDaily.account_id == account_id] if account_id else []),
        ).group_by(MetaAdsInsightsDaily.ad_id).all()
        return {
            r.ad_id: (int(r.clicks or 0) / int(r.impr) * 100.0) if r.impr else 0.0
            for r in rows
        }

    ctr_recent = _ctr_map(recent_start, now)
    ctr_prior = _ctr_map(prior_start, recent_start - timedelta(days=1))

    fresh = stable = fatigued = 0
    for r in first_rows:
        if not r.first_date:
            continue
        age_days = (now - r.first_date).days
        if age_days < 7:
            fresh += 1
        elif age_days <= 21:
            stable += 1
        else:
            # Fatigue requires a measurable CTR drop
            recent = ctr_recent.get(r.ad_id, 0.0)
            prior = ctr_prior.get(r.ad_id, 0.0)
            delta = ((recent - prior) / prior * 100.0) if prior else 0.0
            if delta <= -5:
                fatigued += 1
            else:
                stable += 1

    total = fresh + stable + fatigued
    return RotationHealth(
        total_ads=total,
        fatigued_count=fatigued,
        buckets=[
            RotationBucket(bucket="fresh", count=fresh, threshold_days="<7d"),
            RotationBucket(bucket="stable", count=stable, threshold_days="7-21d"),
            RotationBucket(bucket="fatigued", count=fatigued, threshold_days=">21d, CTR dropping"),
        ],
    )


# =============================================================================
# Leads
# =============================================================================

class LeadSummary(BaseModel):
    new_count: int       # status == 'new'
    qualified_count: int # status == 'qualified'
    admitted_count: int  # status == 'promoted' or 'admitted'
    disqualified_count: int  # status == 'disqualified' or 'archived'
    total_count: int


class LeadSourceRow(BaseModel):
    source: str       # e.g. "Detox · Conversion" — best available label
    campaign_id: str  # Meta campaign_id, used for drilldown filtering
    leads: int        # total leads attributed to this source
    qualified: int
    admitted: int
    cpl: float        # spend / leads from insights, joined by campaign_id


@router.get("/leads/summary", response_model=LeadSummary)
async def get_leads_summary(
    days: int = Query(30, ge=1, le=365),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Lead pipeline stage counts over the last `days`."""
    from app.models.sqlalchemy_models import OrganizationMetaLead

    start = datetime.utcnow() - timedelta(days=days)
    lead_q = db.query(
        OrganizationMetaLead.status,
        func.count(OrganizationMetaLead.id).label("count"),
    ).filter(
        OrganizationMetaLead.organization_id == tenant.org_id,
        OrganizationMetaLead.created_at >= start,
    )
    # Epic 12 — scope leads to the facility's campaigns.
    lead_q = derive_meta_leads_facility(lead_q, fctx.facility_id, resolver)
    rows = lead_q.group_by(OrganizationMetaLead.status).all()

    counts = {r.status: int(r.count or 0) for r in rows}
    new_count = counts.get("new", 0) + counts.get("contacted", 0)
    qualified_count = counts.get("qualified", 0)
    admitted_count = counts.get("promoted", 0) + counts.get("admitted", 0)
    disqualified_count = counts.get("disqualified", 0) + counts.get("archived", 0)
    total = sum(counts.values())

    return LeadSummary(
        new_count=new_count,
        qualified_count=qualified_count,
        admitted_count=admitted_count,
        disqualified_count=disqualified_count,
        total_count=total,
    )


@router.get("/leads/source-attribution", response_model=List[LeadSourceRow])
async def get_leads_source_attribution(
    days: int = Query(30, ge=7, le=365),
    account_id: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    limit: int = Query(8, ge=1, le=20),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Top Meta-attributed campaigns ranked by lead count, with qualified+admitted depth.

    Source label = campaign_name. CPL joins from daily insights (same window).
    """
    account_id = _strip_act(account_id)
    from app.models.sqlalchemy_models import OrganizationMetaLead

    start = datetime.utcnow() - timedelta(days=days)

    lead_q = (
        db.query(
            OrganizationMetaLead.campaign_id,
            OrganizationMetaLead.campaign_name,
            OrganizationMetaLead.status,
            func.count(OrganizationMetaLead.id).label("count"),
        )
        .filter(
            OrganizationMetaLead.organization_id == tenant.org_id,
            OrganizationMetaLead.created_at >= start,
            OrganizationMetaLead.campaign_id.isnot(None),
        )
        .group_by(
            OrganizationMetaLead.campaign_id,
            OrganizationMetaLead.campaign_name,
            OrganizationMetaLead.status,
        )
    )
    # Epic 12 — scope leads to the facility's campaigns.
    lead_q = derive_meta_leads_facility(lead_q, fctx.facility_id, resolver)
    lead_rows = lead_q.all()

    # Fold into per-campaign counts
    by_campaign: dict[str, dict] = {}
    for r in lead_rows:
        cid = r.campaign_id or "unknown"
        slot = by_campaign.setdefault(
            cid,
            {
                "campaign_id": cid,
                "campaign_name": r.campaign_name or f"Campaign {cid}",
                "leads": 0,
                "qualified": 0,
                "admitted": 0,
            },
        )
        slot["leads"] += int(r.count or 0)
        if r.status in ("qualified",):
            slot["qualified"] += int(r.count or 0)
        if r.status in ("promoted", "admitted"):
            slot["admitted"] += int(r.count or 0)
            slot["qualified"] += int(r.count or 0)  # admitted rolls up into qualified

    if not by_campaign:
        return []

    # Join spend per campaign to compute CPL
    filters = [
        MetaAdsInsightsDaily.organization_id == tenant.org_id,
        MetaAdsInsightsDaily.date >= start,
        MetaAdsInsightsDaily.campaign_id.in_(list(by_campaign.keys())),
    ]
    if account_id:
        filters.append(MetaAdsInsightsDaily.account_id == account_id)
    spend_rows = db.query(
        MetaAdsInsightsDaily.campaign_id,
        func.sum(MetaAdsInsightsDaily.spend).label("spend"),
    ).filter(*filters).group_by(MetaAdsInsightsDaily.campaign_id).all()
    spend_map = {r.campaign_id: float(r.spend or 0) for r in spend_rows}

    out: list[LeadSourceRow] = []
    for slot in by_campaign.values():
        spend = spend_map.get(slot["campaign_id"], 0.0)
        leads = slot["leads"]
        cpl = (spend / leads) if leads else 0.0
        out.append(
            LeadSourceRow(
                source=slot["campaign_name"],
                campaign_id=slot["campaign_id"],
                leads=leads,
                qualified=slot["qualified"],
                admitted=slot["admitted"],
                cpl=round(cpl, 2),
            )
        )
    out.sort(key=lambda r: r.leads, reverse=True)
    return out[:limit]
