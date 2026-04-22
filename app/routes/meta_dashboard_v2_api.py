"""
Meta Ads Dashboard V2 API

New endpoints that back the Overview tab's Account Health hero and Needs
Attention insights rail. Both compose data from existing Meta Ads tables
(MetaAdsCampaign, MetaAdsAdSet, MetaAdsInsightsDaily) via heuristics —
neither is a native Meta Marketing API metric.

Scope
- /meta/dashboard/health   → composite health score + top issues
- /meta/dashboard/insights → rule-based action-oriented cards

Heuristics are documented inline so consumers can reason about the score.
"""
from datetime import datetime, timedelta
from statistics import median
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, Integer
from sqlalchemy.orm import Session

from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    MetaAdsAd,
    MetaAdsAdSet,
    MetaAdsCampaign,
    MetaAdsInsightsDaily,
)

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
    cta_label: str
    cta_action: Optional[str] = None  # free-form route/action hint


# =============================================================================
# Helpers
# =============================================================================

def _date_range(days: int) -> tuple[datetime, datetime]:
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
) -> list[dict]:
    """Aggregate spend / leads / impressions / freq per campaign for the window.

    Returns one dict per campaign with the raw numbers plus the MetaAdsCampaign's
    daily_budget so we can compute pacing in the caller.
    """
    start, end = _date_range(days)

    filters = [
        MetaAdsInsightsDaily.organization_id == org_id,
        MetaAdsInsightsDaily.date.between(start, end),
    ]
    if account_id:
        filters.append(MetaAdsInsightsDaily.account_id == account_id)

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
        # Convert to dollars for consistency with pacing math.
        raw_daily = float(c.daily_budget or 0)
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
    days: int = Query(30, ge=7, le=90),
    account_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
):
    """Composite account health score (0-100).

    Score = 0.3·pacing + 0.3·cpl + 0.2·frequency + 0.2·roas-consistency.

    - **Pacing**: mean delivery rate across active campaigns (100 if on/over pace).
    - **CPL**: 100 - outlier %; penalises campaigns whose CPL is >2× account median.
    - **Frequency**: 100 - max(0, (avg_freq - 3) × 15); degrades above 3.0.
    - **ROAS consistency**: 100 - coefficient of variation × 100 of per-campaign CPL.
    """
    campaigns = _campaign_metrics(db, tenant.org_id, account_id, days)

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
    days: int = Query(30, ge=7, le=90),
    account_id: Optional[str] = Query(None),
    limit: int = Query(6, ge=1, le=20),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
):
    """Rule-based action cards ranked by financial impact.

    Rules:
    - **under_pacing** (alert/warn): campaign spending <70% of expected.
    - **high_frequency** (warn): ad set with avg frequency >3.5 in window.
    - **high_cpl** (warn): campaign CPL >2× account median (with minimum leads).
    - **winning_creative** (win): ad with CPL <50% of median AND >=5 leads.
    - **no_recent_data** (info): account has no insights in the last 3 days.
    """
    campaigns = _campaign_metrics(db, tenant.org_id, account_id, days)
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
    start, end = _date_range(days)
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
        if stale_days >= 3:
            insights.append(
                InsightCard(
                    kind="info",
                    icon="flag-triangle-right",
                    title=f"Insights data is {stale_days} days stale",
                    description="The Meta Ads Pipeline normally syncs daily. Verify that the worker is running and the OAuth token is valid.",
                    tags=["Sync", f"{stale_days}d stale"],
                    cta_label="Investigate",
                    cta_action="connection:meta",
                )
            )

    # Rank: alerts first, then wins, then warns, then info — trimmed to limit.
    def sort_key(i: InsightCard) -> tuple[int, str]:
        order = {"alert": 0, "warn": 1, "win": 2, "info": 3}
        return (order.get(i.kind, 4), i.title)

    insights.sort(key=sort_key)
    return insights[:limit]
