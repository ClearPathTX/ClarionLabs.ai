"""
SynthReport API — Unified Performance Dashboard + Attribution System

Consolidates Google Ads, Meta Ads, CTM, and CRM data into a single
reporting view. Salesforce/CRM data is the source of truth for
VOB and admission attribution.

Data sources:
- Google Ads spend:   campaign_performance.cost_micros / 1e6
- Meta Ads spend:     meta_ads_insights_daily.spend
- Google leads/VOB/admits: crm_enhancement (lead_created_at)
- Meta leads/VOB/admits:   power_dialer_leads (created_at)
"""

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from loguru import logger
from pydantic import BaseModel
from sqlalchemy import and_, case, cast, Date, func, or_
from sqlalchemy.orm import Session

from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    CampaignPerformance,
    CRMEnhancement,
    MetaAdsCampaign,
    MetaAdsInsightsDaily,
    OrganizationSalesforceLead,
    PowerDialerLead,
)

router = APIRouter(prefix="/synth-report", tags=["SynthReport"])

# ---------------------------------------------------------------------------
# Salesforce stage_status sets for funnel attribution
# (organization_salesforce_leads is the authoritative source for VOB/admit)
# ---------------------------------------------------------------------------

# Leads at or past the VOB stage — insurance has been verified
VOB_STAGE_STATUSES = ("Viable VOB", "Viable_VOB", "Admitted", "Pending Admit")

# Leads that were actually admitted to treatment
ADMIT_STAGE_STATUSES = ("Admitted",)

# ---------------------------------------------------------------------------
# Pydantic response models
# ---------------------------------------------------------------------------

class ChannelKPIs(BaseModel):
    spend: float
    leads: int
    vobs: int
    admissions: int
    cpl: float
    cpvob: float
    cpa: float
    vob_rate: float
    admit_rate: float


class SummaryKPIs(BaseModel):
    spend: float
    leads: int
    vobs: int
    admissions: int
    cpl: float
    cpvob: float
    cpa: float
    vob_rate: float
    admit_rate: float


class FunnelStage(BaseModel):
    stage: str
    count: int
    conversion_rate: Optional[float]


class DailyPoint(BaseModel):
    date: str
    spend: float
    leads: int
    vobs: int
    admissions: int


class KPIResponse(BaseModel):
    period: Dict[str, str]
    summary: SummaryKPIs
    channels: Dict[str, ChannelKPIs]
    funnel: List[FunnelStage]
    daily_trend: List[DailyPoint]


class CampaignRow(BaseModel):
    campaign_id: str
    campaign_name: str
    channel: str
    status: str
    spend: float
    impressions: int
    clicks: int
    leads: int
    vobs: int
    admissions: int
    cpl: float
    cpvob: float
    cpa: float
    vob_rate: float
    admit_rate: float


class LeadRow(BaseModel):
    id: int
    channel: str
    contact_name: Optional[str]
    phone: Optional[str]
    campaign_name: Optional[str]
    created_at: Optional[str]
    vob_verified: bool
    admitted: bool
    status: Optional[str]
    crm_url: Optional[str]


class LeadsResponse(BaseModel):
    total: int
    page: int
    page_size: int
    leads: List[LeadRow]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _safe_div(numerator: float, denominator: float) -> float:
    return round(numerator / denominator, 2) if denominator else 0.0


def _channel_kpis(spend: float, leads: int, vobs: int, admissions: int) -> ChannelKPIs:
    return ChannelKPIs(
        spend=round(spend, 2),
        leads=leads,
        vobs=vobs,
        admissions=admissions,
        cpl=_safe_div(spend, leads),
        cpvob=_safe_div(spend, vobs),
        cpa=_safe_div(spend, admissions),
        vob_rate=_safe_div(vobs, leads),
        admit_rate=_safe_div(admissions, vobs),
    )


def _g_vob_case(sf_stage_col):
    """SQL CASE expression: 1 if the SF stage_status indicates a completed VOB."""
    return case((sf_stage_col.in_(VOB_STAGE_STATUSES), 1), else_=0)


def _g_admit_case(sf_stage_col):
    """SQL CASE expression: 1 if the SF stage_status indicates admitted."""
    return case((sf_stage_col.in_(ADMIT_STAGE_STATUSES), 1), else_=0)


def _m_vob_expr():
    """PowerDialerLead: lead has a verified VOB."""
    return or_(
        PowerDialerLead.vob_verified == True,
        PowerDialerLead.vob_status.ilike("%approved%"),
        PowerDialerLead.vob_status.ilike("%verified%"),
    )


def _m_admit_expr():
    """PowerDialerLead: lead was admitted.

    admitted boolean may not be set; sf_status_override holds the raw
    Salesforce status string which may contain "Admitted".
    """
    return or_(
        PowerDialerLead.admitted == True,
        PowerDialerLead.sf_status_override.ilike("%admitted%"),
    )


def _parse_dates(start_date: Optional[str], end_date: Optional[str]):
    """Return (start, end) as date objects, defaulting to last 30 days."""
    try:
        end = date.fromisoformat(end_date) if end_date else date.today()
        start = date.fromisoformat(start_date) if start_date else end - timedelta(days=29)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD.")
    if start > end:
        raise HTTPException(status_code=400, detail="start_date must be before end_date.")
    return start, end


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/kpis", response_model=KPIResponse)
async def get_kpis(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Unified KPI summary: spend, leads, VOBs, admissions, CPL, CPVOB, CPA.
    Broken down by Google Ads and Meta Ads channels plus daily trend.
    """
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    end_dt = datetime.combine(end, datetime.max.time())

    # ---- Google Ads spend ------------------------------------------------
    g_spend_row = (
        db.query(func.coalesce(func.sum(CampaignPerformance.cost_micros), 0))
        .filter(
            CampaignPerformance.organization_id == org_id,
            CampaignPerformance.date >= datetime.combine(start, datetime.min.time()),
            CampaignPerformance.date <= end_dt,
        )
        .scalar()
    )
    g_spend = float(g_spend_row or 0) / 1_000_000

    # ---- Google impressions + clicks -------------------------------------
    g_clicks_impr = (
        db.query(
            func.coalesce(func.sum(CampaignPerformance.impressions), 0),
            func.coalesce(func.sum(CampaignPerformance.clicks), 0),
        )
        .filter(
            CampaignPerformance.organization_id == org_id,
            CampaignPerformance.date >= datetime.combine(start, datetime.min.time()),
            CampaignPerformance.date <= end_dt,
        )
        .one()
    )
    g_impressions = int(g_clicks_impr[0])
    g_clicks = int(g_clicks_impr[1])

    # ---- Google leads + funnel from organization_salesforce_leads ----------
    # Filter by created_date — the authoritative Salesforce lead creation time.
    # stage_status on the same row drives VOB/admit attribution.
    g_leads_agg = (
        db.query(
            func.count(OrganizationSalesforceLead.id),
            func.sum(_g_vob_case(OrganizationSalesforceLead.stage_status)),
            func.sum(_g_admit_case(OrganizationSalesforceLead.stage_status)),
        )
        .filter(
            OrganizationSalesforceLead.organization_id == org_id,
            OrganizationSalesforceLead.is_deleted != True,
            OrganizationSalesforceLead.created_date >= datetime.combine(start, datetime.min.time()),
            OrganizationSalesforceLead.created_date <= end_dt,
        )
        .one()
    )
    g_leads = int(g_leads_agg[0] or 0)
    g_vobs = int(g_leads_agg[1] or 0)
    g_admits = int(g_leads_agg[2] or 0)

    # ---- Meta Ads spend --------------------------------------------------
    m_spend = (
        db.query(func.coalesce(func.sum(MetaAdsInsightsDaily.spend), 0.0))
        .filter(
            MetaAdsInsightsDaily.organization_id == org_id,
            MetaAdsInsightsDaily.date >= datetime.combine(start, datetime.min.time()),
            MetaAdsInsightsDaily.date <= end_dt,
        )
        .scalar()
    ) or 0.0

    # ---- Meta impressions + clicks ---------------------------------------
    m_clicks_impr = (
        db.query(
            func.coalesce(func.sum(MetaAdsInsightsDaily.impressions), 0),
            func.coalesce(func.sum(MetaAdsInsightsDaily.clicks), 0),
        )
        .filter(
            MetaAdsInsightsDaily.organization_id == org_id,
            MetaAdsInsightsDaily.date >= datetime.combine(start, datetime.min.time()),
            MetaAdsInsightsDaily.date <= end_dt,
        )
        .one()
    )
    m_impressions = int(m_clicks_impr[0])
    m_clicks = int(m_clicks_impr[1])

    # ---- Meta leads from PowerDialerLead ---------------------------------
    m_leads_agg = (
        db.query(
            func.count(PowerDialerLead.id),
            func.sum(case((_m_vob_expr(), 1), else_=0)),
            func.sum(case((_m_admit_expr(), 1), else_=0)),
        )
        .filter(
            PowerDialerLead.organization_id == org_id,
            PowerDialerLead.is_duplicate != True,
            PowerDialerLead.created_at >= datetime.combine(start, datetime.min.time()),
            PowerDialerLead.created_at <= end_dt,
        )
        .one()
    )
    m_leads = int(m_leads_agg[0] or 0)
    m_vobs = int(m_leads_agg[1] or 0)
    m_admits = int(m_leads_agg[2] or 0)

    # ---- Totals ----------------------------------------------------------
    total_spend = g_spend + float(m_spend)
    total_leads = g_leads + m_leads
    total_vobs = g_vobs + m_vobs
    total_admits = g_admits + m_admits

    # ---- Daily trend (Google) -------------------------------------------
    g_daily_spend = (
        db.query(
            cast(CampaignPerformance.date, Date).label("day"),
            func.sum(CampaignPerformance.cost_micros).label("spend_micros"),
        )
        .filter(
            CampaignPerformance.organization_id == org_id,
            CampaignPerformance.date >= datetime.combine(start, datetime.min.time()),
            CampaignPerformance.date <= end_dt,
        )
        .group_by(cast(CampaignPerformance.date, Date))
        .all()
    )
    g_daily_leads = (
        db.query(
            cast(OrganizationSalesforceLead.created_date, Date).label("day"),
            func.count(OrganizationSalesforceLead.id).label("leads"),
            func.sum(_g_vob_case(OrganizationSalesforceLead.stage_status)).label("vobs"),
            func.sum(_g_admit_case(OrganizationSalesforceLead.stage_status)).label("admits"),
        )
        .filter(
            OrganizationSalesforceLead.organization_id == org_id,
            OrganizationSalesforceLead.is_deleted != True,
            OrganizationSalesforceLead.created_date >= datetime.combine(start, datetime.min.time()),
            OrganizationSalesforceLead.created_date <= end_dt,
        )
        .group_by(cast(OrganizationSalesforceLead.created_date, Date))
        .all()
    )
    m_daily_spend = (
        db.query(
            cast(MetaAdsInsightsDaily.date, Date).label("day"),
            func.sum(MetaAdsInsightsDaily.spend).label("spend"),
        )
        .filter(
            MetaAdsInsightsDaily.organization_id == org_id,
            MetaAdsInsightsDaily.date >= datetime.combine(start, datetime.min.time()),
            MetaAdsInsightsDaily.date <= end_dt,
        )
        .group_by(cast(MetaAdsInsightsDaily.date, Date))
        .all()
    )
    m_daily_leads = (
        db.query(
            cast(PowerDialerLead.created_at, Date).label("day"),
            func.count(PowerDialerLead.id).label("leads"),
            func.sum(case((_m_vob_expr(), 1), else_=0)).label("vobs"),
            func.sum(case((_m_admit_expr(), 1), else_=0)).label("admits"),
        )
        .filter(
            PowerDialerLead.organization_id == org_id,
            PowerDialerLead.is_duplicate != True,
            PowerDialerLead.created_at >= datetime.combine(start, datetime.min.time()),
            PowerDialerLead.created_at <= end_dt,
        )
        .group_by(cast(PowerDialerLead.created_at, Date))
        .all()
    )

    # Merge daily data
    daily: Dict[str, Dict] = defaultdict(lambda: {"spend": 0.0, "leads": 0, "vobs": 0, "admissions": 0})
    for row in g_daily_spend:
        key = str(row.day)
        daily[key]["spend"] += float(row.spend_micros or 0) / 1_000_000
    for row in g_daily_leads:
        key = str(row.day)
        daily[key]["leads"] += int(row.leads or 0)
        daily[key]["vobs"] += int(row.vobs or 0)
        daily[key]["admissions"] += int(row.admits or 0)
    for row in m_daily_spend:
        key = str(row.day)
        daily[key]["spend"] += float(row.spend or 0)
    for row in m_daily_leads:
        key = str(row.day)
        daily[key]["leads"] += int(row.leads or 0)
        daily[key]["vobs"] += int(row.vobs or 0)
        daily[key]["admissions"] += int(row.admits or 0)

    trend = [
        DailyPoint(
            date=d,
            spend=round(v["spend"], 2),
            leads=v["leads"],
            vobs=v["vobs"],
            admissions=v["admissions"],
        )
        for d, v in sorted(daily.items())
    ]

    return KPIResponse(
        period={"start": str(start), "end": str(end)},
        summary=SummaryKPIs(
            spend=round(total_spend, 2),
            leads=total_leads,
            vobs=total_vobs,
            admissions=total_admits,
            cpl=_safe_div(total_spend, total_leads),
            cpvob=_safe_div(total_spend, total_vobs),
            cpa=_safe_div(total_spend, total_admits),
            vob_rate=_safe_div(total_vobs, total_leads),
            admit_rate=_safe_div(total_admits, total_vobs),
        ),
        channels={
            "google": _channel_kpis(g_spend, g_leads, g_vobs, g_admits),
            "meta": _channel_kpis(float(m_spend), m_leads, m_vobs, m_admits),
        },
        funnel=[
            FunnelStage(stage="Leads", count=total_leads, conversion_rate=None),
            FunnelStage(stage="VOBs", count=total_vobs, conversion_rate=_safe_div(total_vobs, total_leads)),
            FunnelStage(stage="Admissions", count=total_admits, conversion_rate=_safe_div(total_admits, total_vobs)),
        ],
        daily_trend=trend,
    )


@router.get("/campaigns", response_model=List[CampaignRow])
async def get_campaigns(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    channel: Optional[str] = Query(None, description="google | meta | all"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Campaign-level breakdown: spend, leads, VOBs, admissions, CPL, CPVOB, CPA.
    """
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    end_dt = datetime.combine(end, datetime.max.time())
    rows: List[CampaignRow] = []

    if channel in (None, "all", "google"):
        # Google: aggregate campaign_performance by campaign_id
        g_spend_rows = (
            db.query(
                CampaignPerformance.campaign_id,
                CampaignPerformance.campaign_name,
                CampaignPerformance.campaign_status,
                func.sum(CampaignPerformance.cost_micros).label("spend_micros"),
                func.sum(CampaignPerformance.impressions).label("impressions"),
                func.sum(CampaignPerformance.clicks).label("clicks"),
            )
            .filter(
                CampaignPerformance.organization_id == org_id,
                CampaignPerformance.date >= datetime.combine(start, datetime.min.time()),
                CampaignPerformance.date <= end_dt,
            )
            .group_by(
                CampaignPerformance.campaign_id,
                CampaignPerformance.campaign_name,
                CampaignPerformance.campaign_status,
            )
            .all()
        )

        # Google: SF leads (date-filtered by created_date), LEFT JOIN crm_enhancement
        # for campaign attribution. Leads without a CRM match group under campaign_id=None.
        g_lead_rows = (
            db.query(
                CRMEnhancement.campaign_id,
                func.count(OrganizationSalesforceLead.id).label("leads"),
                func.sum(_g_vob_case(OrganizationSalesforceLead.stage_status)).label("vobs"),
                func.sum(_g_admit_case(OrganizationSalesforceLead.stage_status)).label("admits"),
            )
            .select_from(OrganizationSalesforceLead)
            .outerjoin(
                CRMEnhancement,
                and_(
                    OrganizationSalesforceLead.salesforce_id == CRMEnhancement.lead_id,
                    OrganizationSalesforceLead.organization_id == CRMEnhancement.organization_id,
                ),
            )
            .filter(
                OrganizationSalesforceLead.organization_id == org_id,
                OrganizationSalesforceLead.is_deleted != True,
                OrganizationSalesforceLead.created_date >= datetime.combine(start, datetime.min.time()),
                OrganizationSalesforceLead.created_date <= end_dt,
            )
            .group_by(CRMEnhancement.campaign_id)
            .all()
        )
        g_lead_map = {
            r.campaign_id: (int(r.leads or 0), int(r.vobs or 0), int(r.admits or 0))
            for r in g_lead_rows
        }

        for r in g_spend_rows:
            spend = (r.spend_micros or 0) / 1_000_000
            leads, vobs, admits = g_lead_map.get(r.campaign_id, (0, 0, 0))
            rows.append(CampaignRow(
                campaign_id=str(r.campaign_id),
                campaign_name=r.campaign_name or f"Campaign {r.campaign_id}",
                channel="google",
                status=r.campaign_status or "UNKNOWN",
                spend=round(spend, 2),
                impressions=int(r.impressions or 0),
                clicks=int(r.clicks or 0),
                leads=leads,
                vobs=vobs,
                admissions=admits,
                cpl=_safe_div(spend, leads),
                cpvob=_safe_div(spend, vobs),
                cpa=_safe_div(spend, admits),
                vob_rate=_safe_div(vobs, leads),
                admit_rate=_safe_div(admits, vobs),
            ))

    if channel in (None, "all", "meta"):
        # Meta: aggregate meta_ads_insights_daily by campaign_id
        m_spend_rows = (
            db.query(
                MetaAdsInsightsDaily.campaign_id,
                func.sum(MetaAdsInsightsDaily.spend).label("spend"),
                func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
                func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
            )
            .filter(
                MetaAdsInsightsDaily.organization_id == org_id,
                MetaAdsInsightsDaily.date >= datetime.combine(start, datetime.min.time()),
                MetaAdsInsightsDaily.date <= end_dt,
            )
            .group_by(MetaAdsInsightsDaily.campaign_id)
            .all()
        )

        # Fetch campaign names from meta_ads_campaigns
        campaign_ids = [r.campaign_id for r in m_spend_rows]
        m_campaign_names: Dict[str, str] = {}
        m_campaign_statuses: Dict[str, str] = {}
        if campaign_ids:
            meta_campaigns = (
                db.query(MetaAdsCampaign.campaign_id, MetaAdsCampaign.name, MetaAdsCampaign.status)
                .filter(
                    MetaAdsCampaign.organization_id == org_id,
                    MetaAdsCampaign.campaign_id.in_(campaign_ids),
                )
                .all()
            )
            for mc in meta_campaigns:
                m_campaign_names[mc.campaign_id] = mc.name
                m_campaign_statuses[mc.campaign_id] = mc.status

        # Meta: aggregate power_dialer_leads by campaign_id
        m_lead_rows = (
            db.query(
                PowerDialerLead.campaign_id,
                func.count(PowerDialerLead.id).label("leads"),
                func.sum(case((_m_vob_expr(), 1), else_=0)).label("vobs"),
                func.sum(case((_m_admit_expr(), 1), else_=0)).label("admits"),
            )
            .filter(
                PowerDialerLead.organization_id == org_id,
                PowerDialerLead.is_duplicate != True,
                PowerDialerLead.created_at >= datetime.combine(start, datetime.min.time()),
                PowerDialerLead.created_at <= end_dt,
            )
            .group_by(PowerDialerLead.campaign_id)
            .all()
        )
        m_lead_map = {
            r.campaign_id: (int(r.leads or 0), int(r.vobs or 0), int(r.admits or 0))
            for r in m_lead_rows
        }

        for r in m_spend_rows:
            spend = float(r.spend or 0)
            leads, vobs, admits = m_lead_map.get(r.campaign_id, (0, 0, 0))
            rows.append(CampaignRow(
                campaign_id=str(r.campaign_id),
                campaign_name=m_campaign_names.get(r.campaign_id, f"Campaign {r.campaign_id}"),
                channel="meta",
                status=m_campaign_statuses.get(r.campaign_id, "UNKNOWN"),
                spend=round(spend, 2),
                impressions=int(r.impressions or 0),
                clicks=int(r.clicks or 0),
                leads=leads,
                vobs=vobs,
                admissions=admits,
                cpl=_safe_div(spend, leads),
                cpvob=_safe_div(spend, vobs),
                cpa=_safe_div(spend, admits),
                vob_rate=_safe_div(vobs, leads),
                admit_rate=_safe_div(admits, vobs),
            ))

    # Sort by spend descending
    rows.sort(key=lambda x: x.spend, reverse=True)
    return rows


@router.get("/leads", response_model=LeadsResponse)
async def get_leads(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    channel: Optional[str] = Query(None, description="google | meta"),
    campaign_id: Optional[str] = Query(None),
    stage: Optional[str] = Query(None, description="lead | vob | admission"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Drill-down leads list. Filterable by channel, campaign, and funnel stage.
    Returns links to CRM for full lead profiles.
    """
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    end_dt = datetime.combine(end, datetime.max.time())
    all_leads: List[LeadRow] = []

    if channel in (None, "google"):
        q = (
            db.query(OrganizationSalesforceLead)
            .select_from(OrganizationSalesforceLead)
            .outerjoin(
                CRMEnhancement,
                and_(
                    OrganizationSalesforceLead.salesforce_id == CRMEnhancement.lead_id,
                    OrganizationSalesforceLead.organization_id == CRMEnhancement.organization_id,
                ),
            )
            .filter(
                OrganizationSalesforceLead.organization_id == org_id,
                OrganizationSalesforceLead.is_deleted != True,
                OrganizationSalesforceLead.created_date >= datetime.combine(start, datetime.min.time()),
                OrganizationSalesforceLead.created_date <= end_dt,
            )
        )
        if campaign_id:
            try:
                q = q.filter(CRMEnhancement.campaign_id == int(campaign_id))
            except ValueError:
                pass
        if stage == "vob":
            q = q.filter(OrganizationSalesforceLead.stage_status.in_(VOB_STAGE_STATUSES))
        elif stage == "admission":
            q = q.filter(OrganizationSalesforceLead.stage_status.in_(ADMIT_STAGE_STATUSES))

        for sf_lead, crm in (
            q.add_columns(CRMEnhancement)
            .order_by(OrganizationSalesforceLead.created_date.desc())
            .all()
        ):
            all_leads.append(LeadRow(
                id=sf_lead.id,
                channel="google",
                contact_name=sf_lead.name,
                phone=sf_lead.phone or sf_lead.mobile_phone,
                campaign_name=crm.campaign_name if crm else None,
                created_at=sf_lead.created_date.isoformat() if sf_lead.created_date else None,
                vob_verified=bool(sf_lead.stage_status and sf_lead.stage_status in VOB_STAGE_STATUSES),
                admitted=bool(sf_lead.stage_status and sf_lead.stage_status in ADMIT_STAGE_STATUSES),
                status=sf_lead.stage_status or sf_lead.status,
                crm_url=f"/crm/leads/{crm.id}" if crm else None,
            ))

    if channel in (None, "meta"):
        q = db.query(PowerDialerLead).filter(
            PowerDialerLead.organization_id == org_id,
            PowerDialerLead.is_duplicate != True,
            PowerDialerLead.created_at >= datetime.combine(start, datetime.min.time()),
            PowerDialerLead.created_at <= end_dt,
        )
        if campaign_id:
            q = q.filter(PowerDialerLead.campaign_id == campaign_id)
        if stage == "vob":
            q = q.filter(_m_vob_expr())
        elif stage == "admission":
            q = q.filter(_m_admit_expr())

        for lead in q.order_by(PowerDialerLead.created_at.desc()).all():
            all_leads.append(LeadRow(
                id=lead.id,
                channel="meta",
                contact_name=lead.full_name or lead.contact_name,
                phone=lead.phone_number,
                campaign_name=lead.campaign_name,
                created_at=lead.created_at.isoformat() if lead.created_at else None,
                vob_verified=bool(
                    lead.vob_verified
                    or (lead.vob_status and ("approved" in (lead.vob_status or "").lower() or "verified" in (lead.vob_status or "").lower()))
                ),
                admitted=bool(
                    lead.admitted
                    or ("admitted" in (lead.sf_status_override or "").lower())
                ),
                status=lead.dialer_status,
                crm_url=f"/crm/meta-leads/{lead.id}",
            ))

    # Sort combined list by created_at desc
    all_leads.sort(key=lambda x: x.created_at or "", reverse=True)

    total = len(all_leads)
    offset = (page - 1) * page_size
    paginated = all_leads[offset : offset + page_size]

    return LeadsResponse(total=total, page=page, page_size=page_size, leads=paginated)
