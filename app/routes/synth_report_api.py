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

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from loguru import logger
from pydantic import BaseModel
from sqlalchemy import and_, case, cast, Date, func, or_, text
from sqlalchemy.orm import Session

from app.core.security import block_reps
from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import get_db
from app.services.timezone_service import (
    get_org_tz_name,
    parse_org_date_range_to_utc,
    today_in_org_tz,
)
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
    PowerDialerLead,
    ReportSavedView,
    SearchTermPerformance,
    SynthReportTakeaway,
    User,
    LeadStageTransition,
    OppStageTransition,
)
from app.constants.salesforce_mapping import SYNTH_FUNNEL_STAGES, STAGE_TO_FUNNEL
from sqlalchemy import literal_column
from sqlalchemy.sql.expression import ColumnElement


# ---------------------------------------------------------------------------
# Facility-awareness shim (Epic 12 Phase 3.6)
#
# Reads resolve a facility scope from one of:
#   - `?facility_id=<uuid>`             — explicit, highest priority
#   - `X-Facility-Id: <uuid>`           — set by the frontend `useCurrentFacility`
#   - omitted / "all"                   — org-wide aggregate (default)
#
# The Phase 3.5 substrate (`app.core.facility_context.get_facility_context`,
# `app.core.tenant.apply_facility_filter`) is not yet on this branch, so the
# resolver lives in the worker module (which has a leaner import surface,
# making it easier for unit tests to exercise). When the substrate lands
# both call sites can swap to `Depends(get_facility_context)`.
# ---------------------------------------------------------------------------
from app.workers.synth_takeaway_tasks import resolve_facility_scope as _resolve_facility_scope
from app.services.facility_resolver import FacilityResolver, get_facility_resolver
from app.services.facility_derivation import (
    derive_campaign_perf_facility,
    derive_conv_action_facility,
    derive_keyword_perf_facility,
    derive_meta_ad_facility,
    derive_meta_campaign_facility,
    derive_meta_creative_facility,
    derive_meta_demographics_facility,
    derive_meta_insights_facility,
    derive_meta_leads_facility,
    derive_power_dialer_facility,
    derive_search_term_perf_facility,
    derive_sf_lead_facility,
    derive_sf_opp_facility,
)
from app.core.constants import INTERNAL_ORG_ID


def _meta_lead_source(org_id: str):
    """Return the right Meta lead table + helpers for this org.

    Internal org ingests Meta leads via a Zapier sheet pipeline that lands
    in `power_dialer_leads` (the Meta lead webhook is not wired for the
    internal tenant). Every other org receives Meta leads via the webhook
    directly into `organization_meta_leads`.

    Returns a 4-tuple so call sites stay one-line: `(Model, created_col,
    derive_fn, org_filter_col)`. Both tables expose `id`, `campaign_id`,
    and `ad_id` under the same names; only the created-timestamp column
    differs (`created_at` vs `created_time`).
    """
    if str(org_id) == INTERNAL_ORG_ID:
        return (
            PowerDialerLead,
            PowerDialerLead.created_time,
            derive_power_dialer_facility,
            PowerDialerLead.organization_id,
        )
    return (
        OrganizationMetaLead,
        OrganizationMetaLead.created_at,
        derive_meta_leads_facility,
        OrganizationMetaLead.organization_id,
    )

_TAKEAWAY_HAS_FACILITY_COL = "facility_id" in {
    c.name for c in SynthReportTakeaway.__table__.columns
}


def _owner_label(model) -> ColumnElement:
    """COALESCE(owner_name, owner_id, 'Unassigned') — use name if available, else raw SF ID."""
    return func.coalesce(model.owner_name, model.owner_id, literal_column("'Unassigned'"))


def _get_lead_status_field_id(db, org_id: str) -> Optional[int]:
    """Get the source_field_id for the lead_status mapped field."""
    field = db.query(OrganizationSalesforceField.id).filter(
        OrganizationSalesforceField.organization_id == org_id,
        OrganizationSalesforceField.mapped_to_standard == "lead_status",
    ).first()
    return field.id if field else None


def _lead_stage_filter_clause(db, org_id, stage, ctx=None):
    """Return a filter clause for lead stage filtering based on the mapped lead_status field.

    Tree-aware: when `ctx` is supplied, the stage_key is resolved through the
    org's pipeline-stage tree (predefined + custom buckets) and the filter
    captures every raw SF picklist value mapped into that stage's subtree.
    Falls back to the legacy STAGE_TO_FUNNEL-driven lookup when no ctx is
    available (analyst tools).
    """
    if not stage or stage == "new":
        return None

    # Tree-aware path — works for both predefined and custom stage_keys.
    if ctx is not None:
        descendants = ctx.descendants_of(stage, "Lead")
        # Custom standalone (non-funnel) buckets aren't in descendants_of's
        # output but should still filter on the literal stage_key.
        if not descendants:
            descendants = {stage}
        vals = [sv for sv, sk in ctx.lead_value_to_stage_key.items() if sk in descendants]
        if vals:
            return ctx.lead_status_col().in_(vals)
        return None

    # Legacy fallback (no ctx) — relies on the predefined SYNTH_FUNNEL_STAGES
    # constant. Kept for backwards compatibility with analyst-side callers.
    if stage not in SYNTH_FUNNEL_STAGES:
        return None
    stage_info = SYNTH_FUNNEL_STAGES[stage]
    lead_field_id = _get_lead_status_field_id(db, org_id)

    mapping_filter = [
        OrganizationStageMapping.organization_id == org_id,
        OrganizationStageMapping.standard_stage.in_(list(stage_info["includes"])),
        OrganizationStageMapping.is_active == True,  # noqa: E712
    ]
    if lead_field_id:
        mapping_filter.append(OrganizationStageMapping.source_field_id == lead_field_id)

    mapped_values = (
        db.query(OrganizationStageMapping.source_value)
        .filter(*mapping_filter)
        .all()
    )
    if mapped_values:
        vals = [m.source_value for m in mapped_values]
        return OrganizationSalesforceLead.status.in_(vals)
    return None


# ---------------------------------------------------------------------------
# Org SF Context — loads all mapping data once per request
# ---------------------------------------------------------------------------

# Import shared OrgSFContext from service module
from app.services.sf_mapping_context import (
    OrgSFContext as _OrgSFContext,
    apply_cumulative_funnel as _apply_cumulative_funnel,
    apply_cumulative_funnel_with_amounts as _apply_cumulative_funnel_with_amounts,
    apply_cumulative_funnel_tree as _apply_cumulative_funnel_tree,
    apply_cumulative_funnel_tree_with_amounts as _apply_cumulative_funnel_tree_with_amounts,
    stage_definitions_payload as _stage_definitions_payload,
    stage_to_stage_rates_payload as _stage_to_stage_rates_payload,
)

router = APIRouter(
    prefix="/synth-report",
    tags=["SynthReport"],
    dependencies=[Depends(block_reps)],
)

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


def _get_org_stage_values(db: Session, org_id: str, stage_group: set, source_field_id: Optional[int] = None) -> tuple:
    """
    Look up org-specific stage_status values from organization_stage_mappings.

    For each standard_stage in the given group, returns the raw SF picklist
    values that map to it. Falls back to hardcoded defaults if no mappings exist.

    When `source_field_id` is provided, only mappings tied to that field are
    considered — required when the org has both `lead_status` and `opp_stage`
    mapped (otherwise their picklists would be mixed).
    """
    q = db.query(OrganizationStageMapping.source_value).filter(
        OrganizationStageMapping.organization_id == org_id,
        OrganizationStageMapping.standard_stage.in_(list(stage_group)),
        OrganizationStageMapping.is_active == True,  # noqa: E712
    )
    if source_field_id is not None:
        q = q.filter(OrganizationStageMapping.source_field_id == source_field_id)
    mappings = q.all()

    if mappings:
        return tuple(m.source_value for m in mappings)
    return None  # Signal to use defaults


def get_stage_statuses(db: Session, org_id: str, group: str, source_field_id: Optional[int] = None) -> tuple:
    """Get the stage values for a funnel group, org-aware with fallback.

    When the caller knows which side of the mapping it cares about (Lead vs
    Opp), it should pass `source_field_id` (typically `ctx.lead_field_id` or
    `ctx.opp_field_id`) to avoid pulling rows tied to the other object's
    field — otherwise the returned tuple mixes Lead and Opp picklists for
    orgs whose value sets overlap differently per object.
    """
    group_map = {
        "vob": (VOB_STARTED_STAGES, _DEFAULT_VOB_STAGE_STATUSES),
        "viable_vob": (VIABLE_VOB_STAGES, _DEFAULT_VIABLE_VOB_STATUSES),
        "pitched": (PITCHED_STAGES, _DEFAULT_PITCHED_STATUSES),
        "admit": (ADMIT_STAGES, _DEFAULT_ADMIT_STAGE_STATUSES),
    }
    standard_stages, defaults = group_map.get(group, (ADMIT_STAGES, _DEFAULT_ADMIT_STAGE_STATUSES))
    org_values = _get_org_stage_values(db, org_id, standard_stages, source_field_id=source_field_id)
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


class StageDefinition(BaseModel):
    """One pipeline bucket (predefined or custom) for synth-report rendering.

    The frontend reconstructs the funnel tree from parent_stage_key so it can
    draw arrows along parent→child edges and render non-funnel buckets as a
    standalone row below the funnel."""
    key: str
    label: str
    color: str
    display_order: int
    is_funnel_stage: bool
    parent_stage_key: Optional[str] = None
    is_predefined: bool


class StageDefinitionsResponse(BaseModel):
    lead: List[StageDefinition]
    opp: List[StageDefinition]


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
    # Per-org stage tree for the SF Leads / SF Opps tabs. Optional for
    # backward compat — clients that don't read this still work.
    stage_definitions: Optional[StageDefinitionsResponse] = None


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


def _batch_spend_by_campaigns(
    db: Session, org_id: str, ctx: "_OrgSFContext",
    start_dt: datetime, end_dt: datetime,
) -> Dict[str, Dict[str, Any]]:
    """Batch-fetch spend for ALL mapped campaigns via OrgSFContext.

    Returns {source_value: {spend, clicks, impressions}} for every source_value
    that has campaign mappings. Many-to-many: one source can map to multiple
    campaigns — spend is summed across all mapped campaigns.
    At most 2 SQL queries regardless of mapping count.
    """
    result: Dict[str, Dict[str, Any]] = {}
    if not ctx.source_value_to_campaigns:
        return result

    # Collect all unique campaign IDs per platform, tracking which source_values use each
    google_cid_to_svs: Dict[str, List[str]] = defaultdict(list)
    meta_cid_to_svs: Dict[str, List[str]] = defaultdict(list)
    for sv, campaigns in ctx.source_value_to_campaigns.items():
        for info in campaigns:
            if info["platform"] == "google_ads":
                google_cid_to_svs[info["campaign_id"]].append(sv)
            elif info["platform"] == "meta_ads":
                meta_cid_to_svs[info["campaign_id"]].append(sv)

    # Google batch query
    if google_cid_to_svs:
        g_campaign_ids = [int(cid) for cid in google_cid_to_svs]
        g_rows = db.query(
            CampaignPerformance.campaign_id,
            func.sum(CampaignPerformance.cost_micros).label("spend_micros"),
            func.sum(CampaignPerformance.clicks).label("clicks"),
            func.sum(CampaignPerformance.impressions).label("impressions"),
        ).filter(
            CampaignPerformance.organization_id == org_id,
            CampaignPerformance.campaign_id.in_(g_campaign_ids),
            CampaignPerformance.date >= start_dt,
            CampaignPerformance.date <= end_dt,
        ).group_by(CampaignPerformance.campaign_id).all()

        for r in g_rows:
            cid = str(r.campaign_id)
            spend = round(float(r.spend_micros or 0) / 1_000_000, 2)
            clicks = int(r.clicks or 0)
            impressions = int(r.impressions or 0)
            for sv in google_cid_to_svs.get(cid, []):
                if sv not in result:
                    result[sv] = {"spend": 0.0, "clicks": 0, "impressions": 0}
                result[sv]["spend"] = round(result[sv]["spend"] + spend, 2)
                result[sv]["clicks"] += clicks
                result[sv]["impressions"] += impressions

    # Meta batch query
    if meta_cid_to_svs:
        m_campaign_ids = list(meta_cid_to_svs.keys())
        m_rows = db.query(
            MetaAdsInsightsDaily.campaign_id,
            func.sum(MetaAdsInsightsDaily.spend).label("spend"),
            func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
            func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
        ).filter(
            MetaAdsInsightsDaily.organization_id == org_id,
            MetaAdsInsightsDaily.campaign_id.in_(m_campaign_ids),
            MetaAdsInsightsDaily.date >= start_dt,
            MetaAdsInsightsDaily.date <= end_dt,
        ).group_by(MetaAdsInsightsDaily.campaign_id).all()

        for r in m_rows:
            cid = r.campaign_id
            spend = round(float(r.spend or 0), 2)
            clicks = int(r.clicks or 0)
            impressions = int(r.impressions or 0)
            for sv in meta_cid_to_svs.get(cid, []):
                if sv not in result:
                    result[sv] = {"spend": 0.0, "clicks": 0, "impressions": 0}
                result[sv]["spend"] = round(result[sv]["spend"] + spend, 2)
                result[sv]["clicks"] += clicks
                result[sv]["impressions"] += impressions

    return result


def _enrich_with_spend(row: dict, spend_data: Dict[str, Any], total: int, admitted: int) -> None:
    """Add spend/clicks/impressions/cpl/cpa fields to a source breakdown row in-place."""
    row["spend"] = spend_data.get("spend", 0.0)
    row["clicks"] = spend_data.get("clicks", 0)
    row["impressions"] = spend_data.get("impressions", 0)
    s = spend_data.get("spend", 0.0)
    row["cpl"] = round(s / total, 2) if total > 0 and s > 0 else None
    row["cpa"] = round(s / admitted, 2) if admitted > 0 and s > 0 else None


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


def _g_vob_case(sf_stage_col, values=None):
    """SQL CASE expression: 1 if the SF stage value indicates any VOB.

    `values` is the org-mapped tuple of source-of-truth values for this
    funnel group (resolved via get_stage_statuses()). When omitted, falls
    back to the hardcoded defaults — preserves legacy behavior so callers
    that haven't been migrated to pass the per-org values still work."""
    return case((sf_stage_col.in_(tuple(values) if values is not None else VOB_STAGE_STATUSES), 1), else_=0)


def _g_viable_vob_case(sf_stage_col, values=None):
    """SQL CASE expression: 1 if the SF stage value indicates a viable VOB."""
    return case((sf_stage_col.in_(tuple(values) if values is not None else VIABLE_VOB_STATUSES), 1), else_=0)


def _g_pitched_case(sf_stage_col, values=None):
    """SQL CASE expression: 1 if the SF stage value indicates pitched."""
    return case((sf_stage_col.in_(tuple(values) if values is not None else PITCHED_STATUSES), 1), else_=0)


def _g_admit_case(sf_stage_col, values=None):
    """SQL CASE expression: 1 if the SF stage value indicates admitted."""
    return case((sf_stage_col.in_(tuple(values) if values is not None else ADMIT_STAGE_STATUSES), 1), else_=0)


def _is_google_lead(ctx=None):
    """Filter: OrganizationSalesforceLead came from Google Ads.

    Mapping-aware: when an OrgSFContext is supplied AND the org has at
    least one lead_source value mapped to the `google_ads` group, the
    filter uses the user-mapped value list. Falls back to the heuristic
    substring + gclid check otherwise so legacy callers (and orgs that
    haven't completed the lead-source mapping wizard) keep working.
    """
    if ctx is not None:
        google_values = [
            v for v, g in ctx.source_value_to_group.items() if g == "google_ads"
        ]
        if google_values:
            return or_(
                OrganizationSalesforceLead.gclid.isnot(None),
                ctx.lead_source_col().in_(google_values),
            )
        # Fall through to heuristic when the org hasn't mapped sources yet
        return or_(
            OrganizationSalesforceLead.gclid.isnot(None),
            ctx.lead_source_col().ilike("%google%"),
        )
    return or_(
        OrganizationSalesforceLead.gclid.isnot(None),
        OrganizationSalesforceLead.lead_source.ilike("%google%"),
    )


def _is_meta_lead(ctx=None):
    """Filter: OrganizationSalesforceLead came from Meta / Facebook Ads.

    Same shape as _is_google_lead — prefers the user-mapped meta_ads
    bucket, falls back to the substring/fbclid heuristic.
    """
    if ctx is not None:
        meta_values = [
            v for v, g in ctx.source_value_to_group.items() if g == "meta_ads"
        ]
        if meta_values:
            return or_(
                OrganizationSalesforceLead.fbclid.isnot(None),
                ctx.lead_source_col().in_(meta_values),
            )
        return or_(
            OrganizationSalesforceLead.fbclid.isnot(None),
            ctx.lead_source_col().ilike("%meta%"),
            ctx.lead_source_col().ilike("%facebook%"),
        )
    return or_(
        OrganizationSalesforceLead.fbclid.isnot(None),
        OrganizationSalesforceLead.lead_source.ilike("%meta%"),
        OrganizationSalesforceLead.lead_source.ilike("%facebook%"),
    )


def _parse_dates(
    start_date: Optional[str],
    end_date: Optional[str],
    db: Session,
    org_id: str,
):
    """Return (start, end, start_utc, end_utc, tz_name) for the requested window.

    `start` / `end` remain naive `date` objects, used to filter platform-day
    columns (CampaignPerformance.date, MetaAdsInsightsDaily.date, etc.) where
    the date *is* a calendar day in the ad account's reporting TZ.

    `start_utc` / `end_utc` are half-open UTC datetime bounds derived from
    the org's configured timezone — use them when filtering UTC-stored
    timestamp columns (Salesforce / Meta lead created_date). Defaults the
    window to "today and 29 days back" in the org's TZ.

    `tz_name` is the IANA name used to bucket UTC-stored timestamps into
    org-local calendar days for `GROUP BY` / `date_trunc` expressions —
    wrap the column in `func.timezone(tz_name, col)` before casting to
    Date or truncating, otherwise Postgres groups in UTC and the daily /
    weekly trends smear at midnight boundaries.
    """
    org = _load_org_for_tz(db, org_id)
    try:
        end = date.fromisoformat(end_date) if end_date else today_in_org_tz(org)
        start = date.fromisoformat(start_date) if start_date else end - timedelta(days=29)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD.")
    if start > end:
        raise HTTPException(status_code=400, detail="start_date must be before end_date.")
    start_utc, end_utc = parse_org_date_range_to_utc(start, end, org)
    tz_name = get_org_tz_name(org)
    return start, end, start_utc, end_utc, tz_name


def _load_org_for_tz(db: Session, org_id: str):
    """Cheap lookup of an org row used only by `parse_org_date_range_to_utc`.

    The TZ helpers read `org.settings["timezone"]` and accept either an ORM
    object or any duck-typed `.settings` carrier. Raises 404 if the row
    is missing — silently falling back to the default TZ would mis-bucket
    dates without anyone noticing.
    """
    from app.models.sqlalchemy_models import Organization
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if org is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    return org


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
# Pipeline-stage tree → response payload
# ---------------------------------------------------------------------------


def _ctx_to_stage_definitions(ctx: _OrgSFContext) -> StageDefinitionsResponse:
    """Snapshot the org's per-scope pipeline stage tree for the frontend.

    Includes only enabled buckets — disabled stages are hidden entirely from
    the synth report (per design decision).
    """
    def _pack(stages):
        return [
            StageDefinition(
                key=s.key,
                label=s.label,
                color=s.color,
                display_order=s.display_order,
                is_funnel_stage=s.is_funnel_stage,
                parent_stage_key=s.parent_stage_key,
                is_predefined=s.is_predefined,
            )
            for s in stages
            if s.is_enabled
        ]
    return StageDefinitionsResponse(
        lead=_pack(ctx.lead_pipeline_stages),
        opp=_pack(ctx.opp_pipeline_stages),
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("/stage-definitions", response_model=StageDefinitionsResponse)
async def get_stage_definitions(
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Return the org's pipeline stage tree for both Lead and Opportunity scopes.

    Used by the synth report frontend to render dynamic stage cards. Seeds
    the 5 predefined defaults on first call (lazy initialization in
    OrgSFContext)."""
    ctx = _OrgSFContext(db, tenant.org_id)
    db.commit()  # persist any seeded predefined rows
    return _ctx_to_stage_definitions(ctx)


@router.get("/kpis", response_model=KPIResponse)
async def get_kpis(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """
    Unified KPI summary: spend, leads, VOBs, admissions, CPL, CPVOB, CPA.
    Broken down by Google Ads and Meta Ads channels plus daily trend.
    Dynamically adapts based on available data sources.

    Facility scope (Epic 12 Phase 8b): when `facility_id` (query) or
    `X-Facility-Id` (header) is set, every sub-query is scoped via the
    derive_*_facility helpers so the headline KPIs and the daily-trend
    buckets stay in sync. 'all'/'aggregate' or missing → org-wide.
    """
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    data = _detect_available_data(db, org_id)

    # Org-aware context + field-aware lead column expressions
    ctx = _OrgSFContext(db, org_id)
    lead_status_expr = ctx.lead_status_col()
    lead_source_expr = ctx.lead_source_col()
    vob_values = get_stage_statuses(db, org_id, "vob", source_field_id=ctx.lead_field_id)
    viable_values = get_stage_statuses(db, org_id, "viable_vob", source_field_id=ctx.lead_field_id)
    pitched_values = get_stage_statuses(db, org_id, "pitched", source_field_id=ctx.lead_field_id)
    admit_values = get_stage_statuses(db, org_id, "admit", source_field_id=ctx.lead_field_id)

    # ---- Google Ads spend + impressions + clicks -------------------------
    g_spend = 0.0
    g_impressions = 0
    g_clicks = 0

    if data["google_ads"]:
        g_spend_q = db.query(func.coalesce(func.sum(CampaignPerformance.cost_micros), 0)).filter(
            CampaignPerformance.organization_id == org_id,
            CampaignPerformance.date >= start_dt,
            CampaignPerformance.date <= end_dt,
        )
        g_spend_q = derive_campaign_perf_facility(g_spend_q, scope_facility_id, resolver)
        g_spend_row = g_spend_q.scalar()
        g_spend = float(g_spend_row or 0) / 1_000_000

        g_clicks_impr_q = db.query(
            func.coalesce(func.sum(CampaignPerformance.impressions), 0),
            func.coalesce(func.sum(CampaignPerformance.clicks), 0),
        ).filter(
            CampaignPerformance.organization_id == org_id,
            CampaignPerformance.date >= start_dt,
            CampaignPerformance.date <= end_dt,
        )
        g_clicks_impr_q = derive_campaign_perf_facility(g_clicks_impr_q, scope_facility_id, resolver)
        g_clicks_impr = g_clicks_impr_q.one()
        g_impressions = int(g_clicks_impr[0])
        g_clicks = int(g_clicks_impr[1])

    # ---- Google conversions (from conversion_actions) --------------------
    g_conversions = 0.0
    g_conversion_value = 0.0

    if data["google_conversions"]:
        g_conv_q = db.query(
            func.coalesce(func.sum(ConversionAction.all_conversions), 0),
            func.coalesce(func.sum(ConversionAction.all_conversions_value), 0),
        ).filter(
            ConversionAction.organization_id == org_id,
            ConversionAction.date >= start_dt,
            ConversionAction.date <= end_dt,
            ConversionAction.primary_for_goal == True,
        )
        g_conv_q = derive_conv_action_facility(g_conv_q, scope_facility_id, resolver)
        g_conv_row = g_conv_q.one()
        g_conversions = float(g_conv_row[0] or 0)
        g_conversion_value = float(g_conv_row[1] or 0)

    # ---- Google leads + funnel from organization_salesforce_leads ----------
    g_leads = g_vobs = g_viable_vobs = g_pitched = g_admits = 0

    if data["google_ads"] and data["salesforce"]:
        g_leads_q = db.query(
            func.count(OrganizationSalesforceLead.id),
            func.sum(_g_vob_case(lead_status_expr, vob_values)),
            func.sum(_g_viable_vob_case(lead_status_expr, viable_values)),
            func.sum(_g_pitched_case(lead_status_expr, pitched_values)),
            func.sum(_g_admit_case(lead_status_expr, admit_values)),
        ).filter(
            OrganizationSalesforceLead.organization_id == org_id,
            OrganizationSalesforceLead.is_deleted != True,
            OrganizationSalesforceLead.created_date >= start_utc,
            OrganizationSalesforceLead.created_date < end_utc,
            _is_google_lead(ctx),
        )
        g_leads_q = derive_sf_lead_facility(g_leads_q, scope_facility_id, resolver)
        g_leads_agg = g_leads_q.one()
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
        m_spend_q = db.query(func.coalesce(func.sum(MetaAdsInsightsDaily.spend), 0.0)).filter(
            MetaAdsInsightsDaily.organization_id == org_id,
            MetaAdsInsightsDaily.date >= start_dt,
            MetaAdsInsightsDaily.date <= end_dt,
        )
        m_spend_q = derive_meta_insights_facility(m_spend_q, scope_facility_id, resolver)
        m_spend = m_spend_q.scalar() or 0.0

        m_clicks_impr_q = db.query(
            func.coalesce(func.sum(MetaAdsInsightsDaily.impressions), 0),
            func.coalesce(func.sum(MetaAdsInsightsDaily.clicks), 0),
        ).filter(
            MetaAdsInsightsDaily.organization_id == org_id,
            MetaAdsInsightsDaily.date >= start_dt,
            MetaAdsInsightsDaily.date <= end_dt,
        )
        m_clicks_impr_q = derive_meta_insights_facility(m_clicks_impr_q, scope_facility_id, resolver)
        m_clicks_impr = m_clicks_impr_q.one()
        m_impressions = int(m_clicks_impr[0])
        m_clicks = int(m_clicks_impr[1])

    # ---- Meta lead count from organization_meta_leads --------------------
    m_meta_lead_count = 0

    if data["meta_leads"]:
        m_meta_lead_q = db.query(func.count(OrganizationMetaLead.id)).filter(
            OrganizationMetaLead.organization_id == org_id,
            OrganizationMetaLead.created_at >= start_utc,
            OrganizationMetaLead.created_at < end_utc,
        )
        m_meta_lead_q = derive_meta_leads_facility(m_meta_lead_q, scope_facility_id, resolver)
        m_meta_lead_count = m_meta_lead_q.scalar() or 0

    # ---- Meta leads + funnel from organization_salesforce_leads -----------
    m_leads = m_vobs = m_viable_vobs = m_pitched = m_admits = 0

    if data["meta_ads"] and data["salesforce"]:
        m_leads_q = db.query(
            func.count(OrganizationSalesforceLead.id),
            func.sum(_g_vob_case(lead_status_expr, vob_values)),
            func.sum(_g_viable_vob_case(lead_status_expr, viable_values)),
            func.sum(_g_pitched_case(lead_status_expr, pitched_values)),
            func.sum(_g_admit_case(lead_status_expr, admit_values)),
        ).filter(
            OrganizationSalesforceLead.organization_id == org_id,
            OrganizationSalesforceLead.is_deleted != True,
            OrganizationSalesforceLead.created_date >= start_utc,
            OrganizationSalesforceLead.created_date < end_utc,
            _is_meta_lead(ctx),
        )
        m_leads_q = derive_sf_lead_facility(m_leads_q, scope_facility_id, resolver)
        m_leads_agg = m_leads_q.one()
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
        g_daily_spend_q = db.query(
            cast(CampaignPerformance.date, Date).label("day"),
            func.sum(CampaignPerformance.cost_micros).label("spend_micros"),
        ).filter(
            CampaignPerformance.organization_id == org_id,
            CampaignPerformance.date >= start_dt,
            CampaignPerformance.date <= end_dt,
        )
        g_daily_spend_q = derive_campaign_perf_facility(g_daily_spend_q, scope_facility_id, resolver)
        g_daily_spend = g_daily_spend_q.group_by(cast(CampaignPerformance.date, Date)).all()
        for row in g_daily_spend:
            key = str(row.day)
            daily[key]["spend"] += float(row.spend_micros or 0) / 1_000_000

    if data["google_ads"] and data["salesforce"]:
        g_daily_leads_q = db.query(
            cast(func.timezone(tz_name, OrganizationSalesforceLead.created_date), Date).label("day"),
            func.count(OrganizationSalesforceLead.id).label("leads"),
            func.sum(_g_vob_case(lead_status_expr, vob_values)).label("vobs"),
            func.sum(_g_admit_case(lead_status_expr, admit_values)).label("admits"),
        ).filter(
            OrganizationSalesforceLead.organization_id == org_id,
            OrganizationSalesforceLead.is_deleted != True,
            OrganizationSalesforceLead.created_date >= start_utc,
            OrganizationSalesforceLead.created_date < end_utc,
            _is_google_lead(ctx),
        )
        g_daily_leads_q = derive_sf_lead_facility(g_daily_leads_q, scope_facility_id, resolver)
        g_daily_leads = g_daily_leads_q.group_by(
            cast(func.timezone(tz_name, OrganizationSalesforceLead.created_date), Date)
        ).all()
        for row in g_daily_leads:
            key = str(row.day)
            daily[key]["leads"] += int(row.leads or 0)
            daily[key]["vobs"] += int(row.vobs or 0)
            daily[key]["admissions"] += int(row.admits or 0)

    if data["meta_ads"]:
        m_daily_spend_q = db.query(
            cast(MetaAdsInsightsDaily.date, Date).label("day"),
            func.sum(MetaAdsInsightsDaily.spend).label("spend"),
        ).filter(
            MetaAdsInsightsDaily.organization_id == org_id,
            MetaAdsInsightsDaily.date >= start_dt,
            MetaAdsInsightsDaily.date <= end_dt,
        )
        m_daily_spend_q = derive_meta_insights_facility(m_daily_spend_q, scope_facility_id, resolver)
        m_daily_spend = m_daily_spend_q.group_by(cast(MetaAdsInsightsDaily.date, Date)).all()
        for row in m_daily_spend:
            key = str(row.day)
            daily[key]["spend"] += float(row.spend or 0)

    if data["meta_ads"] and data["salesforce"]:
        m_daily_leads_q = db.query(
            cast(func.timezone(tz_name, OrganizationSalesforceLead.created_date), Date).label("day"),
            func.count(OrganizationSalesforceLead.id).label("leads"),
            func.sum(_g_vob_case(lead_status_expr, vob_values)).label("vobs"),
            func.sum(_g_admit_case(lead_status_expr, admit_values)).label("admits"),
        ).filter(
            OrganizationSalesforceLead.organization_id == org_id,
            OrganizationSalesforceLead.is_deleted != True,
            OrganizationSalesforceLead.created_date >= start_utc,
            OrganizationSalesforceLead.created_date < end_utc,
            _is_meta_lead(ctx),
        )
        m_daily_leads_q = derive_sf_lead_facility(m_daily_leads_q, scope_facility_id, resolver)
        m_daily_leads = m_daily_leads_q.group_by(
            cast(func.timezone(tz_name, OrganizationSalesforceLead.created_date), Date)
        ).all()
        for row in m_daily_leads:
            key = str(row.day)
            daily[key]["leads"] += int(row.leads or 0)
            daily[key]["vobs"] += int(row.vobs or 0)
            daily[key]["admissions"] += int(row.admits or 0)
    elif data["meta_leads"]:
        # No Salesforce: show meta lead counts from organization_meta_leads
        m_daily_meta_leads_q = db.query(
            cast(func.timezone(tz_name, OrganizationMetaLead.created_at), Date).label("day"),
            func.count(OrganizationMetaLead.id).label("leads"),
        ).filter(
            OrganizationMetaLead.organization_id == org_id,
            OrganizationMetaLead.created_at >= start_utc,
            OrganizationMetaLead.created_at < end_utc,
        )
        m_daily_meta_leads_q = derive_meta_leads_facility(m_daily_meta_leads_q, scope_facility_id, resolver)
        m_daily_meta_leads = m_daily_meta_leads_q.group_by(
            cast(func.timezone(tz_name, OrganizationMetaLead.created_at), Date)
        ).all()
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
        stage_definitions=_ctx_to_stage_definitions(ctx),
    )


@router.get("/campaigns", response_model=List[CampaignRow])
async def get_campaigns(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    channel: Optional[str] = Query(None, description="google | meta | all"),
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """
    Campaign-level breakdown: spend, leads, VOBs, admissions, CPL, CPVOB, CPA.
    Dynamically adapts based on available data sources.
    """
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())
    rows: List[CampaignRow] = []

    data = _detect_available_data(db, org_id)

    # Org-aware context + field-aware lead column expressions
    ctx = _OrgSFContext(db, org_id)
    lead_status_expr = ctx.lead_status_col()
    lead_source_expr = ctx.lead_source_col()
    vob_values = get_stage_statuses(db, org_id, "vob", source_field_id=ctx.lead_field_id)
    viable_values = get_stage_statuses(db, org_id, "viable_vob", source_field_id=ctx.lead_field_id)
    pitched_values = get_stage_statuses(db, org_id, "pitched", source_field_id=ctx.lead_field_id)
    admit_values = get_stage_statuses(db, org_id, "admit", source_field_id=ctx.lead_field_id)

    if channel in (None, "all", "google") and data["google_ads"]:
        # Google: aggregate campaign_performance by campaign_id
        q_g_spend = (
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
        )
        q_g_spend = derive_campaign_perf_facility(q_g_spend, scope_facility_id, resolver)
        g_spend_rows = (
            q_g_spend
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
            q_g_lead = (
                db.query(
                    CRMEnhancement.campaign_id,
                    func.count(OrganizationSalesforceLead.id).label("leads"),
                    func.sum(_g_vob_case(lead_status_expr, vob_values)).label("vobs"),
                    func.sum(_g_viable_vob_case(lead_status_expr, viable_values)).label("viable_vobs"),
                    func.sum(_g_pitched_case(lead_status_expr, pitched_values)).label("pitched"),
                    func.sum(_g_admit_case(lead_status_expr, admit_values)).label("admits"),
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
                    OrganizationSalesforceLead.created_date >= start_utc,
                    OrganizationSalesforceLead.created_date < end_utc,
                    _is_google_lead(ctx),
                )
            )
            q_g_lead = derive_sf_lead_facility(q_g_lead, scope_facility_id, resolver)
            g_lead_rows = q_g_lead.group_by(CRMEnhancement.campaign_id).all()
            g_lead_map = {
                r.campaign_id: (int(r.leads or 0), int(r.vobs or 0), int(r.viable_vobs or 0), int(r.pitched or 0), int(r.admits or 0))
                for r in g_lead_rows
            }

        # Google: conversion_actions per campaign
        g_conv_map: Dict = {}
        if data["google_conversions"]:
            q_g_conv = (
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
            )
            q_g_conv = derive_conv_action_facility(q_g_conv, scope_facility_id, resolver)
            g_conv_rows = q_g_conv.group_by(ConversionAction.campaign_id).all()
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
        q_m_spend = (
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
        )
        q_m_spend = derive_meta_insights_facility(q_m_spend, scope_facility_id, resolver)
        m_spend_rows = q_m_spend.group_by(MetaAdsInsightsDaily.campaign_id).all()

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
            q_m_lead = (
                db.query(
                    OrganizationMetaLead.campaign_id,
                    func.count(OrganizationMetaLead.id).label("leads"),
                )
                .filter(
                    OrganizationMetaLead.organization_id == org_id,
                    OrganizationMetaLead.created_at >= start_utc,
                    OrganizationMetaLead.created_at < end_utc,
                )
            )
            q_m_lead = derive_meta_leads_facility(q_m_lead, scope_facility_id, resolver)
            m_lead_rows = q_m_lead.group_by(OrganizationMetaLead.campaign_id).all()
            m_lead_map = {
                r.campaign_id: int(r.leads or 0)
                for r in m_lead_rows
            }

        # Meta: SF funnel data per campaign (if Salesforce available)
        m_sf_funnel_map: Dict = {}
        if data["salesforce"]:
            q_m_sf = (
                db.query(
                    func.count(OrganizationSalesforceLead.id).label("leads"),
                    func.sum(_g_vob_case(lead_status_expr, vob_values)).label("vobs"),
                    func.sum(_g_viable_vob_case(lead_status_expr, viable_values)).label("viable_vobs"),
                    func.sum(_g_pitched_case(lead_status_expr, pitched_values)).label("pitched"),
                    func.sum(_g_admit_case(lead_status_expr, admit_values)).label("admits"),
                )
                .filter(
                    OrganizationSalesforceLead.organization_id == org_id,
                    OrganizationSalesforceLead.is_deleted != True,
                    OrganizationSalesforceLead.created_date >= start_utc,
                    OrganizationSalesforceLead.created_date < end_utc,
                    _is_meta_lead(ctx),
                )
            )
            q_m_sf = derive_sf_lead_facility(q_m_sf, scope_facility_id, resolver)
            m_sf_lead_rows = q_m_sf.one()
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
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """
    Drill-down leads list. Filterable by channel, campaign, and funnel stage.
    Returns links to CRM for full lead profiles.
    Falls back to organization_meta_leads when Salesforce is not available.
    """
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())
    all_leads: List[LeadRow] = []

    data = _detect_available_data(db, org_id)

    # Org-aware context + field-aware lead column expressions
    ctx = _OrgSFContext(db, org_id)
    lead_status_expr = ctx.lead_status_col()
    lead_source_expr = ctx.lead_source_col()
    vob_values = get_stage_statuses(db, org_id, "vob", source_field_id=ctx.lead_field_id)
    admit_values = get_stage_statuses(db, org_id, "admit", source_field_id=ctx.lead_field_id)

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
                OrganizationSalesforceLead.created_date >= start_utc,
                OrganizationSalesforceLead.created_date < end_utc,
                _is_google_lead(ctx),
            )
        )
        q = derive_sf_lead_facility(q, scope_facility_id, resolver)
        if campaign_id:
            try:
                q = q.filter(CRMEnhancement.campaign_id == int(campaign_id))
            except ValueError:
                pass
        if stage == "vob":
            q = q.filter(lead_status_expr.in_(vob_values))
        elif stage == "admission":
            q = q.filter(lead_status_expr.in_(admit_values))

        for sf_lead, crm in (
            q.add_columns(CRMEnhancement)
            .order_by(OrganizationSalesforceLead.created_date.desc())
            .all()
        ):
            mapped_status = ctx.resolve_lead_status(sf_lead)
            all_leads.append(LeadRow(
                id=sf_lead.id,
                channel="google",
                contact_name=sf_lead.name,
                phone=sf_lead.phone or sf_lead.mobile_phone,
                campaign_name=crm.campaign_name if crm else None,
                created_at=sf_lead.created_date.isoformat() if sf_lead.created_date else None,
                vob_verified=bool(mapped_status and mapped_status in vob_values),
                admitted=bool(mapped_status and mapped_status in admit_values),
                status=mapped_status,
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
                    OrganizationSalesforceLead.created_date >= start_utc,
                    OrganizationSalesforceLead.created_date < end_utc,
                    _is_meta_lead(ctx),
                )
            )
            mq = derive_sf_lead_facility(mq, scope_facility_id, resolver)
            if stage == "vob":
                mq = mq.filter(lead_status_expr.in_(vob_values))
            elif stage == "admission":
                mq = mq.filter(lead_status_expr.in_(admit_values))

            for sf_lead in mq.order_by(OrganizationSalesforceLead.created_date.desc()).all():
                mapped_status = ctx.resolve_lead_status(sf_lead)
                all_leads.append(LeadRow(
                    id=sf_lead.id,
                    channel="meta",
                    contact_name=sf_lead.name,
                    phone=sf_lead.phone or sf_lead.mobile_phone,
                    campaign_name=None,
                    created_at=sf_lead.created_date.isoformat() if sf_lead.created_date else None,
                    vob_verified=bool(mapped_status and mapped_status in vob_values),
                    admitted=bool(mapped_status and mapped_status in admit_values),
                    status=mapped_status,
                    crm_url=None,
                ))
        elif data["meta_leads"]:
            # Fallback: organization_meta_leads (no funnel data)
            mlq = (
                db.query(OrganizationMetaLead)
                .filter(
                    OrganizationMetaLead.organization_id == org_id,
                    OrganizationMetaLead.created_at >= start_utc,
                    OrganizationMetaLead.created_at < end_utc,
                )
            )
            mlq = derive_meta_leads_facility(mlq, scope_facility_id, resolver)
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
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """
    Weekly aggregation of spend, clicks, and CRM funnel metrics.
    Weeks start on Monday (ISO week). Rows are sorted oldest → newest.
    Dynamically adapts based on available data sources.
    """
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    data = _detect_available_data(db, org_id)

    # Org-aware context + field-aware lead column expressions
    ctx = _OrgSFContext(db, org_id)
    lead_status_expr = ctx.lead_status_col()
    lead_source_expr = ctx.lead_source_col()
    vob_values = get_stage_statuses(db, org_id, "vob", source_field_id=ctx.lead_field_id)
    viable_values = get_stage_statuses(db, org_id, "viable_vob", source_field_id=ctx.lead_field_id)
    pitched_values = get_stage_statuses(db, org_id, "pitched", source_field_id=ctx.lead_field_id)
    admit_values = get_stage_statuses(db, org_id, "admit", source_field_id=ctx.lead_field_id)

    # Accumulator keyed by week-start (Monday) date
    weekly: Dict[Any, Dict] = defaultdict(lambda: {
        "g_spend": 0.0, "g_clicks": 0,
        "m_spend": 0.0, "m_clicks": 0,
        "g_leads": 0, "g_vobs": 0, "g_viable_vobs": 0, "g_pitched": 0, "g_admits": 0,
        "m_leads": 0, "m_vobs": 0, "m_viable_vobs": 0, "m_pitched": 0, "m_admits": 0,
        "g_conversions": 0.0, "g_conversion_value": 0.0,
    })

    week_trunc_cp = func.date_trunc("week", CampaignPerformance.date).label("week_start")
    week_trunc_sf = func.date_trunc("week", func.timezone(tz_name, OrganizationSalesforceLead.created_date)).label("week_start")
    week_trunc_meta = func.date_trunc("week", MetaAdsInsightsDaily.date).label("week_start")

    if channel in (None, "all", "google") and data["google_ads"]:
        q_wk_cp = (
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
        )
        q_wk_cp = derive_campaign_perf_facility(q_wk_cp, scope_facility_id, resolver)
        for row in (
            q_wk_cp
            .group_by(week_trunc_cp)
            .all()
        ):
            wk = row[0].date() if hasattr(row[0], "date") else row[0]
            weekly[wk]["g_spend"] += float(row[1] or 0) / 1_000_000
            weekly[wk]["g_clicks"] += int(row[2] or 0)

        if data["salesforce"]:
            q_wk_g_sf = (
                db.query(
                    week_trunc_sf,
                    func.count(OrganizationSalesforceLead.id),
                    func.sum(_g_vob_case(lead_status_expr, vob_values)),
                    func.sum(_g_viable_vob_case(lead_status_expr, viable_values)),
                    func.sum(_g_pitched_case(lead_status_expr, pitched_values)),
                    func.sum(_g_admit_case(lead_status_expr, admit_values)),
                )
                .filter(
                    OrganizationSalesforceLead.organization_id == org_id,
                    OrganizationSalesforceLead.is_deleted != True,
                    OrganizationSalesforceLead.created_date >= start_utc,
                    OrganizationSalesforceLead.created_date < end_utc,
                    _is_google_lead(ctx),
                )
            )
            q_wk_g_sf = derive_sf_lead_facility(q_wk_g_sf, scope_facility_id, resolver)
            for row in q_wk_g_sf.group_by(week_trunc_sf).all():
                wk = row[0].date() if hasattr(row[0], "date") else row[0]
                weekly[wk]["g_leads"] += int(row[1] or 0)
                weekly[wk]["g_vobs"] += int(row[2] or 0)
                weekly[wk]["g_viable_vobs"] += int(row[3] or 0)
                weekly[wk]["g_pitched"] += int(row[4] or 0)
                weekly[wk]["g_admits"] += int(row[5] or 0)

        if data["google_conversions"]:
            week_trunc_conv = func.date_trunc("week", ConversionAction.date).label("week_start")
            q_wk_conv = (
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
            )
            q_wk_conv = derive_conv_action_facility(q_wk_conv, scope_facility_id, resolver)
            for row in q_wk_conv.group_by(week_trunc_conv).all():
                wk = row[0].date() if hasattr(row[0], "date") else row[0]
                weekly[wk]["g_conversions"] += float(row[1] or 0)
                weekly[wk]["g_conversion_value"] += float(row[2] or 0)

    if channel in (None, "all", "meta") and data["meta_ads"]:
        q_wk_m = (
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
        )
        q_wk_m = derive_meta_insights_facility(q_wk_m, scope_facility_id, resolver)
        for row in q_wk_m.group_by(week_trunc_meta).all():
            wk = row[0].date() if hasattr(row[0], "date") else row[0]
            weekly[wk]["m_spend"] += float(row[1] or 0)
            weekly[wk]["m_clicks"] += int(row[2] or 0)

        if data["salesforce"]:
            q_wk_m_sf = (
                db.query(
                    week_trunc_sf,
                    func.count(OrganizationSalesforceLead.id),
                    func.sum(_g_vob_case(lead_status_expr, vob_values)),
                    func.sum(_g_viable_vob_case(lead_status_expr, viable_values)),
                    func.sum(_g_pitched_case(lead_status_expr, pitched_values)),
                    func.sum(_g_admit_case(lead_status_expr, admit_values)),
                )
                .filter(
                    OrganizationSalesforceLead.organization_id == org_id,
                    OrganizationSalesforceLead.is_deleted != True,
                    OrganizationSalesforceLead.created_date >= start_utc,
                    OrganizationSalesforceLead.created_date < end_utc,
                    _is_meta_lead(ctx),
                )
            )
            q_wk_m_sf = derive_sf_lead_facility(q_wk_m_sf, scope_facility_id, resolver)
            for row in q_wk_m_sf.group_by(week_trunc_sf).all():
                wk = row[0].date() if hasattr(row[0], "date") else row[0]
                weekly[wk]["m_leads"] += int(row[1] or 0)
                weekly[wk]["m_vobs"] += int(row[2] or 0)
                weekly[wk]["m_viable_vobs"] += int(row[3] or 0)
                weekly[wk]["m_pitched"] += int(row[4] or 0)
                weekly[wk]["m_admits"] += int(row[5] or 0)
        elif data["meta_leads"]:
            # Fallback: meta lead counts from organization_meta_leads
            week_trunc_ml = func.date_trunc("week", func.timezone(tz_name, OrganizationMetaLead.created_at)).label("week_start")
            q_wk_ml = (
                db.query(
                    week_trunc_ml,
                    func.count(OrganizationMetaLead.id),
                )
                .filter(
                    OrganizationMetaLead.organization_id == org_id,
                    OrganizationMetaLead.created_at >= start_utc,
                    OrganizationMetaLead.created_at < end_utc,
                )
            )
            q_wk_ml = derive_meta_leads_facility(q_wk_ml, scope_facility_id, resolver)
            for row in q_wk_ml.group_by(week_trunc_ml).all():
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
# Overview Tab — Combined Executive Dashboard
# ---------------------------------------------------------------------------

@router.get("/overview")
async def get_overview(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Combined executive overview pulling data from all 4 report sources.

    Facility-aware (Epic 12 Phase 8b): every sub-query is wrapped with the
    matching derive_*_facility helper so spend/leads/opps + their
    daily-trend buckets stay consistent under per-facility filtering.
    """
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())
    now = datetime.now(timezone.utc)

    available = _detect_available_data(db, org_id)
    ctx = _OrgSFContext(db, org_id)
    lead_status_expr = ctx.lead_status_col()
    lead_source_expr = ctx.lead_source_col()
    vob_values = get_stage_statuses(db, org_id, "vob", source_field_id=ctx.lead_field_id)
    viable_values = get_stage_statuses(db, org_id, "viable_vob", source_field_id=ctx.lead_field_id)
    pitched_values = get_stage_statuses(db, org_id, "pitched", source_field_id=ctx.lead_field_id)
    admit_values = get_stage_statuses(db, org_id, "admit", source_field_id=ctx.lead_field_id)

    # Tree-aware bucket key sets — replaces hardcoded SYNTH_FUNNEL_STAGES references.
    _lead_funnel_keys = [s.key for s in ctx.funnel_stages_for("Lead")]
    _lead_standalone_keys = [s.key for s in ctx.non_funnel_stages_for("Lead")]
    _lead_all_bucket_keys = _lead_funnel_keys + _lead_standalone_keys
    _opp_funnel_keys = [s.key for s in ctx.funnel_stages_for("Opportunity")]
    _opp_standalone_keys = [s.key for s in ctx.non_funnel_stages_for("Opportunity")]
    _opp_all_bucket_keys = _opp_funnel_keys + _opp_standalone_keys
    _lead_pred_keys = {s.key for s in ctx.funnel_stages_for("Lead") if s.is_predefined}

    # ── Ad Spend (Google + Meta) ──
    google_spend = 0.0
    meta_spend = 0.0
    daily_google = {}
    daily_meta = {}

    if available["google_ads"]:
        g_q = db.query(
            cast(CampaignPerformance.date, Date).label("day"),
            func.sum(CampaignPerformance.cost_micros).label("cost"),
        ).filter(
            CampaignPerformance.organization_id == org_id,
            CampaignPerformance.date >= start,
            CampaignPerformance.date <= end,
        )
        g_q = derive_campaign_perf_facility(g_q, scope_facility_id, resolver)
        g_rows = g_q.group_by(cast(CampaignPerformance.date, Date)).all()
        for r in g_rows:
            amt = float(r.cost or 0) / 1e6
            google_spend += amt
            daily_google[str(r.day)] = round(amt, 2)

    if available["meta_ads"]:
        m_q = db.query(
            cast(MetaAdsInsightsDaily.date, Date).label("day"),
            func.sum(MetaAdsInsightsDaily.spend).label("spend"),
        ).filter(
            MetaAdsInsightsDaily.organization_id == org_id,
            MetaAdsInsightsDaily.date >= start,
            MetaAdsInsightsDaily.date <= end,
        )
        m_q = derive_meta_insights_facility(m_q, scope_facility_id, resolver)
        m_rows = m_q.group_by(cast(MetaAdsInsightsDaily.date, Date)).all()
        for r in m_rows:
            amt = float(r.spend or 0)
            meta_spend += amt
            daily_meta[str(r.day)] = round(amt, 2)

    total_spend = round(google_spend + meta_spend, 2)

    # Merge daily spend trends
    all_days = sorted(set(list(daily_google.keys()) + list(daily_meta.keys())))
    daily_spend = [
        {
            "date": d,
            "google": daily_google.get(d, 0),
            "meta": daily_meta.get(d, 0),
            "total": round(daily_google.get(d, 0) + daily_meta.get(d, 0), 2),
        }
        for d in all_days
    ]

    # ── SF Leads ──
    total_leads = 0
    google_leads = 0
    meta_leads = 0
    other_leads = 0
    admitted_count = 0
    lead_funnel = {k: 0 for k in _lead_all_bucket_keys}
    lead_source_data = defaultdict(lambda: {"total": 0, "admitted": 0})
    owner_lead_data = defaultdict(lambda: {"total": 0, "admitted": 0})

    if available["salesforce"]:
        lead_base = [
            OrganizationSalesforceLead.organization_id == org_id,
            OrganizationSalesforceLead.created_date >= start_utc,
            OrganizationSalesforceLead.created_date < end_utc,
        ]

        # Main lead aggregation: by lead_source, stage_status, owner
        owner_col = func.coalesce(OrganizationSalesforceLead.owner_name, literal_column("'Unassigned'"))
        lead_rows_q = db.query(
            lead_source_expr.label("lead_source"),
            lead_status_expr.label("stage_status"),
            OrganizationSalesforceLead.gclid,
            OrganizationSalesforceLead.fbclid,
            owner_col.label("owner_label"),
            func.count(OrganizationSalesforceLead.id).label("cnt"),
        ).filter(*lead_base)
        lead_rows_q = derive_sf_lead_facility(lead_rows_q, scope_facility_id, resolver)
        lead_rows = lead_rows_q.group_by(
            lead_source_expr,
            lead_status_expr,
            OrganizationSalesforceLead.gclid,
            OrganizationSalesforceLead.fbclid,
            owner_col,
        ).all()

        # Channel attribution counts (using gclid/fbclid + lead_source)
        g_count_q = db.query(func.count(OrganizationSalesforceLead.id)).filter(
            *lead_base, _is_google_lead(ctx)
        )
        g_count_q = derive_sf_lead_facility(g_count_q, scope_facility_id, resolver)
        g_count = g_count_q.scalar() or 0
        m_count_q = db.query(func.count(OrganizationSalesforceLead.id)).filter(
            *lead_base, _is_meta_lead(ctx)
        )
        m_count_q = derive_sf_lead_facility(m_count_q, scope_facility_id, resolver)
        m_count = m_count_q.scalar() or 0

        for row in lead_rows:
            total_leads += row.cnt
            # Bucket by literal stage_key (custom-aware), fall back to funnel mapping.
            # Bucket "new" too — leaving it out and seeding lead_funnel["new"] =
            # total_leads after the loop double-counts in the tree roll-up
            # (since "new" is the root and its subtree already covers every
            # downstream stage).
            bucket_key = ctx.lead_value_to_stage_key.get(row.stage_status)
            fs = ctx.lead_value_to_funnel.get(row.stage_status)
            if bucket_key:
                lead_funnel[bucket_key] = lead_funnel.get(bucket_key, 0) + row.cnt
            else:
                # Lead's status doesn't map to any bucket — counts as "new" so
                # the funnel total still reflects every lead in the window.
                lead_funnel["new"] = lead_funnel.get("new", 0) + row.cnt

            # Source group breakdown
            group = ctx.source_value_to_group.get(row.lead_source, "other")
            lead_source_data[group]["total"] += row.cnt
            if fs == "admitted":
                lead_source_data[group]["admitted"] += row.cnt

            # Owner breakdown
            owner_lead_data[row.owner_label]["total"] += row.cnt
            if fs == "admitted":
                owner_lead_data[row.owner_label]["admitted"] += row.cnt

        google_leads = g_count
        meta_leads = m_count
        other_leads = total_leads - google_leads - meta_leads
        if other_leads < 0:
            other_leads = 0  # Overlap between gclid + lead_source filters

        # Cumulative funnel — tree-aware. Subtree sum at "new" reproduces the
        # legacy total_leads number for linear funnels and stays correct under
        # branching trees; no need to seed lead_funnel["new"] here.
        lead_funnel = _apply_cumulative_funnel_tree(lead_funnel, ctx, "Lead")
        admitted_count = lead_funnel.get("admitted", 0)

        # Build funnel result — iterate org's funnel + standalone stages
        funnel_result = []
        for stage_def in ctx.funnel_stages_for("Lead"):
            funnel_result.append({
                "stage": stage_def.key,
                "label": stage_def.label,
                "color": stage_def.color,
                "count": lead_funnel.get(stage_def.key, 0),
                "rate": _safe_div(lead_funnel.get(stage_def.key, 0) * 100, total_leads),
                "is_funnel_stage": stage_def.is_funnel_stage,
                "parent_stage_key": stage_def.parent_stage_key,
                "is_predefined": stage_def.is_predefined,
            })
        for stage_def in ctx.non_funnel_stages_for("Lead"):
            funnel_result.append({
                "stage": stage_def.key,
                "label": stage_def.label,
                "color": stage_def.color,
                "count": lead_funnel.get(stage_def.key, 0),
                "rate": _safe_div(lead_funnel.get(stage_def.key, 0) * 100, total_leads),
                "is_funnel_stage": False,
                "parent_stage_key": None,
                "is_predefined": stage_def.is_predefined,
            })
    else:
        funnel_result = []

    admit_rate = _safe_div(admitted_count * 100, total_leads)

    # ── SF Opportunities ──
    opp_total = 0
    opp_amount = 0.0
    opp_pipeline = 0.0
    opp_admitted = 0
    opp_source_data = defaultdict(lambda: {"total": 0, "amount": 0.0, "admitted": 0})
    owner_opp_data = defaultdict(lambda: {"total": 0, "amount": 0.0})
    # Raw per-stage opp counts keyed by literal stage_key — fed into the
    # tree-aware cumulative roll-up so the Overview's Opp funnel honours the
    # org's pipeline shape (custom branches like Referred Out, etc.).
    opp_funnel_raw = {
        s.key: 0 for s in ctx.funnel_stages_for("Opportunity")
    }
    opp_funnel_raw.update(
        {s.key: 0 for s in ctx.non_funnel_stages_for("Opportunity")}
    )
    opp_funnel_result: list = []
    opp_stage_to_stage_rates: list = []

    if available["sf_opportunities"]:
        opp_base = [
            OrganizationSalesforceOpportunity.organization_id == org_id,
            OrganizationSalesforceOpportunity.created_date >= start_utc,
            OrganizationSalesforceOpportunity.created_date < end_utc,
        ]

        # Resolve user-mapped lead_source / stage columns. For orgs whose
        # opp_lead_source / opp_stage point at custom SF fields, these are
        # JSONB key paths instead of the standard top-level columns.
        opp_lead_source_expr = ctx.opp_lead_source_col()
        opp_stage_expr = ctx.opp_stage_col()
        opp_owner_col = func.coalesce(OrganizationSalesforceOpportunity.owner_name, literal_column("'Unassigned'"))
        opp_rows_q = db.query(
            opp_lead_source_expr.label("lead_source"),
            opp_stage_expr.label("stage_name"),
            opp_owner_col.label("owner_label"),
            func.count(OrganizationSalesforceOpportunity.id).label("cnt"),
            func.coalesce(func.sum(OrganizationSalesforceOpportunity.amount), 0).label("amt"),
        ).filter(*opp_base)
        opp_rows_q = derive_sf_opp_facility(opp_rows_q, scope_facility_id, resolver)
        opp_rows = opp_rows_q.group_by(
            opp_lead_source_expr,
            opp_stage_expr,
            opp_owner_col,
        ).all()

        for row in opp_rows:
            opp_total += row.cnt
            amt = float(row.amt or 0)
            opp_amount += amt
            fs = ctx.opp_value_to_funnel.get(row.stage_name)
            bucket_key = ctx.opp_value_to_stage_key.get(row.stage_name)
            # Bucket the row into its literal stage_key — including "new".
            # Don't pre-seed opp_funnel_raw["new"] = opp_total later: the tree
            # subtree-sum at the root would double-count downstream stages.
            if bucket_key:
                opp_funnel_raw[bucket_key] = opp_funnel_raw.get(bucket_key, 0) + row.cnt
            else:
                opp_funnel_raw["new"] = opp_funnel_raw.get("new", 0) + row.cnt

            group = ctx.source_value_to_group.get(row.lead_source, "other")
            opp_source_data[group]["total"] += row.cnt
            opp_source_data[group]["amount"] += amt
            if fs == "admitted":
                opp_source_data[group]["admitted"] += row.cnt
                opp_admitted += row.cnt

            owner_opp_data[row.owner_label]["total"] += row.cnt
            owner_opp_data[row.owner_label]["amount"] += amt

        # Pipeline (open opps)
        opp_pipeline_q = db.query(
            func.coalesce(func.sum(OrganizationSalesforceOpportunity.amount), 0)
        ).filter(*opp_base, OrganizationSalesforceOpportunity.is_closed == False)  # noqa: E712
        opp_pipeline_q = derive_sf_opp_facility(opp_pipeline_q, scope_facility_id, resolver)
        opp_pipeline = float(opp_pipeline_q.scalar() or 0)

        # Cumulative funnel — tree-aware. The row loop has already bucketed
        # every opp into its literal stage_key (including "new"); subtree sum
        # at the root will reproduce opp_total without double-counting.
        opp_funnel_cumulative = _apply_cumulative_funnel_tree(opp_funnel_raw, ctx, "Opportunity")

        # Build funnel_result in the same shape as the lead side so the
        # frontend can hand both arrays to StageCards uniformly.
        for stage_def in ctx.funnel_stages_for("Opportunity"):
            opp_funnel_result.append({
                "stage": stage_def.key,
                "label": stage_def.label,
                "color": stage_def.color,
                "count": opp_funnel_cumulative.get(stage_def.key, 0),
                "rate": _safe_div(opp_funnel_cumulative.get(stage_def.key, 0) * 100, opp_total),
                "is_funnel_stage": stage_def.is_funnel_stage,
                "parent_stage_key": stage_def.parent_stage_key,
                "is_predefined": stage_def.is_predefined,
            })
        for stage_def in ctx.non_funnel_stages_for("Opportunity"):
            opp_funnel_result.append({
                "stage": stage_def.key,
                "label": stage_def.label,
                "color": stage_def.color,
                "count": opp_funnel_cumulative.get(stage_def.key, 0),
                "rate": _safe_div(opp_funnel_cumulative.get(stage_def.key, 0) * 100, opp_total),
                "is_funnel_stage": False,
                "parent_stage_key": None,
                "is_predefined": stage_def.is_predefined,
            })
        opp_stage_to_stage_rates = _stage_to_stage_rates_payload(opp_funnel_cumulative, ctx, "Opportunity")

    win_rate = _safe_div(opp_admitted * 100, opp_total)

    # ── Efficiency Metrics ──
    overall_cpl = _safe_div(total_spend, total_leads)
    google_cpl = _safe_div(google_spend, google_leads)
    meta_cpl = _safe_div(meta_spend, meta_leads)
    cost_per_admit = _safe_div(total_spend, admitted_count)
    google_cpa = _safe_div(google_spend, lead_source_data.get("google_ads", {}).get("admitted", 0))
    meta_cpa = _safe_div(meta_spend, lead_source_data.get("meta_ads", {}).get("admitted", 0))

    # ── Combined Source Breakdown ──
    all_groups = set(list(lead_source_data.keys()) + list(opp_source_data.keys()))
    # Map spend to source groups
    group_spend = {}
    if available["google_ads"]:
        group_spend["google_ads"] = round(google_spend, 2)
    if available["meta_ads"]:
        group_spend["meta_ads"] = round(meta_spend, 2)

    combined_breakdown = []
    for gn in all_groups:
        ld = lead_source_data.get(gn, {"total": 0, "admitted": 0})
        od = opp_source_data.get(gn, {"total": 0, "amount": 0.0, "admitted": 0})
        sp = group_spend.get(gn, 0)
        combined_breakdown.append({
            "group_name": gn,
            "group_label": ctx.source_group_labels.get(gn, gn.replace("_", " ").title()),
            "leads_total": ld["total"],
            "leads_admitted": ld["admitted"],
            "leads_admit_rate": _safe_div(ld["admitted"] * 100, ld["total"]),
            "opps_total": od["total"],
            "opps_amount": round(od["amount"], 2),
            "opps_admitted": od["admitted"],
            "spend": sp,
            "cpl": _safe_div(sp, ld["total"]),
            "cpa": _safe_div(sp, ld["admitted"]),
        })
    combined_breakdown.sort(key=lambda r: r["leads_total"], reverse=True)

    # ── Channel Comparison ──
    channel_comparison = []
    if available["google_ads"] or google_leads > 0:
        g_admitted = lead_source_data.get("google_ads", {}).get("admitted", 0)
        channel_comparison.append({
            "channel": "Google Ads",
            "spend": round(google_spend, 2),
            "leads": google_leads,
            "admitted": g_admitted,
            "cpl": round(google_cpl, 2),
            "cpa": _safe_div(google_spend, g_admitted),
            "admit_rate": _safe_div(g_admitted * 100, google_leads),
        })
    if available["meta_ads"] or meta_leads > 0:
        m_admitted = lead_source_data.get("meta_ads", {}).get("admitted", 0)
        channel_comparison.append({
            "channel": "Meta Ads",
            "spend": round(meta_spend, 2),
            "leads": meta_leads,
            "admitted": m_admitted,
            "cpl": round(meta_cpl, 2),
            "cpa": _safe_div(meta_spend, m_admitted),
            "admit_rate": _safe_div(m_admitted * 100, meta_leads),
        })
    if other_leads > 0:
        o_admitted = sum(
            v["admitted"] for k, v in lead_source_data.items()
            if k not in ("google_ads", "meta_ads")
        )
        channel_comparison.append({
            "channel": "Other Sources",
            "spend": 0,
            "leads": other_leads,
            "admitted": o_admitted,
            "cpl": 0,
            "cpa": 0,
            "admit_rate": _safe_div(o_admitted * 100, other_leads),
        })

    # ── Activity Staleness (leads) ──
    staleness = {"active": 0, "aging": 0, "stale": 0, "dead": 0, "no_activity": 0}
    if available["salesforce"]:
        staleness_q = db.query(
            case(
                (func.coalesce(OrganizationSalesforceLead.last_activity_date, OrganizationSalesforceLead.last_modified_date).is_(None), literal_column("'no_activity'")),
                (func.coalesce(OrganizationSalesforceLead.last_activity_date, OrganizationSalesforceLead.last_modified_date) >= (now - timedelta(days=7)), literal_column("'active'")),
                (func.coalesce(OrganizationSalesforceLead.last_activity_date, OrganizationSalesforceLead.last_modified_date) >= (now - timedelta(days=14)), literal_column("'aging'")),
                (func.coalesce(OrganizationSalesforceLead.last_activity_date, OrganizationSalesforceLead.last_modified_date) >= (now - timedelta(days=30)), literal_column("'stale'")),
                else_=literal_column("'dead'"),
            ).label("bucket"),
            func.count(OrganizationSalesforceLead.id).label("cnt"),
        ).filter(
            OrganizationSalesforceLead.organization_id == org_id,
            OrganizationSalesforceLead.created_date >= start_utc,
            OrganizationSalesforceLead.created_date < end_utc,
        )
        staleness_q = derive_sf_lead_facility(staleness_q, scope_facility_id, resolver)
        staleness_rows = staleness_q.group_by("bucket").all()
        for r in staleness_rows:
            staleness[r.bucket] = r.cnt

    # ── Top Owners (combined leads + opps, top 10) ──
    all_owners = set(list(owner_lead_data.keys()) + list(owner_opp_data.keys()))
    top_owners = []
    for oname in all_owners:
        ld = owner_lead_data.get(oname, {"total": 0, "admitted": 0})
        od = owner_opp_data.get(oname, {"total": 0, "amount": 0.0})
        top_owners.append({
            "owner_name": oname,
            "leads_total": ld["total"],
            "leads_admitted": ld["admitted"],
            "admit_rate": _safe_div(ld["admitted"] * 100, ld["total"]),
            "opps_total": od["total"],
            "opps_amount": round(od["amount"], 2),
        })
    top_owners.sort(key=lambda r: r["leads_total"], reverse=True)
    top_owners = top_owners[:10]

    return {
        "period": {"start": str(start), "end": str(end)},
        "available_data": available,
        "spend_summary": {
            "total_spend": round(total_spend, 2),
            "google_spend": round(google_spend, 2),
            "meta_spend": round(meta_spend, 2),
            "daily_spend": daily_spend,
        },
        "lead_summary": {
            "total_leads": total_leads,
            "google_leads": google_leads,
            "meta_leads": meta_leads,
            "other_leads": other_leads,
            "admit_rate": admit_rate,
            "admitted_count": admitted_count,
            "funnel": funnel_result,
        },
        "opp_summary": {
            "total_opportunities": opp_total,
            "total_amount": round(opp_amount, 2),
            "pipeline_value": round(opp_pipeline, 2),
            "win_rate": win_rate,
            "admitted_count": opp_admitted,
            "funnel": opp_funnel_result,
        },
        "efficiency": {
            "overall_cpl": round(overall_cpl, 2),
            "google_cpl": round(google_cpl, 2),
            "meta_cpl": round(meta_cpl, 2),
            "cost_per_admit": round(cost_per_admit, 2),
            "google_cpa": round(google_cpa, 2),
            "meta_cpa": round(meta_cpa, 2),
        },
        "combined_source_breakdown": combined_breakdown,
        "channel_comparison": channel_comparison,
        "staleness": staleness,
        "top_owners": top_owners,
        # Tree-aware stage metadata for the dynamic funnel — Lead scope is the
        # primary surface for the Overview, but we expose both so the frontend
        # can render either side without an extra request.
        "stage_definitions": _stage_definitions_payload(ctx, "Lead"),
        "stage_to_stage_rates": _stage_to_stage_rates_payload(lead_funnel, ctx, "Lead"),
        "opp_stage_definitions": _stage_definitions_payload(ctx, "Opportunity"),
        "opp_stage_to_stage_rates": opp_stage_to_stage_rates,
    }


# ---------------------------------------------------------------------------
# Google Ads Tab — Executive Summary
# ---------------------------------------------------------------------------

@router.get("/google/summary")
async def get_google_summary(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Google Ads executive summary: spend, clicks, impressions, CPC, CTR, ROAS
    + conversion goals + campaign summary + daily trend.

    Facility-aware (Epic 12 Phase 8b).
    """
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    # --- Summary KPIs from campaign_performance ---
    totals_q = db.query(
        func.coalesce(func.sum(CampaignPerformance.cost_micros), 0),
        func.coalesce(func.sum(CampaignPerformance.impressions), 0),
        func.coalesce(func.sum(CampaignPerformance.clicks), 0),
        func.coalesce(func.sum(CampaignPerformance.conversions), 0),
        func.coalesce(func.sum(CampaignPerformance.conversion_value), 0),
    ).filter(
        CampaignPerformance.organization_id == org_id,
        CampaignPerformance.date >= start_dt,
        CampaignPerformance.date <= end_dt,
    )
    totals_q = derive_campaign_perf_facility(totals_q, scope_facility_id, resolver)
    totals = totals_q.one()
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
    goal_rows_q = db.query(
        ConversionAction.conversion_action_name,
        ConversionAction.conversion_action_category,
        ConversionAction.primary_for_goal,
        func.sum(ConversionAction.all_conversions).label("total_conversions"),
        func.sum(ConversionAction.all_conversions_value).label("total_value"),
    ).filter(
        ConversionAction.organization_id == org_id,
        ConversionAction.date >= start_dt,
        ConversionAction.date <= end_dt,
    )
    goal_rows_q = derive_conv_action_facility(goal_rows_q, scope_facility_id, resolver)
    goal_rows = goal_rows_q.group_by(
        ConversionAction.conversion_action_name,
        ConversionAction.conversion_action_category,
        ConversionAction.primary_for_goal,
    ).all()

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
    camp_rows_q = db.query(
        CampaignPerformance.campaign_id,
        CampaignPerformance.campaign_name,
        CampaignPerformance.campaign_status,
        func.sum(CampaignPerformance.cost_micros).label("spend"),
        func.sum(CampaignPerformance.impressions).label("impressions"),
        func.sum(CampaignPerformance.clicks).label("clicks"),
        func.sum(CampaignPerformance.conversions).label("conversions"),
        func.sum(CampaignPerformance.conversion_value).label("conversion_value"),
    ).filter(
        CampaignPerformance.organization_id == org_id,
        CampaignPerformance.date >= start_dt,
        CampaignPerformance.date <= end_dt,
    )
    camp_rows_q = derive_campaign_perf_facility(camp_rows_q, scope_facility_id, resolver)
    camp_rows = camp_rows_q.group_by(
        CampaignPerformance.campaign_id,
        CampaignPerformance.campaign_name,
        CampaignPerformance.campaign_status,
    ).all()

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
    daily_rows_q = db.query(
        cast(CampaignPerformance.date, Date).label("day"),
        func.sum(CampaignPerformance.cost_micros).label("spend"),
        func.sum(CampaignPerformance.clicks).label("clicks"),
        func.sum(CampaignPerformance.impressions).label("impressions"),
    ).filter(
        CampaignPerformance.organization_id == org_id,
        CampaignPerformance.date >= start_dt,
        CampaignPerformance.date <= end_dt,
    )
    daily_rows_q = derive_campaign_perf_facility(daily_rows_q, scope_facility_id, resolver)
    daily_rows = (
        daily_rows_q.group_by(cast(CampaignPerformance.date, Date))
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
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Meta Ads executive summary: spend, clicks, impressions, CPC, CTR, CPM, leads
    + campaign summary + daily trend."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    # --- Summary KPIs from meta_ads_insights_daily ---
    q_totals = (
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
    )
    q_totals = derive_meta_insights_facility(q_totals, scope_facility_id, resolver)
    totals = q_totals.one()
    m_spend = float(totals[0] or 0)
    m_impressions = int(totals[1])
    m_clicks = int(totals[2])
    m_reach = int(totals[3])

    # Total meta leads in period — internal org reads from power_dialer_leads
    # (Zapier sheet ingest), all other orgs from organization_meta_leads
    # (webhook ingest). Both tables expose `id` + `campaign_id`; only the
    # created-timestamp column differs.
    LeadModel, lead_created_col, derive_lead_facility, lead_org_col = _meta_lead_source(org_id)
    q_m_leads = (
        db.query(func.count(LeadModel.id))
        .filter(
            lead_org_col == org_id,
            lead_created_col >= start_utc,
            lead_created_col < end_utc,
        )
    )
    q_m_leads = derive_lead_facility(q_m_leads, scope_facility_id, resolver)
    m_leads = q_m_leads.scalar() or 0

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
    q_camp_spend = (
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
    )
    q_camp_spend = derive_meta_insights_facility(q_camp_spend, scope_facility_id, resolver)
    camp_spend = (
        q_camp_spend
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
        # Per-campaign lead counts — uses the same source (PowerDialerLead
        # for internal, OrganizationMetaLead otherwise) selected above.
        lead_rows = (
            db.query(
                LeadModel.campaign_id,
                func.count(LeadModel.id).label("leads"),
            )
            .filter(
                lead_org_col == org_id,
                LeadModel.campaign_id.in_(camp_ids),
                lead_created_col >= start_utc,
                lead_created_col < end_utc,
            )
            .group_by(LeadModel.campaign_id)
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
    q_daily = (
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
    )
    q_daily = derive_meta_insights_facility(q_daily, scope_facility_id, resolver)
    daily_rows = (
        q_daily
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
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Meta Ads audience demographics — age and gender breakdown."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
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
    q_age = (
        db.query(
            MetaAdsInsightsDemographics.age,
            func.sum(MetaAdsInsightsDemographics.spend).label("spend"),
            func.sum(MetaAdsInsightsDemographics.clicks).label("clicks"),
            func.sum(MetaAdsInsightsDemographics.impressions).label("impressions"),
        )
        .filter(*filters, MetaAdsInsightsDemographics.age.isnot(None))
    )
    q_age = derive_meta_demographics_facility(q_age, scope_facility_id, resolver)
    age_rows = (
        q_age
        .group_by(MetaAdsInsightsDemographics.age)
        .order_by(MetaAdsInsightsDemographics.age)
        .all()
    )

    # Gender breakdown
    q_gender = (
        db.query(
            MetaAdsInsightsDemographics.gender,
            func.sum(MetaAdsInsightsDemographics.spend).label("spend"),
            func.sum(MetaAdsInsightsDemographics.clicks).label("clicks"),
            func.sum(MetaAdsInsightsDemographics.impressions).label("impressions"),
        )
        .filter(*filters, MetaAdsInsightsDemographics.gender.isnot(None))
    )
    q_gender = derive_meta_demographics_facility(q_gender, scope_facility_id, resolver)
    gender_rows = (
        q_gender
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
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Top Meta Ads creatives by spend with performance metrics."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    # Aggregate insights at ad level
    q_ad_stats = (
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
    )
    q_ad_stats = derive_meta_insights_facility(q_ad_stats, scope_facility_id, resolver)
    ad_stats = (
        q_ad_stats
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

    # Get lead counts per ad — internal org reads from power_dialer_leads
    # (Zapier ingest), all other orgs from organization_meta_leads (webhook).
    LeadModel, lead_created_col, _derive_lead_facility, lead_org_col = _meta_lead_source(org_id)
    lead_counts = {}
    lead_rows = (
        db.query(
            LeadModel.ad_id,
            func.count(LeadModel.id).label("leads"),
        )
        .filter(
            lead_org_col == org_id,
            LeadModel.ad_id.in_(ad_ids),
            lead_created_col >= start_utc,
            lead_created_col < end_utc,
        )
        .group_by(LeadModel.ad_id)
        .all()
    )
    for lr in lead_rows:
        lead_counts[lr.ad_id] = lr.leads

    # Prefer S3 presigned URLs (don't 403 like Meta CDN URLs). Fall back to the raw
    # thumbnail_url stored on the creative row only if no S3 media is available.
    from app.services.s3_meta_media import get_image_url_cached, get_thumbnail_url_cached

    result = []
    for r in ad_stats:
        ad = ad_info.get(r.ad_id)
        creative = creative_info.get(ad.creative_id) if ad and ad.creative_id else None
        c_spend = float(r.spend or 0)
        c_clicks = int(r.clicks or 0)
        c_impressions = int(r.impressions or 0)
        c_leads = lead_counts.get(r.ad_id, 0)

        thumbnail_url = None
        if ad and ad.account_id:
            image_hash = getattr(ad, "image_hash", None) or (getattr(creative, "image_hash", None) if creative else None)
            video_id = getattr(ad, "video_id", None) or (getattr(creative, "video_id", None) if creative else None)
            if image_hash:
                thumbnail_url = get_image_url_cached(ad.account_id, image_hash)
            if not thumbnail_url and video_id:
                thumbnail_url = get_thumbnail_url_cached(ad.account_id, video_id)
        if not thumbnail_url and creative:
            thumbnail_url = creative.thumbnail_url

        result.append({
            "ad_id": str(r.ad_id),
            "ad_name": ad.name if ad else "Unknown",
            "headline": creative.headline if creative else None,
            "body": (creative.body[:150] + "...") if creative and creative.body and len(creative.body) > 150 else (creative.body if creative else None),
            "thumbnail_url": thumbnail_url,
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
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Meta Ads quality ranking distribution across ads."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    filters = [
        MetaAdsInsightsDaily.organization_id == org_id,
        MetaAdsInsightsDaily.date >= start_dt,
        MetaAdsInsightsDaily.date <= end_dt,
    ]

    def _ranking_dist(col):
        q = (
            db.query(col, func.count(func.distinct(MetaAdsInsightsDaily.ad_id)))
            .filter(*filters, col.isnot(None), col != "")
        )
        q = derive_meta_insights_facility(q, scope_facility_id, resolver)
        rows = q.group_by(col).all()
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
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Top keywords by spend with performance metrics."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    filters = [
        KeywordPerformance.organization_id == org_id,
        KeywordPerformance.date >= start_dt,
        KeywordPerformance.date <= end_dt,
    ]
    if campaign_id:
        filters.append(KeywordPerformance.campaign_id == campaign_id)

    q_kw = (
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
    )
    q_kw = derive_keyword_perf_facility(q_kw, scope_facility_id, resolver)
    rows = (
        q_kw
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
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Top search terms by spend — what people actually search."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    filters = [
        SearchTermPerformance.organization_id == org_id,
        SearchTermPerformance.date >= start_dt,
        SearchTermPerformance.date <= end_dt,
    ]
    if campaign_id:
        filters.append(SearchTermPerformance.campaign_id == campaign_id)

    q_st = (
        db.query(
            SearchTermPerformance.search_term,
            func.sum(SearchTermPerformance.clicks).label("clicks"),
            func.sum(SearchTermPerformance.impressions).label("impressions"),
            func.sum(SearchTermPerformance.cost_micros).label("cost_micros"),
            func.sum(SearchTermPerformance.conversions).label("conversions"),
        )
        .filter(*filters)
    )
    q_st = derive_search_term_perf_facility(q_st, scope_facility_id, resolver)
    rows = (
        q_st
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

def _get_funnel_counts(db: Session, org_id: str, start_dt, end_dt, ctx=None, *, facility_id: Optional[str] = None, resolver: Optional[FacilityResolver] = None):
    """Count SF leads per synth funnel stage using org-specific stage mappings."""
    # CPTS-created SF tables use 'app.organization_id' in RLS policies,
    # while our activate_rls() only sets 'app.current_org_id'. Set both.
    db.execute(text("SELECT set_config('app.organization_id', :org_id, true)"), {"org_id": str(org_id)})

    if ctx is None:
        ctx = _OrgSFContext(db, org_id)
    lead_status_expr = ctx.lead_status_col()

    # Find the lead_status field to scope mappings correctly
    lead_status_field_id = ctx.lead_field_id

    mapping_filter = [
        OrganizationStageMapping.organization_id == org_id,
        OrganizationStageMapping.is_active == True,  # noqa: E712
    ]
    if lead_status_field_id:
        mapping_filter.append(OrganizationStageMapping.source_field_id == lead_status_field_id)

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
                    }

    # Query lead stage counts
    q_stage = (
        db.query(
            lead_status_expr.label("stage_status"),
            func.count(OrganizationSalesforceLead.id),
        )
        .filter(
            OrganizationSalesforceLead.organization_id == org_id,
            OrganizationSalesforceLead.created_date >= start_utc,
            OrganizationSalesforceLead.created_date < end_utc,
        )
    )
    q_stage = derive_sf_lead_facility(q_stage, facility_id, resolver)
    stage_counts = q_stage.group_by(lead_status_expr).all()

    # Roll up into funnel stages — tree-aware, custom-bucket-aware
    _all_bucket_keys = (
        [s.key for s in ctx.funnel_stages_for("Lead")]
        + [s.key for s in ctx.non_funnel_stages_for("Lead")]
    )
    funnel = {k: 0 for k in _all_bucket_keys}
    total = 0
    for stage_val, cnt in stage_counts:
        total += cnt
        # Bucket by literal stage_key (supports custom branches like "Referred Out").
        # Bucket "new" too — under tree-cumulative the root's subtree-sum already
        # produces the total, so seeding funnel["new"] = total after the loop
        # would double-count downstream stages.
        bucket_key = ctx.lead_value_to_stage_key.get(stage_val)
        if bucket_key:
            funnel[bucket_key] = funnel.get(bucket_key, 0) + cnt
        else:
            # Unmapped → counts as "new" so the funnel total still ties out.
            funnel["new"] = funnel.get("new", 0) + cnt

    # Cumulative funnel — tree-aware (handles custom branches)
    funnel = _apply_cumulative_funnel_tree(funnel, ctx, "Lead")
    unmapped_count = 0  # No longer relevant; all leads are counted

    result = []
    for stage_def in ctx.funnel_stages_for("Lead"):
        result.append({
            "stage": stage_def.key,
            "label": stage_def.label,
            "color": stage_def.color,
            "count": funnel.get(stage_def.key, 0),
            "rate": _safe_div(funnel.get(stage_def.key, 0) * 100, total),
            "is_funnel_stage": stage_def.is_funnel_stage,
            "parent_stage_key": stage_def.parent_stage_key,
            "is_predefined": stage_def.is_predefined,
        })
    for stage_def in ctx.non_funnel_stages_for("Lead"):
        result.append({
            "stage": stage_def.key,
            "label": stage_def.label,
            "color": stage_def.color,
            "count": funnel.get(stage_def.key, 0),
            "rate": _safe_div(funnel.get(stage_def.key, 0) * 100, total),
            "is_funnel_stage": False,
            "parent_stage_key": None,
            "is_predefined": stage_def.is_predefined,
        })

    return result, total, unmapped_count


@router.get("/sf-leads/summary")
async def get_sf_leads_summary(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """SF Leads 5-stage funnel summary."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    ctx = _OrgSFContext(db, org_id)
    funnel, total, unmapped = _get_funnel_counts(db, org_id, start_dt, end_dt, ctx=ctx, facility_id=scope_facility_id, resolver=resolver)

    # Compute conversion metrics from funnel counts — only emit predefined-key
    # KPIs when the org actually has those stages enabled. Frontend hides tiles
    # for None values; computing 0/total when the key is missing would lie.
    funnel_map = {f["stage"]: f["count"] for f in funnel}
    _pred_keys = {s.key for s in ctx.funnel_stages_for("Lead") if s.is_predefined}
    vob_rate = _safe_div(funnel_map.get("pending_vob", 0) * 100, total) if "pending_vob" in _pred_keys else None
    viable_rate = _safe_div(funnel_map.get("viable_vob", 0) * 100, total) if "viable_vob" in _pred_keys else None
    admit_rate = _safe_div(funnel_map.get("admitted", 0) * 100, total) if "admitted" in _pred_keys else None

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
        "stage_definitions": _stage_definitions_payload(ctx, "Lead"),
        "stage_to_stage_rates": _stage_to_stage_rates_payload(funnel_map, ctx, "Lead"),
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
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Paginated SF lead list with optional filters."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    db.execute(text("SELECT set_config('app.organization_id', :org_id, true)"), {"org_id": str(org_id)})

    # Org-aware context + field-aware lead column expressions
    ctx = _OrgSFContext(db, org_id)
    lead_status_expr = ctx.lead_status_col()
    lead_source_expr = ctx.lead_source_col()

    # Build stage mapping lookup scoped to the lead_status field
    lead_field_id = ctx.lead_field_id
    mapping_filter = [
        OrganizationStageMapping.organization_id == org_id,
        OrganizationStageMapping.is_active == True,  # noqa: E712
    ]
    if lead_field_id:
        mapping_filter.append(OrganizationStageMapping.source_field_id == lead_field_id)
    stage_maps = db.query(
        OrganizationStageMapping.source_value,
        OrganizationStageMapping.standard_stage,
    ).filter(*mapping_filter).all()
    value_to_funnel = {}
    for m in stage_maps:
        f = STAGE_TO_FUNNEL.get(m.standard_stage)
        if f:
            value_to_funnel[m.source_value] = f

    q = db.query(OrganizationSalesforceLead).filter(
        OrganizationSalesforceLead.organization_id == org_id,
        OrganizationSalesforceLead.created_date >= start_utc,
        OrganizationSalesforceLead.created_date < end_utc,
    )
    q = derive_sf_lead_facility(q, scope_facility_id, resolver)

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
            q = q.filter(lead_source_expr.in_(vals))
        else:
            q = q.filter(lead_source_expr == source_group)

    # Filter by funnel stage — uses the mapped lead_status field
    stage_clause = _lead_stage_filter_clause(db, org_id, stage, ctx=ctx)
    if stage_clause is not None:
        q = q.filter(stage_clause)

    # Filter by owner (match on owner_name OR owner_id since owner_name may be null)
    if owner:
        q = q.filter(or_(
            OrganizationSalesforceLead.owner_name == owner,
            OrganizationSalesforceLead.owner_id == owner,
        ))

    # Server-side sorting
    owner_col = _owner_label(OrganizationSalesforceLead)
    sort_col_map = {
        "created_date": OrganizationSalesforceLead.created_date,
        "owner_name": owner_col,
        "stage_status": lead_status_expr,
        "lead_source": lead_source_expr,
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

    now = datetime.now(timezone.utc)
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "leads": [
            {
                "id": l.id,
                "salesforce_id": l.salesforce_id,
                "name": f"{l.first_name or ''} {l.last_name or ''}".strip() or None,
                "stage_status": ctx.resolve_lead_status(l),
                "funnel_stage": value_to_funnel.get(ctx.resolve_lead_status(l)),
                "lead_source": ctx.resolve_lead_source(l),
                "owner_name": l.owner_name or l.owner_id or "Unassigned",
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
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Lead source breakdown table: rows = source groups, cols = funnel stage counts."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    # Org-aware context + field-aware lead column expressions
    ctx = _OrgSFContext(db, org_id)
    lead_status_expr = ctx.lead_status_col()
    lead_source_expr = ctx.lead_source_col()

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
    q_lead_rows = (
        db.query(
            lead_source_expr.label("lead_source"),
            lead_status_expr.label("stage_status"),
            func.count(OrganizationSalesforceLead.id).label("cnt"),
        )
        .filter(
            OrganizationSalesforceLead.organization_id == org_id,
            OrganizationSalesforceLead.created_date >= start_utc,
            OrganizationSalesforceLead.created_date < end_utc,
        )
    )
    q_lead_rows = derive_sf_lead_facility(q_lead_rows, scope_facility_id, resolver)
    lead_rows = (
        q_lead_rows
        .group_by(
            lead_source_expr,
            lead_status_expr,
        )
        .all()
    )

    # Tree-aware bucket key set
    _all_bucket_keys = (
        [s.key for s in ctx.funnel_stages_for("Lead")]
        + [s.key for s in ctx.non_funnel_stages_for("Lead")]
    )

    # Build breakdown: group → {stage → raw count}
    breakdown = defaultdict(lambda: {k: 0 for k in _all_bucket_keys})
    group_totals = defaultdict(int)
    for row in lead_rows:
        group = value_to_group.get(row.lead_source, "other")
        group_totals[group] += row.cnt
        # Bucket by literal stage_key to support custom branches
        bucket_key = ctx.lead_value_to_stage_key.get(row.stage_status)
        if bucket_key and bucket_key != "new":
            breakdown[group][bucket_key] = breakdown[group].get(bucket_key, 0) + row.cnt

    # Apply tree-aware cumulative funnel + auto "new" = total per group
    for group in list(breakdown.keys()):
        if "new" in breakdown[group]:
            breakdown[group]["new"] = group_totals[group]
        breakdown[group] = _apply_cumulative_funnel_tree(breakdown[group], ctx, "Lead")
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

    return {
        "period": {"start": str(start), "end": str(end)},
        "breakdown": result,
        "stage_definitions": _stage_definitions_payload(ctx, "Lead"),
    }


@router.get("/sf-leads/filter-options")
async def get_sf_leads_filter_options(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Return available filter options for SF Leads tab."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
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

    # Funnel stages — pull from org's pipeline config (predefined + custom)
    ctx_filter = _OrgSFContext(db, org_id)
    funnel_stages = [
        {"value": s.key, "label": s.label}
        for s in ctx_filter.funnel_stages_for("Lead")
        if s.key != "new"  # "new" = all leads, not a useful filter
    ]

    # Owners — use COALESCE(owner_name, owner_id) since owner_name may be NULL
    owner_col = _owner_label(OrganizationSalesforceLead)
    q_owners = (
        db.query(owner_col.label("owner_label"))
        .filter(
            OrganizationSalesforceLead.organization_id == org_id,
            OrganizationSalesforceLead.created_date >= start_utc,
            OrganizationSalesforceLead.created_date < end_utc,
        )
    )
    q_owners = derive_sf_lead_facility(q_owners, scope_facility_id, resolver)
    owners = (
        q_owners
        .distinct()
        .order_by(owner_col)
        .all()
    )

    return {
        "source_groups": source_groups,
        "funnel_stages": funnel_stages,
        "owners": [o.owner_label for o in owners if o.owner_label and o.owner_label != "Unassigned"],
    }


@router.get("/sf-leads/trend")
async def get_sf_leads_trend(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    source_group: Optional[str] = Query(None),
    stage: Optional[str] = Query(None),
    owner: Optional[str] = Query(None),
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Daily lead creation trend with optional filters."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    db.execute(text("SELECT set_config('app.organization_id', :org_id, true)"), {"org_id": str(org_id)})

    # Org-aware context + field-aware lead column expressions
    ctx = _OrgSFContext(db, org_id)
    lead_source_expr = ctx.lead_source_col()

    filters = [
        OrganizationSalesforceLead.organization_id == org_id,
        OrganizationSalesforceLead.created_date >= start_utc,
        OrganizationSalesforceLead.created_date < end_utc,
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
            filters.append(lead_source_expr.in_(vals))

    stage_clause = _lead_stage_filter_clause(db, org_id, stage, ctx=ctx)
    if stage_clause is not None:
        filters.append(stage_clause)

    if owner:
        filters.append(or_(
            OrganizationSalesforceLead.owner_name == owner,
            OrganizationSalesforceLead.owner_id == owner,
        ))

    q_trend = (
        db.query(
            cast(func.timezone(tz_name, OrganizationSalesforceLead.created_date), Date).label("day"),
            func.count(OrganizationSalesforceLead.id).label("count"),
        )
        .filter(*filters)
    )
    q_trend = derive_sf_lead_facility(q_trend, scope_facility_id, resolver)
    rows = (
        q_trend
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
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Per-owner lead breakdown with funnel stage counts."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    db.execute(text("SELECT set_config('app.organization_id', :org_id, true)"), {"org_id": str(org_id)})

    # Org-aware context + field-aware lead column expressions
    ctx = _OrgSFContext(db, org_id)
    lead_status_expr = ctx.lead_status_col()
    lead_source_expr = ctx.lead_source_col()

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
        OrganizationSalesforceLead.created_date >= start_utc,
        OrganizationSalesforceLead.created_date < end_utc,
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
            filters.append(lead_source_expr.in_(vals))

    stage_clause = _lead_stage_filter_clause(db, org_id, stage, ctx=ctx)
    if stage_clause is not None:
        filters.append(stage_clause)

    owner_col = _owner_label(OrganizationSalesforceLead)
    q_owner_rows = (
        db.query(
            owner_col.label("owner_label"),
            lead_status_expr.label("stage_status"),
            func.count(OrganizationSalesforceLead.id).label("cnt"),
        )
        .filter(*filters)
    )
    q_owner_rows = derive_sf_lead_facility(q_owner_rows, scope_facility_id, resolver)
    rows = (
        q_owner_rows
        .group_by(owner_col, lead_status_expr)
        .all()
    )

    # Tree-aware bucket key set
    _all_bucket_keys = (
        [s.key for s in ctx.funnel_stages_for("Lead")]
        + [s.key for s in ctx.non_funnel_stages_for("Lead")]
    )

    # Aggregate by owner
    owner_data = defaultdict(lambda: {k: 0 for k in _all_bucket_keys})
    owner_totals = defaultdict(int)
    for row in rows:
        owner = row.owner_label or "Unassigned"
        owner_totals[owner] += row.cnt
        # Bucket by literal stage_key (supports custom branches). Bucket "new"
        # too; unmapped statuses fall back to "new" so the row count rolls up
        # correctly via tree subtree-sum.
        bucket_key = ctx.lead_value_to_stage_key.get(row.stage_status) or "new"
        owner_data[owner][bucket_key] = owner_data[owner].get(bucket_key, 0) + row.cnt

    # Apply tree-aware cumulative funnel — no "new" seeding; row loop already
    # produced raw counts that subtree-sum correctly.
    for owner in list(owner_data.keys()):
        owner_data[owner] = _apply_cumulative_funnel_tree(owner_data[owner], ctx, "Lead")
    result = []
    for owner_name, stages in owner_data.items():
        result.append({"owner_name": owner_name, "total": owner_totals[owner_name], **stages})
    result.sort(key=lambda r: r["total"], reverse=True)

    return {
        "period": {"start": str(start), "end": str(end)},
        "breakdown": result,
        "stage_definitions": _stage_definitions_payload(ctx, "Lead"),
    }


@router.get("/sf-leads/stage-distribution")
async def get_sf_leads_stage_distribution(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Raw SF stage_status distribution — every unique status with count."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    db.execute(text("SELECT set_config('app.organization_id', :org_id, true)"), {"org_id": str(org_id)})

    # Org-aware context + field-aware lead column expressions
    ctx = _OrgSFContext(db, org_id)
    lead_status_expr = ctx.lead_status_col()

    # Stage mappings for coloring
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

    q_stage_dist = (
        db.query(
            lead_status_expr.label("stage_status"),
            func.count(OrganizationSalesforceLead.id).label("count"),
        )
        .filter(
            OrganizationSalesforceLead.organization_id == org_id,
            OrganizationSalesforceLead.created_date >= start_utc,
            OrganizationSalesforceLead.created_date < end_utc,
        )
    )
    q_stage_dist = derive_sf_lead_facility(q_stage_dist, scope_facility_id, resolver)
    rows = (
        q_stage_dist
        .group_by(lead_status_expr)
        .order_by(func.count(OrganizationSalesforceLead.id).desc())
        .all()
    )

    total = sum(r.count for r in rows)
    return {
        "period": {"start": str(start), "end": str(end)},
        "total": total,
        "stages": [
            {
                "stage_status": r.stage_status or "Unknown",
                "count": r.count,
                "percentage": _safe_div(r.count * 100, total),
                "funnel_stage": value_to_funnel.get(r.stage_status),
            }
            for r in rows
        ],
    }


@router.get("/sf-leads/source-performance")
async def get_sf_leads_source_performance(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Source group performance — total, admitted, admit rate per source group."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    db.execute(text("SELECT set_config('app.organization_id', :org_id, true)"), {"org_id": str(org_id)})

    # Org-aware context + field-aware lead column expressions
    ctx = _OrgSFContext(db, org_id)
    lead_status_expr = ctx.lead_status_col()
    lead_source_expr = ctx.lead_source_col()

    # Source and stage mappings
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

    admit_values = get_stage_statuses(db, org_id, "admit", source_field_id=ctx.lead_field_id)

    q_src_perf = (
        db.query(
            lead_source_expr.label("lead_source"),
            lead_status_expr.label("stage_status"),
            func.count(OrganizationSalesforceLead.id).label("cnt"),
        )
        .filter(
            OrganizationSalesforceLead.organization_id == org_id,
            OrganizationSalesforceLead.created_date >= start_utc,
            OrganizationSalesforceLead.created_date < end_utc,
        )
    )
    q_src_perf = derive_sf_lead_facility(q_src_perf, scope_facility_id, resolver)
    rows = (
        q_src_perf
        .group_by(lead_source_expr, lead_status_expr)
        .all()
    )

    group_totals = defaultdict(int)
    group_admitted = defaultdict(int)
    for row in rows:
        group = value_to_group.get(row.lead_source, "other")
        group_totals[group] += row.cnt
        if row.stage_status in admit_values:
            group_admitted[group] += row.cnt

    result = []
    for group_name, total in group_totals.items():
        admitted = group_admitted.get(group_name, 0)
        result.append({
            "group_name": group_name,
            "group_label": group_labels.get(group_name, group_name.replace("_", " ").title()),
            "total": total,
            "admitted": admitted,
            "admit_rate": _safe_div(admitted * 100, total),
        })
    result.sort(key=lambda r: r["total"], reverse=True)

    return {"period": {"start": str(start), "end": str(end)}, "sources": result}


@router.get("/sf-opps/stage-distribution")
async def get_sf_opps_stage_distribution(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Raw SF stage_name distribution for opportunities."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    # Use OrgSFContext to resolve the user's mapped opp_stage column —
    # could be the standard `stage_name` or a JSONB key on a custom field.
    ctx = _OrgSFContext(db, org_id)
    opp_stage_expr = ctx.opp_stage_col()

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

    q_opp_dist = (
        db.query(
            opp_stage_expr.label("stage_name"),
            func.count(OrganizationSalesforceOpportunity.id).label("count"),
            func.coalesce(func.sum(OrganizationSalesforceOpportunity.amount), 0).label("amount"),
        )
        .filter(
            OrganizationSalesforceOpportunity.organization_id == org_id,
            OrganizationSalesforceOpportunity.created_date >= start_utc,
            OrganizationSalesforceOpportunity.created_date < end_utc,
        )
    )
    q_opp_dist = derive_sf_opp_facility(q_opp_dist, scope_facility_id, resolver)
    rows = (
        q_opp_dist
        .group_by(opp_stage_expr)
        .order_by(func.count(OrganizationSalesforceOpportunity.id).desc())
        .all()
    )

    total = sum(r.count for r in rows)
    return {
        "period": {"start": str(start), "end": str(end)},
        "total": total,
        "stages": [
            {
                "stage_name": r.stage_name or "Unknown",
                "count": r.count,
                "amount": round(float(r.amount or 0), 2),
                "percentage": _safe_div(r.count * 100, total),
                "funnel_stage": value_to_funnel.get(r.stage_name),
            }
            for r in rows
        ],
    }


# ---------------------------------------------------------------------------
# SF Opportunities Tab
# ---------------------------------------------------------------------------

def _get_opp_funnel_counts(db: Session, org_id: str, start_dt, end_dt, *, facility_id: Optional[str] = None, resolver: Optional[FacilityResolver] = None):
    """Count SF opportunities per synth funnel stage."""
    # Build OrgSFContext so the SQL respects the user's opp_stage field
    # mapping (standard column vs custom JSONB key).
    ctx = _OrgSFContext(db, org_id)
    opp_stage_expr = ctx.opp_stage_col()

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
                    }

    q_stage = (
        db.query(
            opp_stage_expr.label("stage_name"),
            func.count(OrganizationSalesforceOpportunity.id),
            func.coalesce(func.sum(OrganizationSalesforceOpportunity.amount), 0),
        )
        .filter(
            OrganizationSalesforceOpportunity.organization_id == org_id,
            OrganizationSalesforceOpportunity.created_date >= start_utc,
            OrganizationSalesforceOpportunity.created_date < end_utc,
        )
    )
    q_stage = derive_sf_opp_facility(q_stage, facility_id, resolver)
    stage_counts = q_stage.group_by(opp_stage_expr).all()

    # Tree-aware bucket key set (predefined + custom, funnel + standalone)
    _all_bucket_keys = (
        [s.key for s in ctx.funnel_stages_for("Opportunity")]
        + [s.key for s in ctx.non_funnel_stages_for("Opportunity")]
    )
    funnel_counts = {k: 0 for k in _all_bucket_keys}
    funnel_amounts = {k: 0.0 for k in _all_bucket_keys}
    total = 0
    raw_amount_total = 0.0
    for stage_val, cnt, amt in stage_counts:
        total += cnt
        amt_f = float(amt or 0)
        raw_amount_total += amt_f
        # Bucket by literal stage_key — supports custom branches.
        # Bucket "new" too: the tree subtree-sum at root reproduces the total
        # without needing post-loop seeding (see lead-side fix above).
        bucket_key = ctx.opp_value_to_stage_key.get(stage_val)
        if bucket_key:
            funnel_counts[bucket_key] = funnel_counts.get(bucket_key, 0) + cnt
            funnel_amounts[bucket_key] = funnel_amounts.get(bucket_key, 0.0) + amt_f
        else:
            funnel_counts["new"] = funnel_counts.get("new", 0) + cnt
            funnel_amounts["new"] = funnel_amounts.get("new", 0.0) + amt_f

    # Tree-aware cumulative roll-up
    funnel_counts, funnel_amounts = _apply_cumulative_funnel_tree_with_amounts(
        funnel_counts, funnel_amounts, ctx, "Opportunity"
    )
    unmapped_count = 0
    total_amount = raw_amount_total

    result = []
    for stage_def in ctx.funnel_stages_for("Opportunity"):
        result.append({
            "stage": stage_def.key,
            "label": stage_def.label,
            "color": stage_def.color,
            "count": funnel_counts.get(stage_def.key, 0),
            "amount": round(funnel_amounts.get(stage_def.key, 0.0), 2),
            "rate": _safe_div(funnel_counts.get(stage_def.key, 0) * 100, total),
            "is_funnel_stage": stage_def.is_funnel_stage,
            "parent_stage_key": stage_def.parent_stage_key,
            "is_predefined": stage_def.is_predefined,
        })
    for stage_def in ctx.non_funnel_stages_for("Opportunity"):
        result.append({
            "stage": stage_def.key,
            "label": stage_def.label,
            "color": stage_def.color,
            "count": funnel_counts.get(stage_def.key, 0),
            "amount": round(funnel_amounts.get(stage_def.key, 0.0), 2),
            "rate": _safe_div(funnel_counts.get(stage_def.key, 0) * 100, total),
            "is_funnel_stage": False,
            "parent_stage_key": None,
            "is_predefined": stage_def.is_predefined,
        })

    return result, total, total_amount, unmapped_count, ctx, funnel_counts


@router.get("/sf-opps/summary")
async def get_sf_opps_summary(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """SF Opportunities 5-stage funnel summary with amounts."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    funnel, total, total_amount, unmapped, ctx, funnel_counts = _get_opp_funnel_counts(
        db, org_id, start_dt, end_dt, facility_id=scope_facility_id, resolver=resolver
    )

    # Conversion metrics — admit-derived KPIs only emit when "admitted" is in
    # the org's predefined enabled funnel; otherwise leave None for the FE.
    funnel_map = {f["stage"]: f for f in funnel}
    admitted = funnel_map.get("admitted", {})
    _pred_keys = {s.key for s in ctx.funnel_stages_for("Opportunity") if s.is_predefined}
    win_rate = _safe_div((admitted.get("count", 0)) * 100, total) if "admitted" in _pred_keys else None
    avg_deal_size = _safe_div(total_amount, total)

    q_pipeline = db.query(
        func.coalesce(func.sum(OrganizationSalesforceOpportunity.amount), 0),
    ).filter(
        OrganizationSalesforceOpportunity.organization_id == org_id,
        OrganizationSalesforceOpportunity.created_date >= start_utc,
        OrganizationSalesforceOpportunity.created_date < end_utc,
        OrganizationSalesforceOpportunity.is_closed == False,  # noqa: E712
    )
    q_pipeline = derive_sf_opp_facility(q_pipeline, scope_facility_id, resolver)
    pipeline = q_pipeline.scalar()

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
        "stage_definitions": _stage_definitions_payload(ctx, "Opportunity"),
        "stage_to_stage_rates": _stage_to_stage_rates_payload(funnel_counts, ctx, "Opportunity"),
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
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Paginated SF opportunity list with optional filters."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    # ctx resolves the user-mapped fields for opp_stage / opp_lead_source.
    ctx = _OrgSFContext(db, org_id)
    opp_stage_expr = ctx.opp_stage_col()
    opp_lead_source_expr = ctx.opp_lead_source_col()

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
        OrganizationSalesforceOpportunity.created_date >= start_utc,
        OrganizationSalesforceOpportunity.created_date < end_utc,
    )
    q = derive_sf_opp_facility(q, scope_facility_id, resolver)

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
            q = q.filter(opp_lead_source_expr.in_(vals))
        else:
            q = q.filter(opp_lead_source_expr == source_group)

    if stage:
        # Tree-aware stage filter — collect raw SF picklist values whose
        # mapped stage_key is in the subtree of the picked stage. Uses the
        # field-aware column expression so custom-field-mapped opp_stage works.
        descendants = ctx.descendants_of(stage, "Opportunity")
        if descendants:
            vals = [sv for sv, sk in ctx.opp_value_to_stage_key.items() if sk in descendants]
            if vals:
                q = q.filter(opp_stage_expr.in_(vals))

    if owner:
        q = q.filter(or_(
            OrganizationSalesforceOpportunity.owner_name == owner,
            OrganizationSalesforceOpportunity.owner_id == owner,
        ))

    # Server-side sorting
    opp_owner_col = _owner_label(OrganizationSalesforceOpportunity)
    sort_col_map = {
        "created_date": OrganizationSalesforceOpportunity.created_date,
        "owner_name": opp_owner_col,
        "stage_name": opp_stage_expr,
        "lead_source": opp_lead_source_expr,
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

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "opportunities": [
            {
                "id": o.id,
                "salesforce_id": o.salesforce_id,
                "name": o.name,
                "stage_name": ctx.resolve_opp_stage(o),
                "funnel_stage": value_to_funnel.get(ctx.resolve_opp_stage(o)),
                "lead_source": ctx.resolve_opp_lead_source(o),
                "owner_name": o.owner_name or o.owner_id or "Unassigned",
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
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Opportunity source breakdown table: rows = source groups, cols = funnel stage counts + amounts."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    ctx = _OrgSFContext(db, org_id)
    opp_lead_source_expr = ctx.opp_lead_source_col()
    opp_stage_expr = ctx.opp_stage_col()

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

    q_opp_rows = (
        db.query(
            opp_lead_source_expr.label("lead_source"),
            opp_stage_expr.label("stage_name"),
            func.count(OrganizationSalesforceOpportunity.id).label("cnt"),
            func.coalesce(func.sum(OrganizationSalesforceOpportunity.amount), 0).label("amt"),
        )
        .filter(
            OrganizationSalesforceOpportunity.organization_id == org_id,
            OrganizationSalesforceOpportunity.created_date >= start_utc,
            OrganizationSalesforceOpportunity.created_date < end_utc,
        )
    )
    q_opp_rows = derive_sf_opp_facility(q_opp_rows, scope_facility_id, resolver)
    opp_rows = (
        q_opp_rows
        .group_by(
            opp_lead_source_expr,
            opp_stage_expr,
        )
        .all()
    )

    # Tree-aware bucket key set
    _all_bucket_keys = (
        [s.key for s in ctx.funnel_stages_for("Opportunity")]
        + [s.key for s in ctx.non_funnel_stages_for("Opportunity")]
    )

    breakdown = defaultdict(lambda: {"counts": {k: 0 for k in _all_bucket_keys}, "amounts": {k: 0.0 for k in _all_bucket_keys}})
    group_totals = defaultdict(lambda: {"count": 0, "amount": 0.0})
    for row in opp_rows:
        group = value_to_group.get(row.lead_source, "other")
        group_totals[group]["count"] += row.cnt
        group_totals[group]["amount"] += float(row.amt or 0)
        bucket_key = ctx.opp_value_to_stage_key.get(row.stage_name)
        if bucket_key and bucket_key != "new":
            breakdown[group]["counts"][bucket_key] = breakdown[group]["counts"].get(bucket_key, 0) + row.cnt
            breakdown[group]["amounts"][bucket_key] = breakdown[group]["amounts"].get(bucket_key, 0.0) + float(row.amt or 0)

    # Apply tree-aware cumulative funnel + auto "new" = total per group
    for group in list(breakdown.keys()):
        if "new" in breakdown[group]["counts"]:
            breakdown[group]["counts"]["new"] = group_totals[group]["count"]
            breakdown[group]["amounts"]["new"] = group_totals[group]["amount"]
        new_counts, new_amounts = _apply_cumulative_funnel_tree_with_amounts(
            breakdown[group]["counts"], breakdown[group]["amounts"], ctx, "Opportunity"
        )
        breakdown[group]["counts"] = new_counts
        breakdown[group]["amounts"] = new_amounts
    result = []
    for group_name, data in breakdown.items():
        total_count = group_totals[group_name]["count"]
        total_amount = group_totals[group_name]["amount"]
        result.append({
            "group_name": group_name,
            "group_label": group_labels.get(group_name, group_name.replace("_", " ").title()),
            "total_count": total_count,
            "total_amount": round(total_amount, 2),
            "stages": {k: {"count": data["counts"].get(k, 0), "amount": round(data["amounts"].get(k, 0.0), 2)} for k in _all_bucket_keys},
        })
    result.sort(key=lambda r: r["total_count"], reverse=True)

    return {
        "period": {"start": str(start), "end": str(end)},
        "breakdown": result,
        "stage_definitions": _stage_definitions_payload(ctx, "Opportunity"),
    }


@router.get("/sf-opps/filter-options")
async def get_sf_opps_filter_options(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Return available filter options for SF Opps tab."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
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

    # Org-aware funnel stages (predefined + custom)
    ctx_filter = _OrgSFContext(db, org_id)
    funnel_stages = [
        {"value": s.key, "label": s.label}
        for s in ctx_filter.funnel_stages_for("Opportunity")
        if s.key != "new"
    ]

    opp_owner_col = _owner_label(OrganizationSalesforceOpportunity)
    q_opp_owners = (
        db.query(opp_owner_col.label("owner_label"))
        .filter(
            OrganizationSalesforceOpportunity.organization_id == org_id,
            OrganizationSalesforceOpportunity.created_date >= start_utc,
            OrganizationSalesforceOpportunity.created_date < end_utc,
        )
    )
    q_opp_owners = derive_sf_opp_facility(q_opp_owners, scope_facility_id, resolver)
    owners = (
        q_opp_owners
        .distinct()
        .order_by(opp_owner_col)
        .all()
    )

    return {
        "source_groups": source_groups,
        "funnel_stages": funnel_stages,
        "owners": [o.owner_label for o in owners if o.owner_label and o.owner_label != "Unassigned"],
    }


@router.get("/sf-opps/trend")
async def get_sf_opps_trend(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    source_group: Optional[str] = Query(None),
    stage: Optional[str] = Query(None),
    owner: Optional[str] = Query(None),
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Daily opportunity creation trend with optional filters."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    ctx = _OrgSFContext(db, org_id)
    opp_lead_source_expr = ctx.opp_lead_source_col()
    opp_stage_expr = ctx.opp_stage_col()

    filters = [
        OrganizationSalesforceOpportunity.organization_id == org_id,
        OrganizationSalesforceOpportunity.created_date >= start_utc,
        OrganizationSalesforceOpportunity.created_date < end_utc,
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
            filters.append(opp_lead_source_expr.in_(vals))

    if stage:
        # Tree-aware stage subtree filter (custom-bucket aware)
        descendants = ctx.descendants_of(stage, "Opportunity")
        if descendants:
            vals = [sv for sv, sk in ctx.opp_value_to_stage_key.items() if sk in descendants]
            if vals:
                filters.append(opp_stage_expr.in_(vals))

    if owner:
        filters.append(or_(
            OrganizationSalesforceOpportunity.owner_name == owner,
            OrganizationSalesforceOpportunity.owner_id == owner,
        ))

    q_opp_trend = (
        db.query(
            cast(func.timezone(tz_name, OrganizationSalesforceOpportunity.created_date), Date).label("day"),
            func.count(OrganizationSalesforceOpportunity.id).label("count"),
            func.coalesce(func.sum(OrganizationSalesforceOpportunity.amount), 0).label("amount"),
        )
        .filter(*filters)
    )
    q_opp_trend = derive_sf_opp_facility(q_opp_trend, scope_facility_id, resolver)
    rows = (
        q_opp_trend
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
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Per-owner opportunity breakdown with funnel stage counts and amounts."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    ctx = _OrgSFContext(db, org_id)
    opp_lead_source_expr = ctx.opp_lead_source_col()
    opp_stage_expr = ctx.opp_stage_col()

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
        OrganizationSalesforceOpportunity.created_date >= start_utc,
        OrganizationSalesforceOpportunity.created_date < end_utc,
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
            filters.append(opp_lead_source_expr.in_(vals))

    if stage:
        # Tree-aware stage subtree filter (custom-bucket aware)
        descendants = ctx.descendants_of(stage, "Opportunity")
        if descendants:
            vals = [sv for sv, sk in ctx.opp_value_to_stage_key.items() if sk in descendants]
            if vals:
                filters.append(opp_stage_expr.in_(vals))

    opp_owner_col = _owner_label(OrganizationSalesforceOpportunity)
    q_opp_owner_rows = (
        db.query(
            opp_owner_col.label("owner_label"),
            opp_stage_expr.label("stage_name"),
            func.count(OrganizationSalesforceOpportunity.id).label("cnt"),
            func.coalesce(func.sum(OrganizationSalesforceOpportunity.amount), 0).label("amt"),
        )
        .filter(*filters)
    )
    q_opp_owner_rows = derive_sf_opp_facility(q_opp_owner_rows, scope_facility_id, resolver)
    rows = q_opp_owner_rows.group_by(opp_owner_col, opp_stage_expr).all()

    # Tree-aware bucket key set
    _all_bucket_keys = (
        [s.key for s in ctx.funnel_stages_for("Opportunity")]
        + [s.key for s in ctx.non_funnel_stages_for("Opportunity")]
    )
    owner_counts = defaultdict(lambda: {k: 0 for k in _all_bucket_keys})
    owner_amounts = defaultdict(lambda: {k: 0.0 for k in _all_bucket_keys})
    owner_totals = defaultdict(lambda: {"count": 0, "amount": 0.0})
    for row in rows:
        o = row.owner_label or "Unassigned"
        owner_totals[o]["count"] += row.cnt
        owner_totals[o]["amount"] += float(row.amt or 0)
        bucket_key = ctx.opp_value_to_stage_key.get(row.stage_name) or "new"
        owner_counts[o][bucket_key] = owner_counts[o].get(bucket_key, 0) + row.cnt
        owner_amounts[o][bucket_key] = owner_amounts[o].get(bucket_key, 0.0) + float(row.amt or 0)

    # Apply tree-aware cumulative funnel — no "new" seeding; row loop already
    # produced raw counts that subtree-sum correctly.
    for o in list(owner_counts.keys()):
        new_counts, new_amounts = _apply_cumulative_funnel_tree_with_amounts(
            owner_counts[o], owner_amounts[o], ctx, "Opportunity"
        )
        owner_counts[o] = new_counts
        owner_amounts[o] = new_amounts
    result = []
    for owner_name in owner_counts:
        result.append({
            "owner_name": owner_name,
            "total_count": owner_totals[owner_name]["count"],
            "total_amount": round(owner_totals[owner_name]["amount"], 2),
            "stages": {k: {"count": owner_counts[owner_name].get(k, 0), "amount": round(owner_amounts[owner_name].get(k, 0.0), 2)} for k in _all_bucket_keys},
        })
    result.sort(key=lambda r: r["total_count"], reverse=True)

    return {
        "period": {"start": str(start), "end": str(end)},
        "breakdown": result,
        "stage_definitions": _stage_definitions_payload(ctx, "Opportunity"),
    }


# ---------------------------------------------------------------------------
# Batch Endpoints — single-request tab data
# ---------------------------------------------------------------------------

@router.get("/sf-leads/batch")
async def get_sf_leads_batch(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    source_group: Optional[str] = Query(None, description="Source group view filter"),
    owner: Optional[str] = Query(None, description="Owner click-to-filter"),
    stage: Optional[str] = Query(None, description="Stage click-to-filter"),
    sort_by: Optional[str] = Query(None, description="Sort column for lead list"),
    sort_dir: Optional[str] = Query("desc", description="asc or desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Batch endpoint — returns all SF Leads tab data in a single request.

    Replaces 7 individual API calls with 1, reducing ~30 DB queries to ~10.
    """
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())
    now = datetime.now(timezone.utc)

    # Load all org mapping data once (5 queries: RLS + fields + stage maps + source maps + campaign maps)
    ctx = _OrgSFContext(db, org_id)
    lead_status_expr = ctx.lead_status_col()
    lead_source_expr = ctx.lead_source_col()

    # Batch-fetch spend for all campaign-mapped lead sources (at most 2 queries)
    spend_by_sv = _batch_spend_by_campaigns(db, org_id, ctx, start_dt, end_dt)

    # ── Base filters (applied to aggregation queries) ──
    base_filters = [
        OrganizationSalesforceLead.organization_id == org_id,
        OrganizationSalesforceLead.created_date >= start_utc,
        OrganizationSalesforceLead.created_date < end_utc,
    ]
    if source_group:
        if source_group == "other":
            # "Other" includes explicitly mapped-to-other values AND truly unmapped/NULL
            mapped_non_other = [sv for sv, gn in ctx.source_value_to_group.items() if gn != "other"]
            if mapped_non_other:
                base_filters.append(or_(
                    lead_source_expr.notin_(mapped_non_other),
                    lead_source_expr.is_(None),
                ))
        else:
            vals = ctx.get_source_values_for_group(source_group)
            if vals:
                base_filters.append(lead_source_expr.in_(vals))

    # ── Main aggregation query ──
    # GROUP BY lead_source, stage_status, owner_name, DATE(created_date)
    # This single query feeds: summary, source-breakdown, owner-breakdown, trend, source-performance
    owner_col = func.coalesce(OrganizationSalesforceLead.owner_name, literal_column("'Unassigned'"))
    q_agg = (
        db.query(
            lead_source_expr.label("lead_source"),
            lead_status_expr.label("stage_status"),
            owner_col.label("owner_label"),
            cast(func.timezone(tz_name, OrganizationSalesforceLead.created_date), Date).label("day"),
            func.count(OrganizationSalesforceLead.id).label("cnt"),
        )
        .filter(*base_filters)
    )
    q_agg = derive_sf_lead_facility(q_agg, scope_facility_id, resolver)
    agg_rows = (
        q_agg
        .group_by(
            lead_source_expr,
            lead_status_expr,
            owner_col,
            cast(func.timezone(tz_name, OrganizationSalesforceLead.created_date), Date),
        )
        .all()
    )

    # ── Derive all sections from aggregation rows ──

    # Tree-aware bucket key sets — replaces hardcoded SYNTH_FUNNEL_STAGES.
    _lead_funnel_keys = [s.key for s in ctx.funnel_stages_for("Lead")]
    _lead_standalone_keys = [s.key for s in ctx.non_funnel_stages_for("Lead")]
    _lead_all_bucket_keys = _lead_funnel_keys + _lead_standalone_keys

    # Overall funnel counts
    funnel = {k: 0 for k in _lead_all_bucket_keys}
    total = 0

    # Source breakdown: group → {stage → count}
    source_bd = defaultdict(lambda: {k: 0 for k in _lead_all_bucket_keys})
    source_totals = defaultdict(int)

    # Source-value drill-down: group → source_value → {stage → count}
    sv_bd = defaultdict(lambda: defaultdict(lambda: {k: 0 for k in _lead_all_bucket_keys}))
    sv_totals = defaultdict(lambda: defaultdict(int))

    # Owner breakdown: owner → {stage → count}
    owner_bd = defaultdict(lambda: {k: 0 for k in _lead_all_bucket_keys})
    owner_totals = defaultdict(int)

    # Trend: date → count
    daily_counts = defaultdict(int)

    # Source performance: group → {total, admitted}
    source_perf = defaultdict(lambda: {"total": 0, "admitted": 0})

    # Stage analysis: stage → {sources: counter}
    stage_sources = defaultdict(lambda: defaultdict(int))

    # Custom-bucket totals (anything mapped to a stage_key the user
    # defined in the wizard but that isn't one of the predefined 5).
    custom_bucket_counts: dict = defaultdict(int)

    for row in agg_rows:
        total += row.cnt
        group = ctx.source_value_to_group.get(row.lead_source, "other")
        funnel_stage = ctx.lead_value_to_funnel.get(row.stage_status)
        # Literal mapped key (predefined or custom). Used as the bucketing
        # key throughout this loop so custom branches (e.g. Referred Out)
        # contribute to their own subtree, not get bubbled up to the
        # nearest predefined ancestor. Bucket "new" too — see comment in
        # the /sf-leads/summary endpoint above for why post-loop seeding
        # "new" = total double-counts under tree subtree-sum.
        raw_stage_key = ctx.lead_value_to_stage_key.get(row.stage_status) or "new"

        # Summary funnel — bucket by literal stage_key
        funnel[raw_stage_key] = funnel.get(raw_stage_key, 0) + row.cnt
        # Custom buckets (referred_out, not_viable, etc. on the Lead side)
        if raw_stage_key not in STAGE_TO_FUNNEL:
            custom_bucket_counts[raw_stage_key] += row.cnt

        # Source breakdown
        source_totals[group] += row.cnt
        source_bd[group][raw_stage_key] = source_bd[group].get(raw_stage_key, 0) + row.cnt

        # Source-value drill-down (individual lead_source within group)
        sv_key = row.lead_source or "(not set)"
        sv_totals[group][sv_key] += row.cnt
        sv_bd[group][sv_key][raw_stage_key] = sv_bd[group][sv_key].get(raw_stage_key, 0) + row.cnt

        # Owner breakdown
        owner_totals[row.owner_label] += row.cnt
        owner_bd[row.owner_label][raw_stage_key] = owner_bd[row.owner_label].get(raw_stage_key, 0) + row.cnt

        # Daily trend
        daily_counts[str(row.day)] += row.cnt

        # Source performance (track admits)
        source_perf[group]["total"] += row.cnt
        if funnel_stage == "admitted":
            source_perf[group]["admitted"] += row.cnt

        # Stage → source tracking
        if funnel_stage and funnel_stage != "new":
            source_label = ctx.source_group_labels.get(group, group.replace("_", " ").title())
            stage_sources[funnel_stage][source_label] += row.cnt

    # Apply tree-aware cumulative funnel to overall. The row loop has already
    # bucketed every lead into its literal stage_key (with unmapped → "new"),
    # so subtree-sum at root reproduces `total` without double-counting.
    funnel = _apply_cumulative_funnel_tree(funnel, ctx, "Lead")

    # ── Status breakdown per funnel stage ──
    # Shows the distribution of mapped lead_status values within each cumulative
    # stage bucket. lead_status_expr resolves to the org's user-mapped status
    # field (standard or JSONB key), so both the funnel mapping and the human
    # label come from the same source value.
    q_status_bd = (
        db.query(
            lead_status_expr.label("stage_status"),
            func.count(OrganizationSalesforceLead.id).label("cnt"),
        )
        .filter(*base_filters)
    )
    q_status_bd = derive_sf_lead_facility(q_status_bd, scope_facility_id, resolver)
    status_bd_rows = (
        q_status_bd
        .group_by(
            lead_status_expr,
        )
        .all()
    )
    # Group statuses by the BUCKET the user mapped them to (literal stage_key).
    # The drawer iterates these so a status under the user-defined "Referred
    # Out" bucket is shown there, not under "Pending VOB" just because that's
    # where it bubbles up to in the cumulative funnel cascade.
    status_by_bucket = defaultdict(lambda: defaultdict(int))
    for row in status_bd_rows:
        bucket_key = ctx.lead_value_to_stage_key.get(row.stage_status)
        label = row.stage_status or "Unknown"
        if bucket_key:
            status_by_bucket[bucket_key][label] += row.cnt
        else:
            status_by_bucket["_unmapped"][label] += row.cnt

    # Lead-side pipeline tree (parent_stage_key) used for cumulative drawer
    # contents on funnel-stage clicks.
    _lead_stage_by_key = {s.key: s for s in ctx.lead_pipeline_stages}
    _lead_children_of: Dict[str, List[str]] = defaultdict(list)
    for s in ctx.lead_pipeline_stages:
        if s.is_funnel_stage and s.parent_stage_key:
            _lead_children_of[s.parent_stage_key].append(s.key)

    def _lead_subtree_keys(root_key: str) -> List[str]:
        result = [root_key]
        stack = list(_lead_children_of.get(root_key, []))
        while stack:
            k = stack.pop()
            if k in result:
                continue
            result.append(k)
            stack.extend(_lead_children_of.get(k, []))
        return result

    def _build_status_breakdown(stage_key: str) -> list:
        """Return the status_breakdown for a Lead-side bucket card.

        Mirrors the Opp-side: includes the bucket's own statuses + every
        descendant in the funnel tree (cumulative). Each entry is tagged
        with the bucket label the value is mapped to so the drawer can
        group/render statuses under the user-defined bucket name.
        """
        stage_def = _lead_stage_by_key.get(stage_key)
        if stage_def and stage_def.is_funnel_stage:
            keys = _lead_subtree_keys(stage_key)
        else:
            keys = [stage_key]

        merged = defaultdict(lambda: {"count": 0, "bucket_key": None, "bucket_label": None})
        for k in keys:
            bucket_def = _lead_stage_by_key.get(k)
            bucket_label = bucket_def.label if bucket_def else k
            for status_val, cnt in status_by_bucket.get(k, {}).items():
                key = (status_val, k)
                merged[key]["count"] += cnt
                merged[key]["bucket_key"] = k
                merged[key]["bucket_label"] = bucket_label

        if stage_key == "new":
            for status_val, cnt in status_by_bucket.get("_unmapped", {}).items():
                key = (status_val, "_unmapped")
                merged[key]["count"] += cnt
                merged[key]["bucket_key"] = "_unmapped"
                merged[key]["bucket_label"] = "Unmapped"

        def _bucket_order(k: str) -> int:
            d = _lead_stage_by_key.get(k)
            return d.display_order if d else 999

        return [
            {
                "status": k[0],
                "count": v["count"],
                "bucket_key": v["bucket_key"],
                "bucket_label": v["bucket_label"],
                # Backward-compat funnel_stage field for legacy clients.
                "funnel_stage": (
                    v["bucket_key"]
                    if v["bucket_key"] in STAGE_TO_FUNNEL
                    else ctx.lead_value_to_funnel.get(k[0])
                ),
            }
            for k, v in sorted(
                merged.items(),
                key=lambda x: (_bucket_order(x[1]["bucket_key"] or ""), -x[1]["count"]),
            )
        ]

    # Build funnel result in the org's chosen display_order so custom
    # branches slot in next to their tree siblings rather than getting
    # tacked onto the end. Predefined buckets use the cumulative funnel
    # values; custom buckets use the per-stage_key totals.
    funnel_result = []
    for stage_def in ctx.lead_pipeline_stages:
        if not stage_def.is_enabled:
            continue
        if stage_def.is_predefined:
            cnt = funnel.get(stage_def.key, 0)
            funnel_result.append({
                "stage": stage_def.key,
                "label": stage_def.label,
                "color": stage_def.color,
                "count": cnt,
                "rate": _safe_div(cnt * 100, total),
                "is_funnel_stage": stage_def.is_funnel_stage,
                "parent_stage_key": stage_def.parent_stage_key,
                "is_predefined": True,
                "status_breakdown": _build_status_breakdown(stage_def.key),
            })
        else:
            cnt = custom_bucket_counts.get(stage_def.key, 0)
            funnel_result.append({
                "stage": stage_def.key,
                "label": stage_def.label,
                "color": stage_def.color,
                "count": cnt,
                "rate": _safe_div(cnt * 100, total),
                "is_funnel_stage": stage_def.is_funnel_stage,
                "parent_stage_key": stage_def.parent_stage_key,
                "is_predefined": False,
                "status_breakdown": _build_status_breakdown(stage_def.key),
            })

    # Conversion metrics — predefined-key tiles only emit when the org has
    # those stages enabled. None signals "hide tile" to the frontend.
    _lead_pred_keys = {s.key for s in ctx.funnel_stages_for("Lead") if s.is_predefined}
    vob_rate = _safe_div(funnel.get("pending_vob", 0) * 100, total) if "pending_vob" in _lead_pred_keys else None
    viable_rate = _safe_div(funnel.get("viable_vob", 0) * 100, total) if "viable_vob" in _lead_pred_keys else None
    admit_rate = _safe_div(funnel.get("admitted", 0) * 100, total) if "admitted" in _lead_pred_keys else None

    # Source breakdown with tree-aware cumulative funnel
    # Iterate over source_totals so groups with no funnel-stage progression still appear
    source_breakdown_result = []
    for gn, total_cnt in source_totals.items():
        stages = dict(source_bd.get(gn, {k: 0 for k in _lead_all_bucket_keys}))
        # Don't seed "new" here — the row loop already bucketed every lead
        # in this source into its literal stage_key (unmapped → "new").
        stages = _apply_cumulative_funnel_tree(stages, ctx, "Lead")
        # Per-source-value drill-down within this group
        source_values_list = []
        group_spend = 0.0
        group_clicks = 0
        group_impressions = 0
        for sv, sv_total in sv_totals.get(gn, {}).items():
            sv_stages = dict(sv_bd.get(gn, {}).get(sv, {k: 0 for k in _lead_all_bucket_keys}))
            sv_stages = _apply_cumulative_funnel_tree(sv_stages, ctx, "Lead")
            sv_row = {"source_value": sv, "total": sv_total, **sv_stages,
                      "campaigns": ctx.source_value_to_campaigns.get(sv, [])}
            sv_spend_data = spend_by_sv.get(sv, {})
            if sv_spend_data:
                _enrich_with_spend(sv_row, sv_spend_data, sv_total, sv_stages.get("admitted", 0))
                group_spend += sv_spend_data.get("spend", 0.0)
                group_clicks += sv_spend_data.get("clicks", 0)
                group_impressions += sv_spend_data.get("impressions", 0)
            source_values_list.append(sv_row)
        source_values_list.sort(key=lambda r: r["total"], reverse=True)
        group_row = {
            "group_name": gn,
            "group_label": ctx.source_group_labels.get(gn, gn.replace("_", " ").title()),
            "total": total_cnt,
            "source_values": source_values_list,
            **stages,
        }
        if group_spend > 0:
            group_row["spend"] = round(group_spend, 2)
            group_row["clicks"] = group_clicks
            group_row["impressions"] = group_impressions
            group_row["cpl"] = round(group_spend / total_cnt, 2) if total_cnt > 0 else None
            group_row["cpa"] = round(group_spend / stages.get("admitted", 0), 2) if stages.get("admitted", 0) > 0 else None
        source_breakdown_result.append(group_row)
    source_breakdown_result.sort(key=lambda r: r["total"], reverse=True)

    # Owner performance with cumulative funnel + admit rate + stale count
    # Stale leads query (separate — needs last_activity_date)
    q_stale_by_owner = (
        db.query(
            owner_col.label("owner_label"),
            func.count(OrganizationSalesforceLead.id).label("stale"),
        )
        .filter(
            *base_filters,
            or_(
                func.coalesce(OrganizationSalesforceLead.last_activity_date, OrganizationSalesforceLead.last_modified_date) < (now - timedelta(days=14)),
                func.coalesce(OrganizationSalesforceLead.last_activity_date, OrganizationSalesforceLead.last_modified_date).is_(None),
            ),
        )
    )
    q_stale_by_owner = derive_sf_lead_facility(q_stale_by_owner, scope_facility_id, resolver)
    stale_by_owner_q = q_stale_by_owner.group_by(owner_col).all()
    stale_by_owner = {r.owner_label: r.stale for r in stale_by_owner_q}

    owner_perf_result = []
    for oname, o_total in owner_totals.items():
        stages = dict(owner_bd.get(oname, {k: 0 for k in _lead_all_bucket_keys}))
        # Don't seed "new" — row loop already bucketed correctly.
        stages = _apply_cumulative_funnel_tree(stages, ctx, "Lead")
        o_admitted = stages.get("admitted", 0)
        owner_perf_result.append({
            "owner_name": oname,
            "total": o_total,
            "admit_rate": _safe_div(o_admitted * 100, o_total),
            "stale_leads": stale_by_owner.get(oname, 0),
            **stages,
        })
    owner_perf_result.sort(key=lambda r: r["total"], reverse=True)

    # Source performance
    source_perf_result = []
    for gn, sp in source_perf.items():
        source_perf_result.append({
            "group_name": gn,
            "group_label": ctx.source_group_labels.get(gn, gn.replace("_", " ").title()),
            "total": sp["total"],
            "admitted": sp["admitted"],
            "admit_rate": _safe_div(sp["admitted"] * 100, sp["total"]),
        })
    source_perf_result.sort(key=lambda r: r["total"], reverse=True)

    # Stage analysis with stale counts and top sources
    stage_analysis_result = []
    # Stale by stage query
    q_stale_by_stage = (
        db.query(
            lead_status_expr.label("stage_status"),
            func.count(OrganizationSalesforceLead.id).label("stale"),
        )
        .filter(
            *base_filters,
            or_(
                func.coalesce(OrganizationSalesforceLead.last_activity_date, OrganizationSalesforceLead.last_modified_date) < (now - timedelta(days=14)),
                func.coalesce(OrganizationSalesforceLead.last_activity_date, OrganizationSalesforceLead.last_modified_date).is_(None),
            ),
        )
    )
    q_stale_by_stage = derive_sf_lead_facility(q_stale_by_stage, scope_facility_id, resolver)
    stale_by_stage_q = q_stale_by_stage.group_by(lead_status_expr).all()
    stale_by_stage_raw = {r.stage_status: r.stale for r in stale_by_stage_q}
    stale_by_funnel = defaultdict(int)
    for sv, cnt in stale_by_stage_raw.items():
        fs = ctx.lead_value_to_funnel.get(sv)
        if fs:
            stale_by_funnel[fs] += cnt

    for stage_def in ctx.funnel_stages_for("Lead"):
        top = sorted(stage_sources.get(stage_def.key, {}).items(), key=lambda x: x[1], reverse=True)[:3]
        stage_analysis_result.append({
            "stage": stage_def.key,
            "label": stage_def.label,
            "color": stage_def.color,
            "count": funnel.get(stage_def.key, 0),
            "rate": _safe_div(funnel.get(stage_def.key, 0) * 100, total),
            "stale_count": stale_by_funnel.get(stage_def.key, 0),
            "top_sources": [{"source": s, "count": c} for s, c in top],
            "is_funnel_stage": stage_def.is_funnel_stage,
            "parent_stage_key": stage_def.parent_stage_key,
            "is_predefined": stage_def.is_predefined,
        })

    # Daily trend (sorted)
    trend_daily = [{"date": d, "count": c} for d, c in sorted(daily_counts.items())]

    # ── Activity Staleness ──
    q_staleness = (
        db.query(
            case(
                (func.coalesce(OrganizationSalesforceLead.last_activity_date, OrganizationSalesforceLead.last_modified_date).is_(None), literal_column("'no_activity'")),
                (func.coalesce(OrganizationSalesforceLead.last_activity_date, OrganizationSalesforceLead.last_modified_date) >= (now - timedelta(days=7)), literal_column("'active'")),
                (func.coalesce(OrganizationSalesforceLead.last_activity_date, OrganizationSalesforceLead.last_modified_date) >= (now - timedelta(days=14)), literal_column("'aging'")),
                (func.coalesce(OrganizationSalesforceLead.last_activity_date, OrganizationSalesforceLead.last_modified_date) >= (now - timedelta(days=30)), literal_column("'stale'")),
                else_=literal_column("'dead'"),
            ).label("bucket"),
            func.count(OrganizationSalesforceLead.id).label("cnt"),
        )
        .filter(*base_filters)
    )
    q_staleness = derive_sf_lead_facility(q_staleness, scope_facility_id, resolver)
    staleness_q = q_staleness.group_by("bucket").all()
    staleness = {"active": 0, "aging": 0, "stale": 0, "dead": 0, "no_activity": 0}
    for r in staleness_q:
        staleness[r.bucket] = r.cnt

    # ── Referred Out count (standalone stat, not part of funnel) ──
    q_referred_out = (
        db.query(func.count(OrganizationSalesforceLead.id))
        .filter(*base_filters, func.lower(lead_status_expr) == "referred out")
    )
    q_referred_out = derive_sf_lead_facility(q_referred_out, scope_facility_id, resolver)
    referred_out_count = q_referred_out.scalar() or 0

    # ── Status Distribution (for donut chart) ──
    q_status_dist = (
        db.query(
            func.coalesce(lead_status_expr, literal_column("'Unknown'")).label("status"),
            func.count(OrganizationSalesforceLead.id).label("cnt"),
        )
        .filter(*base_filters)
    )
    q_status_dist = derive_sf_lead_facility(q_status_dist, scope_facility_id, resolver)
    status_dist_rows = (
        q_status_dist
        .group_by("status")
        .order_by(func.count(OrganizationSalesforceLead.id).desc())
        .all()
    )
    status_distribution = [{"status": r.status, "count": r.cnt} for r in status_dist_rows]

    # ── State Breakdown (top 15 states) ──
    # `state` is encrypted at rest (CPTS writes via EncryptedString and Fernet
    # is non-deterministic — every row encrypts to a unique ciphertext), so SQL
    # GROUP BY would produce one bucket per row. Fetch via the ORM (which
    # decrypts through the TypeDecorator) and aggregate in Python.
    q_state = (
        db.query(OrganizationSalesforceLead.state)
        .filter(*base_filters)
    )
    q_state = derive_sf_lead_facility(q_state, scope_facility_id, resolver)
    state_values = q_state.all()
    state_counter: Counter = Counter()
    for row in state_values:
        s = (row[0] or "").strip() or "Unknown"
        state_counter[s] += 1
    state_breakdown = [
        {"state": s, "count": c} for s, c in state_counter.most_common(15)
    ]

    # ── Lead-to-Opportunity Conversion ──
    q_converted = (
        db.query(func.count(OrganizationSalesforceLead.id))
        .filter(*base_filters, OrganizationSalesforceLead.is_converted == True)  # noqa: E712
    )
    q_converted = derive_sf_lead_facility(q_converted, scope_facility_id, resolver)
    converted_count = q_converted.scalar() or 0

    # Conversion by source group
    q_conv_by_source = (
        db.query(
            lead_source_expr.label("lead_source"),
            func.count(OrganizationSalesforceLead.id).label("converted"),
        )
        .filter(*base_filters, OrganizationSalesforceLead.is_converted == True)  # noqa: E712
    )
    q_conv_by_source = derive_sf_lead_facility(q_conv_by_source, scope_facility_id, resolver)
    conv_by_source_rows = q_conv_by_source.group_by(lead_source_expr).all()
    conv_by_source = defaultdict(int)
    for r in conv_by_source_rows:
        group = ctx.source_value_to_group.get(r.lead_source, "other")
        conv_by_source[group] += r.converted

    conversion_by_source = [
        {
            "group_name": gn,
            "group_label": ctx.source_group_labels.get(gn, gn.replace("_", " ").title()),
            "total": source_totals[gn],
            "converted": conv_by_source.get(gn, 0),
            "conversion_rate": _safe_div(conv_by_source.get(gn, 0) * 100, source_totals[gn]),
        }
        for gn in source_totals
    ]
    conversion_by_source.sort(key=lambda r: r["converted"], reverse=True)

    # Conversion by owner
    q_conv_by_owner = (
        db.query(
            owner_col.label("owner_label"),
            func.count(OrganizationSalesforceLead.id).label("converted"),
        )
        .filter(*base_filters, OrganizationSalesforceLead.is_converted == True)  # noqa: E712
    )
    q_conv_by_owner = derive_sf_lead_facility(q_conv_by_owner, scope_facility_id, resolver)
    conv_by_owner_rows = q_conv_by_owner.group_by(owner_col).all()
    conv_by_owner = {r.owner_label: r.converted for r in conv_by_owner_rows}
    conversion_by_owner = [
        {
            "owner_name": o,
            "total": owner_totals[o],
            "converted": conv_by_owner.get(o, 0),
            "conversion_rate": _safe_div(conv_by_owner.get(o, 0) * 100, owner_totals[o]),
        }
        for o in owner_totals
    ]
    conversion_by_owner.sort(key=lambda r: r["converted"], reverse=True)

    # Conversion by funnel stage
    q_conv_by_stage = (
        db.query(
            lead_status_expr.label("stage_status"),
            func.count(OrganizationSalesforceLead.id).label("converted"),
        )
        .filter(*base_filters, OrganizationSalesforceLead.is_converted == True)  # noqa: E712
    )
    q_conv_by_stage = derive_sf_lead_facility(q_conv_by_stage, scope_facility_id, resolver)
    conv_by_stage_rows = q_conv_by_stage.group_by(lead_status_expr).all()
    conv_by_funnel = defaultdict(int)
    for r in conv_by_stage_rows:
        fs = ctx.lead_value_to_funnel.get(r.stage_status)
        conv_by_funnel[fs or "unmapped"] += r.converted

    # Avg days to convert
    q_avg_days = (
        db.query(
            func.avg(
                func.extract("epoch", OrganizationSalesforceLead.converted_date - OrganizationSalesforceLead.created_date) / 86400
            )
        )
        .filter(
            *base_filters,
            OrganizationSalesforceLead.is_converted == True,  # noqa: E712
            OrganizationSalesforceLead.converted_date.isnot(None),
            OrganizationSalesforceLead.created_date.isnot(None),
        )
    )
    q_avg_days = derive_sf_lead_facility(q_avg_days, scope_facility_id, resolver)
    avg_days_to_convert = q_avg_days.scalar()

    conversion = {
        "converted_count": converted_count,
        "total": total,
        "conversion_rate": _safe_div(converted_count * 100, total),
        "avg_days_to_convert": round(float(avg_days_to_convert), 1) if avg_days_to_convert else None,
        "by_source": conversion_by_source,
        "by_owner": conversion_by_owner[:10],
        "by_funnel_stage": {k: v for k, v in conv_by_funnel.items()},
    }

    # ── UTM Attribution (top 10, conditional) ──
    q_utm = (
        db.query(
            OrganizationSalesforceLead.utm_source,
            func.count(OrganizationSalesforceLead.id).label("cnt"),
        )
        .filter(
            *base_filters,
            OrganizationSalesforceLead.utm_source.isnot(None),
            OrganizationSalesforceLead.utm_source != "",
        )
    )
    q_utm = derive_sf_lead_facility(q_utm, scope_facility_id, resolver)
    utm_rows = (
        q_utm
        .group_by(OrganizationSalesforceLead.utm_source)
        .order_by(func.count(OrganizationSalesforceLead.id).desc())
        .limit(10)
        .all()
    )
    utm_breakdown = []
    if utm_rows:
        # Get admit counts per utm_source
        q_utm_admit = (
            db.query(
                OrganizationSalesforceLead.utm_source,
                func.count(OrganizationSalesforceLead.id).label("admitted"),
            )
            .filter(
                *base_filters,
                OrganizationSalesforceLead.utm_source.isnot(None),
                OrganizationSalesforceLead.utm_source != "",
                lead_status_expr.in_(
                    [sv for sv, f in ctx.lead_value_to_funnel.items() if f == "admitted"]
                ),
            )
        )
        q_utm_admit = derive_sf_lead_facility(q_utm_admit, scope_facility_id, resolver)
        utm_admit_rows = q_utm_admit.group_by(OrganizationSalesforceLead.utm_source).all()
        utm_admits = {r.utm_source: r.admitted for r in utm_admit_rows}
        for r in utm_rows:
            admitted = utm_admits.get(r.utm_source, 0)
            utm_breakdown.append({
                "utm_source": r.utm_source,
                "count": r.cnt,
                "admitted": admitted,
                "admit_rate": _safe_div(admitted * 100, r.cnt),
            })

    # ── Conversion Velocity (avg days between stages) ──
    # Approximate by avg days_since_created for leads at each funnel stage
    q_velocity = (
        db.query(
            lead_status_expr.label("stage_status"),
            func.avg(func.extract("epoch", OrganizationSalesforceLead.last_modified_date - OrganizationSalesforceLead.created_date) / 86400).label("avg_days"),
        )
        .filter(
            *base_filters,
            OrganizationSalesforceLead.last_modified_date.isnot(None),
            OrganizationSalesforceLead.created_date.isnot(None),
        )
    )
    q_velocity = derive_sf_lead_facility(q_velocity, scope_facility_id, resolver)
    velocity_rows = q_velocity.group_by(lead_status_expr).all()
    stage_avg_days = defaultdict(list)
    for r in velocity_rows:
        fs = ctx.lead_value_to_funnel.get(r.stage_status)
        if fs and r.avg_days is not None:
            stage_avg_days[fs].append(float(r.avg_days))

    velocity = {}
    for fs in ["pending_vob", "viable_vob", "pitched", "admitted"]:
        vals = stage_avg_days.get(fs, [])
        velocity[fs] = round(sum(vals) / len(vals), 1) if vals else None

    # ── Paginated lead list ──
    list_filters = list(base_filters)
    stage_clause = ctx.lead_stage_filter(stage)
    if stage_clause is not None:
        list_filters.append(stage_clause)
    if owner:
        list_filters.append(or_(
            OrganizationSalesforceLead.owner_name == owner,
            OrganizationSalesforceLead.owner_id == owner,
        ))

    list_q = db.query(OrganizationSalesforceLead).filter(*list_filters)
    list_q = derive_sf_lead_facility(list_q, scope_facility_id, resolver)

    owner_sort_col = _owner_label(OrganizationSalesforceLead)
    sort_col_map = {
        "created_date": OrganizationSalesforceLead.created_date,
        "owner_name": owner_sort_col,
        "stage_status": lead_status_expr,
        "lead_source": lead_source_expr,
    }
    sort_column = sort_col_map.get(sort_by, OrganizationSalesforceLead.created_date)
    order = sort_column.asc() if sort_dir == "asc" else sort_column.desc()

    list_total = list_q.count()
    leads = list_q.order_by(order).offset((page - 1) * page_size).limit(page_size).all()

    leads_result = {
        "total": list_total,
        "page": page,
        "page_size": page_size,
        "leads": [
            {
                "id": l.id,
                "salesforce_id": l.salesforce_id,
                "name": f"{l.first_name or ''} {l.last_name or ''}".strip() or None,
                "stage_status": ctx.resolve_lead_status(l),
                "funnel_stage": ctx.lead_value_to_funnel.get(ctx.resolve_lead_status(l)),
                "lead_source": ctx.resolve_lead_source(l),
                "owner_name": l.owner_name or l.owner_id or "Unassigned",
                "company": l.company,
                "created_date": str(l.created_date) if l.created_date else None,
                "days_since_created": (now - l.created_date).days if l.created_date else None,
                "gclid": l.gclid,
                "fbclid": l.fbclid,
            }
            for l in leads
        ],
    }

    return {
        "period": {"start": str(start), "end": str(end)},
        "summary": {
            "total_leads": total,
            "funnel": funnel_result,
            "conversion_metrics": {
                "vob_rate": vob_rate,
                "viable_rate": viable_rate,
                "admit_rate": admit_rate,
            },
        },
        "filter_options": {"source_groups": ctx.source_groups},
        "trend": {"daily": trend_daily},
        "source_breakdown": source_breakdown_result,
        "owner_performance": owner_perf_result,
        "source_performance": source_perf_result,
        "stage_analysis": stage_analysis_result,
        "staleness": staleness,
        "conversion": conversion,
        "utm_breakdown": utm_breakdown,
        "velocity": velocity,
        "referred_out_count": referred_out_count,
        "status_distribution": status_distribution,
        "state_breakdown": state_breakdown,
        "leads": leads_result,
        "stage_definitions": _stage_definitions_payload(ctx, "Lead"),
        "stage_to_stage_rates": _stage_to_stage_rates_payload(funnel, ctx, "Lead"),
    }


@router.get("/sf-opps/batch")
async def get_sf_opps_batch(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    source_group: Optional[str] = Query(None, description="Source group view filter"),
    owner: Optional[str] = Query(None, description="Owner click-to-filter"),
    stage: Optional[str] = Query(None, description="Stage click-to-filter"),
    sort_by: Optional[str] = Query(None, description="Sort column for opp list"),
    sort_dir: Optional[str] = Query("desc", description="asc or desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Batch endpoint — returns all SF Opportunities tab data in a single request."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())
    now = datetime.now(timezone.utc)

    ctx = _OrgSFContext(db, org_id)
    opp_lead_source_expr = ctx.opp_lead_source_col()
    opp_stage_expr = ctx.opp_stage_col()
    spend_by_sv = _batch_spend_by_campaigns(db, org_id, ctx, start_dt, end_dt)

    # ── Base filters ──
    base_filters = [
        OrganizationSalesforceOpportunity.organization_id == org_id,
        OrganizationSalesforceOpportunity.created_date >= start_utc,
        OrganizationSalesforceOpportunity.created_date < end_utc,
    ]
    if source_group:
        if source_group == "other":
            mapped_non_other = [sv for sv, gn in ctx.source_value_to_group.items() if gn != "other"]
            if mapped_non_other:
                base_filters.append(or_(
                    opp_lead_source_expr.notin_(mapped_non_other),
                    opp_lead_source_expr.is_(None),
                ))
        else:
            vals = ctx.get_source_values_for_group(source_group)
            if vals:
                base_filters.append(opp_lead_source_expr.in_(vals))

    # ── Main aggregation query ──
    opp_owner_col = func.coalesce(OrganizationSalesforceOpportunity.owner_name, literal_column("'Unassigned'"))
    q_opp_agg = (
        db.query(
            opp_lead_source_expr.label("lead_source"),
            opp_stage_expr.label("stage_name"),
            opp_owner_col.label("owner_label"),
            cast(func.timezone(tz_name, OrganizationSalesforceOpportunity.created_date), Date).label("day"),
            func.count(OrganizationSalesforceOpportunity.id).label("cnt"),
            func.coalesce(func.sum(OrganizationSalesforceOpportunity.amount), 0).label("amt"),
        )
        .filter(*base_filters)
    )
    q_opp_agg = derive_sf_opp_facility(q_opp_agg, scope_facility_id, resolver)
    agg_rows = (
        q_opp_agg
        .group_by(
            opp_lead_source_expr,
            opp_stage_expr,
            opp_owner_col,
            cast(func.timezone(tz_name, OrganizationSalesforceOpportunity.created_date), Date),
        )
        .all()
    )

    # ── Derive sections ──
    # Tree-aware bucket key sets — replaces hardcoded SYNTH_FUNNEL_STAGES.
    _opp_funnel_keys = [s.key for s in ctx.funnel_stages_for("Opportunity")]
    _opp_standalone_keys = [s.key for s in ctx.non_funnel_stages_for("Opportunity")]
    _opp_all_bucket_keys = _opp_funnel_keys + _opp_standalone_keys

    funnel_counts = {k: 0 for k in _opp_all_bucket_keys}
    funnel_amounts = {k: 0.0 for k in _opp_all_bucket_keys}
    total = 0
    total_amount = 0.0

    source_bd_c = defaultdict(lambda: {k: 0 for k in _opp_all_bucket_keys})
    source_bd_a = defaultdict(lambda: {k: 0.0 for k in _opp_all_bucket_keys})
    source_totals = defaultdict(lambda: {"count": 0, "amount": 0.0})

    # Source-value drill-down: group → source_value → {stage → count/amount}
    sv_bd_c = defaultdict(lambda: defaultdict(lambda: {k: 0 for k in _opp_all_bucket_keys}))
    sv_bd_a = defaultdict(lambda: defaultdict(lambda: {k: 0.0 for k in _opp_all_bucket_keys}))
    sv_totals_opp = defaultdict(lambda: defaultdict(lambda: {"count": 0, "amount": 0.0}))

    owner_bd_c = defaultdict(lambda: {k: 0 for k in _opp_all_bucket_keys})
    owner_bd_a = defaultdict(lambda: {k: 0.0 for k in _opp_all_bucket_keys})
    owner_totals = defaultdict(lambda: {"count": 0, "amount": 0.0})

    daily = defaultdict(lambda: {"count": 0, "amount": 0.0})

    source_perf = defaultdict(lambda: {"total": 0, "admitted": 0, "amount": 0.0})

    stage_sources = defaultdict(lambda: defaultdict(int))

    # Custom-bucket accumulators (anything mapped to a stage_key that
    # isn't one of the 5 predefined funnel stages — e.g. "referred_out",
    # "not_viable"). The user defined these in the SF mapping wizard via
    # organization_pipeline_stages; they should render as their own cards
    # alongside the predefined funnel cards.
    custom_bucket_counts: dict = defaultdict(int)
    custom_bucket_amounts: dict = defaultdict(float)

    for row in agg_rows:
        total += row.cnt
        amt = float(row.amt or 0)
        total_amount += amt
        group = ctx.source_value_to_group.get(row.lead_source, "other")
        fs = ctx.opp_value_to_funnel.get(row.stage_name)
        # Stage key the user actually mapped this value to. May be a
        # predefined key (e.g. "pending_vob") or a custom one (e.g.
        # "referred_out"). Unmapped → "new" so the row count rolls up via
        # the tree subtree-sum. (See lead-batch fix above for rationale.)
        raw_stage_key = ctx.opp_value_to_stage_key.get(row.stage_name) or "new"

        # Bucket by literal stage_key (tree-aware) so custom branches
        # contribute to their own subtree, not the bubble-up funnel target.
        funnel_counts[raw_stage_key] = funnel_counts.get(raw_stage_key, 0) + row.cnt
        funnel_amounts[raw_stage_key] = funnel_amounts.get(raw_stage_key, 0.0) + amt
        # Custom funnel/standalone bucket totals (kept for back-compat with
        # downstream code that reads these dicts directly)
        if raw_stage_key not in STAGE_TO_FUNNEL:
            custom_bucket_counts[raw_stage_key] += row.cnt
            custom_bucket_amounts[raw_stage_key] += amt

        source_totals[group]["count"] += row.cnt
        source_totals[group]["amount"] += amt
        source_bd_c[group][raw_stage_key] = source_bd_c[group].get(raw_stage_key, 0) + row.cnt
        source_bd_a[group][raw_stage_key] = source_bd_a[group].get(raw_stage_key, 0.0) + amt

        # Source-value drill-down (individual lead_source within group)
        sv_key = row.lead_source or "(not set)"
        sv_totals_opp[group][sv_key]["count"] += row.cnt
        sv_totals_opp[group][sv_key]["amount"] += amt
        sv_bd_c[group][sv_key][raw_stage_key] = sv_bd_c[group][sv_key].get(raw_stage_key, 0) + row.cnt
        sv_bd_a[group][sv_key][raw_stage_key] = sv_bd_a[group][sv_key].get(raw_stage_key, 0.0) + amt

        owner_totals[row.owner_label]["count"] += row.cnt
        owner_totals[row.owner_label]["amount"] += amt
        owner_bd_c[row.owner_label][raw_stage_key] = owner_bd_c[row.owner_label].get(raw_stage_key, 0) + row.cnt
        owner_bd_a[row.owner_label][raw_stage_key] = owner_bd_a[row.owner_label].get(raw_stage_key, 0.0) + amt

        daily[str(row.day)]["count"] += row.cnt
        daily[str(row.day)]["amount"] += amt

        source_perf[group]["total"] += row.cnt
        source_perf[group]["amount"] += amt
        if fs == "admitted":
            source_perf[group]["admitted"] += row.cnt

        if fs and fs != "new":
            source_label = ctx.source_group_labels.get(group, group.replace("_", " ").title())
            stage_sources[fs][source_label] += row.cnt

    # Tree-aware cumulative funnel — no "new" seeding; row loop already
    # produced raw counts (with unmapped → "new") that subtree-sum correctly.
    funnel_counts, funnel_amounts = _apply_cumulative_funnel_tree_with_amounts(
        funnel_counts, funnel_amounts, ctx, "Opportunity"
    )

    # ── Status breakdown per funnel stage (for opps, stage_name IS the status) ──
    q_opp_status_bd = (
        db.query(
            opp_stage_expr.label("stage_name"),
            func.count(OrganizationSalesforceOpportunity.id).label("cnt"),
        )
        .filter(*base_filters)
    )
    q_opp_status_bd = derive_sf_opp_facility(q_opp_status_bd, scope_facility_id, resolver)
    opp_status_bd_rows = q_opp_status_bd.group_by(opp_stage_expr).all()
    # Group raw SF status values by the BUCKET the user actually mapped them
    # to (e.g. "referred_out") rather than by the bubble-up funnel target.
    # That way the drawer shows a status under the bucket label the user
    # configured, instead of pretending it's a "Pending VOB" status just
    # because Referred Out branches off Pending VOB in the tree.
    opp_status_by_bucket = defaultdict(lambda: defaultdict(int))
    for row in opp_status_bd_rows:
        bucket_key = ctx.opp_value_to_stage_key.get(row.stage_name)
        label = row.stage_name or "Unknown"
        if bucket_key:
            opp_status_by_bucket[bucket_key][label] += row.cnt
        else:
            opp_status_by_bucket["_unmapped"][label] += row.cnt

    # Pre-compute the org's pipeline-stage tree: parent_stage_key links
    # children to parents, used to walk the subtree of a given bucket so
    # the drawer can show "this bucket's own statuses + everything
    # downstream + sibling branches that bubble up to this same parent".
    _opp_stage_by_key = {s.key: s for s in ctx.opp_pipeline_stages}
    _opp_children_of: Dict[str, List[str]] = defaultdict(list)
    for s in ctx.opp_pipeline_stages:
        if s.is_funnel_stage and s.parent_stage_key:
            _opp_children_of[s.parent_stage_key].append(s.key)

    def _opp_subtree_keys(root_key: str) -> List[str]:
        """Return root + all descendant funnel-stage keys via parent_stage_key."""
        result = [root_key]
        stack = list(_opp_children_of.get(root_key, []))
        while stack:
            k = stack.pop()
            if k in result:
                continue
            result.append(k)
            stack.extend(_opp_children_of.get(k, []))
        return result

    def _build_opp_status_breakdown(stage_key: str) -> list:
        """Return the status_breakdown for a bucket card.

        For predefined funnel stages, includes the bucket's own raw statuses
        plus everything downstream in its tree (cumulative). For custom
        funnel branches (e.g. referred_out), includes only the branch's own
        statuses + its descendants — siblings are NOT included since a lead
        can't be in both branches at once. For standalone (non-funnel)
        buckets, only the bucket's own statuses.

        Each entry is tagged with the bucket label the value is mapped to,
        so the frontend can group/render them by bucket rather than smearing
        them all under one funnel category.
        """
        stage_def = _opp_stage_by_key.get(stage_key)
        if stage_def and stage_def.is_funnel_stage:
            keys = _opp_subtree_keys(stage_key)
        else:
            # Standalone bucket or unknown — no descendants.
            keys = [stage_key]

        merged = defaultdict(lambda: {"count": 0, "bucket_key": None, "bucket_label": None})
        for k in keys:
            bucket_def = _opp_stage_by_key.get(k)
            bucket_label = bucket_def.label if bucket_def else k
            for status_val, cnt in opp_status_by_bucket.get(k, {}).items():
                key = (status_val, k)
                merged[key]["count"] += cnt
                merged[key]["bucket_key"] = k
                merged[key]["bucket_label"] = bucket_label

        if stage_key == "new":
            # "New" represents the total count; show unmapped-status
            # opps too so the user can spot statuses that fell through the
            # mapping cracks.
            for status_val, cnt in opp_status_by_bucket.get("_unmapped", {}).items():
                key = (status_val, "_unmapped")
                merged[key]["count"] += cnt
                merged[key]["bucket_key"] = "_unmapped"
                merged[key]["bucket_label"] = "Unmapped"

        # Stable display order: items in the same bucket come together,
        # buckets ordered by display_order, statuses within a bucket
        # ordered by count desc.
        def _bucket_order(k: str) -> int:
            d = _opp_stage_by_key.get(k)
            return d.display_order if d else 999

        return [
            {
                "status": k[0],
                "count": v["count"],
                "bucket_key": v["bucket_key"],
                "bucket_label": v["bucket_label"],
                # Backward-compat field — older clients still read funnel_stage.
                # For predefined buckets it's the same string; for customs we
                # surface the bubble-up funnel target so legacy renderers don't
                # blow up on unknown stage keys.
                "funnel_stage": (
                    v["bucket_key"]
                    if v["bucket_key"] in STAGE_TO_FUNNEL
                    else ctx.opp_value_to_funnel.get(k[0])
                ),
            }
            for k, v in sorted(
                merged.items(),
                key=lambda x: (_bucket_order(x[1]["bucket_key"] or ""), -x[1]["count"]),
            )
        ]

    # Build the funnel result in the org's chosen display_order so custom
    # branches (e.g. "Referred Out") slot in next to their tree siblings
    # rather than getting tacked on after the predefined 5. We iterate
    # ctx.opp_pipeline_stages (already sorted by display_order in
    # OrgSFContext.__init__) and emit a card per enabled bucket. For
    # predefined stages we use the cumulative counts from funnel_counts;
    # for custom buckets we use the per-stage_key totals collected during
    # the agg_rows loop.
    funnel_result = []
    for stage_def in ctx.opp_pipeline_stages:
        if not stage_def.is_enabled:
            continue
        if stage_def.is_predefined:
            # Predefined: use the cumulative funnel cascade values
            cnt = funnel_counts.get(stage_def.key, 0)
            amt = funnel_amounts.get(stage_def.key, 0.0)
            funnel_result.append({
                "stage": stage_def.key,
                "label": stage_def.label,
                "color": stage_def.color,
                "count": cnt,
                "amount": round(amt, 2),
                "rate": _safe_div(cnt * 100, total),
                "is_funnel_stage": stage_def.is_funnel_stage,
                "parent_stage_key": stage_def.parent_stage_key,
                "is_predefined": True,
                "status_breakdown": _build_opp_status_breakdown(stage_def.key),
            })
        else:
            # Custom bucket — counts come from the per-stage_key totals.
            cnt = custom_bucket_counts.get(stage_def.key, 0)
            amt = custom_bucket_amounts.get(stage_def.key, 0.0)
            funnel_result.append({
                "stage": stage_def.key,
                "label": stage_def.label,
                "color": stage_def.color,
                "count": cnt,
                "amount": round(amt, 2),
                "rate": _safe_div(cnt * 100, total),
                "is_funnel_stage": stage_def.is_funnel_stage,
                "parent_stage_key": stage_def.parent_stage_key,
                "is_predefined": False,
                "status_breakdown": _build_opp_status_breakdown(stage_def.key),
            })

    # Conversion metrics — admit-derived KPIs only emit when the org has
    # the predefined "admitted" stage enabled.
    _opp_pred_keys = {s.key for s in ctx.funnel_stages_for("Opportunity") if s.is_predefined}
    admitted_count = funnel_counts.get("admitted", 0)
    win_rate = _safe_div(admitted_count * 100, total) if "admitted" in _opp_pred_keys else None
    avg_deal_size = _safe_div(total_amount, total)

    # Pipeline value (open opps)
    pipeline = db.query(
        func.coalesce(func.sum(OrganizationSalesforceOpportunity.amount), 0),
    ).filter(
        *base_filters,
        OrganizationSalesforceOpportunity.is_closed == False,  # noqa: E712
    ).scalar()

    # Source breakdown
    source_breakdown_result = []
    for gn in set(list(source_bd_c.keys()) + list(source_totals.keys())):
        counts = dict(source_bd_c.get(gn, {k: 0 for k in _opp_all_bucket_keys}))
        amounts = dict(source_bd_a.get(gn, {k: 0.0 for k in _opp_all_bucket_keys}))
        # No "new" seeding — row loop produced subtree-summable raw counts.
        counts, amounts = _apply_cumulative_funnel_tree_with_amounts(counts, amounts, ctx, "Opportunity")
        # Per-source-value drill-down within this group
        source_values_list = []
        group_spend = 0.0
        group_clicks = 0
        group_impressions = 0
        for sv, sv_data in sv_totals_opp.get(gn, {}).items():
            sv_counts = dict(sv_bd_c.get(gn, {}).get(sv, {k: 0 for k in _opp_all_bucket_keys}))
            sv_amounts = dict(sv_bd_a.get(gn, {}).get(sv, {k: 0.0 for k in _opp_all_bucket_keys}))
            sv_counts, sv_amounts = _apply_cumulative_funnel_tree_with_amounts(sv_counts, sv_amounts, ctx, "Opportunity")
            sv_row = {
                "source_value": sv,
                "total_count": sv_data["count"],
                "total_amount": round(sv_data["amount"], 2),
                "stages": {k: {"count": sv_counts.get(k, 0), "amount": round(sv_amounts.get(k, 0.0), 2)} for k in _opp_all_bucket_keys},
                "campaigns": ctx.source_value_to_campaigns.get(sv, []),
            }
            sv_spend_data = spend_by_sv.get(sv, {})
            if sv_spend_data:
                _enrich_with_spend(sv_row, sv_spend_data, sv_data["count"], sv_counts.get("admitted", 0))
                group_spend += sv_spend_data.get("spend", 0.0)
                group_clicks += sv_spend_data.get("clicks", 0)
                group_impressions += sv_spend_data.get("impressions", 0)
            source_values_list.append(sv_row)
        source_values_list.sort(key=lambda r: r["total_count"], reverse=True)
        group_row = {
            "group_name": gn,
            "group_label": ctx.source_group_labels.get(gn, gn.replace("_", " ").title()),
            "total_count": source_totals[gn]["count"],
            "total_amount": round(source_totals[gn]["amount"], 2),
            "source_values": source_values_list,
            "stages": {k: {"count": counts.get(k, 0), "amount": round(amounts.get(k, 0.0), 2)} for k in _opp_all_bucket_keys},
        }
        if group_spend > 0:
            group_row["spend"] = round(group_spend, 2)
            group_row["clicks"] = group_clicks
            group_row["impressions"] = group_impressions
            group_row["cpl"] = round(group_spend / source_totals[gn]["count"], 2) if source_totals[gn]["count"] > 0 else None
            group_row["cpa"] = round(group_spend / counts.get("admitted", 0), 2) if counts.get("admitted", 0) > 0 else None
        source_breakdown_result.append(group_row)
    source_breakdown_result.sort(key=lambda r: r["total_count"], reverse=True)

    # Owner performance with stale counts
    stale_by_owner_q = (
        db.query(
            opp_owner_col.label("owner_label"),
            func.count(OrganizationSalesforceOpportunity.id).label("stale"),
        )
        .filter(
            *base_filters,
            OrganizationSalesforceOpportunity.is_closed == False,  # noqa: E712
            or_(
                func.coalesce(OrganizationSalesforceOpportunity.last_activity_date, OrganizationSalesforceOpportunity.last_modified_date) < (now - timedelta(days=14)),
                func.coalesce(OrganizationSalesforceOpportunity.last_activity_date, OrganizationSalesforceOpportunity.last_modified_date).is_(None),
            ),
        )
        .group_by(opp_owner_col)
        .all()
    )
    stale_by_owner = {r.owner_label: r.stale for r in stale_by_owner_q}

    owner_perf_result = []
    for oname in set(list(owner_bd_c.keys()) + list(owner_totals.keys())):
        counts = dict(owner_bd_c.get(oname, {k: 0 for k in _opp_all_bucket_keys}))
        amounts = dict(owner_bd_a.get(oname, {k: 0.0 for k in _opp_all_bucket_keys}))
        # No "new" seeding — row loop produced subtree-summable raw counts.
        counts, amounts = _apply_cumulative_funnel_tree_with_amounts(counts, amounts, ctx, "Opportunity")
        o_admitted = counts.get("admitted", 0)
        owner_perf_result.append({
            "owner_name": oname,
            "total_count": owner_totals[oname]["count"],
            "total_amount": round(owner_totals[oname]["amount"], 2),
            "admit_rate": _safe_div(o_admitted * 100, owner_totals[oname]["count"]),
            "stale_opps": stale_by_owner.get(oname, 0),
            "stages": {k: {"count": counts.get(k, 0), "amount": round(amounts.get(k, 0.0), 2)} for k in _opp_all_bucket_keys},
        })
    owner_perf_result.sort(key=lambda r: r["total_count"], reverse=True)

    # Source performance
    source_perf_result = []
    for gn, sp in source_perf.items():
        source_perf_result.append({
            "group_name": gn,
            "group_label": ctx.source_group_labels.get(gn, gn.replace("_", " ").title()),
            "total": sp["total"],
            "admitted": sp["admitted"],
            "admit_rate": _safe_div(sp["admitted"] * 100, sp["total"]),
        })
    source_perf_result.sort(key=lambda r: r["total"], reverse=True)

    # Stage analysis
    q_opp_stale_stage = (
        db.query(
            opp_stage_expr.label("stage_name"),
            func.count(OrganizationSalesforceOpportunity.id).label("stale"),
        )
        .filter(
            *base_filters,
            OrganizationSalesforceOpportunity.is_closed == False,  # noqa: E712
            or_(
                func.coalesce(OrganizationSalesforceOpportunity.last_activity_date, OrganizationSalesforceOpportunity.last_modified_date) < (now - timedelta(days=14)),
                func.coalesce(OrganizationSalesforceOpportunity.last_activity_date, OrganizationSalesforceOpportunity.last_modified_date).is_(None),
            ),
        )
    )
    q_opp_stale_stage = derive_sf_opp_facility(q_opp_stale_stage, scope_facility_id, resolver)
    stale_by_stage_q = q_opp_stale_stage.group_by(opp_stage_expr).all()
    stale_by_funnel = defaultdict(int)
    for r in stale_by_stage_q:
        fs = ctx.opp_value_to_funnel.get(r.stage_name)
        if fs:
            stale_by_funnel[fs] += r.stale

    stage_analysis_result = []
    for stage_def in ctx.funnel_stages_for("Opportunity"):
        top = sorted(stage_sources.get(stage_def.key, {}).items(), key=lambda x: x[1], reverse=True)[:3]
        stage_analysis_result.append({
            "stage": stage_def.key,
            "label": stage_def.label,
            "color": stage_def.color,
            "count": funnel_counts.get(stage_def.key, 0),
            "amount": round(funnel_amounts.get(stage_def.key, 0.0), 2),
            "rate": _safe_div(funnel_counts.get(stage_def.key, 0) * 100, total),
            "stale_count": stale_by_funnel.get(stage_def.key, 0),
            "top_sources": [{"source": s, "count": c} for s, c in top],
            "is_funnel_stage": stage_def.is_funnel_stage,
            "parent_stage_key": stage_def.parent_stage_key,
            "is_predefined": stage_def.is_predefined,
        })

    # Trend
    trend_daily = [{"date": d, "count": v["count"], "amount": round(v["amount"], 2)} for d, v in sorted(daily.items())]

    # Activity staleness (open opps only)
    q_opp_staleness = (
        db.query(
            case(
                (func.coalesce(OrganizationSalesforceOpportunity.last_activity_date, OrganizationSalesforceOpportunity.last_modified_date).is_(None), literal_column("'no_activity'")),
                (func.coalesce(OrganizationSalesforceOpportunity.last_activity_date, OrganizationSalesforceOpportunity.last_modified_date) >= (now - timedelta(days=7)), literal_column("'active'")),
                (func.coalesce(OrganizationSalesforceOpportunity.last_activity_date, OrganizationSalesforceOpportunity.last_modified_date) >= (now - timedelta(days=14)), literal_column("'aging'")),
                (func.coalesce(OrganizationSalesforceOpportunity.last_activity_date, OrganizationSalesforceOpportunity.last_modified_date) >= (now - timedelta(days=30)), literal_column("'stale'")),
                else_=literal_column("'dead'"),
            ).label("bucket"),
            func.count(OrganizationSalesforceOpportunity.id).label("cnt"),
        )
        .filter(*base_filters)
    )
    q_opp_staleness = derive_sf_opp_facility(q_opp_staleness, scope_facility_id, resolver)
    staleness_q = q_opp_staleness.group_by("bucket").all()
    staleness = {"active": 0, "aging": 0, "stale": 0, "dead": 0, "no_activity": 0}
    for r in staleness_q:
        staleness[r.bucket] = r.cnt

    # ── Referred Out count (standalone stat) ──
    q_opp_referred = (
        db.query(func.count(OrganizationSalesforceOpportunity.id))
        .filter(*base_filters, func.lower(opp_stage_expr) == "referred out")
    )
    q_opp_referred = derive_sf_opp_facility(q_opp_referred, scope_facility_id, resolver)
    referred_out_count = q_opp_referred.scalar() or 0

    # ── Status Distribution (for donut chart — using stage_name for opps) ──
    q_opp_status_dist = (
        db.query(
            func.coalesce(opp_stage_expr, literal_column("'Unknown'")).label("status"),
            func.count(OrganizationSalesforceOpportunity.id).label("cnt"),
        )
        .filter(*base_filters)
    )
    q_opp_status_dist = derive_sf_opp_facility(q_opp_status_dist, scope_facility_id, resolver)
    status_dist_rows = (
        q_opp_status_dist
        .group_by("status")
        .order_by(func.count(OrganizationSalesforceOpportunity.id).desc())
        .all()
    )
    status_distribution = [{"status": r.status, "count": r.cnt} for r in status_dist_rows]

    # Conversion velocity (use last_stage_change_date if available)
    q_opp_velocity = (
        db.query(
            opp_stage_expr.label("stage_name"),
            func.avg(
                func.extract("epoch",
                    func.coalesce(
                        OrganizationSalesforceOpportunity.last_stage_change_date,
                        OrganizationSalesforceOpportunity.last_modified_date,
                    ) - OrganizationSalesforceOpportunity.created_date
                ) / 86400
            ).label("avg_days"),
        )
        .filter(
            *base_filters,
            OrganizationSalesforceOpportunity.created_date.isnot(None),
        )
    )
    q_opp_velocity = derive_sf_opp_facility(q_opp_velocity, scope_facility_id, resolver)
    velocity_rows = q_opp_velocity.group_by(opp_stage_expr).all()
    stage_avg_days = defaultdict(list)
    for r in velocity_rows:
        fs = ctx.opp_value_to_funnel.get(r.stage_name)
        if fs and r.avg_days is not None:
            stage_avg_days[fs].append(float(r.avg_days))

    velocity = {}
    for fs in ["pending_vob", "viable_vob", "pitched", "admitted"]:
        vals = stage_avg_days.get(fs, [])
        velocity[fs] = round(sum(vals) / len(vals), 1) if vals else None

    # ── Paginated opp list ──
    list_filters = list(base_filters)
    stage_clause = ctx.opp_stage_filter(stage)
    if stage_clause is not None:
        list_filters.append(stage_clause)
    if owner:
        list_filters.append(or_(
            OrganizationSalesforceOpportunity.owner_name == owner,
            OrganizationSalesforceOpportunity.owner_id == owner,
        ))

    list_q = db.query(OrganizationSalesforceOpportunity).filter(*list_filters)
    list_q = derive_sf_opp_facility(list_q, scope_facility_id, resolver)

    opp_owner_sort = _owner_label(OrganizationSalesforceOpportunity)
    sort_col_map = {
        "created_date": OrganizationSalesforceOpportunity.created_date,
        "owner_name": opp_owner_sort,
        "stage_name": opp_stage_expr,
        "lead_source": opp_lead_source_expr,
        "amount": OrganizationSalesforceOpportunity.amount,
        "close_date": OrganizationSalesforceOpportunity.close_date,
    }
    sort_column = sort_col_map.get(sort_by, OrganizationSalesforceOpportunity.created_date)
    order = sort_column.asc() if sort_dir == "asc" else sort_column.desc()

    list_total = list_q.count()
    opps = list_q.order_by(order).offset((page - 1) * page_size).limit(page_size).all()

    opps_result = {
        "total": list_total,
        "page": page,
        "page_size": page_size,
        "opportunities": [
            {
                "id": o.id,
                "salesforce_id": o.salesforce_id,
                "name": o.name,
                "stage_name": ctx.resolve_opp_stage(o),
                "funnel_stage": ctx.opp_value_to_funnel.get(ctx.resolve_opp_stage(o)),
                "lead_source": ctx.resolve_opp_lead_source(o),
                "owner_name": o.owner_name or o.owner_id or "Unassigned",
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

    return {
        "period": {"start": str(start), "end": str(end)},
        "summary": {
            "total_opportunities": total,
            "total_amount": round(total_amount, 2),
            "funnel": funnel_result,
            "conversion_metrics": {
                "win_rate": win_rate,
                "avg_deal_size": round(avg_deal_size, 2),
                "pipeline_value": round(float(pipeline or 0), 2),
            },
        },
        "filter_options": {"source_groups": ctx.source_groups},
        "trend": {"daily": trend_daily},
        "source_breakdown": source_breakdown_result,
        "owner_performance": owner_perf_result,
        "source_performance": source_perf_result,
        "stage_analysis": stage_analysis_result,
        "staleness": staleness,
        "velocity": velocity,
        "referred_out_count": referred_out_count,
        "status_distribution": status_distribution,
        "leads": opps_result,
        "stage_definitions": _stage_definitions_payload(ctx, "Opportunity"),
        "stage_to_stage_rates": _stage_to_stage_rates_payload(funnel_counts, ctx, "Opportunity"),
    }


# ---------------------------------------------------------------------------
# Source Group Detail — per-lead-source analytics within a source group
# ---------------------------------------------------------------------------

@router.get("/sf-leads/source-group-detail")
async def get_sf_leads_source_group_detail(
    group_name: str = Query(..., description="Source group slug (e.g. google_ads)"),
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    include_all: bool = Query(False, description="Include sources with zero data"),
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Detailed per-lead-source analytics for a source group."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())
    now = datetime.now(timezone.utc)

    ctx = _OrgSFContext(db, org_id)
    lead_status_expr = ctx.lead_status_col()
    lead_source_expr = ctx.lead_source_col()
    spend_by_sv = _batch_spend_by_campaigns(db, org_id, ctx, start_dt, end_dt)
    vals = ctx.get_source_values_for_group(group_name)
    # Include unmapped leads when viewing "other"
    has_other = group_name == "other"

    base_filters = [
        OrganizationSalesforceLead.organization_id == org_id,
        OrganizationSalesforceLead.created_date >= start_utc,
        OrganizationSalesforceLead.created_date < end_utc,
    ]
    if has_other:
        # "Other" includes explicitly mapped-to-other values AND truly unmapped/NULL
        mapped_non_other = [sv for sv, gn in ctx.source_value_to_group.items() if gn != "other"]
        if mapped_non_other:
            base_filters.append(or_(
                lead_source_expr.notin_(mapped_non_other),
                lead_source_expr.is_(None),
            ))
    elif vals:
        base_filters.append(lead_source_expr.in_(vals))

    # ── Query 1: Main aggregation ──
    q_sgd_agg = (
        db.query(
            lead_source_expr.label("lead_source"),
            lead_status_expr.label("stage_status"),
            cast(func.timezone(tz_name, OrganizationSalesforceLead.created_date), Date).label("day"),
            func.count(OrganizationSalesforceLead.id).label("cnt"),
        )
        .filter(*base_filters)
    )
    q_sgd_agg = derive_sf_lead_facility(q_sgd_agg, scope_facility_id, resolver)
    agg_rows = (
        q_sgd_agg
        .group_by(
            lead_source_expr,
            lead_status_expr,
            cast(func.timezone(tz_name, OrganizationSalesforceLead.created_date), Date),
        )
        .all()
    )

    # Tree-aware bucket key set (predefined + custom funnel & standalone)
    _lead_all_bucket_keys = (
        [s.key for s in ctx.funnel_stages_for("Lead")]
        + [s.key for s in ctx.non_funnel_stages_for("Lead")]
    )

    # Accumulate per-source-value data + group-level daily funnel
    sv_funnel = defaultdict(lambda: {k: 0 for k in _lead_all_bucket_keys})
    sv_totals = defaultdict(int)
    sv_trend = defaultdict(lambda: defaultdict(int))
    group_funnel = {k: 0 for k in _lead_all_bucket_keys}
    group_total = 0
    # Group-level daily data for period breakdown
    daily_leads = defaultdict(int)
    daily_funnel = defaultdict(lambda: {k: 0 for k in _lead_all_bucket_keys})

    for row in agg_rows:
        sv = row.lead_source or "(not set)"
        # Bucket by literal stage_key (tree-aware) so custom branches go
        # into their own subtree, not bubbled up to the predefined ancestor.
        # Unmapped → "new" so the row count rolls up via subtree-sum.
        bucket_key = ctx.lead_value_to_stage_key.get(row.stage_status) or "new"
        sv_totals[sv] += row.cnt
        group_total += row.cnt
        sv_trend[sv][str(row.day)] += row.cnt
        day_key = str(row.day)
        daily_leads[day_key] += row.cnt
        sv_funnel[sv][bucket_key] = sv_funnel[sv].get(bucket_key, 0) + row.cnt
        group_funnel[bucket_key] = group_funnel.get(bucket_key, 0) + row.cnt
        daily_funnel[day_key][bucket_key] = daily_funnel[day_key].get(bucket_key, 0) + row.cnt

    # ── Query 2: Staleness by source ──
    q_sgd_stale = (
        db.query(
            func.coalesce(lead_source_expr, literal_column("'(not set)'")).label("sv"),
            case(
                (func.coalesce(OrganizationSalesforceLead.last_activity_date, OrganizationSalesforceLead.last_modified_date).is_(None), literal_column("'no_activity'")),
                (func.coalesce(OrganizationSalesforceLead.last_activity_date, OrganizationSalesforceLead.last_modified_date) >= (now - timedelta(days=7)), literal_column("'active'")),
                (func.coalesce(OrganizationSalesforceLead.last_activity_date, OrganizationSalesforceLead.last_modified_date) >= (now - timedelta(days=14)), literal_column("'aging'")),
                (func.coalesce(OrganizationSalesforceLead.last_activity_date, OrganizationSalesforceLead.last_modified_date) >= (now - timedelta(days=30)), literal_column("'stale'")),
                else_=literal_column("'dead'"),
            ).label("bucket"),
            func.count(OrganizationSalesforceLead.id).label("cnt"),
        )
        .filter(*base_filters)
    )
    q_sgd_stale = derive_sf_lead_facility(q_sgd_stale, scope_facility_id, resolver)
    staleness_rows = q_sgd_stale.group_by("sv", "bucket").all()
    sv_staleness = defaultdict(lambda: {"active": 0, "aging": 0, "stale": 0, "dead": 0, "no_activity": 0})
    group_staleness = {"active": 0, "aging": 0, "stale": 0, "dead": 0, "no_activity": 0}
    for r in staleness_rows:
        sv_staleness[r.sv][r.bucket] = r.cnt
        group_staleness[r.bucket] += r.cnt

    # ── Query 3: Velocity by source ──
    q_sgd_vel = (
        db.query(
            func.coalesce(lead_source_expr, literal_column("'(not set)'")).label("sv"),
            lead_status_expr.label("stage_status"),
            func.avg(
                func.extract("epoch", OrganizationSalesforceLead.last_modified_date - OrganizationSalesforceLead.created_date) / 86400
            ).label("avg_days"),
        )
        .filter(
            *base_filters,
            OrganizationSalesforceLead.last_modified_date.isnot(None),
            OrganizationSalesforceLead.created_date.isnot(None),
        )
    )
    q_sgd_vel = derive_sf_lead_facility(q_sgd_vel, scope_facility_id, resolver)
    velocity_rows = q_sgd_vel.group_by("sv", lead_status_expr).all()
    sv_velocity_raw = defaultdict(lambda: defaultdict(list))
    group_velocity_raw = defaultdict(list)
    for r in velocity_rows:
        fs = ctx.lead_value_to_funnel.get(r.stage_status)
        if fs and r.avg_days is not None:
            sv_velocity_raw[r.sv][fs].append(float(r.avg_days))
            group_velocity_raw[fs].append(float(r.avg_days))

    def _avg_velocity(raw):
        result = {}
        for fs in ["pending_vob", "viable_vob", "pitched", "admitted"]:
            v = raw.get(fs, [])
            result[fs] = round(sum(v) / len(v), 1) if v else None
        return result

    # ── Query 4: Conversion by source ──
    q_sgd_conv = (
        db.query(
            func.coalesce(lead_source_expr, literal_column("'(not set)'")).label("sv"),
            func.count(OrganizationSalesforceLead.id).label("converted"),
            func.avg(
                func.extract("epoch", OrganizationSalesforceLead.converted_date - OrganizationSalesforceLead.created_date) / 86400
            ).label("avg_days"),
        )
        .filter(*base_filters, OrganizationSalesforceLead.is_converted == True)  # noqa: E712
    )
    q_sgd_conv = derive_sf_lead_facility(q_sgd_conv, scope_facility_id, resolver)
    conv_rows = q_sgd_conv.group_by("sv").all()
    sv_conversion = {}
    group_converted = 0
    group_conv_days = []
    for r in conv_rows:
        sv_conversion[r.sv] = {"converted": r.converted, "avg_days": round(float(r.avg_days), 1) if r.avg_days else None}
        group_converted += r.converted
        if r.avg_days is not None:
            group_conv_days.append(float(r.avg_days))

    # ── Query 5: Top owners by source ──
    owner_col = func.coalesce(OrganizationSalesforceLead.owner_name, literal_column("'Unassigned'"))
    q_sgd_owner = (
        db.query(
            func.coalesce(lead_source_expr, literal_column("'(not set)'")).label("sv"),
            owner_col.label("owner_label"),
            func.count(OrganizationSalesforceLead.id).label("cnt"),
        )
        .filter(*base_filters)
    )
    q_sgd_owner = derive_sf_lead_facility(q_sgd_owner, scope_facility_id, resolver)
    owner_rows = q_sgd_owner.group_by("sv", owner_col).all()
    sv_owners = defaultdict(list)
    for r in owner_rows:
        sv_owners[r.sv].append({"name": r.owner_label, "count": r.cnt})
    for sv in sv_owners:
        sv_owners[sv].sort(key=lambda x: x["count"], reverse=True)
        sv_owners[sv] = sv_owners[sv][:3]

    # ── Assemble response ──
    # No "new" seeding — row loop already produced subtree-summable raw counts.
    group_funnel = _apply_cumulative_funnel_tree(group_funnel, ctx, "Lead")
    group_velocity = _avg_velocity(group_velocity_raw)
    group_stale_pct = _safe_div((group_staleness["stale"] + group_staleness["dead"]) * 100, group_total)
    admitted_vel = [v for v in group_velocity_raw.get("admitted", []) if v is not None]

    source_values = []
    for sv, sv_total in sv_totals.items():
        stages = dict(sv_funnel.get(sv, {k: 0 for k in _lead_all_bucket_keys}))
        # No "new" seeding — row loop already bucketed correctly.
        stages = _apply_cumulative_funnel_tree(stages, ctx, "Lead")
        admitted = stages.get("admitted", 0)
        stale_data = dict(sv_staleness.get(sv, {"active": 0, "aging": 0, "stale": 0, "dead": 0, "no_activity": 0}))
        conv = sv_conversion.get(sv, {"converted": 0, "avg_days": None})
        trend = [{"date": d, "count": c} for d, c in sorted(sv_trend[sv].items())]
        sv_row = {
            "source_value": sv,
            "total": sv_total,
            "funnel": stages,
            "admit_rate": _safe_div(admitted * 100, sv_total),
            "staleness": stale_data,
            "velocity": _avg_velocity(sv_velocity_raw.get(sv, {})),
            "conversion": {
                "total": sv_total,
                "converted": conv["converted"],
                "rate": _safe_div(conv["converted"] * 100, sv_total),
                "avg_days": conv["avg_days"],
            },
            "trend": trend,
            "top_owners": sv_owners.get(sv, []),
            "campaigns": ctx.source_value_to_campaigns.get(sv, []),
        }
        sv_spend_data = spend_by_sv.get(sv, {})
        if sv_spend_data:
            _enrich_with_spend(sv_row, sv_spend_data, sv_total, admitted)
        source_values.append(sv_row)

    # Include sources with zero data if requested
    if include_all:
        existing_svs = {sv["source_value"] for sv in source_values}
        all_group_svs = vals if vals else []
        empty_funnel = {k: 0 for k in _lead_all_bucket_keys}
        empty_staleness = {"active": 0, "aging": 0, "stale": 0, "dead": 0, "no_activity": 0}
        empty_velocity = {"pending_vob": None, "viable_vob": None, "pitched": None, "admitted": None}
        for sv_name in all_group_svs:
            if sv_name not in existing_svs:
                sv_row = {
                    "source_value": sv_name, "total": 0,
                    "funnel": dict(empty_funnel), "admit_rate": 0.0,
                    "staleness": dict(empty_staleness),
                    "velocity": dict(empty_velocity),
                    "conversion": {"total": 0, "converted": 0, "rate": 0.0, "avg_days": None},
                    "trend": [], "top_owners": [],
                    "campaigns": ctx.source_value_to_campaigns.get(sv_name, []),
                }
                sv_spend_data = spend_by_sv.get(sv_name, {})
                if sv_spend_data:
                    _enrich_with_spend(sv_row, sv_spend_data, 0, 0)
                source_values.append(sv_row)

    source_values.sort(key=lambda r: r["total"], reverse=True)

    group_spend = sum(spend_by_sv.get(sv, {}).get("spend", 0) for sv in sv_totals)

    # ── Period breakdown (weekly rows with spend + funnel + conversion rates) ──
    # Query daily spend for this group's mapped campaigns
    daily_spend: Dict[str, Dict[str, float]] = defaultdict(lambda: {"spend": 0.0, "clicks": 0, "impressions": 0})
    # Collect all campaign IDs for this group
    google_cids = set()
    meta_cids = set()
    for sv in sv_totals:
        for c in ctx.source_value_to_campaigns.get(sv, []):
            if c["platform"] == "google_ads":
                google_cids.add(c["campaign_id"])
            elif c["platform"] == "meta_ads":
                meta_cids.add(c["campaign_id"])

    if google_cids:
        g_daily = db.query(
            cast(CampaignPerformance.date, Date).label("day"),
            func.sum(CampaignPerformance.cost_micros).label("spend_micros"),
            func.sum(CampaignPerformance.clicks).label("clicks"),
            func.sum(CampaignPerformance.impressions).label("impressions"),
        ).filter(
            CampaignPerformance.organization_id == org_id,
            CampaignPerformance.campaign_id.in_([int(c) for c in google_cids]),
            CampaignPerformance.date >= start_dt,
            CampaignPerformance.date <= end_dt,
        ).group_by(cast(CampaignPerformance.date, Date)).all()
        for r in g_daily:
            dk = str(r.day)
            daily_spend[dk]["spend"] += round(float(r.spend_micros or 0) / 1_000_000, 2)
            daily_spend[dk]["clicks"] += int(r.clicks or 0)
            daily_spend[dk]["impressions"] += int(r.impressions or 0)

    if meta_cids:
        m_daily = db.query(
            cast(MetaAdsInsightsDaily.date, Date).label("day"),
            func.sum(MetaAdsInsightsDaily.spend).label("spend"),
            func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
            func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
        ).filter(
            MetaAdsInsightsDaily.organization_id == org_id,
            MetaAdsInsightsDaily.campaign_id.in_(list(meta_cids)),
            MetaAdsInsightsDaily.date >= start_dt,
            MetaAdsInsightsDaily.date <= end_dt,
        ).group_by(cast(MetaAdsInsightsDaily.date, Date)).all()
        for r in m_daily:
            dk = str(r.day)
            daily_spend[dk]["spend"] += round(float(r.spend or 0), 2)
            daily_spend[dk]["clicks"] += int(r.clicks or 0)
            daily_spend[dk]["impressions"] += int(r.impressions or 0)

    # Build weekly buckets from daily data
    all_days = sorted(set(list(daily_leads.keys()) + list(daily_spend.keys())))
    week_buckets: Dict[str, Dict] = {}
    for day_str in all_days:
        d = date.fromisoformat(day_str)
        # Week starts Monday
        week_start = d - timedelta(days=d.weekday())
        week_end = week_start + timedelta(days=6)
        wk = f"{week_start.strftime('%m/%d')} - {week_end.strftime('%m/%d')}"
        if wk not in week_buckets:
            week_buckets[wk] = {"week_start": str(week_start), "leads": 0, "funnel": {k: 0 for k in _lead_all_bucket_keys}, "spend": 0.0, "clicks": 0, "impressions": 0}
        wb = week_buckets[wk]
        wb["leads"] += daily_leads.get(day_str, 0)
        wb["spend"] += daily_spend.get(day_str, {}).get("spend", 0.0)
        wb["clicks"] += daily_spend.get(day_str, {}).get("clicks", 0)
        wb["impressions"] += daily_spend.get(day_str, {}).get("impressions", 0)
        # Carry every bucket — including "new" — through to the weekly bucket.
        # daily_funnel already has unmapped rows accumulated under "new" via
        # the row loop above, so the tree subtree-sum will reproduce the
        # weekly total without double-counting.
        for fs in _lead_all_bucket_keys:
            wb["funnel"][fs] = wb["funnel"].get(fs, 0) + daily_funnel.get(day_str, {}).get(fs, 0)

    period_breakdown = []
    for wk, wb in sorted(week_buckets.items(), key=lambda x: x[1]["week_start"]):
        leads = wb["leads"]
        funnel = dict(wb["funnel"])
        # No "new" seeding — daily_funnel already includes "new" raw counts.
        funnel = _apply_cumulative_funnel_tree(funnel, ctx, "Lead")
        spend = round(wb["spend"], 2)
        clicks = wb["clicks"]
        impressions = wb["impressions"]
        vobs = funnel.get("pending_vob", 0)
        viable = funnel.get("viable_vob", 0)
        pitched = funnel.get("pitched", 0)
        admitted = funnel.get("admitted", 0)
        period_breakdown.append({
            "period": wk,
            "week_start": wb["week_start"],
            "cost": spend,
            "clicks": clicks,
            "impressions": impressions,
            "cpc": round(spend / clicks, 2) if clicks > 0 and spend > 0 else None,
            "leads": leads,
            "click_to_lead_pct": _safe_div(leads * 100, clicks) if clicks > 0 else None,
            "vobs": vobs,
            "viable_vob": viable,
            "pitched": pitched,
            "admitted": admitted,
            "lead_to_vob_pct": _safe_div(vobs * 100, leads),
            "vob_to_viable_pct": _safe_div(viable * 100, vobs),
            "viable_to_pitched_pct": _safe_div(pitched * 100, viable),
            "pitched_to_admit_pct": _safe_div(admitted * 100, pitched),
            "cost_per_lead": round(spend / leads, 2) if leads > 0 and spend > 0 else None,
            "cost_per_vob": round(spend / vobs, 2) if vobs > 0 and spend > 0 else None,
            "cost_per_viable": round(spend / viable, 2) if viable > 0 and spend > 0 else None,
            "cost_per_admit": round(spend / admitted, 2) if admitted > 0 and spend > 0 else None,
        })

    return {
        "period": {"start": str(start), "end": str(end)},
        "group_name": group_name,
        "group_label": ctx.source_group_labels.get(group_name, group_name.replace("_", " ").title()),
        "summary": {
            "total": group_total,
            "funnel": group_funnel,
            "admit_rate": _safe_div(group_funnel.get("admitted", 0) * 100, group_total),
            "avg_velocity_days": round(sum(admitted_vel) / len(admitted_vel), 1) if admitted_vel else None,
            "stale_pct": group_stale_pct,
            "converted_count": group_converted,
            "conversion_rate": _safe_div(group_converted * 100, group_total),
            "total_spend": round(group_spend, 2) if group_spend > 0 else None,
            "cpl": round(group_spend / group_total, 2) if group_total > 0 and group_spend > 0 else None,
            "cpa": round(group_spend / group_funnel.get("admitted", 0), 2) if group_funnel.get("admitted", 0) > 0 and group_spend > 0 else None,
        },
        "period_breakdown": period_breakdown,
        "has_campaign_mappings": bool(ctx.source_value_to_campaigns),
        "source_values": source_values,
        "stage_definitions": _stage_definitions_payload(ctx, "Lead"),
        "stage_to_stage_rates": _stage_to_stage_rates_payload(group_funnel, ctx, "Lead"),
    }


@router.get("/sf-opps/source-group-detail")
async def get_sf_opps_source_group_detail(
    group_name: str = Query(..., description="Source group slug (e.g. google_ads)"),
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    include_all: bool = Query(False, description="Include sources with zero data"),
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Detailed per-lead-source analytics for an opp source group."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # Naive day bounds for platform-day columns only (CampaignPerformance.date,
    # MetaAdsInsightsDaily.date, ConversionAction.date, KeywordPerformance.date,
    # SearchTermPerformance.date, MetaAdsInsightsDemographics.date) — those are
    # calendar days in the ad-account TZ, not org TZ. UTC-stored timestamps
    # (Salesforce / Meta lead created_at) use start_utc / end_utc instead.
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())
    now = datetime.now(timezone.utc)

    ctx = _OrgSFContext(db, org_id)
    opp_lead_source_expr = ctx.opp_lead_source_col()
    opp_stage_expr = ctx.opp_stage_col()
    spend_by_sv = _batch_spend_by_campaigns(db, org_id, ctx, start_dt, end_dt)
    vals = ctx.get_source_values_for_group(group_name)
    has_other = group_name == "other"

    base_filters = [
        OrganizationSalesforceOpportunity.organization_id == org_id,
        OrganizationSalesforceOpportunity.created_date >= start_utc,
        OrganizationSalesforceOpportunity.created_date < end_utc,
    ]
    if has_other:
        # "Other" includes explicitly mapped-to-other values AND truly unmapped/NULL
        mapped_non_other = [sv for sv, gn in ctx.source_value_to_group.items() if gn != "other"]
        if mapped_non_other:
            base_filters.append(or_(
                opp_lead_source_expr.notin_(mapped_non_other),
                opp_lead_source_expr.is_(None),
            ))
    elif vals:
        base_filters.append(opp_lead_source_expr.in_(vals))

    # ── Query 1: Main aggregation ──
    q_opp_sgd_agg = (
        db.query(
            opp_lead_source_expr.label("lead_source"),
            opp_stage_expr.label("stage_name"),
            cast(func.timezone(tz_name, OrganizationSalesforceOpportunity.created_date), Date).label("day"),
            func.count(OrganizationSalesforceOpportunity.id).label("cnt"),
            func.coalesce(func.sum(OrganizationSalesforceOpportunity.amount), 0).label("amt"),
        )
        .filter(*base_filters)
    )
    q_opp_sgd_agg = derive_sf_opp_facility(q_opp_sgd_agg, scope_facility_id, resolver)
    agg_rows = (
        q_opp_sgd_agg
        .group_by(
            opp_lead_source_expr,
            opp_stage_expr,
            cast(func.timezone(tz_name, OrganizationSalesforceOpportunity.created_date), Date),
        )
        .all()
    )

    # Tree-aware bucket key set (predefined + custom funnel & standalone).
    all_bucket_keys = (
        [s.key for s in ctx.funnel_stages_for("Opportunity")]
        + [s.key for s in ctx.non_funnel_stages_for("Opportunity")]
    )

    sv_funnel_c = defaultdict(lambda: {k: 0 for k in all_bucket_keys})
    sv_funnel_a = defaultdict(lambda: {k: 0.0 for k in all_bucket_keys})
    sv_totals = defaultdict(lambda: {"count": 0, "amount": 0.0})
    sv_trend = defaultdict(lambda: defaultdict(lambda: {"count": 0, "amount": 0.0}))
    group_funnel_c = {k: 0 for k in all_bucket_keys}
    group_funnel_a = {k: 0.0 for k in all_bucket_keys}
    group_total = 0
    group_total_amount = 0.0

    for row in agg_rows:
        sv = row.lead_source or "(not set)"
        amt = float(row.amt or 0)
        # Bucket by literal stage_key (tree-aware). Custom branches go
        # into their own subtree, not bubbled up to a predefined ancestor.
        # Unmapped → "new" so the row count rolls up via subtree-sum.
        raw_stage_key = ctx.opp_value_to_stage_key.get(row.stage_name) or "new"
        sv_totals[sv]["count"] += row.cnt
        sv_totals[sv]["amount"] += amt
        group_total += row.cnt
        group_total_amount += amt
        sv_trend[sv][str(row.day)]["count"] += row.cnt
        sv_trend[sv][str(row.day)]["amount"] += amt
        sv_funnel_c[sv][raw_stage_key] = sv_funnel_c[sv].get(raw_stage_key, 0) + row.cnt
        sv_funnel_a[sv][raw_stage_key] = sv_funnel_a[sv].get(raw_stage_key, 0.0) + amt
        group_funnel_c[raw_stage_key] = group_funnel_c.get(raw_stage_key, 0) + row.cnt
        group_funnel_a[raw_stage_key] = group_funnel_a.get(raw_stage_key, 0.0) + amt

    # ── Query 2: Staleness by source ──
    q_opp_sgd_stale = (
        db.query(
            func.coalesce(opp_lead_source_expr, literal_column("'(not set)'")).label("sv"),
            case(
                (func.coalesce(OrganizationSalesforceOpportunity.last_activity_date, OrganizationSalesforceOpportunity.last_modified_date).is_(None), literal_column("'no_activity'")),
                (func.coalesce(OrganizationSalesforceOpportunity.last_activity_date, OrganizationSalesforceOpportunity.last_modified_date) >= (now - timedelta(days=7)), literal_column("'active'")),
                (func.coalesce(OrganizationSalesforceOpportunity.last_activity_date, OrganizationSalesforceOpportunity.last_modified_date) >= (now - timedelta(days=14)), literal_column("'aging'")),
                (func.coalesce(OrganizationSalesforceOpportunity.last_activity_date, OrganizationSalesforceOpportunity.last_modified_date) >= (now - timedelta(days=30)), literal_column("'stale'")),
                else_=literal_column("'dead'"),
            ).label("bucket"),
            func.count(OrganizationSalesforceOpportunity.id).label("cnt"),
        )
        .filter(*base_filters)
    )
    q_opp_sgd_stale = derive_sf_opp_facility(q_opp_sgd_stale, scope_facility_id, resolver)
    staleness_rows = q_opp_sgd_stale.group_by("sv", "bucket").all()
    sv_staleness = defaultdict(lambda: {"active": 0, "aging": 0, "stale": 0, "dead": 0, "no_activity": 0})
    group_staleness = {"active": 0, "aging": 0, "stale": 0, "dead": 0, "no_activity": 0}
    for r in staleness_rows:
        sv_staleness[r.sv][r.bucket] = r.cnt
        group_staleness[r.bucket] += r.cnt

    # ── Query 3: Velocity by source ──
    vel_date_col = func.coalesce(
        OrganizationSalesforceOpportunity.last_stage_change_date,
        OrganizationSalesforceOpportunity.last_modified_date,
    )
    q_opp_sgd_vel = (
        db.query(
            func.coalesce(opp_lead_source_expr, literal_column("'(not set)'")).label("sv"),
            opp_stage_expr.label("stage_name"),
            func.avg(func.extract("epoch", vel_date_col - OrganizationSalesforceOpportunity.created_date) / 86400).label("avg_days"),
        )
        .filter(
            *base_filters,
            vel_date_col.isnot(None),
            OrganizationSalesforceOpportunity.created_date.isnot(None),
        )
    )
    q_opp_sgd_vel = derive_sf_opp_facility(q_opp_sgd_vel, scope_facility_id, resolver)
    velocity_rows = q_opp_sgd_vel.group_by("sv", opp_stage_expr).all()
    sv_velocity_raw = defaultdict(lambda: defaultdict(list))
    group_velocity_raw = defaultdict(list)
    for r in velocity_rows:
        fs = ctx.opp_value_to_funnel.get(r.stage_name)
        if fs and r.avg_days is not None:
            sv_velocity_raw[r.sv][fs].append(float(r.avg_days))
            group_velocity_raw[fs].append(float(r.avg_days))

    def _avg_velocity_opp(raw):
        result = {}
        for fs in ["pending_vob", "viable_vob", "pitched", "admitted"]:
            v = raw.get(fs, [])
            result[fs] = round(sum(v) / len(v), 1) if v else None
        return result

    # ── Query 4: Top owners by source ──
    opp_owner_col = func.coalesce(OrganizationSalesforceOpportunity.owner_name, literal_column("'Unassigned'"))
    q_opp_sgd_owner = (
        db.query(
            func.coalesce(opp_lead_source_expr, literal_column("'(not set)'")).label("sv"),
            opp_owner_col.label("owner_label"),
            func.count(OrganizationSalesforceOpportunity.id).label("cnt"),
        )
        .filter(*base_filters)
    )
    q_opp_sgd_owner = derive_sf_opp_facility(q_opp_sgd_owner, scope_facility_id, resolver)
    owner_rows = q_opp_sgd_owner.group_by("sv", opp_owner_col).all()
    sv_owners = defaultdict(list)
    for r in owner_rows:
        sv_owners[r.sv].append({"name": r.owner_label, "count": r.cnt})
    for sv in sv_owners:
        sv_owners[sv].sort(key=lambda x: x["count"], reverse=True)
        sv_owners[sv] = sv_owners[sv][:3]

    # ── Assemble response ──
    # No "new" seeding — row loop already produced subtree-summable raw counts.
    group_funnel_c, group_funnel_a = _apply_cumulative_funnel_tree_with_amounts(
        group_funnel_c, group_funnel_a, ctx, "Opportunity"
    )
    group_velocity = _avg_velocity_opp(group_velocity_raw)
    group_stale_pct = _safe_div((group_staleness["stale"] + group_staleness["dead"]) * 100, group_total)
    admitted_vel = [v for v in group_velocity_raw.get("admitted", []) if v is not None]

    source_values = []
    for sv, sv_data in sv_totals.items():
        counts = dict(sv_funnel_c.get(sv, {k: 0 for k in all_bucket_keys}))
        amounts = dict(sv_funnel_a.get(sv, {k: 0.0 for k in all_bucket_keys}))
        # No "new" seeding — row loop already bucketed correctly.
        counts, amounts = _apply_cumulative_funnel_tree_with_amounts(counts, amounts, ctx, "Opportunity")
        admitted = counts.get("admitted", 0)
        stale_data = dict(sv_staleness.get(sv, {"active": 0, "aging": 0, "stale": 0, "dead": 0, "no_activity": 0}))
        trend = [{"date": d, "count": t["count"], "amount": round(t["amount"], 2)} for d, t in sorted(sv_trend[sv].items())]
        sv_row = {
            "source_value": sv,
            "total_count": sv_data["count"],
            "total_amount": round(sv_data["amount"], 2),
            # Per-bucket counts, including custom funnel/standalone buckets
            # the user defined for this org. Frontend can iterate the dict
            # and surface custom keys alongside the predefined ones.
            "funnel": {k: {"count": counts.get(k, 0), "amount": round(amounts.get(k, 0.0), 2)} for k in all_bucket_keys},
            "admit_rate": _safe_div(admitted * 100, sv_data["count"]),
            "staleness": stale_data,
            "velocity": _avg_velocity_opp(sv_velocity_raw.get(sv, {})),
            "trend": trend,
            "top_owners": sv_owners.get(sv, []),
            "campaigns": ctx.source_value_to_campaigns.get(sv, []),
        }
        sv_spend_data = spend_by_sv.get(sv, {})
        if sv_spend_data:
            _enrich_with_spend(sv_row, sv_spend_data, sv_data["count"], admitted)
        source_values.append(sv_row)

    # Include sources with zero data if requested
    if include_all:
        existing_svs = {sv["source_value"] for sv in source_values}
        all_group_svs = vals if vals else []
        empty_funnel = {k: {"count": 0, "amount": 0.0} for k in all_bucket_keys}
        empty_staleness = {"active": 0, "aging": 0, "stale": 0, "dead": 0, "no_activity": 0}
        empty_velocity = {"pending_vob": None, "viable_vob": None, "pitched": None, "admitted": None}
        for sv_name in all_group_svs:
            if sv_name not in existing_svs:
                sv_row = {
                    "source_value": sv_name, "total_count": 0, "total_amount": 0.0,
                    "funnel": dict(empty_funnel), "admit_rate": 0.0,
                    "staleness": dict(empty_staleness),
                    "velocity": dict(empty_velocity),
                    "trend": [], "top_owners": [],
                    "campaigns": ctx.source_value_to_campaigns.get(sv_name, []),
                }
                sv_spend_data = spend_by_sv.get(sv_name, {})
                if sv_spend_data:
                    _enrich_with_spend(sv_row, sv_spend_data, 0, 0)
                source_values.append(sv_row)

    source_values.sort(key=lambda r: r["total_count"], reverse=True)

    group_spend = sum(spend_by_sv.get(sv, {}).get("spend", 0) for sv in sv_totals)
    return {
        "period": {"start": str(start), "end": str(end)},
        "group_name": group_name,
        "group_label": ctx.source_group_labels.get(group_name, group_name.replace("_", " ").title()),
        "summary": {
            "total_count": group_total,
            "total_amount": round(group_total_amount, 2),
            "funnel": {k: {"count": group_funnel_c.get(k, 0), "amount": round(group_funnel_a.get(k, 0.0), 2)} for k in all_bucket_keys},
            "admit_rate": _safe_div(group_funnel_c.get("admitted", 0) * 100, group_total),
            "avg_velocity_days": round(sum(admitted_vel) / len(admitted_vel), 1) if admitted_vel else None,
            "stale_pct": group_stale_pct,
            "win_rate": _safe_div(group_funnel_c.get("admitted", 0) * 100, group_total),
            "total_spend": round(group_spend, 2) if group_spend > 0 else None,
            "cpl": round(group_spend / group_total, 2) if group_total > 0 and group_spend > 0 else None,
            "cpa": round(group_spend / group_funnel_c.get("admitted", 0), 2) if group_funnel_c.get("admitted", 0) > 0 and group_spend > 0 else None,
        },
        "has_campaign_mappings": bool(ctx.source_value_to_campaigns),
        "source_values": source_values,
        "stage_definitions": _stage_definitions_payload(ctx, "Opportunity"),
        "stage_to_stage_rates": _stage_to_stage_rates_payload(group_funnel_c, ctx, "Opportunity"),
    }


# ---------------------------------------------------------------------------
# Actualized Admits — admits grouped by admit date, not lead creation date
# ---------------------------------------------------------------------------

@router.get("/sf-leads/admits")
async def get_sf_leads_admits(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD (filters on admit date)"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Leads admitted within the date range, grouped by actual admit date."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # All filters and groupings here run against UTC-stored timestamptz columns
    # (transitioned_at, created_date, last_modified_date). Use start_utc/end_utc
    # for SQL bounds, and convert each row timestamp through the org TZ before
    # calling .date() so admit-day buckets line up with the user's local calendar.
    tz = ZoneInfo(tz_name)

    ctx = _OrgSFContext(db, org_id)
    lead_source_expr = ctx.lead_source_col()
    lead_status_expr = ctx.lead_status_col()
    admitted_values = ctx.get_admitted_lead_stage_values()
    if not admitted_values:
        return {"period": {"start": str(start), "end": str(end)}, "total_admits": 0, "daily_trend": [], "by_source": [], "by_owner": [], "admits": []}

    # Resolve transition columns per the org's lead_status mapping. For
    # custom-field orgs the funnel signal lives in to_custom_fields ->>
    # '<api_name>' rather than to_stage_status.
    transition_to_expr = ctx.lead_status_transition_to_col()
    transition_from_expr = ctx.lead_status_transition_from_col()

    # Join transitions to leads, filter by admit date
    owner_col = func.coalesce(OrganizationSalesforceLead.owner_name, literal_column("'Unassigned'"))
    q_admit = (
        db.query(
            LeadStageTransition.transitioned_at,
            OrganizationSalesforceLead.id,
            OrganizationSalesforceLead.first_name,
            OrganizationSalesforceLead.last_name,
            lead_source_expr.label("lead_source"),
            owner_col.label("owner_name"),
            OrganizationSalesforceLead.created_date,
            OrganizationSalesforceLead.state,
        )
        .join(OrganizationSalesforceLead, and_(
            LeadStageTransition.lead_id == OrganizationSalesforceLead.id,
            LeadStageTransition.organization_id == OrganizationSalesforceLead.organization_id,
        ))
        .filter(
            LeadStageTransition.organization_id == org_id,
            transition_to_expr.in_(admitted_values),
            transition_from_expr.isnot(None),  # exclude backfill
            LeadStageTransition.transitioned_at >= start_utc,
            LeadStageTransition.transitioned_at < end_utc,
        )
    )
    q_admit = derive_sf_lead_facility(q_admit, scope_facility_id, resolver)
    admit_q = q_admit.order_by(LeadStageTransition.transitioned_at.desc()).all()

    # Deduplicate — one admit per lead (first transition to admitted)
    seen_leads = set()
    admits = []
    daily_counts = defaultdict(int)
    by_source = defaultdict(int)
    by_owner = defaultdict(int)
    total_days = []

    for row in admit_q:
        if row.id in seen_leads:
            continue
        seen_leads.add(row.id)
        admit_date = row.transitioned_at
        admit_local = admit_date.astimezone(tz).date() if admit_date else None
        created_local = row.created_date.astimezone(tz).date() if row.created_date else None
        admit_day = str(admit_local) if admit_local else None
        group = ctx.source_value_to_group.get(row.lead_source, "other")
        days_to_admit = (admit_local - created_local).days if admit_local and created_local else None

        if admit_day:
            daily_counts[admit_day] += 1
        by_source[group] += 1
        by_owner[row.owner_name] += 1
        if days_to_admit is not None:
            total_days.append(days_to_admit)

        admits.append({
            "id": row.id,
            "name": f"{row.first_name or ''} {row.last_name or ''}".strip() or None,
            "lead_source": row.lead_source,
            "source_group": group,
            "source_group_label": ctx.source_group_labels.get(group, group.replace("_", " ").title()),
            "owner_name": row.owner_name,
            "admit_date": admit_day,
            "created_date": str(created_local) if created_local else None,
            "days_to_admit": days_to_admit,
            "state": row.state,
        })

    # ── Fallback: union with current-state admits ──
    # Pre-trigger and pre-mig-168 admits are missing from LeadStageTransition.
    # Pick those up directly: leads currently mapped to admitted whose
    # last_modified_date sits in the window. Skip ids already seen.
    q_current_admit = (
        db.query(
            OrganizationSalesforceLead.id,
            OrganizationSalesforceLead.first_name,
            OrganizationSalesforceLead.last_name,
            lead_source_expr.label("lead_source"),
            owner_col.label("owner_name"),
            OrganizationSalesforceLead.created_date,
            OrganizationSalesforceLead.state,
            OrganizationSalesforceLead.last_modified_date,
        )
        .filter(
            OrganizationSalesforceLead.organization_id == org_id,
            lead_status_expr.in_(admitted_values),
            OrganizationSalesforceLead.last_modified_date >= start_utc,
            OrganizationSalesforceLead.last_modified_date < end_utc,
        )
    )
    q_current_admit = derive_sf_lead_facility(q_current_admit, scope_facility_id, resolver)
    current_admit_q = q_current_admit.all()

    for row in current_admit_q:
        if row.id in seen_leads:
            continue
        seen_leads.add(row.id)
        admit_date = row.last_modified_date
        admit_local = admit_date.astimezone(tz).date() if admit_date else None
        created_local = row.created_date.astimezone(tz).date() if row.created_date else None
        admit_day = str(admit_local) if admit_local else None
        group = ctx.source_value_to_group.get(row.lead_source, "other")
        days_to_admit = (
            (admit_local - created_local).days
            if admit_local and created_local
            else None
        )

        if admit_day:
            daily_counts[admit_day] += 1
        by_source[group] += 1
        by_owner[row.owner_name] += 1
        if days_to_admit is not None:
            total_days.append(days_to_admit)

        admits.append({
            "id": row.id,
            "name": f"{row.first_name or ''} {row.last_name or ''}".strip() or None,
            "lead_source": row.lead_source,
            "source_group": group,
            "source_group_label": ctx.source_group_labels.get(group, group.replace("_", " ").title()),
            "owner_name": row.owner_name,
            "admit_date": admit_day,
            "created_date": str(created_local) if created_local else None,
            "days_to_admit": days_to_admit,
            "state": row.state,
        })

    admits.sort(key=lambda a: a["admit_date"] or "", reverse=True)

    return {
        "period": {"start": str(start), "end": str(end)},
        "total_admits": len(admits),
        "avg_days_to_admit": round(sum(total_days) / len(total_days), 1) if total_days else None,
        "daily_trend": [{"date": d, "count": c} for d, c in sorted(daily_counts.items())],
        "by_source": sorted([
            {"group_name": gn, "group_label": ctx.source_group_labels.get(gn, gn.replace("_", " ").title()), "count": c}
            for gn, c in by_source.items()
        ], key=lambda r: r["count"], reverse=True),
        "by_owner": sorted([
            {"owner_name": o, "count": c} for o, c in by_owner.items()
        ], key=lambda r: r["count"], reverse=True),
        "admits": admits,
    }


@router.get("/sf-opps/admits")
async def get_sf_opps_admits(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD (filters on admit date)"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Opps admitted within the date range, grouped by actual admit date."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    start, end, start_utc, end_utc, tz_name = _parse_dates(start_date, end_date, db, org_id)
    # All filters and groupings here run against UTC-stored timestamptz columns
    # (transitioned_at, created_date, last_stage_change_date, last_modified_date).
    # Use start_utc/end_utc for SQL bounds, and convert each row timestamp through
    # the org TZ before calling .date() so admit-day buckets line up with the
    # user's local calendar.
    tz = ZoneInfo(tz_name)

    ctx = _OrgSFContext(db, org_id)
    opp_lead_source_expr = ctx.opp_lead_source_col()
    opp_stage_expr = ctx.opp_stage_col()
    admitted_values = ctx.get_admitted_opp_stage_values()
    if not admitted_values:
        return {"period": {"start": str(start), "end": str(end)}, "total_admits": 0, "daily_trend": [], "by_source": [], "by_owner": [], "admits": []}

    # Resolve transition columns per the org's opp_stage mapping. For
    # custom-field orgs (e.g. Peak Path) the funnel signal lives in
    # to_custom_fields ->> '<api_name>' rather than to_stage_name.
    transition_to_expr = ctx.opp_stage_transition_to_col()
    transition_from_expr = ctx.opp_stage_transition_from_col()

    owner_col = func.coalesce(OrganizationSalesforceOpportunity.owner_name, literal_column("'Unassigned'"))
    q_opp_admit = (
        db.query(
            OppStageTransition.transitioned_at,
            OrganizationSalesforceOpportunity.id,
            OrganizationSalesforceOpportunity.name,
            opp_lead_source_expr.label("lead_source"),
            owner_col.label("owner_name"),
            OrganizationSalesforceOpportunity.created_date,
            OrganizationSalesforceOpportunity.amount,
        )
        .join(OrganizationSalesforceOpportunity, and_(
            OppStageTransition.opportunity_id == OrganizationSalesforceOpportunity.id,
            OppStageTransition.organization_id == OrganizationSalesforceOpportunity.organization_id,
        ))
        .filter(
            OppStageTransition.organization_id == org_id,
            transition_to_expr.in_(admitted_values),
            # Exclude backfill rows + no-op transitions: real transitions
            # have a populated "from" value on whichever column matters
            # for this org's mapping.
            transition_from_expr.isnot(None),
            OppStageTransition.transitioned_at >= start_utc,
            OppStageTransition.transitioned_at < end_utc,
        )
    )
    q_opp_admit = derive_sf_opp_facility(q_opp_admit, scope_facility_id, resolver)
    admit_q = q_opp_admit.order_by(OppStageTransition.transitioned_at.desc()).all()

    seen_opps = set()
    admits = []
    daily_counts = defaultdict(int)
    by_source = defaultdict(int)
    by_owner = defaultdict(int)
    total_days = []
    total_amount = 0.0

    for row in admit_q:
        if row.id in seen_opps:
            continue
        seen_opps.add(row.id)
        admit_date = row.transitioned_at
        admit_local = admit_date.astimezone(tz).date() if admit_date else None
        created_local = row.created_date.astimezone(tz).date() if row.created_date else None
        admit_day = str(admit_local) if admit_local else None
        group = ctx.source_value_to_group.get(row.lead_source, "other")
        days_to_admit = (admit_local - created_local).days if admit_local and created_local else None
        amt = float(row.amount) if row.amount else 0.0

        if admit_day:
            daily_counts[admit_day] += 1
        by_source[group] += 1
        by_owner[row.owner_name] += 1
        if days_to_admit is not None:
            total_days.append(days_to_admit)
        total_amount += amt

        admits.append({
            "id": row.id,
            "name": row.name,
            "lead_source": row.lead_source,
            "source_group": group,
            "source_group_label": ctx.source_group_labels.get(group, group.replace("_", " ").title()),
            "owner_name": row.owner_name,
            "admit_date": admit_day,
            "created_date": str(created_local) if created_local else None,
            "days_to_admit": days_to_admit,
            "amount": round(amt, 2),
        })

    # ── Fallback: union with current-state admits ──
    # The transition table only has rows the audit trigger captured. Opps
    # imported as already-admitted, or admitted before the trigger was
    # deployed (migration 168, 2026-05-06), have no transition row. Pick
    # those up via the current state of the opp itself when its stage
    # currently maps to admitted AND last_stage_change_date falls in the
    # window. Skip any opp already counted via the transition table.
    q_opp_current_admit = (
        db.query(
            OrganizationSalesforceOpportunity.id,
            OrganizationSalesforceOpportunity.name,
            opp_lead_source_expr.label("lead_source"),
            owner_col.label("owner_name"),
            OrganizationSalesforceOpportunity.created_date,
            OrganizationSalesforceOpportunity.amount,
            OrganizationSalesforceOpportunity.last_stage_change_date,
        )
        .filter(
            OrganizationSalesforceOpportunity.organization_id == org_id,
            opp_stage_expr.in_(admitted_values),
            # Use last_stage_change_date when present; fall back to
            # last_modified_date so opps without a stage-change timestamp
            # still slot into a date bucket.
            func.coalesce(
                OrganizationSalesforceOpportunity.last_stage_change_date,
                OrganizationSalesforceOpportunity.last_modified_date,
            ) >= start_utc,
            func.coalesce(
                OrganizationSalesforceOpportunity.last_stage_change_date,
                OrganizationSalesforceOpportunity.last_modified_date,
            ) < end_utc,
        )
    )
    q_opp_current_admit = derive_sf_opp_facility(q_opp_current_admit, scope_facility_id, resolver)
    current_admit_q = q_opp_current_admit.all()

    for row in current_admit_q:
        if row.id in seen_opps:
            continue
        seen_opps.add(row.id)
        admit_date = row.last_stage_change_date
        admit_local = admit_date.astimezone(tz).date() if admit_date else None
        created_local = row.created_date.astimezone(tz).date() if row.created_date else None
        admit_day = str(admit_local) if admit_local else None
        group = ctx.source_value_to_group.get(row.lead_source, "other")
        days_to_admit = (
            (admit_local - created_local).days
            if admit_local and created_local
            else None
        )
        amt = float(row.amount) if row.amount else 0.0

        if admit_day:
            daily_counts[admit_day] += 1
        by_source[group] += 1
        by_owner[row.owner_name] += 1
        if days_to_admit is not None:
            total_days.append(days_to_admit)
        total_amount += amt

        admits.append({
            "id": row.id,
            "name": row.name,
            "lead_source": row.lead_source,
            "source_group": group,
            "source_group_label": ctx.source_group_labels.get(group, group.replace("_", " ").title()),
            "owner_name": row.owner_name,
            "admit_date": admit_day,
            "created_date": str(created_local) if created_local else None,
            "days_to_admit": days_to_admit,
            "amount": round(amt, 2),
        })

    # Sort newest-admit-first so the table shows recent activity at the top
    # regardless of whether each row came from the transition or current-state
    # path.
    admits.sort(key=lambda a: a["admit_date"] or "", reverse=True)

    return {
        "period": {"start": str(start), "end": str(end)},
        "total_admits": len(admits),
        "total_amount": round(total_amount, 2),
        "avg_days_to_admit": round(sum(total_days) / len(total_days), 1) if total_days else None,
        "daily_trend": [{"date": d, "count": c} for d, c in sorted(daily_counts.items())],
        "by_source": sorted([
            {"group_name": gn, "group_label": ctx.source_group_labels.get(gn, gn.replace("_", " ").title()), "count": c}
            for gn, c in by_source.items()
        ], key=lambda r: r["count"], reverse=True),
        "by_owner": sorted([
            {"owner_name": o, "count": c} for o, c in by_owner.items()
        ], key=lambda r: r["count"], reverse=True),
        "admits": admits,
    }


# ---------------------------------------------------------------------------
# Key Takeaways — AI-generated weekly insights
# ---------------------------------------------------------------------------

@router.get("/takeaways")
async def get_takeaways(
    report_type: str = Query("combined", description="sf_leads, sf_opps, google_ads, meta_ads, or combined"),
    window: str = Query("30d", description="Time horizon — '30d' (default) or '7d'"),
    facility_id: Optional[str] = Query(
        None,
        description="Facility scope — UUID for a single facility, or omit / 'all' for the org-wide aggregate.",
    ),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Return the most recent Key Takeaways for this org, report type, window,
    and facility scope.

    `window` defaults to '30d' so the existing Synth Report flow is unchanged
    when callers don't pass it. `facility_id` (or the `X-Facility-Id` header
    set by the frontend) narrows the result to a single facility; both omitted
    means the org-wide aggregate row.
    """
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)

    q = db.query(SynthReportTakeaway).filter(
        SynthReportTakeaway.organization_id == org_id,
        SynthReportTakeaway.window == window,
    )
    if report_type != "combined":
        q = q.filter(SynthReportTakeaway.report_type == report_type)

    # Facility-scope filter: only applied when the schema supports it.
    # Otherwise we fall back to insights-payload sentinel matching after the
    # query (see below).
    if _TAKEAWAY_HAS_FACILITY_COL:
        if scope_facility_id is None:
            q = q.filter(getattr(SynthReportTakeaway, "facility_id").is_(None))
        else:
            q = q.filter(getattr(SynthReportTakeaway, "facility_id") == scope_facility_id)

    latest = q.order_by(SynthReportTakeaway.generated_at.desc()).first()

    # Sentinel-based fallback for pre-migration deployments: pick the most
    # recent row whose insights[].[`_facility_id`] matches the requested
    # scope. This keeps per-facility filtering live before Phase 2's column
    # migration ships.
    if not _TAKEAWAY_HAS_FACILITY_COL and scope_facility_id is not None:
        candidates = q.order_by(SynthReportTakeaway.generated_at.desc()).limit(50).all()
        latest = next(
            (
                row for row in candidates
                if any(
                    isinstance(i, dict) and i.get("_facility_id") == scope_facility_id
                    for i in (row.insights or [])
                )
            ),
            None,
        )

    if not latest:
        return {"takeaways": None}

    # Strip our sentinel keys from insights so the frontend doesn't see them.
    raw_insights = latest.insights or []
    cleaned_insights = [
        ({k: v for k, v in i.items() if not k.startswith("_facility_")} if isinstance(i, dict) else i)
        for i in raw_insights
    ]

    # Resolve facility_id to return — column if present, otherwise the
    # sentinel embedded in insights.
    response_facility_id: Optional[str] = None
    if _TAKEAWAY_HAS_FACILITY_COL:
        response_facility_id = getattr(latest, "facility_id", None)
    else:
        for i in raw_insights:
            if isinstance(i, dict) and i.get("_facility_id"):
                response_facility_id = i.get("_facility_id")
                break

    return {
        "takeaways": {
            "id": latest.id,
            "generated_at": str(latest.generated_at),
            "period_start": str(latest.period_start),
            "period_end": str(latest.period_end),
            "report_type": latest.report_type,
            "window": latest.window,
            "facility_id": response_facility_id,
            "insights": cleaned_insights,
            "recommended_actions": latest.recommended_actions or [],
        }
    }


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


# ---------------------------------------------------------------------------
# Stage Transition Endpoints
# ---------------------------------------------------------------------------

@router.get("/sf-leads/transition-summary")
async def get_lead_transition_summary(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Aggregate stage-to-stage transition counts for SF leads."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    ctx = _OrgSFContext(db, org_id)

    now = datetime.now(timezone.utc)
    start = datetime.strptime(start_date, "%Y-%m-%d").date() if start_date else (now - timedelta(days=90)).date()
    end = datetime.strptime(end_date, "%Y-%m-%d").date() if end_date else now.date()

    q_trans = (
        db.query(
            LeadStageTransition.from_stage_status,
            LeadStageTransition.to_stage_status,
            func.count(LeadStageTransition.id).label("cnt"),
        )
        .filter(
            LeadStageTransition.organization_id == org_id,
            LeadStageTransition.transitioned_at >= start,
            LeadStageTransition.transitioned_at <= end + timedelta(days=1),
            LeadStageTransition.from_stage_status.isnot(None),
        )
    )
    if scope_facility_id is not None:
        # LeadStageTransition has no facility column — scope by intersecting
        # with the facility-scoped lead set.
        scoped_lead_ids = derive_sf_lead_facility(
            db.query(OrganizationSalesforceLead.id).filter(
                OrganizationSalesforceLead.organization_id == org_id,
            ),
            scope_facility_id,
            resolver,
        ).subquery()
        q_trans = q_trans.filter(LeadStageTransition.lead_id.in_(scoped_lead_ids))
    rows = (
        q_trans
        .group_by(LeadStageTransition.from_stage_status, LeadStageTransition.to_stage_status)
        .all()
    )

    transitions = []
    regressions = 0
    # Build stage_order from the org's pipeline-stage tree so custom branches
    # (e.g. Referred Out) get a sensible rank for regression detection.
    stage_order = {s.key: s.display_order for s in ctx.funnel_stages_for("Lead")}

    for row in rows:
        from_fs = ctx.lead_value_to_funnel.get(row.from_stage_status)
        to_fs = ctx.lead_value_to_funnel.get(row.to_stage_status)
        # Only flag as regression when BOTH endpoints map to a funnel stage
        # AND the new stage is earlier in the funnel. Unmapped→mapped is progress, not regression.
        is_regression = bool(
            from_fs and to_fs and stage_order.get(to_fs, 0) < stage_order.get(from_fs, 0)
        )

        transitions.append({
            "from_stage_status": row.from_stage_status,
            "to_stage_status": row.to_stage_status,
            "from_funnel_stage": from_fs,
            "to_funnel_stage": to_fs,
            "count": row.cnt,
            "is_regression": is_regression,
        })
        if is_regression:
            regressions += row.cnt

    transitions.sort(key=lambda t: t["count"], reverse=True)

    return {
        "period": {"start": str(start), "end": str(end)},
        "transitions": transitions,
        "total_transitions": sum(t["count"] for t in transitions),
        "regressions": regressions,
    }


@router.get("/sf-leads/{lead_id}/transitions")
async def get_lead_transitions(
    lead_id: int,
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Full transition history for a single SF lead."""
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    if scope_facility_id is not None:
        # Verify the lead is in scope before returning its transitions —
        # facility-restricted users shouldn't see cross-facility lead history.
        q_lead = db.query(OrganizationSalesforceLead.id).filter(
            OrganizationSalesforceLead.organization_id == tenant.org_id,
            OrganizationSalesforceLead.id == lead_id,
        )
        q_lead = derive_sf_lead_facility(q_lead, scope_facility_id, resolver)
        if q_lead.first() is None:
            return {"lead_id": lead_id, "transitions": []}

    rows = (
        db.query(LeadStageTransition)
        .filter(
            LeadStageTransition.organization_id == tenant.org_id,
            LeadStageTransition.lead_id == lead_id,
        )
        .order_by(LeadStageTransition.transitioned_at.asc())
        .all()
    )
    return {
        "lead_id": lead_id,
        "transitions": [
            {
                "from_stage_status": r.from_stage_status,
                "to_stage_status": r.to_stage_status,
                "from_status": r.from_status,
                "to_status": r.to_status,
                "transitioned_at": r.transitioned_at.isoformat() if r.transitioned_at else None,
            }
            for r in rows
        ],
    }


@router.get("/sf-opps/transition-summary")
async def get_opp_transition_summary(
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    facility_id: Optional[str] = Query(None),
    x_facility_id: Optional[str] = Header(None, alias="X-Facility-Id"),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Aggregate stage-to-stage transition counts for SF opportunities."""
    org_id = tenant.org_id
    scope_facility_id = _resolve_facility_scope(facility_id, x_facility_id)
    ctx = _OrgSFContext(db, org_id)

    now = datetime.now(timezone.utc)
    start = datetime.strptime(start_date, "%Y-%m-%d").date() if start_date else (now - timedelta(days=90)).date()
    end = datetime.strptime(end_date, "%Y-%m-%d").date() if end_date else now.date()

    transition_to_expr = ctx.opp_stage_transition_to_col()
    transition_from_expr = ctx.opp_stage_transition_from_col()

    q_opp_trans = (
        db.query(
            transition_from_expr.label("from_stage_name"),
            transition_to_expr.label("to_stage_name"),
            func.count(OppStageTransition.id).label("cnt"),
        )
        .filter(
            OppStageTransition.organization_id == org_id,
            OppStageTransition.transitioned_at >= start,
            OppStageTransition.transitioned_at <= end + timedelta(days=1),
            transition_from_expr.isnot(None),
        )
    )
    if scope_facility_id is not None:
        # OppStageTransition has no facility column — scope by joining
        # against the facility-scoped opp set.
        scoped_opp_ids = derive_sf_opp_facility(
            db.query(OrganizationSalesforceOpportunity.id).filter(
                OrganizationSalesforceOpportunity.organization_id == org_id,
            ),
            scope_facility_id,
            resolver,
        ).subquery()
        q_opp_trans = q_opp_trans.filter(OppStageTransition.opportunity_id.in_(scoped_opp_ids))
    rows = q_opp_trans.group_by(transition_from_expr, transition_to_expr).all()

    transitions = []
    regressions = 0
    # Build stage_order from the org's opp pipeline tree so custom branches
    # rank correctly for regression detection.
    stage_order = {s.key: s.display_order for s in ctx.funnel_stages_for("Opportunity")}

    for row in rows:
        from_fs = ctx.opp_value_to_funnel.get(row.from_stage_name)
        to_fs = ctx.opp_value_to_funnel.get(row.to_stage_name)
        # Only flag as regression when BOTH endpoints map to a funnel stage
        # AND the new stage is earlier in the funnel.
        is_regression = bool(
            from_fs and to_fs and stage_order.get(to_fs, 0) < stage_order.get(from_fs, 0)
        )

        transitions.append({
            "from_stage_name": row.from_stage_name,
            "to_stage_name": row.to_stage_name,
            "from_funnel_stage": from_fs,
            "to_funnel_stage": to_fs,
            "count": row.cnt,
            "is_regression": is_regression,
        })
        if is_regression:
            regressions += row.cnt

    transitions.sort(key=lambda t: t["count"], reverse=True)

    return {
        "period": {"start": str(start), "end": str(end)},
        "transitions": transitions,
        "total_transitions": sum(t["count"] for t in transitions),
        "regressions": regressions,
    }
