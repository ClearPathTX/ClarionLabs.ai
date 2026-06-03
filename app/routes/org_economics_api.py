"""Org economic targets + back-calculation API (Epic 12 — benchmarks economics).

The facility owner sets org-wide *business* anchors — what an admit may cost,
how many admits/month they need, the expected lead→admit rate, a spend ceiling.
Clarion back-calculates acceptable upstream costs (CPL/CPC ceilings), the lead
volume required to hit the admit goal, and a suggested monthly budget, using the
org's own measured funnel conversion rates. This lets the analyst/dashboards
judge metrics against the customer's economics rather than the generic rubric.

Surface (all admin-only, under /saas):
  GET    /saas/org-economics                  All active anchors + derived ceilings
  PUT    /saas/org-economics/{metric}         Upsert an anchor
  DELETE /saas/org-economics/{metric}         Clear an anchor

ORG-WIDE only. Anchors are current-only (not versioned); log_audit records
change history.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.feature_gate import require_admin_role
from app.core.tenant import TenantContext
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    CampaignPerformance,
    CRMEnhancement,
    OrgEconomicTarget,
)
from app.services.audit_service import (
    ACTION_CREATE,
    ACTION_DELETE,
    ACTION_UPDATE,
    get_client_ip,
    log_audit,
)


router = APIRouter(prefix="/saas/org-economics", tags=["Org Economics"])


# Anchor metric ids + their unit, for validation and UI rendering. Kept here
# (not in kpi_baselines) because these are owner economic inputs, not bands.
SUPPORTED_ECONOMIC_METRICS: dict[str, str] = {
    "target_cost_per_admit": "usd",     # max profitable cost to acquire an admit
    "monthly_admit_goal": "count",      # admits/month the owner needs
    "target_admit_rate": "percent",     # expected lead→admit %
    "spend_cap": "usd",                 # monthly budget ceiling
}


class EconomicTargetPayload(BaseModel):
    target_value: float = Field(gt=0, description="Positive target value")


class EconomicTargetOut(BaseModel):
    metric: str
    target_value: float
    unit: str


# =============================================================================
# Back-calculation
# =============================================================================


def _measured_rates(db: Session, org_id: str, lookback_days: int = 90) -> dict:
    """The org's recent measured funnel rates, used to back-calc ceilings.

    Reads campaign spend/clicks (CampaignPerformance) and lead/admit counts
    (CRMEnhancement) over the lookback window. Returns rates as fractions (0..1) plus
    the raw counts. Every rate guards divide-by-zero by returning None when the
    denominator is empty — the caller treats None as "not enough data".
    """
    since = date.today() - timedelta(days=lookback_days)

    ads = (
        db.query(
            func.coalesce(func.sum(CampaignPerformance.clicks), 0).label("clicks"),
            func.coalesce(func.sum(CampaignPerformance.cost_micros), 0).label("cost_micros"),
        )
        .filter(
            CampaignPerformance.organization_id == org_id,
            CampaignPerformance.date >= since,
        )
        .one()
    )
    clicks = int(ads.clicks or 0)
    spend = float(ads.cost_micros or 0) / 1_000_000

    leads = (
        db.query(func.count(CRMEnhancement.id))
        .filter(CRMEnhancement.organization_id == org_id, CRMEnhancement.created_at >= since)
        .scalar()
    ) or 0
    admits = (
        db.query(func.count(CRMEnhancement.id))
        .filter(
            CRMEnhancement.organization_id == org_id,
            CRMEnhancement.admitted == True,  # noqa: E712
            CRMEnhancement.created_at >= since,
        )
        .scalar()
    ) or 0

    return {
        "lookback_days": lookback_days,
        "clicks": clicks,
        "spend": round(spend, 2),
        "leads": int(leads),
        "admits": int(admits),
        "click_to_lead": (leads / clicks) if clicks else None,
        "lead_to_admit": (admits / leads) if leads else None,
    }


def _back_calc(anchors: dict[str, float], rates: dict) -> dict:
    """Derive acceptable upstream ceilings + volumes from the anchors and the
    org's measured rates. Pure function — no I/O. Returns None for any output
    that can't be computed (missing anchor or zero-rate denominator), so the UI
    shows "set a target" / "not enough data" instead of a misleading number.

    Math:
      acceptable CPL = target_cost_per_admit × lead_to_admit_rate
      acceptable CPC = acceptable CPL × click_to_lead_rate
      required leads/mo = monthly_admit_goal ÷ lead_to_admit_rate
      suggested budget/mo = monthly_admit_goal × target_cost_per_admit
    target_admit_rate (owner's expectation) overrides the measured lead_to_admit
    for the CPL math when set — it's the rate they're aiming for.
    """
    cpa = anchors.get("target_cost_per_admit")
    admit_goal = anchors.get("monthly_admit_goal")
    target_rate_pct = anchors.get("target_admit_rate")

    # Prefer the owner's target lead→admit rate; fall back to measured.
    lead_to_admit = None
    if target_rate_pct is not None:
        lead_to_admit = target_rate_pct / 100.0
    elif rates.get("lead_to_admit") is not None:
        lead_to_admit = rates["lead_to_admit"]

    click_to_lead = rates.get("click_to_lead")

    acceptable_cpl = None
    if cpa is not None and lead_to_admit:
        acceptable_cpl = round(cpa * lead_to_admit, 2)

    acceptable_cpc = None
    if acceptable_cpl is not None and click_to_lead:
        acceptable_cpc = round(acceptable_cpl * click_to_lead, 2)

    required_leads = None
    if admit_goal is not None and lead_to_admit:
        required_leads = round(admit_goal / lead_to_admit)

    suggested_budget = None
    if admit_goal is not None and cpa is not None:
        suggested_budget = round(admit_goal * cpa)

    return {
        "lead_to_admit_rate_used": round(lead_to_admit * 100, 2) if lead_to_admit else None,
        "lead_to_admit_source": (
            "target" if target_rate_pct is not None
            else ("measured" if rates.get("lead_to_admit") is not None else None)
        ),
        "acceptable_cost_per_lead": acceptable_cpl,
        "acceptable_cost_per_click": acceptable_cpc,
        "required_leads_per_month": required_leads,
        "suggested_monthly_budget": suggested_budget,
    }


# =============================================================================
# Endpoints
# =============================================================================


def _active_anchors(db: Session, org_id: str) -> dict[str, float]:
    rows = (
        db.query(OrgEconomicTarget)
        .filter(
            OrgEconomicTarget.organization_id == org_id,
            OrgEconomicTarget.is_active == True,  # noqa: E712
        )
        .all()
    )
    return {r.metric: float(r.target_value) for r in rows}


@router.get("")
async def get_org_economics(
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """All active anchors + the derived ceilings/volumes Clarion back-calculates."""
    anchors = _active_anchors(db, ctx.org_id)
    rates = _measured_rates(db, ctx.org_id)
    derived = _back_calc(anchors, rates)
    return {
        "metrics": {
            m: {"target_value": anchors[m], "unit": SUPPORTED_ECONOMIC_METRICS[m]}
            for m in anchors
            if m in SUPPORTED_ECONOMIC_METRICS
        },
        "supported": SUPPORTED_ECONOMIC_METRICS,
        "measured_rates": rates,
        "derived": derived,
    }


@router.put("/{metric}")
async def upsert_org_economic(
    metric: str,
    payload: EconomicTargetPayload,
    request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Set an org economic anchor."""
    if metric not in SUPPORTED_ECONOMIC_METRICS:
        raise HTTPException(
            status_code=422,
            detail=f"metric must be one of {', '.join(sorted(SUPPORTED_ECONOMIC_METRICS))}",
        )
    existing = (
        db.query(OrgEconomicTarget)
        .filter(
            OrgEconomicTarget.organization_id == ctx.org_id,
            OrgEconomicTarget.metric == metric,
            OrgEconomicTarget.is_active == True,  # noqa: E712
        )
        .first()
    )
    created = existing is None
    if existing:
        existing.target_value = Decimal(str(payload.target_value))
        existing.updated_at = datetime.utcnow()
        row = existing
    else:
        row = OrgEconomicTarget(
            id=str(uuid.uuid4()),
            organization_id=ctx.org_id,
            metric=metric,
            target_value=Decimal(str(payload.target_value)),
            is_active=True,
            created_by_user_id=ctx.user.id if ctx.user else None,
        )
        db.add(row)
    db.commit()
    db.refresh(row)
    log_audit(
        db, ctx.org_id, ctx.user.id if ctx.user else None,
        ACTION_CREATE if created else ACTION_UPDATE,
        "org_economic_target", resource_id=str(row.id),
        ip_address=get_client_ip(request),
        changes={"metric": metric, "target_value": str(payload.target_value)},
    )
    db.commit()
    return EconomicTargetOut(
        metric=row.metric,
        target_value=float(row.target_value),
        unit=SUPPORTED_ECONOMIC_METRICS[metric],
    )


@router.delete("/{metric}", status_code=204)
async def delete_org_economic(
    metric: str,
    request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Clear an org economic anchor."""
    row = (
        db.query(OrgEconomicTarget)
        .filter(
            OrgEconomicTarget.organization_id == ctx.org_id,
            OrgEconomicTarget.metric == metric,
            OrgEconomicTarget.is_active == True,  # noqa: E712
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="economic target not found")
    rid = str(row.id)
    db.delete(row)
    db.commit()
    log_audit(
        db, ctx.org_id, ctx.user.id if ctx.user else None,
        ACTION_DELETE,
        "org_economic_target", resource_id=rid,
        ip_address=get_client_ip(request),
        changes={"metric": metric},
    )
    db.commit()
    logger.info(f"Cleared org economic anchor {metric} for org {ctx.org_id}")
