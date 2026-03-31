"""
SynthReport API — Unified Performance Dashboard + Attribution System

Consolidates Google Ads, Meta Ads, and CRM data into a single
reporting view. Dynamically adapts based on which data sources
an organization actually has data for.

Data sources:
- Google Ads spend:        campaign_performance.cost_micros / 1e6
- Google conversions:      conversion_actions (primary_for_goal only)
- Meta Ads spend:          meta_ads_insights_daily.spend
- Meta leads:              organization_meta_leads (webhook-based)
- Google leads/funnel:     organization_salesforce_leads filtered by gclid/lead_source
- Meta leads/funnel:       organization_salesforce_leads filtered by fbclid/lead_source
"""

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from loguru import logger
from pydantic import BaseModel
from sqlalchemy import and_, case, cast, Date, func, or_, text
from sqlalchemy.orm import Session

from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    CampaignPerformance,
    ConversionAction,
    CRMEnhancement,
    GoogleAdsCampaign,
    KeywordPerformance,
    MetaAdsAd,
    MetaAdsCampaign,
    MetaAdsCreative,
    MetaAdsInsightsDaily,
    MetaAdsInsightsDemographics,
    OrganizationLeadSourceMapping,
    OrganizationMetaLead,
    OrganizationSalesforceLead,
    OrganizationSalesforceField,
    OrganizationSalesforceOpportunity,
    OrganizationStageMapping,
    ReportSavedView,
    SearchTermPerformance,
    User,
)
from app.constants.salesforce_mapping import SYNTH_FUNNEL_STAGES, STAGE_TO_FUNNEL

router = APIRouter(prefix="/synth-report", tags=["SynthReport"])

# ---------------------------------------------------------------------------
# Salesforce stage_status sets for funnel attribution
# (organization_salesforce_leads is the authoritative source for VOB/admit)
# ---------------------------------------------------------------------------

# Default hardcoded stage values (for orgs without stage mappings)
_DEFAULT_VOB_STAGE_STATUSES = ("Pending VOB", "Referred Out", "Viable VOB", "Viable_VOB", "Pitched", "Pending Admit", "Admitted")
_DEFAULT_VIABLE_VOB_STATUSES = ("Viable VOB", "Viable_VOB", "Pitched", "Pending Admit", "Admitted")
_DEFAULT_PITCHED_STATUSES = ("Pitched", "Pending Admit", "Admitted")
_DEFAULT_ADMIT_STAGE_STATUSES = ("Admitted",)

# Mapping from standard_stage to which funnel groups it belongs to
from app.constants.salesforce_mapping import (
    VOB_STARTED_STAGES,
    VIABLE_VOB_STAGES,
    PITCHED_STAGES,
    ADMIT_STAGES,
)


def _get_org_stage_values(db: Session, org_id: str, stage_group: set) -> tuple:
    """
    Look up org-specific stage_status values from organization_stage_mappings.

    For each standard_stage in the given group, returns the raw SF picklist
    values that map to it. Falls back to hardcoded defaults if no mappings exist.
    """
    mappings = db.query(OrganizationStageMapping.source_value).filter(
        OrganizationStageMapping.organization_id == org_id,
        OrganizationStageMapping.standard_stage.in_(list(stage_group)),
        OrganizationStageMapping.is_active == True,  # noqa: E712
    ).all()

    if mappings:
        return tuple(m.source_value for m in mappings)
    return None  # Signal to use defaults


def get_stage_statuses(db: Session, org_id: str, group: str) -> tuple:
    """Get the stage_status values for a funnel group, org-aware with fallback."""
    group_map = {
        "vob": (VOB_STARTED_STAGES, _DEFAULT_VOB_STAGE_STATUSES),
        "viable_vob": (VIABLE_VOB_STAGES, _DEFAULT_VIABLE_VOB_STATUSES),
        "pitched": (PITCHED_STAGES, _DEFAULT_PITCHED_STATUSES),
        "admit": (ADMIT_STAGES, _DEFAULT_ADMIT_STAGE_STATUSES),
    }
    standard_stages, defaults = group_map.get(group, (ADMIT_STAGES, _DEFAULT_ADMIT_STAGE_STATUSES))
    org_values = _get_org_stage_values(db, org_id, standard_stages)
    return org_values if org_values is not None else defaults


# Keep module-level constants for backward compat (used in places that don't have db/org context)
VOB_STAGE_STATUSES = _DEFAULT_VOB_STAGE_STATUSES
VIABLE_VOB_STATUSES = _DEFAULT_VIABLE_VOB_STATUSES
PITCHED_STATUSES = _DEFAULT_PITCHED_STATUSES
ADMIT_STAGE_STATUSES = _DEFAULT_ADMIT_STAGE_STATUSES

# ---------------------------------------------------------------------------
# Pydantic response models
# ---------------------------------------------------------------------------

class ChannelKPIs(BaseModel):
    spend: float
    impressions: int
    clicks: int
    leads: int
    vobs: int
    viable_vobs: int
    pitched: int
    admissions: int
    cpc: float
    cpl: float
    cpvob: float
    cost_per_viable: float
    cpa: float
    click_to_lead: float
    vob_rate: float
    vob_to_viable_rate: float
    viable_to_pitched_rate: float
    pitched_to_admit_rate: float
    admit_rate: float
    conversions: Optional[float] = None
    conversion_value: Optional[float] = None


class SummaryKPIs(BaseModel):
    spend: float
    impressions: int
    clicks: int
    leads: int
    vobs: int
    viable_vobs: int
    pitched: int
    admissions: int
    cpc: float
    cpl: float
    cpvob: float
    cost_per_viable: float
    cpa: float
    click_to_lead: float
    vob_rate: float
    vob_to_viable_rate: float
    viable_to_pitched_rate: float
    pitched_to_admit_rate: float
    admit_rate: float
    conversions: Optional[float] = None
    conversion_value: Optional[float] = None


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
    available_data: Dict[str, bool]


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
    viable_vobs: int
    pitched: int
    admissions: int
    cpc: float
    cpl: float
    cpvob: float
    cost_per_viable: float
    cpa: float
    click_to_lead: float
    vob_rate: float
    vob_to_viable_rate: float
    viable_to_pitched_rate: float
    pitched_to_admit_rate: float
    admit_rate: float
    conversions: Optional[float] = None
    conversion_value: Optional[float] = None


class WeeklyRow(BaseModel):
    week_label: str
    week_start: str
    spend: float
    clicks: int
    leads: int
    vobs: int
    viable_vobs: int
    pitched: int
    admissions: int
    cpc: float
    cpl: float
    cpvob: float
    cost_per_viable: float
    cpa: float
    click_to_lead: float
    vob_rate: float
    vob_to_viable_rate: float
    viable_to_pitched_rate: float
    pitched_to_admit_rate: float
    conversions: Optional[float] = None
    conversion_value: Optional[float] = None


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


def _channel_kpis(
    spend: float,
    impressions: int,
    clicks: int,
    leads: int,
    vobs: int,
    viable_vobs: int,
    pitched: int,
    admissions: int,
    conversions: Optional[float] = None,
    conversion_value: Optional[float] = None,
) -> ChannelKPIs:
    return ChannelKPIs(
        spend=round(spend, 2),
        impressions=impressions,
        clicks=clicks,
        leads=leads,
        vobs=vobs,
        viable_vobs=viable_vobs,
        pitched=pitched,
        admissions=admissions,
        cpc=_safe_div(spend, clicks),
        cpl=_safe_div(spend, leads),
        cpvob=_safe_div(spend, vobs),
        cost_per_viable=_safe_div(spend, viable_vobs),
        cpa=_safe_div(spend, admissions),
        click_to_lead=_safe_div(leads, clicks),
        vob_rate=_safe_div(vobs, leads),
        vob_to_viable_rate=_safe_div(viable_vobs, vobs),
        viable_to_pitched_rate=_safe_div(pitched, viable_vobs),
        pitched_to_admit_rate=_safe_div(admissions, pitched),
        admit_rate=_safe_div(admissions, vobs),
        conversions=conversions,
        conversion_value=conversion_value,
    )


def _g_vob_case(sf_stage_col):
    """SQL CASE expression: 1 if the SF stage_status indicates any VOB."""
    return case((sf_stage_col.in_(VOB_STAGE_STATUSES), 1), else_=0)


def _g_viable_vob_case(sf_stage_col):
    """SQL CASE expression: 1 if the SF stage_status indicates a viable VOB."""
    return case((sf_stage_col.in_(VIABLE_VOB_STATUSES), 1), else_=0)


def _g_pitched_case(sf_stage_col):
    """SQL CASE expression: 1 if the SF stage_status indicates pitched."""
    return case((sf_stage_col.in_(PITCHED_STATUSES), 1), else_=0)


def _g_admit_case(sf_stage_col):
    """SQL CASE expression: 1 if the SF stage_status indicates admitted."""
    return case((sf_stage_col.in_(ADMIT_STAGE_STATUSES), 1), else_=0)


def _is_google_lead():
    """Filter: OrganizationSalesforceLead came from Google Ads."""
    return or_(
        OrganizationSalesforceLead.gclid.isnot(None),
        OrganizationSalesforceLead.lead_source.ilike("%google%"),
    )


def _is_meta_lead():
    """Filter: OrganizationSalesforceLead came from Meta / Facebook Ads."""
    return or_(
        OrganizationSalesforceLead.fbclid.isnot(None),
        OrganizationSalesforceLead.lead_source.ilike("%meta%"),
        OrganizationSalesforceLead.lead_source.ilike("%facebook%"),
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


def _detect_available_data(db: Session, org_id: str) -> dict:
    """Check which data sources actually have data for this org.

    Uses fast EXISTS subqueries — each terminates as soon as 1 row is found.
    All tables have indexes on organization_id.
    """
    has_google = db.query(
        db.query(CampaignPerformance.id)
        .filter(CampaignPerformance.organization_id == org_id)
        .exists()
    ).scalar()

    has_meta = db.query(
        db.query(MetaAdsInsightsDaily.id)
        .filter(MetaAdsInsightsDaily.organization_id == org_id)
        .exists()
    ).scalar()

    has_salesforce = db.query(
        db.query(OrganizationSalesforceLead.id)
        .filter(OrganizationSalesforceLead.organization_id == org_id)
        .exists()
    ).scalar()

    has_meta_leads = db.query(
        db.query(OrganizationMetaLead.id)
        .filter(OrganizationMetaLead.organization_id == org_id)
        .exists()
    ).scalar()

    has_google_conversions = db.query(
        db.query(ConversionAction.id)
        .filter(ConversionAction.organization_id == org_id)
        .exists()
    ).scalar()

    has_sf_opportunities = db.query(
        db.query(OrganizationSalesforceOpportunity.id)
        .filter(OrganizationSalesforceOpportunity.organization_id == org_id)
        .exists()
    ).scalar()

    return {
        "google_ads": has_google,
        "meta_ads": has_meta,
        "salesforce": has_salesforce,
        "meta_leads": has_meta_leads,
        "google_conversions": has_google_conversions,
        "sf_opportunities": has_sf_opportunities,
    }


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
    Dynamically adapts based on available data sources.
    """
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    data = _detect_available_data(db, org_id)

    # ---- Google Ads spend + impressions + clicks -------------------------
    g_spend = 0.0
    g_impressions = 0
    g_clicks = 0

    if data["google_ads"]:
        g_spend_row = (
            db.query(func.coalesce(func.sum(CampaignPerformance.cost_micros), 0))
            .filter(
                CampaignPerformance.organization_id == org_id,
                CampaignPerformance.date >= start_dt,
                CampaignPerformance.date <= end_dt,
            )
            .scalar()
        )
        g_spend = float(g_spend_row or 0) / 1_000_000

        g_clicks_impr = (
            db.query(
                func.coalesce(func.sum(CampaignPerformance.impressions), 0),
                func.coalesce(func.sum(CampaignPerformance.clicks), 0),
            )
            .filter(
                CampaignPerformance.organization_id == org_id,
                CampaignPerformance.date >= start_dt,
                CampaignPerformance.date <= end_dt,
            )
            .one()
        )
        g_impressions = int(g_clicks_impr[0])
        g_clicks = int(g_clicks_impr[1])

    # ---- Google conversions (from conversion_actions) --------------------
    g_conversions = 0.0
    g_conversion_value = 0.0

    if data["google_conversions"]:
        g_conv_row = (
            db.query(
                func.coalesce(func.sum(ConversionAction.all_conversions), 0),
                func.coalesce(func.sum(ConversionAction.all_conversions_value), 0),
            )
            .filter(
                ConversionAction.organization_id == org_id,
                ConversionAction.date >= start_dt,
                ConversionAction.date <= end_dt,
                ConversionAction.primary_for_goal == True,
            )
            .one()
        )
        g_conversions = float(g_conv_row[0] or 0)
        g_conversion_value = float(g_conv_row[1] or 0)

    # ---- Google leads + funnel from organization_salesforce_leads ----------
    g_leads = g_vobs = g_viable_vobs = g_pitched = g_admits = 0

    if data["google_ads"] and data["salesforce"]:
        g_leads_agg = (
            db.query(
                func.count(OrganizationSalesforceLead.id),
                func.sum(_g_vob_case(OrganizationSalesforceLead.stage_status)),
                func.sum(_g_viable_vob_case(OrganizationSalesforceLead.stage_status)),
                func.sum(_g_pitched_case(OrganizationSalesforceLead.stage_status)),
                func.sum(_g_admit_case(OrganizationSalesforceLead.stage_status)),
            )
            .filter(
                OrganizationSalesforceLead.organization_id == org_id,
                OrganizationSalesforceLead.is_deleted != True,
                OrganizationSalesforceLead.created_date >= start_dt,
                OrganizationSalesforceLead.created_date <= end_dt,
                _is_google_lead(),
            )
            .one()
        )
        g_leads = int(g_leads_agg[0] or 0)
        g_vobs = int(g_leads_agg[1] or 0)
        g_viable_vobs = int(g_leads_agg[2] or 0)
        g_pitched = int(g_leads_agg[3] or 0)
        g_admits = int(g_leads_agg[4] or 0)

    # ---- Meta Ads spend + impressions + clicks ---------------------------
    m_spend = 0.0
    m_impressions = 0
    m_clicks = 0

    if data["meta_ads"]:
        m_spend = (
            db.query(func.coalesce(func.sum(MetaAdsInsightsDaily.spend), 0.0))
            .filter(
                MetaAdsInsightsDaily.organization_id == org_id,
                MetaAdsInsightsDaily.date >= start_dt,
                MetaAdsInsightsDaily.date <= end_dt,
            )
            .scalar()
        ) or 0.0

        m_clicks_impr = (
            db.query(
                func.coalesce(func.sum(MetaAdsInsightsDaily.impressions), 0),
                func.coalesce(func.sum(MetaAdsInsightsDaily.clicks), 0),
            )
            .filter(
                MetaAdsInsightsDaily.organization_id == org_id,
                MetaAdsInsightsDaily.date >= start_dt,
                MetaAdsInsightsDaily.date <= end_dt,
            )
            .one()
        )
        m_impressions = int(m_clicks_impr[0])
        m_clicks = int(m_clicks_impr[1])

    # ---- Meta lead count from organization_meta_leads --------------------
    m_meta_lead_count = 0

    if data["meta_leads"]:
        m_meta_lead_count = (
            db.query(func.count(OrganizationMetaLead.id))
            .filter(
                OrganizationMetaLead.organization_id == org_id,
                OrganizationMetaLead.created_at >= start_dt,
                OrganizationMetaLead.created_at <= end_dt,
            )
            .scalar()
        ) or 0

    # ---- Meta leads + funnel from organization_salesforce_leads -----------
    m_leads = m_vobs = m_viable_vobs = m_pitched = m_admits = 0

    if data["meta_ads"] and data["salesforce"]:
        m_leads_agg = (
            db.query(
                func.count(OrganizationSalesforceLead.id),
                func.sum(_g_vob_case(OrganizationSalesforceLead.stage_status)),
                func.sum(_g_viable_vob_case(OrganizationSalesforceLead.stage_status)),
                func.sum(_g_pitched_case(OrganizationSalesforceLead.stage_status)),
                func.sum(_g_admit_case(OrganizationSalesforceLead.stage_status)),
            )
            .filter(
                OrganizationSalesforceLead.organization_id == org_id,
                OrganizationSalesforceLead.is_deleted != True,
                OrganizationSalesforceLead.created_date >= start_dt,
                OrganizationSalesforceLead.created_date <= end_dt,
                _is_meta_lead(),
            )
            .one()
        )
        m_leads = int(m_leads_agg[0] or 0)
        m_vobs = int(m_leads_agg[1] or 0)
        m_viable_vobs = int(m_leads_agg[2] or 0)
        m_pitched = int(m_leads_agg[3] or 0)
        m_admits = int(m_leads_agg[4] or 0)
    elif data["meta_leads"]:
        # No Salesforce: use meta leads count as lead count
        m_leads = m_meta_lead_count

    # ---- Totals ----------------------------------------------------------
    total_spend = g_spend + float(m_spend)
    total_impressions = g_impressions + m_impressions
    total_clicks = g_clicks + m_clicks
    total_leads = g_leads + m_leads
    total_vobs = g_vobs + m_vobs
    total_viable_vobs = g_viable_vobs + m_viable_vobs
    total_pitched = g_pitched + m_pitched
    total_admits = g_admits + m_admits
    total_conversions = g_conversions
    total_conversion_value = g_conversion_value

    # ---- Daily trend -----------------------------------------------------
    daily: Dict[str, Dict] = defaultdict(lambda: {"spend": 0.0, "leads": 0, "vobs": 0, "admissions": 0})

    if data["google_ads"]:
        g_daily_spend = (
            db.query(
                cast(CampaignPerformance.date, Date).label("day"),
                func.sum(CampaignPerformance.cost_micros).label("spend_micros"),
            )
            .filter(
                CampaignPerformance.organization_id == org_id,
                CampaignPerformance.date >= start_dt,
                CampaignPerformance.date <= end_dt,
            )
            .group_by(cast(CampaignPerformance.date, Date))
            .all()
        )
        for row in g_daily_spend:
            key = str(row.day)
            daily[key]["spend"] += float(row.spend_micros or 0) / 1_000_000

    if data["google_ads"] and data["salesforce"]:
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
                OrganizationSalesforceLead.created_date >= start_dt,
                OrganizationSalesforceLead.created_date <= end_dt,
                _is_google_lead(),
            )
            .group_by(cast(OrganizationSalesforceLead.created_date, Date))
            .all()
        )
        for row in g_daily_leads:
            key = str(row.day)
            daily[key]["leads"] += int(row.leads or 0)
            daily[key]["vobs"] += int(row.vobs or 0)
            daily[key]["admissions"] += int(row.admits or 0)

    if data["meta_ads"]:
        m_daily_spend = (
            db.query(
                cast(MetaAdsInsightsDaily.date, Date).label("day"),
                func.sum(MetaAdsInsightsDaily.spend).label("spend"),
            )
            .filter(
                MetaAdsInsightsDaily.organization_id == org_id,
                MetaAdsInsightsDaily.date >= start_dt,
                MetaAdsInsightsDaily.date <= end_dt,
            )
            .group_by(cast(MetaAdsInsightsDaily.date, Date))
            .all()
        )
        for row in m_daily_spend:
            key = str(row.day)
            daily[key]["spend"] += float(row.spend or 0)

    if data["meta_ads"] and data["salesforce"]:
        m_daily_leads = (
            db.query(
                cast(OrganizationSalesforceLead.created_date, Date).label("day"),
                func.count(OrganizationSalesforceLead.id).label("leads"),
                func.sum(_g_vob_case(OrganizationSalesforceLead.stage_status)).label("vobs"),
                func.sum(_g_admit_case(OrganizationSalesforceLead.stage_status)).label("admits"),
            )
            .filter(
                OrganizationSalesforceLead.organization_id == org_id,
                OrganizationSalesforceLead.is_deleted != True,
                OrganizationSalesforceLead.created_date >= start_dt,
                OrganizationSalesforceLead.created_date <= end_dt,
                _is_meta_lead(),
            )
            .group_by(cast(OrganizationSalesforceLead.created_date, Date))
            .all()
        )
        for row in m_daily_leads:
            key = str(row.day)
            daily[key]["leads"] += int(row.leads or 0)
            daily[key]["vobs"] += int(row.vobs or 0)
            daily[key]["admissions"] += int(row.admits or 0)
    elif data["meta_leads"]:
        # No Salesforce: show meta lead counts from organization_meta_leads
        m_daily_meta_leads = (
            db.query(
                cast(OrganizationMetaLead.created_at, Date).label("day"),
                func.count(OrganizationMetaLead.id).label("leads"),
            )
            .filter(
                OrganizationMetaLead.organization_id == org_id,
                OrganizationMetaLead.created_at >= start_dt,
                OrganizationMetaLead.created_at <= end_dt,
            )
            .group_by(cast(OrganizationMetaLead.created_at, Date))
            .all()
        )
        for row in m_daily_meta_leads:
            key = str(row.day)
            daily[key]["leads"] += int(row.leads or 0)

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
            impressions=total_impressions,
            clicks=total_clicks,
            leads=total_leads,
            vobs=total_vobs,
            viable_vobs=total_viable_vobs,
            pitched=total_pitched,
            admissions=total_admits,
            cpc=_safe_div(total_spend, total_clicks),
            cpl=_safe_div(total_spend, total_leads),
            cpvob=_safe_div(total_spend, total_vobs),
            cost_per_viable=_safe_div(total_spend, total_viable_vobs),
            cpa=_safe_div(total_spend, total_admits),
            click_to_lead=_safe_div(total_leads, total_clicks),
            vob_rate=_safe_div(total_vobs, total_leads),
            vob_to_viable_rate=_safe_div(total_viable_vobs, total_vobs),
            viable_to_pitched_rate=_safe_div(total_pitched, total_viable_vobs),
            pitched_to_admit_rate=_safe_div(total_admits, total_pitched),
            admit_rate=_safe_div(total_admits, total_vobs),
            conversions=total_conversions if data["google_conversions"] else None,
            conversion_value=total_conversion_value if data["google_conversions"] else None,
        ),
        channels={
            "google": _channel_kpis(
                g_spend, g_impressions, g_clicks,
                g_leads, g_vobs, g_viable_vobs, g_pitched, g_admits,
                conversions=g_conversions if data["google_conversions"] else None,
                conversion_value=g_conversion_value if data["google_conversions"] else None,
            ),
            "meta": _channel_kpis(
                float(m_spend), m_impressions, m_clicks,
                m_leads, m_vobs, m_viable_vobs, m_pitched, m_admits,
            ),
        },
        funnel=[
            FunnelStage(stage="Leads", count=total_leads, conversion_rate=None),
            FunnelStage(stage="VOBs", count=total_vobs, conversion_rate=_safe_div(total_vobs, total_leads)),
            FunnelStage(stage="Viable VOB", count=total_viable_vobs, conversion_rate=_safe_div(total_viable_vobs, total_vobs)),
            FunnelStage(stage="Pitched", count=total_pitched, conversion_rate=_safe_div(total_pitched, total_viable_vobs)),
            FunnelStage(stage="Admissions", count=total_admits, conversion_rate=_safe_div(total_admits, total_pitched)),
        ],
        daily_trend=trend,
        available_data=data,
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
    Dynamically adapts based on available data sources.
    """
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())
    rows: List[CampaignRow] = []

    data = _detect_available_data(db, org_id)

    if channel in (None, "all", "google") and data["google_ads"]:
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
                CampaignPerformance.date >= start_dt,
                CampaignPerformance.date <= end_dt,
            )
            .group_by(
                CampaignPerformance.campaign_id,
                CampaignPerformance.campaign_name,
                CampaignPerformance.campaign_status,
            )
            .all()
        )

        # Google: SF leads for campaign attribution (requires Salesforce data)
        g_lead_map: Dict = {}
        if data["salesforce"]:
            g_lead_rows = (
                db.query(
                    CRMEnhancement.campaign_id,
                    func.count(OrganizationSalesforceLead.id).label("leads"),
                    func.sum(_g_vob_case(OrganizationSalesforceLead.stage_status)).label("vobs"),
                    func.sum(_g_viable_vob_case(OrganizationSalesforceLead.stage_status)).label("viable_vobs"),
                    func.sum(_g_pitched_case(OrganizationSalesforceLead.stage_status)).label("pitched"),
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
                    OrganizationSalesforceLead.created_date >= start_dt,
                    OrganizationSalesforceLead.created_date <= end_dt,
                    _is_google_lead(),
                )
                .group_by(CRMEnhancement.campaign_id)
                .all()
            )
            g_lead_map = {
                r.campaign_id: (int(r.leads or 0), int(r.vobs or 0), int(r.viable_vobs or 0), int(r.pitched or 0), int(r.admits or 0))
                for r in g_lead_rows
            }

        # Google: conversion_actions per campaign
        g_conv_map: Dict = {}
        if data["google_conversions"]:
            g_conv_rows = (
                db.query(
                    ConversionAction.campaign_id,
                    func.sum(ConversionAction.all_conversions).label("conversions"),
                    func.sum(ConversionAction.all_conversions_value).label("conversion_value"),
                )
                .filter(
                    ConversionAction.organization_id == org_id,
                    ConversionAction.date >= start_dt,
                    ConversionAction.date <= end_dt,
                    ConversionAction.primary_for_goal == True,
                )
                .group_by(ConversionAction.campaign_id)
                .all()
            )
            g_conv_map = {
                r.campaign_id: (float(r.conversions or 0), float(r.conversion_value or 0))
                for r in g_conv_rows
            }

        for r in g_spend_rows:
            spend = (r.spend_micros or 0) / 1_000_000
            clicks = int(r.clicks or 0)
            leads, vobs, viable_vobs, pitched, admits = g_lead_map.get(r.campaign_id, (0, 0, 0, 0, 0))
            conv, conv_val = g_conv_map.get(r.campaign_id, (0.0, 0.0))
            rows.append(CampaignRow(
                campaign_id=str(r.campaign_id),
                campaign_name=r.campaign_name or f"Campaign {r.campaign_id}",
                channel="google",
                status=r.campaign_status or "UNKNOWN",
                spend=round(spend, 2),
                impressions=int(r.impressions or 0),
                clicks=clicks,
                leads=leads,
                vobs=vobs,
                viable_vobs=viable_vobs,
                pitched=pitched,
                admissions=admits,
                cpc=_safe_div(spend, clicks),
                cpl=_safe_div(spend, leads),
                cpvob=_safe_div(spend, vobs),
                cost_per_viable=_safe_div(spend, viable_vobs),
                cpa=_safe_div(spend, admits),
                click_to_lead=_safe_div(leads, clicks),
                vob_rate=_safe_div(vobs, leads),
                vob_to_viable_rate=_safe_div(viable_vobs, vobs),
                viable_to_pitched_rate=_safe_div(pitched, viable_vobs),
                pitched_to_admit_rate=_safe_div(admits, pitched),
                admit_rate=_safe_div(admits, vobs),
                conversions=conv if data["google_conversions"] else None,
                conversion_value=conv_val if data["google_conversions"] else None,
            ))

    if channel in (None, "all", "meta") and data["meta_ads"]:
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
                MetaAdsInsightsDaily.date >= start_dt,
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

        # Meta: aggregate organization_meta_leads by campaign_id
        m_lead_map: Dict = {}
        if data["meta_leads"]:
            m_lead_rows = (
                db.query(
                    OrganizationMetaLead.campaign_id,
                    func.count(OrganizationMetaLead.id).label("leads"),
                )
                .filter(
                    OrganizationMetaLead.organization_id == org_id,
                    OrganizationMetaLead.created_at >= start_dt,
                    OrganizationMetaLead.created_at <= end_dt,
                )
                .group_by(OrganizationMetaLead.campaign_id)
                .all()
            )
            m_lead_map = {
                r.campaign_id: int(r.leads or 0)
                for r in m_lead_rows
            }

        # Meta: SF funnel data per campaign (if Salesforce available)
        m_sf_funnel_map: Dict = {}
        if data["salesforce"]:
            m_sf_lead_rows = (
                db.query(
                    func.count(OrganizationSalesforceLead.id).label("leads"),
                    func.sum(_g_vob_case(OrganizationSalesforceLead.stage_status)).label("vobs"),
                    func.sum(_g_viable_vob_case(OrganizationSalesforceLead.stage_status)).label("viable_vobs"),
                    func.sum(_g_pitched_case(OrganizationSalesforceLead.stage_status)).label("pitched"),
                    func.sum(_g_admit_case(OrganizationSalesforceLead.stage_status)).label("admits"),
                )
                .filter(
                    OrganizationSalesforceLead.organization_id == org_id,
                    OrganizationSalesforceLead.is_deleted != True,
                    OrganizationSalesforceLead.created_date >= start_dt,
                    OrganizationSalesforceLead.created_date <= end_dt,
                    _is_meta_lead(),
                )
                .one()
            )
            # Meta SF funnel is aggregate (not per-campaign) since SF leads
            # don't have campaign_id for Meta attribution
            m_sf_total_vobs = int(m_sf_lead_rows.vobs or 0)
            m_sf_total_viable = int(m_sf_lead_rows.viable_vobs or 0)
            m_sf_total_pitched = int(m_sf_lead_rows.pitched or 0)
            m_sf_total_admits = int(m_sf_lead_rows.admits or 0)

        for r in m_spend_rows:
            spend = float(r.spend or 0)
            clicks = int(r.clicks or 0)
            leads = m_lead_map.get(r.campaign_id, 0)
            rows.append(CampaignRow(
                campaign_id=str(r.campaign_id),
                campaign_name=m_campaign_names.get(r.campaign_id, f"Campaign {r.campaign_id}"),
                channel="meta",
                status=m_campaign_statuses.get(r.campaign_id, "UNKNOWN"),
                spend=round(spend, 2),
                impressions=int(r.impressions or 0),
                clicks=clicks,
                leads=leads,
                vobs=0,
                viable_vobs=0,
                pitched=0,
                admissions=0,
                cpc=_safe_div(spend, clicks),
                cpl=_safe_div(spend, leads),
                cpvob=0.0,
                cost_per_viable=0.0,
                cpa=0.0,
                click_to_lead=_safe_div(leads, clicks),
                vob_rate=0.0,
                vob_to_viable_rate=0.0,
                viable_to_pitched_rate=0.0,
                pitched_to_admit_rate=0.0,
                admit_rate=0.0,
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
    Falls back to organization_meta_leads when Salesforce is not available.
    """
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())
    all_leads: List[LeadRow] = []

    data = _detect_available_data(db, org_id)

    # Google leads require Salesforce data (SF is source of truth for Google leads)
    if channel in (None, "google") and data["salesforce"]:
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
                OrganizationSalesforceLead.created_date >= start_dt,
                OrganizationSalesforceLead.created_date <= end_dt,
                _is_google_lead(),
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

    # Meta leads: prefer Salesforce, fall back to organization_meta_leads
    if channel in (None, "meta"):
        if data["salesforce"]:
            mq = (
                db.query(OrganizationSalesforceLead)
                .select_from(OrganizationSalesforceLead)
                .filter(
                    OrganizationSalesforceLead.organization_id == org_id,
                    OrganizationSalesforceLead.is_deleted != True,
                    OrganizationSalesforceLead.created_date >= start_dt,
                    OrganizationSalesforceLead.created_date <= end_dt,
                    _is_meta_lead(),
                )
            )
            if stage == "vob":
                mq = mq.filter(OrganizationSalesforceLead.stage_status.in_(VOB_STAGE_STATUSES))
            elif stage == "admission":
                mq = mq.filter(OrganizationSalesforceLead.stage_status.in_(ADMIT_STAGE_STATUSES))

            for sf_lead in mq.order_by(OrganizationSalesforceLead.created_date.desc()).all():
                all_leads.append(LeadRow(
                    id=sf_lead.id,
                    channel="meta",
                    contact_name=sf_lead.name,
                    phone=sf_lead.phone or sf_lead.mobile_phone,
                    campaign_name=None,
                    created_at=sf_lead.created_date.isoformat() if sf_lead.created_date else None,
                    vob_verified=bool(sf_lead.stage_status and sf_lead.stage_status in VOB_STAGE_STATUSES),
                    admitted=bool(sf_lead.stage_status and sf_lead.stage_status in ADMIT_STAGE_STATUSES),
                    status=sf_lead.stage_status or sf_lead.status,
                    crm_url=None,
                ))
        elif data["meta_leads"]:
            # Fallback: organization_meta_leads (no funnel data)
            mlq = (
                db.query(OrganizationMetaLead)
                .filter(
                    OrganizationMetaLead.organization_id == org_id,
                    OrganizationMetaLead.created_at >= start_dt,
                    OrganizationMetaLead.created_at <= end_dt,
                )
            )
            if campaign_id:
                mlq = mlq.filter(OrganizationMetaLead.campaign_id == campaign_id)
            # Stage filter not applicable without SF data
            for ml in mlq.order_by(OrganizationMetaLead.created_at.desc()).all():
                all_leads.append(LeadRow(
                    id=ml.id,
                    channel="meta",
                    contact_name=ml.full_name,
                    phone=ml.phone_number,
                    campaign_name=ml.campaign_name,
                    created_at=ml.created_at.isoformat() if ml.created_at else None,
                    vob_verified=False,
                    admitted=False,
                    status=ml.status or "new",
                    crm_url=None,
                ))

    # Sort combined list by created_at desc
    all_leads.sort(key=lambda x: x.created_at or "", reverse=True)

    total = len(all_leads)
    offset = (page - 1) * page_size
    paginated = all_leads[offset : offset + page_size]

    return LeadsResponse(total=total, page=page, page_size=page_size, leads=paginated)


@router.get("/weekly", response_model=List[WeeklyRow])
async def get_weekly(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    channel: Optional[str] = Query(None, description="google | meta | all"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Weekly aggregation of spend, clicks, and CRM funnel metrics.
    Weeks start on Monday (ISO week). Rows are sorted oldest → newest.
    Dynamically adapts based on available data sources.
    """
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    data = _detect_available_data(db, org_id)

    # Accumulator keyed by week-start (Monday) date
    weekly: Dict[Any, Dict] = defaultdict(lambda: {
        "g_spend": 0.0, "g_clicks": 0,
        "m_spend": 0.0, "m_clicks": 0,
        "g_leads": 0, "g_vobs": 0, "g_viable_vobs": 0, "g_pitched": 0, "g_admits": 0,
        "m_leads": 0, "m_vobs": 0, "m_viable_vobs": 0, "m_pitched": 0, "m_admits": 0,
        "g_conversions": 0.0, "g_conversion_value": 0.0,
    })

    week_trunc_cp = func.date_trunc("week", CampaignPerformance.date).label("week_start")
    week_trunc_sf = func.date_trunc("week", OrganizationSalesforceLead.created_date).label("week_start")
    week_trunc_meta = func.date_trunc("week", MetaAdsInsightsDaily.date).label("week_start")

    if channel in (None, "all", "google") and data["google_ads"]:
        for row in (
            db.query(
                week_trunc_cp,
                func.sum(CampaignPerformance.cost_micros),
                func.sum(CampaignPerformance.clicks),
            )
            .filter(
                CampaignPerformance.organization_id == org_id,
                CampaignPerformance.date >= start_dt,
                CampaignPerformance.date <= end_dt,
            )
            .group_by(week_trunc_cp)
            .all()
        ):
            wk = row[0].date() if hasattr(row[0], "date") else row[0]
            weekly[wk]["g_spend"] += float(row[1] or 0) / 1_000_000
            weekly[wk]["g_clicks"] += int(row[2] or 0)

        if data["salesforce"]:
            for row in (
                db.query(
                    week_trunc_sf,
                    func.count(OrganizationSalesforceLead.id),
                    func.sum(_g_vob_case(OrganizationSalesforceLead.stage_status)),
                    func.sum(_g_viable_vob_case(OrganizationSalesforceLead.stage_status)),
                    func.sum(_g_pitched_case(OrganizationSalesforceLead.stage_status)),
                    func.sum(_g_admit_case(OrganizationSalesforceLead.stage_status)),
                )
                .filter(
                    OrganizationSalesforceLead.organization_id == org_id,
                    OrganizationSalesforceLead.is_deleted != True,
                    OrganizationSalesforceLead.created_date >= start_dt,
                    OrganizationSalesforceLead.created_date <= end_dt,
                    _is_google_lead(),
                )
                .group_by(week_trunc_sf)
                .all()
            ):
                wk = row[0].date() if hasattr(row[0], "date") else row[0]
                weekly[wk]["g_leads"] += int(row[1] or 0)
                weekly[wk]["g_vobs"] += int(row[2] or 0)
                weekly[wk]["g_viable_vobs"] += int(row[3] or 0)
                weekly[wk]["g_pitched"] += int(row[4] or 0)
                weekly[wk]["g_admits"] += int(row[5] or 0)

        if data["google_conversions"]:
            week_trunc_conv = func.date_trunc("week", ConversionAction.date).label("week_start")
            for row in (
                db.query(
                    week_trunc_conv,
                    func.sum(ConversionAction.all_conversions),
                    func.sum(ConversionAction.all_conversions_value),
                )
                .filter(
                    ConversionAction.organization_id == org_id,
                    ConversionAction.date >= start_dt,
                    ConversionAction.date <= end_dt,
                    ConversionAction.primary_for_goal == True,
                )
                .group_by(week_trunc_conv)
                .all()
            ):
                wk = row[0].date() if hasattr(row[0], "date") else row[0]
                weekly[wk]["g_conversions"] += float(row[1] or 0)
                weekly[wk]["g_conversion_value"] += float(row[2] or 0)

    if channel in (None, "all", "meta") and data["meta_ads"]:
        for row in (
            db.query(
                week_trunc_meta,
                func.sum(MetaAdsInsightsDaily.spend),
                func.sum(MetaAdsInsightsDaily.clicks),
            )
            .filter(
                MetaAdsInsightsDaily.organization_id == org_id,
                MetaAdsInsightsDaily.date >= start_dt,
                MetaAdsInsightsDaily.date <= end_dt,
            )
            .group_by(week_trunc_meta)
            .all()
        ):
            wk = row[0].date() if hasattr(row[0], "date") else row[0]
            weekly[wk]["m_spend"] += float(row[1] or 0)
            weekly[wk]["m_clicks"] += int(row[2] or 0)

        if data["salesforce"]:
            for row in (
                db.query(
                    week_trunc_sf,
                    func.count(OrganizationSalesforceLead.id),
                    func.sum(_g_vob_case(OrganizationSalesforceLead.stage_status)),
                    func.sum(_g_viable_vob_case(OrganizationSalesforceLead.stage_status)),
                    func.sum(_g_pitched_case(OrganizationSalesforceLead.stage_status)),
                    func.sum(_g_admit_case(OrganizationSalesforceLead.stage_status)),
                )
                .filter(
                    OrganizationSalesforceLead.organization_id == org_id,
                    OrganizationSalesforceLead.is_deleted != True,
                    OrganizationSalesforceLead.created_date >= start_dt,
                    OrganizationSalesforceLead.created_date <= end_dt,
                    _is_meta_lead(),
                )
                .group_by(week_trunc_sf)
                .all()
            ):
                wk = row[0].date() if hasattr(row[0], "date") else row[0]
                weekly[wk]["m_leads"] += int(row[1] or 0)
                weekly[wk]["m_vobs"] += int(row[2] or 0)
                weekly[wk]["m_viable_vobs"] += int(row[3] or 0)
                weekly[wk]["m_pitched"] += int(row[4] or 0)
                weekly[wk]["m_admits"] += int(row[5] or 0)
        elif data["meta_leads"]:
            # Fallback: meta lead counts from organization_meta_leads
            week_trunc_ml = func.date_trunc("week", OrganizationMetaLead.created_at).label("week_start")
            for row in (
                db.query(
                    week_trunc_ml,
                    func.count(OrganizationMetaLead.id),
                )
                .filter(
                    OrganizationMetaLead.organization_id == org_id,
                    OrganizationMetaLead.created_at >= start_dt,
                    OrganizationMetaLead.created_at <= end_dt,
                )
                .group_by(week_trunc_ml)
                .all()
            ):
                wk = row[0].date() if hasattr(row[0], "date") else row[0]
                weekly[wk]["m_leads"] += int(row[1] or 0)

    rows: List[WeeklyRow] = []
    for wk_start_date, wdata in sorted(weekly.items()):
        if channel == "google":
            spend = wdata["g_spend"]
            clicks = wdata["g_clicks"]
            leads = wdata["g_leads"]
            vobs = wdata["g_vobs"]
            viable_vobs = wdata["g_viable_vobs"]
            pitched = wdata["g_pitched"]
            admits = wdata["g_admits"]
            conversions = wdata["g_conversions"]
            conversion_value = wdata["g_conversion_value"]
        elif channel == "meta":
            spend = wdata["m_spend"]
            clicks = wdata["m_clicks"]
            leads = wdata["m_leads"]
            vobs = wdata["m_vobs"]
            viable_vobs = wdata["m_viable_vobs"]
            pitched = wdata["m_pitched"]
            admits = wdata["m_admits"]
            conversions = 0.0
            conversion_value = 0.0
        else:
            spend = wdata["g_spend"] + wdata["m_spend"]
            clicks = wdata["g_clicks"] + wdata["m_clicks"]
            leads = wdata["g_leads"] + wdata["m_leads"]
            vobs = wdata["g_vobs"] + wdata["m_vobs"]
            viable_vobs = wdata["g_viable_vobs"] + wdata["m_viable_vobs"]
            pitched = wdata["g_pitched"] + wdata["m_pitched"]
            admits = wdata["g_admits"] + wdata["m_admits"]
            conversions = wdata["g_conversions"]
            conversion_value = wdata["g_conversion_value"]

        display_start = max(wk_start_date, start)
        week_end_date = min(wk_start_date + timedelta(days=6), end)
        week_label = f"{display_start.strftime('%m/%d')} - {week_end_date.strftime('%m/%d')}"

        rows.append(WeeklyRow(
            week_label=week_label,
            week_start=str(wk_start_date),
            spend=round(spend, 2),
            clicks=clicks,
            leads=leads,
            vobs=vobs,
            viable_vobs=viable_vobs,
            pitched=pitched,
            admissions=admits,
            cpc=_safe_div(spend, clicks),
            cpl=_safe_div(spend, leads),
            cpvob=_safe_div(spend, vobs),
            cost_per_viable=_safe_div(spend, viable_vobs),
            cpa=_safe_div(spend, admits),
            click_to_lead=_safe_div(leads, clicks),
            vob_rate=_safe_div(vobs, leads),
            vob_to_viable_rate=_safe_div(viable_vobs, vobs),
            viable_to_pitched_rate=_safe_div(pitched, viable_vobs),
            pitched_to_admit_rate=_safe_div(admits, pitched),
            conversions=conversions if data["google_conversions"] else None,
            conversion_value=conversion_value if data["google_conversions"] else None,
        ))

    return rows


# =============================================================================
# NEW TAB-BASED SYNTH REPORT ENDPOINTS
# =============================================================================
# These power the redesigned 4-tab SynthReport page:
#   1. Google Ads  — /synth-report/google/summary
#   2. Meta Ads    — /synth-report/meta/summary
#   3. SF Leads    — /synth-report/sf-leads/summary, /leads, /source-breakdown
#   4. SF Opps     — /synth-report/sf-opps/summary, /opportunities, /source-breakdown
# Plus: /synth-report/available-tabs, /synth-report/views (saved views CRUD)
# =============================================================================


# ---------------------------------------------------------------------------
# Tab availability
# ---------------------------------------------------------------------------

@router.get("/available-tabs")
async def get_available_tabs(
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Return which report tabs should be shown for this org."""
    data = _detect_available_data(db, tenant.org_id)
    return {
        "google_ads": data["google_ads"] or data["google_conversions"],
        "meta_ads": data["meta_ads"] or data["meta_leads"],
        "sf_leads": data["salesforce"],
        "sf_opportunities": data["sf_opportunities"],
        "available_data": data,
    }


# ---------------------------------------------------------------------------
# Google Ads Tab — Executive Summary
# ---------------------------------------------------------------------------

@router.get("/google/summary")
async def get_google_summary(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Google Ads executive summary: spend, clicks, impressions, CPC, CTR, ROAS
    + conversion goals + campaign summary + daily trend."""
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    # --- Summary KPIs from campaign_performance ---
    totals = (
        db.query(
            func.coalesce(func.sum(CampaignPerformance.cost_micros), 0),
            func.coalesce(func.sum(CampaignPerformance.impressions), 0),
            func.coalesce(func.sum(CampaignPerformance.clicks), 0),
            func.coalesce(func.sum(CampaignPerformance.conversions), 0),
            func.coalesce(func.sum(CampaignPerformance.conversion_value), 0),
        )
        .filter(
            CampaignPerformance.organization_id == org_id,
            CampaignPerformance.date >= start_dt,
            CampaignPerformance.date <= end_dt,
        )
        .one()
    )
    spend = float(totals[0] or 0) / 1_000_000
    impressions = int(totals[1])
    clicks = int(totals[2])
    conversions = float(totals[3] or 0)
    conversion_value = float(totals[4] or 0)

    summary = {
        "spend": round(spend, 2),
        "impressions": impressions,
        "clicks": clicks,
        "cpc": _safe_div(spend, clicks),
        "ctr": _safe_div(clicks * 100, impressions),
        "roas": _safe_div(conversion_value, spend),
        "conversions": round(conversions, 2),
        "conversion_value": round(conversion_value, 2),
    }

    # --- Conversion goals from conversion_actions ---
    goal_rows = (
        db.query(
            ConversionAction.conversion_action_name,
            ConversionAction.conversion_action_category,
            ConversionAction.primary_for_goal,
            func.sum(ConversionAction.all_conversions).label("total_conversions"),
            func.sum(ConversionAction.all_conversions_value).label("total_value"),
        )
        .filter(
            ConversionAction.organization_id == org_id,
            ConversionAction.date >= start_dt,
            ConversionAction.date <= end_dt,
        )
        .group_by(
            ConversionAction.conversion_action_name,
            ConversionAction.conversion_action_category,
            ConversionAction.primary_for_goal,
        )
        .all()
    )

    conversion_goals = []
    for row in goal_rows:
        conversion_goals.append({
            "name": row.conversion_action_name,
            "category": row.conversion_action_category,
            "primary_for_goal": row.primary_for_goal,
            "conversions": round(float(row.total_conversions or 0), 2),
            "value": round(float(row.total_value or 0), 2),
        })
    conversion_goals.sort(key=lambda g: (g["category"] or "", g["name"] or ""))

    # --- Campaign summary ---
    camp_rows = (
        db.query(
            CampaignPerformance.campaign_id,
            CampaignPerformance.campaign_name,
            CampaignPerformance.campaign_status,
            func.sum(CampaignPerformance.cost_micros).label("spend"),
            func.sum(CampaignPerformance.impressions).label("impressions"),
            func.sum(CampaignPerformance.clicks).label("clicks"),
            func.sum(CampaignPerformance.conversions).label("conversions"),
            func.sum(CampaignPerformance.conversion_value).label("conversion_value"),
        )
        .filter(
            CampaignPerformance.organization_id == org_id,
            CampaignPerformance.date >= start_dt,
            CampaignPerformance.date <= end_dt,
        )
        .group_by(
            CampaignPerformance.campaign_id,
            CampaignPerformance.campaign_name,
            CampaignPerformance.campaign_status,
        )
        .all()
    )

    campaigns = []
    for r in camp_rows:
        c_spend = float(r.spend or 0) / 1_000_000
        c_clicks = int(r.clicks or 0)
        c_impressions = int(r.impressions or 0)
        c_conversions = float(r.conversions or 0)
        c_value = float(r.conversion_value or 0)
        campaigns.append({
            "campaign_id": str(r.campaign_id),
            "campaign_name": r.campaign_name or "Unknown",
            "status": r.campaign_status or "UNKNOWN",
            "spend": round(c_spend, 2),
            "impressions": c_impressions,
            "clicks": c_clicks,
            "cpc": _safe_div(c_spend, c_clicks),
            "ctr": _safe_div(c_clicks * 100, c_impressions),
            "conversions": round(c_conversions, 2),
            "conversion_value": round(c_value, 2),
        })
    campaigns.sort(key=lambda c: c["spend"], reverse=True)

    # --- Daily trend ---
    daily_rows = (
        db.query(
            cast(CampaignPerformance.date, Date).label("day"),
            func.sum(CampaignPerformance.cost_micros).label("spend"),
            func.sum(CampaignPerformance.clicks).label("clicks"),
            func.sum(CampaignPerformance.impressions).label("impressions"),
        )
        .filter(
            CampaignPerformance.organization_id == org_id,
            CampaignPerformance.date >= start_dt,
            CampaignPerformance.date <= end_dt,
        )
        .group_by(cast(CampaignPerformance.date, Date))
        .order_by(cast(CampaignPerformance.date, Date))
        .all()
    )

    daily_trend = [
        {
            "date": str(r.day),
            "spend": round(float(r.spend or 0) / 1_000_000, 2),
            "clicks": int(r.clicks or 0),
            "impressions": int(r.impressions or 0),
        }
        for r in daily_rows
    ]

    return {
        "period": {"start": str(start), "end": str(end)},
        "summary": summary,
        "conversion_goals": conversion_goals,
        "campaigns": campaigns,
        "daily_trend": daily_trend,
    }


# ---------------------------------------------------------------------------
# Meta Ads Tab — Executive Summary
# ---------------------------------------------------------------------------

@router.get("/meta/summary")
async def get_meta_summary(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Meta Ads executive summary: spend, clicks, impressions, CPC, CTR, CPM, leads
    + campaign summary + daily trend."""
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    # --- Summary KPIs from meta_ads_insights_daily ---
    totals = (
        db.query(
            func.coalesce(func.sum(MetaAdsInsightsDaily.spend), 0),
            func.coalesce(func.sum(MetaAdsInsightsDaily.impressions), 0),
            func.coalesce(func.sum(MetaAdsInsightsDaily.clicks), 0),
            func.coalesce(func.sum(MetaAdsInsightsDaily.reach), 0),
        )
        .filter(
            MetaAdsInsightsDaily.organization_id == org_id,
            MetaAdsInsightsDaily.date >= start_dt,
            MetaAdsInsightsDaily.date <= end_dt,
        )
        .one()
    )
    m_spend = float(totals[0] or 0)
    m_impressions = int(totals[1])
    m_clicks = int(totals[2])
    m_reach = int(totals[3])

    # Total meta leads in period
    m_leads = (
        db.query(func.count(OrganizationMetaLead.id))
        .filter(
            OrganizationMetaLead.organization_id == org_id,
            OrganizationMetaLead.created_at >= start_dt,
            OrganizationMetaLead.created_at <= end_dt,
        )
        .scalar()
    ) or 0

    summary = {
        "spend": round(m_spend, 2),
        "impressions": m_impressions,
        "clicks": m_clicks,
        "reach": m_reach,
        "leads": m_leads,
        "cpc": _safe_div(m_spend, m_clicks),
        "ctr": _safe_div(m_clicks * 100, m_impressions),
        "cpm": _safe_div(m_spend * 1000, m_impressions),
        "cpl": _safe_div(m_spend, m_leads),
    }

    # --- Campaign summary ---
    camp_spend = (
        db.query(
            MetaAdsInsightsDaily.campaign_id,
            func.sum(MetaAdsInsightsDaily.spend).label("spend"),
            func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
            func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
        )
        .filter(
            MetaAdsInsightsDaily.organization_id == org_id,
            MetaAdsInsightsDaily.date >= start_dt,
            MetaAdsInsightsDaily.date <= end_dt,
        )
        .group_by(MetaAdsInsightsDaily.campaign_id)
        .all()
    )

    camp_ids = [r.campaign_id for r in camp_spend]
    camp_info = {}
    if camp_ids:
        camps = db.query(MetaAdsCampaign).filter(
            MetaAdsCampaign.organization_id == org_id,
            MetaAdsCampaign.campaign_id.in_(camp_ids),
        ).all()
        for c in camps:
            camp_info[c.campaign_id] = {"name": c.name, "status": c.status, "objective": c.objective}

    lead_counts = {}
    if camp_ids:
        lead_rows = (
            db.query(
                OrganizationMetaLead.campaign_id,
                func.count(OrganizationMetaLead.id).label("leads"),
            )
            .filter(
                OrganizationMetaLead.organization_id == org_id,
                OrganizationMetaLead.campaign_id.in_(camp_ids),
                OrganizationMetaLead.created_at >= start_dt,
                OrganizationMetaLead.created_at <= end_dt,
            )
            .group_by(OrganizationMetaLead.campaign_id)
            .all()
        )
        for lr in lead_rows:
            lead_counts[lr.campaign_id] = lr.leads

    campaigns = []
    for r in camp_spend:
        info = camp_info.get(r.campaign_id, {})
        c_spend = float(r.spend or 0)
        c_clicks = int(r.clicks or 0)
        c_impressions = int(r.impressions or 0)
        c_leads = lead_counts.get(r.campaign_id, 0)
        campaigns.append({
            "campaign_id": str(r.campaign_id),
            "campaign_name": info.get("name", "Unknown"),
            "status": info.get("status", "UNKNOWN"),
            "objective": info.get("objective"),
            "spend": round(c_spend, 2),
            "impressions": c_impressions,
            "clicks": c_clicks,
            "leads": c_leads,
            "cpc": _safe_div(c_spend, c_clicks),
            "ctr": _safe_div(c_clicks * 100, c_impressions),
            "cpl": _safe_div(c_spend, c_leads),
        })
    campaigns.sort(key=lambda c: c["spend"], reverse=True)

    # --- Daily trend ---
    daily_rows = (
        db.query(
            cast(MetaAdsInsightsDaily.date, Date).label("day"),
            func.sum(MetaAdsInsightsDaily.spend).label("spend"),
            func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
            func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
        )
        .filter(
            MetaAdsInsightsDaily.organization_id == org_id,
            MetaAdsInsightsDaily.date >= start_dt,
            MetaAdsInsightsDaily.date <= end_dt,
        )
        .group_by(cast(MetaAdsInsightsDaily.date, Date))
        .order_by(cast(MetaAdsInsightsDaily.date, Date))
        .all()
    )

    daily_trend = [
        {
            "date": str(r.day),
            "spend": round(float(r.spend or 0), 2),
            "clicks": int(r.clicks or 0),
            "impressions": int(r.impressions or 0),
        }
        for r in daily_rows
    ]

    return {
        "period": {"start": str(start), "end": str(end)},
        "summary": summary,
        "campaigns": campaigns,
        "daily_trend": daily_trend,
    }


@router.get("/meta/demographics")
async def get_meta_demographics(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    campaign_id: Optional[str] = Query(None),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Meta Ads audience demographics — age and gender breakdown."""
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    filters = [
        MetaAdsInsightsDemographics.organization_id == org_id,
        MetaAdsInsightsDemographics.date >= start_dt,
        MetaAdsInsightsDemographics.date <= end_dt,
    ]
    if campaign_id:
        filters.append(MetaAdsInsightsDemographics.campaign_id == campaign_id)

    # Age breakdown
    age_rows = (
        db.query(
            MetaAdsInsightsDemographics.age,
            func.sum(MetaAdsInsightsDemographics.spend).label("spend"),
            func.sum(MetaAdsInsightsDemographics.clicks).label("clicks"),
            func.sum(MetaAdsInsightsDemographics.impressions).label("impressions"),
        )
        .filter(*filters, MetaAdsInsightsDemographics.age.isnot(None))
        .group_by(MetaAdsInsightsDemographics.age)
        .order_by(MetaAdsInsightsDemographics.age)
        .all()
    )

    # Gender breakdown
    gender_rows = (
        db.query(
            MetaAdsInsightsDemographics.gender,
            func.sum(MetaAdsInsightsDemographics.spend).label("spend"),
            func.sum(MetaAdsInsightsDemographics.clicks).label("clicks"),
            func.sum(MetaAdsInsightsDemographics.impressions).label("impressions"),
        )
        .filter(*filters, MetaAdsInsightsDemographics.gender.isnot(None))
        .group_by(MetaAdsInsightsDemographics.gender)
        .all()
    )

    return {
        "period": {"start": str(start), "end": str(end)},
        "age_breakdown": [
            {"age": r.age, "spend": round(float(r.spend or 0), 2), "clicks": int(r.clicks or 0), "impressions": int(r.impressions or 0)}
            for r in age_rows
        ],
        "gender_breakdown": [
            {"gender": r.gender, "spend": round(float(r.spend or 0), 2), "clicks": int(r.clicks or 0), "impressions": int(r.impressions or 0)}
            for r in gender_rows
        ],
    }


@router.get("/meta/creatives")
async def get_meta_creatives(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    limit: int = Query(10, ge=1, le=50),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Top Meta Ads creatives by spend with performance metrics."""
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    # Aggregate insights at ad level
    ad_stats = (
        db.query(
            MetaAdsInsightsDaily.ad_id,
            func.sum(MetaAdsInsightsDaily.spend).label("spend"),
            func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
            func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
        )
        .filter(
            MetaAdsInsightsDaily.organization_id == org_id,
            MetaAdsInsightsDaily.date >= start_dt,
            MetaAdsInsightsDaily.date <= end_dt,
            MetaAdsInsightsDaily.ad_id.isnot(None),
        )
        .group_by(MetaAdsInsightsDaily.ad_id)
        .order_by(func.sum(MetaAdsInsightsDaily.spend).desc())
        .limit(limit)
        .all()
    )

    if not ad_stats:
        return {"period": {"start": str(start), "end": str(end)}, "creatives": []}

    ad_ids = [r.ad_id for r in ad_stats]

    # Get ad info (name, creative_id, media_type)
    ads = db.query(MetaAdsAd).filter(
        MetaAdsAd.organization_id == org_id,
        MetaAdsAd.ad_id.in_(ad_ids),
    ).all()
    ad_info = {a.ad_id: a for a in ads}

    # Get creative info (headline, body, thumbnail)
    creative_ids = [a.creative_id for a in ads if a.creative_id]
    creative_info = {}
    if creative_ids:
        creatives = db.query(MetaAdsCreative).filter(
            MetaAdsCreative.organization_id == org_id,
            MetaAdsCreative.creative_id.in_(creative_ids),
        ).all()
        creative_info = {c.creative_id: c for c in creatives}

    # Get lead counts per ad
    lead_counts = {}
    lead_rows = (
        db.query(
            OrganizationMetaLead.ad_id,
            func.count(OrganizationMetaLead.id).label("leads"),
        )
        .filter(
            OrganizationMetaLead.organization_id == org_id,
            OrganizationMetaLead.ad_id.in_(ad_ids),
            OrganizationMetaLead.created_at >= start_dt,
            OrganizationMetaLead.created_at <= end_dt,
        )
        .group_by(OrganizationMetaLead.ad_id)
        .all()
    )
    for lr in lead_rows:
        lead_counts[lr.ad_id] = lr.leads

    result = []
    for r in ad_stats:
        ad = ad_info.get(r.ad_id)
        creative = creative_info.get(ad.creative_id) if ad and ad.creative_id else None
        c_spend = float(r.spend or 0)
        c_clicks = int(r.clicks or 0)
        c_impressions = int(r.impressions or 0)
        c_leads = lead_counts.get(r.ad_id, 0)
        result.append({
            "ad_id": str(r.ad_id),
            "ad_name": ad.name if ad else "Unknown",
            "headline": creative.headline if creative else None,
            "body": (creative.body[:150] + "...") if creative and creative.body and len(creative.body) > 150 else (creative.body if creative else None),
            "thumbnail_url": creative.thumbnail_url if creative else None,
            "media_type": ad.media_type if ad else None,
            "spend": round(c_spend, 2),
            "clicks": c_clicks,
            "impressions": c_impressions,
            "ctr": _safe_div(c_clicks * 100, c_impressions),
            "leads": c_leads,
            "cpl": _safe_div(c_spend, c_leads),
        })

    return {"period": {"start": str(start), "end": str(end)}, "creatives": result}


@router.get("/meta/quality-rankings")
async def get_meta_quality_rankings(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Meta Ads quality ranking distribution across ads."""
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    filters = [
        MetaAdsInsightsDaily.organization_id == org_id,
        MetaAdsInsightsDaily.date >= start_dt,
        MetaAdsInsightsDaily.date <= end_dt,
    ]

    def _ranking_dist(col):
        rows = (
            db.query(col, func.count(func.distinct(MetaAdsInsightsDaily.ad_id)))
            .filter(*filters, col.isnot(None), col != "")
            .group_by(col)
            .all()
        )
        return {r[0]: r[1] for r in rows}

    return {
        "period": {"start": str(start), "end": str(end)},
        "quality": _ranking_dist(MetaAdsInsightsDaily.quality_ranking),
        "engagement": _ranking_dist(MetaAdsInsightsDaily.engagement_rate_ranking),
        "conversion": _ranking_dist(MetaAdsInsightsDaily.conversion_rate_ranking),
    }


# ---------------------------------------------------------------------------
# Google Ads — Additional Endpoints
# ---------------------------------------------------------------------------

@router.get("/google/keywords")
async def get_google_keywords(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    campaign_id: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=100),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Top keywords by spend with performance metrics."""
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    filters = [
        KeywordPerformance.organization_id == org_id,
        KeywordPerformance.date >= start_dt,
        KeywordPerformance.date <= end_dt,
    ]
    if campaign_id:
        filters.append(KeywordPerformance.campaign_id == campaign_id)

    rows = (
        db.query(
            KeywordPerformance.keyword_text,
            KeywordPerformance.match_type,
            func.avg(KeywordPerformance.quality_score).label("quality_score"),
            func.sum(KeywordPerformance.clicks).label("clicks"),
            func.sum(KeywordPerformance.impressions).label("impressions"),
            func.sum(KeywordPerformance.cost_micros).label("cost_micros"),
            func.sum(KeywordPerformance.conversions).label("conversions"),
        )
        .filter(*filters)
        .group_by(KeywordPerformance.keyword_text, KeywordPerformance.match_type)
        .order_by(func.sum(KeywordPerformance.cost_micros).desc())
        .limit(limit)
        .all()
    )

    result = []
    for r in rows:
        cost = float(r.cost_micros or 0) / 1e6
        clicks = int(r.clicks or 0)
        impressions = int(r.impressions or 0)
        conversions = float(r.conversions or 0)
        result.append({
            "keyword": r.keyword_text,
            "match_type": r.match_type,
            "quality_score": round(float(r.quality_score), 1) if r.quality_score else None,
            "clicks": clicks,
            "impressions": impressions,
            "ctr": _safe_div(clicks * 100, impressions),
            "cost": round(cost, 2),
            "conversions": round(conversions, 1),
            "cpa": _safe_div(cost, conversions),
        })

    return {"period": {"start": str(start), "end": str(end)}, "keywords": result}


@router.get("/google/search-terms")
async def get_google_search_terms(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    campaign_id: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=100),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Top search terms by spend — what people actually search."""
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    filters = [
        SearchTermPerformance.organization_id == org_id,
        SearchTermPerformance.date >= start_dt,
        SearchTermPerformance.date <= end_dt,
    ]
    if campaign_id:
        filters.append(SearchTermPerformance.campaign_id == campaign_id)

    rows = (
        db.query(
            SearchTermPerformance.search_term,
            func.sum(SearchTermPerformance.clicks).label("clicks"),
            func.sum(SearchTermPerformance.impressions).label("impressions"),
            func.sum(SearchTermPerformance.cost_micros).label("cost_micros"),
            func.sum(SearchTermPerformance.conversions).label("conversions"),
        )
        .filter(*filters)
        .group_by(SearchTermPerformance.search_term)
        .order_by(func.sum(SearchTermPerformance.cost_micros).desc())
        .limit(limit)
        .all()
    )

    result = []
    for r in rows:
        cost = float(r.cost_micros or 0) / 1e6
        clicks = int(r.clicks or 0)
        impressions = int(r.impressions or 0)
        conversions = float(r.conversions or 0)
        result.append({
            "search_term": r.search_term,
            "clicks": clicks,
            "impressions": impressions,
            "ctr": _safe_div(clicks * 100, impressions),
            "cost": round(cost, 2),
            "conversions": round(conversions, 1),
            "cpa": _safe_div(cost, conversions),
        })

    return {"period": {"start": str(start), "end": str(end)}, "search_terms": result}


# ---------------------------------------------------------------------------
# SF Leads Tab
# ---------------------------------------------------------------------------

def _get_funnel_counts(db: Session, org_id: str, start_dt, end_dt):
    """Count SF leads per synth funnel stage using org-specific stage mappings."""
    # CPTS-created SF tables use 'app.organization_id' in RLS policies,
    # while our activate_rls() only sets 'app.current_org_id'. Set both.
    db.execute(text("SELECT set_config('app.organization_id', :org_id, true)"), {"org_id": str(org_id)})

    # Find the lead_status field to scope mappings correctly
    lead_status_field = db.query(OrganizationSalesforceField).filter(
        OrganizationSalesforceField.organization_id == org_id,
        OrganizationSalesforceField.mapped_to_standard == "lead_status",
    ).first()

    mapping_filter = [
        OrganizationStageMapping.organization_id == org_id,
        OrganizationStageMapping.is_active == True,  # noqa: E712
    ]
    if lead_status_field:
        mapping_filter.append(OrganizationStageMapping.source_field_id == lead_status_field.id)

    mappings = db.query(
        OrganizationStageMapping.source_value,
        OrganizationStageMapping.standard_stage,
    ).filter(*mapping_filter).all()

    # Build source_value → funnel_stage lookup
    value_to_funnel = {}
    for m in mappings:
        funnel = STAGE_TO_FUNNEL.get(m.standard_stage)
        if funnel:
            value_to_funnel[m.source_value] = funnel

    # If no mappings, use defaults (no "new" — it's auto-calculated as total count)
    if not value_to_funnel:
        value_to_funnel = {
            "Pending VOB": "pending_vob",
            "Viable VOB": "viable_vob", "Viable_VOB": "viable_vob", "VOB Approved": "viable_vob",
            "Pitched": "pitched", "Pending Admit": "pitched",
            "Admitted": "admitted",
            "Referred Out": "referred_out",
        }

    # Query lead stage counts
    stage_counts = (
        db.query(
            OrganizationSalesforceLead.stage_status,
            func.count(OrganizationSalesforceLead.id),
        )
        .filter(
            OrganizationSalesforceLead.organization_id == org_id,
            OrganizationSalesforceLead.created_date >= start_dt,
            OrganizationSalesforceLead.created_date <= end_dt,
        )
        .group_by(OrganizationSalesforceLead.stage_status)
        .all()
    )

    # Roll up into funnel stages
    funnel = {k: 0 for k in SYNTH_FUNNEL_STAGES}
    total = 0
    for stage_val, cnt in stage_counts:
        total += cnt
        funnel_key = value_to_funnel.get(stage_val)
        if funnel_key and funnel_key != "new":
            funnel[funnel_key] += cnt

    # "New" = total count — every lead is new regardless of current stage
    funnel["new"] = total

    # Cumulative: each stage includes leads that reached it or progressed beyond.
    # Funnel: new → pending_vob → (referred_out | viable_vob → pitched → admitted)
    # referred_out branches off from pending_vob — it's NOT downstream of viable_vob.
    raw = {k: v for k, v in funnel.items()}
    funnel["pitched"] = raw["pitched"] + raw["admitted"]
    funnel["viable_vob"] = raw["viable_vob"] + funnel["pitched"]
    # pending_vob includes viable_vob path + referred_out branch
    funnel["pending_vob"] = raw["pending_vob"] + funnel["viable_vob"] + raw["referred_out"]

    unmapped_count = 0  # No longer relevant; all leads are counted

    result = []
    for key, info in SYNTH_FUNNEL_STAGES.items():
        result.append({
            "stage": key,
            "label": info["label"],
            "color": info["color"],
            "count": funnel[key],
            "rate": _safe_div(funnel[key] * 100, total),
        })

    return result, total, unmapped_count


@router.get("/sf-leads/summary")
async def get_sf_leads_summary(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """SF Leads 5-stage funnel summary."""
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    funnel, total, unmapped = _get_funnel_counts(db, org_id, start_dt, end_dt)

    # Compute conversion metrics from funnel counts
    funnel_map = {f["stage"]: f["count"] for f in funnel}
    vob_rate = _safe_div(funnel_map.get("pending_vob", 0) * 100, total)
    viable_rate = _safe_div(funnel_map.get("viable_vob", 0) * 100, total)
    admit_rate = _safe_div(funnel_map.get("admitted", 0) * 100, total)

    return {
        "period": {"start": str(start), "end": str(end)},
        "total_leads": total,
        "unmapped_count": unmapped,
        "funnel": funnel,
        "conversion_metrics": {
            "vob_rate": vob_rate,
            "viable_rate": viable_rate,
            "admit_rate": admit_rate,
        },
    }


@router.get("/sf-leads/leads")
async def get_sf_leads_list(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    source_group: Optional[str] = Query(None, description="Lead source group filter"),
    stage: Optional[str] = Query(None, description="Funnel stage filter"),
    owner: Optional[str] = Query(None, description="Owner name filter"),
    sort_by: Optional[str] = Query(None, description="Sort column"),
    sort_dir: Optional[str] = Query("desc", description="asc or desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Paginated SF lead list with optional filters."""
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    db.execute(text("SELECT set_config('app.organization_id', :org_id, true)"), {"org_id": str(org_id)})

    # Build stage mapping lookup for funnel_stage computation
    stage_maps = db.query(
        OrganizationStageMapping.source_value,
        OrganizationStageMapping.standard_stage,
    ).filter(
        OrganizationStageMapping.organization_id == org_id,
        OrganizationStageMapping.is_active == True,  # noqa: E712
    ).all()
    value_to_funnel = {}
    for m in stage_maps:
        f = STAGE_TO_FUNNEL.get(m.standard_stage)
        if f:
            value_to_funnel[m.source_value] = f

    q = db.query(OrganizationSalesforceLead).filter(
        OrganizationSalesforceLead.organization_id == org_id,
        OrganizationSalesforceLead.created_date >= start_dt,
        OrganizationSalesforceLead.created_date <= end_dt,
    )

    # Filter by lead source group
    if source_group:
        source_values = (
            db.query(OrganizationLeadSourceMapping.source_value)
            .filter(
                OrganizationLeadSourceMapping.organization_id == org_id,
                OrganizationLeadSourceMapping.group_name == source_group,
                OrganizationLeadSourceMapping.is_active == True,  # noqa: E712
            )
            .all()
        )
        vals = [sv.source_value for sv in source_values]
        if vals:
            q = q.filter(OrganizationSalesforceLead.lead_source.in_(vals))
        else:
            q = q.filter(OrganizationSalesforceLead.lead_source == source_group)

    # Filter by funnel stage
    if stage and stage in SYNTH_FUNNEL_STAGES:
        stage_info = SYNTH_FUNNEL_STAGES[stage]
        included_standard = stage_info["includes"]
        mapped_values = (
            db.query(OrganizationStageMapping.source_value)
            .filter(
                OrganizationStageMapping.organization_id == org_id,
                OrganizationStageMapping.standard_stage.in_(list(included_standard)),
                OrganizationStageMapping.is_active == True,  # noqa: E712
            )
            .all()
        )
        if mapped_values:
            q = q.filter(OrganizationSalesforceLead.stage_status.in_([m.source_value for m in mapped_values]))

    # Filter by owner
    if owner:
        q = q.filter(OrganizationSalesforceLead.owner_name == owner)

    # Server-side sorting
    sort_col_map = {
        "created_date": OrganizationSalesforceLead.created_date,
        "owner_name": OrganizationSalesforceLead.owner_name,
        "stage_status": OrganizationSalesforceLead.stage_status,
        "lead_source": OrganizationSalesforceLead.lead_source,
    }
    sort_column = sort_col_map.get(sort_by, OrganizationSalesforceLead.created_date)
    order = sort_column.asc() if sort_dir == "asc" else sort_column.desc()

    total = q.count()
    leads = (
        q.order_by(order)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    now = datetime.now()
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "leads": [
            {
                "id": l.id,
                "salesforce_id": l.salesforce_id,
                "name": f"{l.first_name or ''} {l.last_name or ''}".strip() or None,
                "stage_status": l.stage_status,
                "funnel_stage": value_to_funnel.get(l.stage_status),
                "lead_source": l.lead_source,
                "owner_name": l.owner_name,
                "company": l.company,
                "created_date": str(l.created_date) if l.created_date else None,
                "days_since_created": (now - l.created_date).days if l.created_date else None,
                "gclid": l.gclid,
                "fbclid": l.fbclid,
            }
            for l in leads
        ],
    }


@router.get("/sf-leads/source-breakdown")
async def get_sf_leads_source_breakdown(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Lead source breakdown table: rows = source groups, cols = funnel stage counts."""
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    # Get source value → group mapping
    source_mappings = (
        db.query(OrganizationLeadSourceMapping)
        .filter(
            OrganizationLeadSourceMapping.organization_id == org_id,
            OrganizationLeadSourceMapping.is_active == True,  # noqa: E712
        )
        .all()
    )
    value_to_group = {m.source_value: m.group_name for m in source_mappings}
    group_labels = {m.group_name: m.group_label for m in source_mappings}

    # Get stage mappings
    stage_maps = db.query(
        OrganizationStageMapping.source_value,
        OrganizationStageMapping.standard_stage,
    ).filter(
        OrganizationStageMapping.organization_id == org_id,
        OrganizationStageMapping.is_active == True,  # noqa: E712
    ).all()
    value_to_funnel_stage = {}
    for m in stage_maps:
        funnel = STAGE_TO_FUNNEL.get(m.standard_stage)
        if funnel:
            value_to_funnel_stage[m.source_value] = funnel

    # Query all leads in period
    lead_rows = (
        db.query(
            OrganizationSalesforceLead.lead_source,
            OrganizationSalesforceLead.stage_status,
            func.count(OrganizationSalesforceLead.id).label("cnt"),
        )
        .filter(
            OrganizationSalesforceLead.organization_id == org_id,
            OrganizationSalesforceLead.created_date >= start_dt,
            OrganizationSalesforceLead.created_date <= end_dt,
        )
        .group_by(
            OrganizationSalesforceLead.lead_source,
            OrganizationSalesforceLead.stage_status,
        )
        .all()
    )

    # Build breakdown: group → {stage → raw count}
    breakdown = defaultdict(lambda: {k: 0 for k in SYNTH_FUNNEL_STAGES})
    group_totals = defaultdict(int)
    for row in lead_rows:
        group = value_to_group.get(row.lead_source, "other")
        group_totals[group] += row.cnt
        funnel_stage = value_to_funnel_stage.get(row.stage_status)
        if funnel_stage and funnel_stage != "new":
            breakdown[group][funnel_stage] += row.cnt

    # Apply cumulative funnel + auto "new" = total per group
    # referred_out branches off from pending_vob, not downstream of viable_vob.
    for group in breakdown:
        raw = {k: v for k, v in breakdown[group].items()}
        breakdown[group]["new"] = group_totals[group]
        breakdown[group]["pitched"] = raw["pitched"] + raw["admitted"]
        breakdown[group]["viable_vob"] = raw["viable_vob"] + breakdown[group]["pitched"]
        breakdown[group]["pending_vob"] = raw["pending_vob"] + breakdown[group]["viable_vob"] + raw["referred_out"]

    # Format response
    result = []
    for group_name, stages in breakdown.items():
        total = group_totals[group_name]
        result.append({
            "group_name": group_name,
            "group_label": group_labels.get(group_name, group_name.replace("_", " ").title()),
            "total": total,
            **stages,
        })
    result.sort(key=lambda r: r["total"], reverse=True)

    return {"period": {"start": str(start), "end": str(end)}, "breakdown": result}


@router.get("/sf-leads/filter-options")
async def get_sf_leads_filter_options(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Return available filter options for SF Leads tab."""
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    # Set RLS for CPTS tables
    db.execute(text("SELECT set_config('app.organization_id', :org_id, true)"), {"org_id": str(org_id)})

    # Source groups
    source_mappings = (
        db.query(
            OrganizationLeadSourceMapping.group_name,
            OrganizationLeadSourceMapping.group_label,
        )
        .filter(
            OrganizationLeadSourceMapping.organization_id == org_id,
            OrganizationLeadSourceMapping.is_active == True,  # noqa: E712
        )
        .distinct()
        .all()
    )
    source_groups = [{"value": m.group_name, "label": m.group_label} for m in source_mappings]

    # Funnel stages
    funnel_stages = [
        {"value": k, "label": v["label"]}
        for k, v in SYNTH_FUNNEL_STAGES.items()
        if k != "new"  # "new" = all leads, not a useful filter
    ]

    # Owners
    owners = (
        db.query(OrganizationSalesforceLead.owner_name)
        .filter(
            OrganizationSalesforceLead.organization_id == org_id,
            OrganizationSalesforceLead.created_date >= start_dt,
            OrganizationSalesforceLead.created_date <= end_dt,
            OrganizationSalesforceLead.owner_name.isnot(None),
            OrganizationSalesforceLead.owner_name != "",
        )
        .distinct()
        .order_by(OrganizationSalesforceLead.owner_name)
        .all()
    )

    return {
        "source_groups": source_groups,
        "funnel_stages": funnel_stages,
        "owners": [o.owner_name for o in owners],
    }


@router.get("/sf-leads/trend")
async def get_sf_leads_trend(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    source_group: Optional[str] = Query(None),
    stage: Optional[str] = Query(None),
    owner: Optional[str] = Query(None),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Daily lead creation trend with optional filters."""
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    db.execute(text("SELECT set_config('app.organization_id', :org_id, true)"), {"org_id": str(org_id)})

    filters = [
        OrganizationSalesforceLead.organization_id == org_id,
        OrganizationSalesforceLead.created_date >= start_dt,
        OrganizationSalesforceLead.created_date <= end_dt,
    ]

    if source_group:
        source_values = (
            db.query(OrganizationLeadSourceMapping.source_value)
            .filter(
                OrganizationLeadSourceMapping.organization_id == org_id,
                OrganizationLeadSourceMapping.group_name == source_group,
                OrganizationLeadSourceMapping.is_active == True,  # noqa: E712
            )
            .all()
        )
        vals = [sv.source_value for sv in source_values]
        if vals:
            filters.append(OrganizationSalesforceLead.lead_source.in_(vals))

    if stage and stage in SYNTH_FUNNEL_STAGES:
        stage_info = SYNTH_FUNNEL_STAGES[stage]
        mapped_values = (
            db.query(OrganizationStageMapping.source_value)
            .filter(
                OrganizationStageMapping.organization_id == org_id,
                OrganizationStageMapping.standard_stage.in_(list(stage_info["includes"])),
                OrganizationStageMapping.is_active == True,  # noqa: E712
            )
            .all()
        )
        if mapped_values:
            filters.append(OrganizationSalesforceLead.stage_status.in_([m.source_value for m in mapped_values]))

    if owner:
        filters.append(OrganizationSalesforceLead.owner_name == owner)

    rows = (
        db.query(
            cast(OrganizationSalesforceLead.created_date, Date).label("day"),
            func.count(OrganizationSalesforceLead.id).label("count"),
        )
        .filter(*filters)
        .group_by("day")
        .order_by("day")
        .all()
    )

    return {
        "period": {"start": str(start), "end": str(end)},
        "daily": [{"date": str(r.day), "count": r.count} for r in rows],
    }


@router.get("/sf-leads/owner-breakdown")
async def get_sf_leads_owner_breakdown(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    source_group: Optional[str] = Query(None),
    stage: Optional[str] = Query(None),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Per-owner lead breakdown with funnel stage counts."""
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    db.execute(text("SELECT set_config('app.organization_id', :org_id, true)"), {"org_id": str(org_id)})

    # Build stage mapping lookup
    stage_maps = db.query(
        OrganizationStageMapping.source_value,
        OrganizationStageMapping.standard_stage,
    ).filter(
        OrganizationStageMapping.organization_id == org_id,
        OrganizationStageMapping.is_active == True,  # noqa: E712
    ).all()
    value_to_funnel_stage = {}
    for m in stage_maps:
        funnel = STAGE_TO_FUNNEL.get(m.standard_stage)
        if funnel:
            value_to_funnel_stage[m.source_value] = funnel

    filters = [
        OrganizationSalesforceLead.organization_id == org_id,
        OrganizationSalesforceLead.created_date >= start_dt,
        OrganizationSalesforceLead.created_date <= end_dt,
    ]

    if source_group:
        source_values = (
            db.query(OrganizationLeadSourceMapping.source_value)
            .filter(
                OrganizationLeadSourceMapping.organization_id == org_id,
                OrganizationLeadSourceMapping.group_name == source_group,
                OrganizationLeadSourceMapping.is_active == True,  # noqa: E712
            )
            .all()
        )
        vals = [sv.source_value for sv in source_values]
        if vals:
            filters.append(OrganizationSalesforceLead.lead_source.in_(vals))

    if stage and stage in SYNTH_FUNNEL_STAGES:
        stage_info = SYNTH_FUNNEL_STAGES[stage]
        mapped_values = (
            db.query(OrganizationStageMapping.source_value)
            .filter(
                OrganizationStageMapping.organization_id == org_id,
                OrganizationStageMapping.standard_stage.in_(list(stage_info["includes"])),
                OrganizationStageMapping.is_active == True,  # noqa: E712
            )
            .all()
        )
        if mapped_values:
            filters.append(OrganizationSalesforceLead.stage_status.in_([m.source_value for m in mapped_values]))

    rows = (
        db.query(
            OrganizationSalesforceLead.owner_name,
            OrganizationSalesforceLead.stage_status,
            func.count(OrganizationSalesforceLead.id).label("cnt"),
        )
        .filter(*filters)
        .group_by(OrganizationSalesforceLead.owner_name, OrganizationSalesforceLead.stage_status)
        .all()
    )

    # Aggregate by owner
    owner_data = defaultdict(lambda: {k: 0 for k in SYNTH_FUNNEL_STAGES})
    owner_totals = defaultdict(int)
    for row in rows:
        owner = row.owner_name or "Unassigned"
        owner_totals[owner] += row.cnt
        funnel_stage = value_to_funnel_stage.get(row.stage_status)
        if funnel_stage and funnel_stage != "new":
            owner_data[owner][funnel_stage] += row.cnt

    # Apply cumulative funnel
    for owner in owner_data:
        raw = {k: v for k, v in owner_data[owner].items()}
        owner_data[owner]["new"] = owner_totals[owner]
        owner_data[owner]["pitched"] = raw["pitched"] + raw["admitted"]
        owner_data[owner]["viable_vob"] = raw["viable_vob"] + owner_data[owner]["pitched"]
        owner_data[owner]["pending_vob"] = raw["pending_vob"] + owner_data[owner]["viable_vob"] + raw["referred_out"]

    result = []
    for owner_name, stages in owner_data.items():
        result.append({"owner_name": owner_name, "total": owner_totals[owner_name], **stages})
    result.sort(key=lambda r: r["total"], reverse=True)

    return {"period": {"start": str(start), "end": str(end)}, "breakdown": result}


# ---------------------------------------------------------------------------
# SF Opportunities Tab
# ---------------------------------------------------------------------------

def _get_opp_funnel_counts(db: Session, org_id: str, start_dt, end_dt):
    """Count SF opportunities per synth funnel stage."""
    # CPTS-created SF tables use 'app.organization_id' in RLS policies,
    # while our activate_rls() only sets 'app.current_org_id'. Set both.
    db.execute(text("SELECT set_config('app.organization_id', :org_id, true)"), {"org_id": str(org_id)})

    # Find the opp_stage field to scope mappings correctly
    opp_stage_field = db.query(OrganizationSalesforceField).filter(
        OrganizationSalesforceField.organization_id == org_id,
        OrganizationSalesforceField.mapped_to_standard == "opp_stage",
    ).first()

    mapping_filter = [
        OrganizationStageMapping.organization_id == org_id,
        OrganizationStageMapping.is_active == True,  # noqa: E712
    ]
    if opp_stage_field:
        mapping_filter.append(OrganizationStageMapping.source_field_id == opp_stage_field.id)

    mappings = db.query(
        OrganizationStageMapping.source_value,
        OrganizationStageMapping.standard_stage,
    ).filter(*mapping_filter).all()

    value_to_funnel = {}
    for m in mappings:
        funnel = STAGE_TO_FUNNEL.get(m.standard_stage)
        if funnel:
            value_to_funnel[m.source_value] = funnel

    # Defaults for opportunities (no "new" — it's auto-calculated as total count)
    if not value_to_funnel:
        value_to_funnel = {
            "Pending VOB": "pending_vob",
            "Viable VOB": "viable_vob",
            "Negotiation/Review": "pitched", "Proposal/Price Quote": "pitched",
            "Closed Won": "admitted",
            "Referred Out": "referred_out",
        }

    stage_counts = (
        db.query(
            OrganizationSalesforceOpportunity.stage_name,
            func.count(OrganizationSalesforceOpportunity.id),
            func.coalesce(func.sum(OrganizationSalesforceOpportunity.amount), 0),
        )
        .filter(
            OrganizationSalesforceOpportunity.organization_id == org_id,
            OrganizationSalesforceOpportunity.created_date >= start_dt,
            OrganizationSalesforceOpportunity.created_date <= end_dt,
        )
        .group_by(OrganizationSalesforceOpportunity.stage_name)
        .all()
    )

    funnel_counts = {k: 0 for k in SYNTH_FUNNEL_STAGES}
    funnel_amounts = {k: 0.0 for k in SYNTH_FUNNEL_STAGES}
    total = 0
    for stage_val, cnt, amt in stage_counts:
        total += cnt
        funnel_key = value_to_funnel.get(stage_val)
        if funnel_key and funnel_key != "new":
            funnel_counts[funnel_key] += cnt
            funnel_amounts[funnel_key] += float(amt or 0)

    # "New" = total count — every opportunity is counted as new
    funnel_counts["new"] = total

    # Cumulative: new → pending_vob → (referred_out | viable_vob → pitched → admitted)
    # referred_out branches off from pending_vob, not downstream of viable_vob.
    raw_c = {k: v for k, v in funnel_counts.items()}
    raw_a = {k: v for k, v in funnel_amounts.items()}
    funnel_counts["pitched"] = raw_c["pitched"] + raw_c["admitted"]
    funnel_amounts["pitched"] = raw_a["pitched"] + raw_a["admitted"]
    funnel_counts["viable_vob"] = raw_c["viable_vob"] + funnel_counts["pitched"]
    funnel_amounts["viable_vob"] = raw_a["viable_vob"] + funnel_amounts["pitched"]
    funnel_counts["pending_vob"] = raw_c["pending_vob"] + funnel_counts["viable_vob"] + raw_c["referred_out"]
    funnel_amounts["pending_vob"] = raw_a["pending_vob"] + funnel_amounts["viable_vob"] + raw_a["referred_out"]

    unmapped_count = 0
    total_amount = sum(raw_a.values())

    result = []
    for key, info in SYNTH_FUNNEL_STAGES.items():
        result.append({
            "stage": key,
            "label": info["label"],
            "color": info["color"],
            "count": funnel_counts[key],
            "amount": round(funnel_amounts[key], 2),
            "rate": _safe_div(funnel_counts[key] * 100, total),
        })

    return result, total, total_amount, unmapped_count


@router.get("/sf-opps/summary")
async def get_sf_opps_summary(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """SF Opportunities 5-stage funnel summary with amounts."""
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    funnel, total, total_amount, unmapped = _get_opp_funnel_counts(db, org_id, start_dt, end_dt)

    # Conversion metrics
    funnel_map = {f["stage"]: f for f in funnel}
    admitted = funnel_map.get("admitted", {})
    win_rate = _safe_div((admitted.get("count", 0)) * 100, total)
    avg_deal_size = _safe_div(total_amount, total)

    pipeline = db.query(
        func.coalesce(func.sum(OrganizationSalesforceOpportunity.amount), 0),
    ).filter(
        OrganizationSalesforceOpportunity.organization_id == org_id,
        OrganizationSalesforceOpportunity.created_date >= start_dt,
        OrganizationSalesforceOpportunity.created_date <= end_dt,
        OrganizationSalesforceOpportunity.is_closed == False,  # noqa: E712
    ).scalar()

    return {
        "period": {"start": str(start), "end": str(end)},
        "total_opportunities": total,
        "total_amount": round(total_amount, 2),
        "unmapped_count": unmapped,
        "funnel": funnel,
        "conversion_metrics": {
            "win_rate": win_rate,
            "avg_deal_size": round(avg_deal_size, 2),
            "pipeline_value": round(float(pipeline or 0), 2),
        },
    }


@router.get("/sf-opps/opportunities")
async def get_sf_opps_list(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    source_group: Optional[str] = Query(None, description="Lead source group filter"),
    stage: Optional[str] = Query(None, description="Funnel stage filter"),
    owner: Optional[str] = Query(None, description="Owner name filter"),
    sort_by: Optional[str] = Query(None, description="Sort column"),
    sort_dir: Optional[str] = Query("desc", description="asc or desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Paginated SF opportunity list with optional filters."""
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    db.execute(text("SELECT set_config('app.organization_id', :org_id, true)"), {"org_id": str(org_id)})

    # Build stage mapping lookup for funnel_stage computation
    stage_maps = db.query(
        OrganizationStageMapping.source_value,
        OrganizationStageMapping.standard_stage,
    ).filter(
        OrganizationStageMapping.organization_id == org_id,
        OrganizationStageMapping.is_active == True,  # noqa: E712
    ).all()
    value_to_funnel = {}
    for m in stage_maps:
        f = STAGE_TO_FUNNEL.get(m.standard_stage)
        if f:
            value_to_funnel[m.source_value] = f

    q = db.query(OrganizationSalesforceOpportunity).filter(
        OrganizationSalesforceOpportunity.organization_id == org_id,
        OrganizationSalesforceOpportunity.created_date >= start_dt,
        OrganizationSalesforceOpportunity.created_date <= end_dt,
    )

    if source_group:
        source_values = (
            db.query(OrganizationLeadSourceMapping.source_value)
            .filter(
                OrganizationLeadSourceMapping.organization_id == org_id,
                OrganizationLeadSourceMapping.group_name == source_group,
                OrganizationLeadSourceMapping.is_active == True,  # noqa: E712
            )
            .all()
        )
        vals = [sv.source_value for sv in source_values]
        if vals:
            q = q.filter(OrganizationSalesforceOpportunity.lead_source.in_(vals))
        else:
            q = q.filter(OrganizationSalesforceOpportunity.lead_source == source_group)

    if stage and stage in SYNTH_FUNNEL_STAGES:
        stage_info = SYNTH_FUNNEL_STAGES[stage]
        included_standard = stage_info["includes"]
        mapped_values = (
            db.query(OrganizationStageMapping.source_value)
            .filter(
                OrganizationStageMapping.organization_id == org_id,
                OrganizationStageMapping.standard_stage.in_(list(included_standard)),
                OrganizationStageMapping.is_active == True,  # noqa: E712
            )
            .all()
        )
        if mapped_values:
            q = q.filter(OrganizationSalesforceOpportunity.stage_name.in_([m.source_value for m in mapped_values]))

    if owner:
        q = q.filter(OrganizationSalesforceOpportunity.owner_name == owner)

    # Server-side sorting
    sort_col_map = {
        "created_date": OrganizationSalesforceOpportunity.created_date,
        "owner_name": OrganizationSalesforceOpportunity.owner_name,
        "stage_name": OrganizationSalesforceOpportunity.stage_name,
        "lead_source": OrganizationSalesforceOpportunity.lead_source,
        "amount": OrganizationSalesforceOpportunity.amount,
        "close_date": OrganizationSalesforceOpportunity.close_date,
    }
    sort_column = sort_col_map.get(sort_by, OrganizationSalesforceOpportunity.created_date)
    order = sort_column.asc() if sort_dir == "asc" else sort_column.desc()

    total = q.count()
    opps = (
        q.order_by(order)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    now = datetime.now()
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "opportunities": [
            {
                "id": o.id,
                "salesforce_id": o.salesforce_id,
                "name": o.name,
                "stage_name": o.stage_name,
                "funnel_stage": value_to_funnel.get(o.stage_name),
                "lead_source": o.lead_source,
                "owner_name": o.owner_name,
                "amount": float(o.amount) if o.amount else None,
                "probability": float(o.probability) if o.probability else None,
                "close_date": str(o.close_date) if o.close_date else None,
                "days_to_close": (o.close_date - o.created_date).days if (o.close_date and o.created_date) else None,
                "is_won": o.is_won,
                "is_closed": o.is_closed,
                "created_date": str(o.created_date) if o.created_date else None,
            }
            for o in opps
        ],
    }


@router.get("/sf-opps/source-breakdown")
async def get_sf_opps_source_breakdown(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Opportunity source breakdown table: rows = source groups, cols = funnel stage counts + amounts."""
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    source_mappings = (
        db.query(OrganizationLeadSourceMapping)
        .filter(
            OrganizationLeadSourceMapping.organization_id == org_id,
            OrganizationLeadSourceMapping.is_active == True,  # noqa: E712
        )
        .all()
    )
    value_to_group = {m.source_value: m.group_name for m in source_mappings}
    group_labels = {m.group_name: m.group_label for m in source_mappings}

    stage_maps = db.query(
        OrganizationStageMapping.source_value,
        OrganizationStageMapping.standard_stage,
    ).filter(
        OrganizationStageMapping.organization_id == org_id,
        OrganizationStageMapping.is_active == True,  # noqa: E712
    ).all()
    value_to_funnel_stage = {}
    for m in stage_maps:
        funnel = STAGE_TO_FUNNEL.get(m.standard_stage)
        if funnel:
            value_to_funnel_stage[m.source_value] = funnel

    opp_rows = (
        db.query(
            OrganizationSalesforceOpportunity.lead_source,
            OrganizationSalesforceOpportunity.stage_name,
            func.count(OrganizationSalesforceOpportunity.id).label("cnt"),
            func.coalesce(func.sum(OrganizationSalesforceOpportunity.amount), 0).label("amt"),
        )
        .filter(
            OrganizationSalesforceOpportunity.organization_id == org_id,
            OrganizationSalesforceOpportunity.created_date >= start_dt,
            OrganizationSalesforceOpportunity.created_date <= end_dt,
        )
        .group_by(
            OrganizationSalesforceOpportunity.lead_source,
            OrganizationSalesforceOpportunity.stage_name,
        )
        .all()
    )

    breakdown = defaultdict(lambda: {"counts": {k: 0 for k in SYNTH_FUNNEL_STAGES}, "amounts": {k: 0.0 for k in SYNTH_FUNNEL_STAGES}})
    group_totals = defaultdict(lambda: {"count": 0, "amount": 0.0})
    for row in opp_rows:
        group = value_to_group.get(row.lead_source, "other")
        group_totals[group]["count"] += row.cnt
        group_totals[group]["amount"] += float(row.amt or 0)
        funnel_stage = value_to_funnel_stage.get(row.stage_name)
        if funnel_stage and funnel_stage != "new":
            breakdown[group]["counts"][funnel_stage] += row.cnt
            breakdown[group]["amounts"][funnel_stage] += float(row.amt or 0)

    # Apply cumulative funnel + auto "new" = total per group
    # referred_out branches off from pending_vob, not downstream of viable_vob.
    for group in breakdown:
        raw_c = {k: v for k, v in breakdown[group]["counts"].items()}
        raw_a = {k: v for k, v in breakdown[group]["amounts"].items()}
        breakdown[group]["counts"]["new"] = group_totals[group]["count"]
        breakdown[group]["amounts"]["new"] = group_totals[group]["amount"]
        breakdown[group]["counts"]["pitched"] = raw_c["pitched"] + raw_c["admitted"]
        breakdown[group]["amounts"]["pitched"] = raw_a["pitched"] + raw_a["admitted"]
        breakdown[group]["counts"]["viable_vob"] = raw_c["viable_vob"] + breakdown[group]["counts"]["pitched"]
        breakdown[group]["amounts"]["viable_vob"] = raw_a["viable_vob"] + breakdown[group]["amounts"]["pitched"]
        breakdown[group]["counts"]["pending_vob"] = raw_c["pending_vob"] + breakdown[group]["counts"]["viable_vob"] + raw_c["referred_out"]
        breakdown[group]["amounts"]["pending_vob"] = raw_a["pending_vob"] + breakdown[group]["amounts"]["viable_vob"] + raw_a["referred_out"]

    result = []
    for group_name, data in breakdown.items():
        total_count = group_totals[group_name]["count"]
        total_amount = group_totals[group_name]["amount"]
        result.append({
            "group_name": group_name,
            "group_label": group_labels.get(group_name, group_name.replace("_", " ").title()),
            "total_count": total_count,
            "total_amount": round(total_amount, 2),
            "stages": {k: {"count": data["counts"][k], "amount": round(data["amounts"][k], 2)} for k in SYNTH_FUNNEL_STAGES},
        })
    result.sort(key=lambda r: r["total_count"], reverse=True)

    return {"period": {"start": str(start), "end": str(end)}, "breakdown": result}


@router.get("/sf-opps/filter-options")
async def get_sf_opps_filter_options(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Return available filter options for SF Opps tab."""
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    db.execute(text("SELECT set_config('app.organization_id', :org_id, true)"), {"org_id": str(org_id)})

    source_mappings = (
        db.query(
            OrganizationLeadSourceMapping.group_name,
            OrganizationLeadSourceMapping.group_label,
        )
        .filter(
            OrganizationLeadSourceMapping.organization_id == org_id,
            OrganizationLeadSourceMapping.is_active == True,  # noqa: E712
        )
        .distinct()
        .all()
    )
    source_groups = [{"value": m.group_name, "label": m.group_label} for m in source_mappings]

    funnel_stages = [
        {"value": k, "label": v["label"]}
        for k, v in SYNTH_FUNNEL_STAGES.items()
        if k != "new"
    ]

    owners = (
        db.query(OrganizationSalesforceOpportunity.owner_name)
        .filter(
            OrganizationSalesforceOpportunity.organization_id == org_id,
            OrganizationSalesforceOpportunity.created_date >= start_dt,
            OrganizationSalesforceOpportunity.created_date <= end_dt,
            OrganizationSalesforceOpportunity.owner_name.isnot(None),
            OrganizationSalesforceOpportunity.owner_name != "",
        )
        .distinct()
        .order_by(OrganizationSalesforceOpportunity.owner_name)
        .all()
    )

    return {
        "source_groups": source_groups,
        "funnel_stages": funnel_stages,
        "owners": [o.owner_name for o in owners],
    }


@router.get("/sf-opps/trend")
async def get_sf_opps_trend(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    source_group: Optional[str] = Query(None),
    stage: Optional[str] = Query(None),
    owner: Optional[str] = Query(None),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Daily opportunity creation trend with optional filters."""
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    db.execute(text("SELECT set_config('app.organization_id', :org_id, true)"), {"org_id": str(org_id)})

    filters = [
        OrganizationSalesforceOpportunity.organization_id == org_id,
        OrganizationSalesforceOpportunity.created_date >= start_dt,
        OrganizationSalesforceOpportunity.created_date <= end_dt,
    ]

    if source_group:
        source_values = (
            db.query(OrganizationLeadSourceMapping.source_value)
            .filter(
                OrganizationLeadSourceMapping.organization_id == org_id,
                OrganizationLeadSourceMapping.group_name == source_group,
                OrganizationLeadSourceMapping.is_active == True,  # noqa: E712
            )
            .all()
        )
        vals = [sv.source_value for sv in source_values]
        if vals:
            filters.append(OrganizationSalesforceOpportunity.lead_source.in_(vals))

    if stage and stage in SYNTH_FUNNEL_STAGES:
        stage_info = SYNTH_FUNNEL_STAGES[stage]
        mapped_values = (
            db.query(OrganizationStageMapping.source_value)
            .filter(
                OrganizationStageMapping.organization_id == org_id,
                OrganizationStageMapping.standard_stage.in_(list(stage_info["includes"])),
                OrganizationStageMapping.is_active == True,  # noqa: E712
            )
            .all()
        )
        if mapped_values:
            filters.append(OrganizationSalesforceOpportunity.stage_name.in_([m.source_value for m in mapped_values]))

    if owner:
        filters.append(OrganizationSalesforceOpportunity.owner_name == owner)

    rows = (
        db.query(
            cast(OrganizationSalesforceOpportunity.created_date, Date).label("day"),
            func.count(OrganizationSalesforceOpportunity.id).label("count"),
            func.coalesce(func.sum(OrganizationSalesforceOpportunity.amount), 0).label("amount"),
        )
        .filter(*filters)
        .group_by("day")
        .order_by("day")
        .all()
    )

    return {
        "period": {"start": str(start), "end": str(end)},
        "daily": [{"date": str(r.day), "count": r.count, "amount": round(float(r.amount), 2)} for r in rows],
    }


@router.get("/sf-opps/owner-breakdown")
async def get_sf_opps_owner_breakdown(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    source_group: Optional[str] = Query(None),
    stage: Optional[str] = Query(None),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Per-owner opportunity breakdown with funnel stage counts and amounts."""
    start, end = _parse_dates(start_date, end_date)
    org_id = tenant.org_id
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    db.execute(text("SELECT set_config('app.organization_id', :org_id, true)"), {"org_id": str(org_id)})

    stage_maps = db.query(
        OrganizationStageMapping.source_value,
        OrganizationStageMapping.standard_stage,
    ).filter(
        OrganizationStageMapping.organization_id == org_id,
        OrganizationStageMapping.is_active == True,  # noqa: E712
    ).all()
    value_to_funnel_stage = {}
    for m in stage_maps:
        funnel = STAGE_TO_FUNNEL.get(m.standard_stage)
        if funnel:
            value_to_funnel_stage[m.source_value] = funnel

    filters = [
        OrganizationSalesforceOpportunity.organization_id == org_id,
        OrganizationSalesforceOpportunity.created_date >= start_dt,
        OrganizationSalesforceOpportunity.created_date <= end_dt,
    ]

    if source_group:
        source_values = (
            db.query(OrganizationLeadSourceMapping.source_value)
            .filter(
                OrganizationLeadSourceMapping.organization_id == org_id,
                OrganizationLeadSourceMapping.group_name == source_group,
                OrganizationLeadSourceMapping.is_active == True,  # noqa: E712
            )
            .all()
        )
        vals = [sv.source_value for sv in source_values]
        if vals:
            filters.append(OrganizationSalesforceOpportunity.lead_source.in_(vals))

    if stage and stage in SYNTH_FUNNEL_STAGES:
        stage_info = SYNTH_FUNNEL_STAGES[stage]
        mapped_values = (
            db.query(OrganizationStageMapping.source_value)
            .filter(
                OrganizationStageMapping.organization_id == org_id,
                OrganizationStageMapping.standard_stage.in_(list(stage_info["includes"])),
                OrganizationStageMapping.is_active == True,  # noqa: E712
            )
            .all()
        )
        if mapped_values:
            filters.append(OrganizationSalesforceOpportunity.stage_name.in_([m.source_value for m in mapped_values]))

    rows = (
        db.query(
            OrganizationSalesforceOpportunity.owner_name,
            OrganizationSalesforceOpportunity.stage_name,
            func.count(OrganizationSalesforceOpportunity.id).label("cnt"),
            func.coalesce(func.sum(OrganizationSalesforceOpportunity.amount), 0).label("amt"),
        )
        .filter(*filters)
        .group_by(OrganizationSalesforceOpportunity.owner_name, OrganizationSalesforceOpportunity.stage_name)
        .all()
    )

    owner_counts = defaultdict(lambda: {k: 0 for k in SYNTH_FUNNEL_STAGES})
    owner_amounts = defaultdict(lambda: {k: 0.0 for k in SYNTH_FUNNEL_STAGES})
    owner_totals = defaultdict(lambda: {"count": 0, "amount": 0.0})
    for row in rows:
        o = row.owner_name or "Unassigned"
        owner_totals[o]["count"] += row.cnt
        owner_totals[o]["amount"] += float(row.amt or 0)
        funnel_stage = value_to_funnel_stage.get(row.stage_name)
        if funnel_stage and funnel_stage != "new":
            owner_counts[o][funnel_stage] += row.cnt
            owner_amounts[o][funnel_stage] += float(row.amt or 0)

    # Apply cumulative funnel
    for o in owner_counts:
        raw_c = {k: v for k, v in owner_counts[o].items()}
        raw_a = {k: v for k, v in owner_amounts[o].items()}
        owner_counts[o]["new"] = owner_totals[o]["count"]
        owner_amounts[o]["new"] = owner_totals[o]["amount"]
        owner_counts[o]["pitched"] = raw_c["pitched"] + raw_c["admitted"]
        owner_amounts[o]["pitched"] = raw_a["pitched"] + raw_a["admitted"]
        owner_counts[o]["viable_vob"] = raw_c["viable_vob"] + owner_counts[o]["pitched"]
        owner_amounts[o]["viable_vob"] = raw_a["viable_vob"] + owner_amounts[o]["pitched"]
        owner_counts[o]["pending_vob"] = raw_c["pending_vob"] + owner_counts[o]["viable_vob"] + raw_c["referred_out"]
        owner_amounts[o]["pending_vob"] = raw_a["pending_vob"] + owner_amounts[o]["viable_vob"] + raw_a["referred_out"]

    result = []
    for owner_name in owner_counts:
        result.append({
            "owner_name": owner_name,
            "total_count": owner_totals[owner_name]["count"],
            "total_amount": round(owner_totals[owner_name]["amount"], 2),
            "stages": {k: {"count": owner_counts[owner_name][k], "amount": round(owner_amounts[owner_name][k], 2)} for k in SYNTH_FUNNEL_STAGES},
        })
    result.sort(key=lambda r: r["total_count"], reverse=True)

    return {"period": {"start": str(start), "end": str(end)}, "breakdown": result}


# ---------------------------------------------------------------------------
# Saved Views CRUD
# ---------------------------------------------------------------------------

@router.get("/views")
async def list_saved_views(
    report_type: Optional[str] = Query(None, description="Filter by report type"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """List saved views for the current user/org."""
    q = db.query(ReportSavedView).filter(
        ReportSavedView.organization_id == tenant.org_id,
        ReportSavedView.user_id == tenant.user.id,
    )
    if report_type:
        q = q.filter(ReportSavedView.report_type == report_type)

    views = q.order_by(ReportSavedView.name).all()
    return [
        {
            "id": v.id,
            "report_type": v.report_type,
            "name": v.name,
            "filters": v.filters,
            "is_default": v.is_default,
            "created_at": str(v.created_at) if v.created_at else None,
            "updated_at": str(v.updated_at) if v.updated_at else None,
        }
        for v in views
    ]


@router.post("/views")
async def create_saved_view(
    body: dict,
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Create a new saved view."""
    report_type = body.get("report_type")
    name = body.get("name")
    filters = body.get("filters", {})
    is_default = body.get("is_default", False)

    if not report_type or not name:
        raise HTTPException(status_code=400, detail="report_type and name are required")

    if report_type not in ("google_ads", "meta_ads", "sf_leads", "sf_opportunities"):
        raise HTTPException(status_code=400, detail="Invalid report_type")

    # If setting as default, unset existing default
    if is_default:
        db.query(ReportSavedView).filter(
            ReportSavedView.organization_id == tenant.org_id,
            ReportSavedView.user_id == tenant.user.id,
            ReportSavedView.report_type == report_type,
            ReportSavedView.is_default == True,  # noqa: E712
        ).update({"is_default": False})

    view = ReportSavedView(
        organization_id=tenant.org_id,
        user_id=tenant.user.id,
        report_type=report_type,
        name=name,
        filters=filters,
        is_default=is_default,
    )
    db.add(view)
    db.commit()
    db.refresh(view)

    return {
        "id": view.id,
        "report_type": view.report_type,
        "name": view.name,
        "filters": view.filters,
        "is_default": view.is_default,
    }


@router.put("/views/{view_id}")
async def update_saved_view(
    view_id: int,
    body: dict,
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Update a saved view."""
    view = db.query(ReportSavedView).filter(
        ReportSavedView.id == view_id,
        ReportSavedView.organization_id == tenant.org_id,
        ReportSavedView.user_id == tenant.user.id,
    ).first()

    if not view:
        raise HTTPException(status_code=404, detail="View not found")

    if "name" in body:
        view.name = body["name"]
    if "filters" in body:
        view.filters = body["filters"]
    if "is_default" in body:
        if body["is_default"]:
            db.query(ReportSavedView).filter(
                ReportSavedView.organization_id == tenant.org_id,
                ReportSavedView.user_id == tenant.user.id,
                ReportSavedView.report_type == view.report_type,
                ReportSavedView.is_default == True,  # noqa: E712
                ReportSavedView.id != view.id,
            ).update({"is_default": False})
        view.is_default = body["is_default"]

    db.commit()
    db.refresh(view)

    return {
        "id": view.id,
        "report_type": view.report_type,
        "name": view.name,
        "filters": view.filters,
        "is_default": view.is_default,
    }


@router.delete("/views/{view_id}")
async def delete_saved_view(
    view_id: int,
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Delete a saved view."""
    view = db.query(ReportSavedView).filter(
        ReportSavedView.id == view_id,
        ReportSavedView.organization_id == tenant.org_id,
        ReportSavedView.user_id == tenant.user.id,
    ).first()

    if not view:
        raise HTTPException(status_code=404, detail="View not found")

    db.delete(view)
    db.commit()

    return {"status": "ok"}
