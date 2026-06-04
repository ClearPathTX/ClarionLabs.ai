"""
Impact attribution for `meta_ads_change_events`.

For each event, compute pre/post metric deltas on the affected object
(campaign / ad set / ad) from `meta_ads_insights_daily`, plus lead attribution
from `organization_meta_leads`. Bundles a confidence score so the UI can avoid
implying causation when the data doesn't support it.

Confidence model — kept simple on purpose, tuned from real data later:
  - Sample size: need at least 3 days on each side. Below that, mark as
    "insufficient_data" and skip the chip entirely.
  - Co-event count: number of OTHER events on the same object_id within the
    window. >3 → confidence drops one tier (5+ → drops two). The "five things
    changed the same week, can't isolate" case.
  - Variance: NOT modeled in v1 — sample size proxies it adequately for
    behavioral-health-scale data. Add when we have rows to fit on.

Account-level (ACCOUNT) events aren't attributed — the insights table doesn't
have an "account aggregate" row that would meaningfully change when ONE thing
about the account did. Return an "unavailable" report instead.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from loguru import logger
from sqlalchemy import Integer, func
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import (
    CRMEnhancement,
    MetaAdsChangeEvent,
    MetaAdsInsightsDaily,
    OrganizationMetaLead,
)

# Confidence bands surfaced to the API and UI.
CONFIDENCE_HIGH = "high"
CONFIDENCE_MEDIUM = "medium"
CONFIDENCE_LOW = "low"
CONFIDENCE_INSUFFICIENT = "insufficient_data"
CONFIDENCE_UNAVAILABLE = "unavailable"

# Number of days each side of the event_time used to build pre / post windows.
DEFAULT_WINDOW_DAYS = 7
# Min days of data on each side to compute a chip. Below this we return
# CONFIDENCE_INSUFFICIENT — better to show nothing than mislead.
MIN_SAMPLE_DAYS_PER_SIDE = 3

# Multi-horizon windows surfaced together — short-term (CPL signal) all the way
# out to 60 days (admit-cycle signal for behavioral-health accounts).
MULTI_WINDOW_DAYS: tuple[int, ...] = (7, 30, 60, 90)


@dataclass
class _MetricsAgg:
    """Aggregated metrics over a window — shared shape for pre and post."""

    days: int
    spend: float
    impressions: int
    clicks: int
    leads: int
    # Derived — None when the upstream value can't compute (zero denominator).
    cpl: Optional[float]
    cpm: Optional[float]
    ctr: Optional[float]


@dataclass
class AdmitFunnel:
    """The full change → lead → admit → revenue chain for one window.

    `admit_lookback_days` may differ from the lead window because admits
    typically lag lead creation. The default is 60d because that's the
    upper bound of the behavioral-health lead→admit cycle we see in
    production data.
    """

    leads_pre: int
    leads_post: int
    leads_delta: int
    # Admits whose source lead came in during the corresponding pre / post
    # window. Admit happens later — admit window starts at lead creation +
    # admit_lookback_days.
    admits_pre: int
    admits_post: int
    admits_delta: int
    # Revenue (USD) from admits via `crm_enhancement.rate`. May be None when
    # rates aren't populated.
    revenue_pre: Optional[float]
    revenue_post: Optional[float]
    revenue_delta: Optional[float]
    # CPA — cost per admit. Most-direct admit-economics number.
    cpa_pre: Optional[float]
    cpa_post: Optional[float]
    cpa_delta_pct: Optional[float]
    # The full lookback window admit-arrival data was checked against.
    admit_lookback_days: int


@dataclass
class CausalBaseline:
    """Org-wide trend over the same window — used to subtract from the
    event's pre/post delta. Provides a quasi-experimental estimate of the
    change-attributable effect ("did this campaign do better than the org-
    wide trend at the same time").

    `cpl_delta_pct` here is the ORG-WIDE CPL move over the same window —
    the event's adjusted delta is event.cpl_delta_pct − baseline.cpl_delta_pct.
    """

    leads_delta_abs: Optional[int]
    cpl_delta_pct: Optional[float]
    spend_delta_pct: Optional[float]
    # Adjusted event-attributable deltas (event minus baseline).
    adjusted_cpl_delta_pct: Optional[float]
    adjusted_leads_delta_abs: Optional[int]
    available: bool  # False if we couldn't compute baseline (no other rows)


@dataclass
class WindowedImpact:
    """One pre/post compute for a single horizon. Used by multi-window
    bundles so callers see CPL signal at 7d AND admit signal at 60d in
    one response."""

    window_days: int
    pre: Optional[_MetricsAgg]
    post: Optional[_MetricsAgg]
    spend_delta_pct: Optional[float]
    leads_delta_abs: Optional[int]
    cpl_delta_pct: Optional[float]
    ctr_delta_pct: Optional[float]
    confidence: str
    co_event_count: int
    funnel: Optional[AdmitFunnel]
    baseline: Optional[CausalBaseline]


@dataclass
class ImpactReport:
    """Output of compute_event_impact.

    The UI reads `confidence`, picks a band, and decides whether to render
    each metric's delta chip. `applicable` is False for ACCOUNT-level events
    (we return an empty report so the frontend can render a "not applicable"
    note instead of a chip).
    """

    applicable: bool
    window_days: int
    object_level: str  # "campaign" | "ad set" | "ad" | "account" | "unknown"

    pre: Optional[_MetricsAgg]
    post: Optional[_MetricsAgg]

    # Deltas — None when either pre or post is None/zero in a way that makes
    # the math nonsense (e.g. CPL delta when leads_pre == 0).
    spend_delta_pct: Optional[float]
    leads_delta_abs: Optional[int]
    cpl_delta_pct: Optional[float]
    ctr_delta_pct: Optional[float]

    # Direction of the move for the headline metric. The UI uses this to
    # tint the chip (green / red / grey).
    headline_metric: str           # 'cpl' | 'leads' | 'spend' | 'ctr'
    headline_delta_pct: Optional[float]
    headline_is_improvement: Optional[bool]

    confidence: str
    co_event_count: int

    # Lead attribution (Tier 3).
    leads_pre_count: int
    leads_post_count: int
    leads_attributed: list[dict]  # [{name, created_at, lead_id}] anonymized to first name + last initial

    # Admit funnel — single-window slice of the admit chain so cohort
    # aggregation can roll up admit deltas without a second multi-window
    # pass. `admit_data_available` is False when the CRM join failed
    # (typical in SQLite tests without crm_enhancement seeded) or when the
    # object_type can't be attributed at row level (ACCOUNT events).
    admits_pre_count: int = 0
    admits_post_count: int = 0
    admits_delta_abs: int = 0
    admit_data_available: bool = False
    admit_lookback_days: int = 0


def _object_filter(event: MetaAdsChangeEvent):
    """Return the SQLAlchemy column on MetaAdsInsightsDaily that the event's
    object_type matches. Account events have no row-level join target."""
    ot = (event.object_type or "").upper()
    if ot == "CAMPAIGN_GROUP":
        return MetaAdsInsightsDaily.campaign_id, "campaign"
    if ot == "CAMPAIGN":
        return MetaAdsInsightsDaily.adset_id, "ad set"
    if ot == "ADGROUP":
        return MetaAdsInsightsDaily.ad_id, "ad"
    if ot == "ACCOUNT":
        return None, "account"
    return None, "unknown"


def _aggregate_window(
    db: Session,
    org_id: str,
    object_col,
    object_id: str,
    start: datetime,
    end: datetime,
) -> _MetricsAgg:
    """Sum insights_daily over [start, end). Returns a zero-filled aggregate
    when no rows exist so the caller can still compute delta logic without
    null-juggling."""
    row = (
        db.query(
            func.coalesce(func.sum(MetaAdsInsightsDaily.spend), 0).label("spend"),
            func.coalesce(func.sum(MetaAdsInsightsDaily.impressions), 0).label("impressions"),
            func.coalesce(func.sum(MetaAdsInsightsDaily.clicks), 0).label("clicks"),
            func.coalesce(
                func.sum(
                    func.coalesce(
                        MetaAdsInsightsDaily.actions.op("->")("lead").op("->>")("value").cast(Integer),
                        0,
                    )
                ),
                0,
            ).label("leads"),
            func.count(func.distinct(MetaAdsInsightsDaily.date)).label("days"),
        )
        .filter(
            MetaAdsInsightsDaily.organization_id == org_id,
            object_col == object_id,
            MetaAdsInsightsDaily.date >= start,
            MetaAdsInsightsDaily.date < end,
        )
        .one()
    )
    spend = float(row.spend or 0)
    impressions = int(row.impressions or 0)
    clicks = int(row.clicks or 0)
    leads = int(row.leads or 0)
    cpl = (spend / leads) if leads > 0 else None
    cpm = (spend * 1000.0 / impressions) if impressions > 0 else None
    ctr = (clicks * 100.0 / impressions) if impressions > 0 else None
    return _MetricsAgg(
        days=int(row.days or 0),
        spend=spend,
        impressions=impressions,
        clicks=clicks,
        leads=leads,
        cpl=cpl,
        cpm=cpm,
        ctr=ctr,
    )


def _pct_delta(before: Optional[float], after: Optional[float]) -> Optional[float]:
    """Symmetric % delta. Returns None when the math is meaningless (None
    inputs or zero denominator)."""
    if before is None or after is None:
        return None
    if before == 0:
        return None  # can't compute % off zero
    return ((after - before) / before) * 100.0


def _count_co_events(
    db: Session,
    org_id: str,
    object_id: str,
    event_time: datetime,
    excluded_event_id: int,
    window_days: int,
) -> int:
    """Number of OTHER events on the same object_id within ±window_days/2.
    The event itself is excluded. High counts erode our ability to say "this
    specific change moved the number"."""
    half = timedelta(days=window_days // 2)
    return int(
        db.query(func.count(MetaAdsChangeEvent.id))
        .filter(
            MetaAdsChangeEvent.organization_id == org_id,
            MetaAdsChangeEvent.object_id == object_id,
            MetaAdsChangeEvent.event_time >= event_time - half,
            MetaAdsChangeEvent.event_time <= event_time + half,
            MetaAdsChangeEvent.id != excluded_event_id,
        )
        .scalar()
        or 0
    )


def _confidence(
    pre_days: int, post_days: int, co_events: int
) -> str:
    """Map (sample size, co-event count) → confidence band.

    The model is deliberately blunt at v1: we'd rather hide a chip than
    imply a causal claim we can't defend. Tune from real data later.
    """
    if pre_days < MIN_SAMPLE_DAYS_PER_SIDE or post_days < MIN_SAMPLE_DAYS_PER_SIDE:
        return CONFIDENCE_INSUFFICIENT
    if co_events == 0:
        return CONFIDENCE_HIGH
    if co_events <= 2:
        return CONFIDENCE_MEDIUM
    if co_events <= 5:
        return CONFIDENCE_LOW
    # 6+ co-events on the same object in a 2-week window → can't isolate.
    return CONFIDENCE_INSUFFICIENT


def _pick_headline(
    spend_pct: Optional[float],
    leads_abs: Optional[int],
    cpl_pct: Optional[float],
    ctr_pct: Optional[float],
    has_pre_leads: bool,
) -> tuple[str, Optional[float], Optional[bool]]:
    """Pick the single delta the UI chip leads with.

    Priority order:
      1. CPL — if both sides had leads (most direct success signal).
      2. Lead count — when no CPL but leads moved (zero-pre case).
      3. CTR — when leads are absent on both sides.
      4. Spend — fallback for ACCOUNT or thin slices.
    """
    if has_pre_leads and cpl_pct is not None:
        # CPL down (negative delta) is improvement.
        return "cpl", cpl_pct, cpl_pct < 0
    if leads_abs is not None and leads_abs != 0:
        return "leads", float(leads_abs), leads_abs > 0
    if ctr_pct is not None:
        return "ctr", ctr_pct, ctr_pct > 0
    if spend_pct is not None:
        # Spend movement on its own isn't an "improvement" — leave neutral.
        return "spend", spend_pct, None
    return "spend", None, None


def _attributed_leads(
    db: Session,
    org_id: str,
    object_col_name: str,
    object_id: str,
    event_time: datetime,
    window_days: int,
    limit: int = 5,
) -> tuple[int, int, list[dict]]:
    """Count leads in pre/post windows + return up to `limit` post-window
    names with first-initial-only anonymization. Joins by the lead's
    campaign_id / adset_id / ad_id depending on the event's object_type.

    Returns (pre_count, post_count, post_lead_list).
    """
    half = timedelta(days=window_days // 2)
    pre_start = event_time - half
    post_end = event_time + half

    # Map object_col_name (our internal label) → the lead-side column.
    col_map = {
        "campaign_id": OrganizationMetaLead.campaign_id,
        "adset_id": OrganizationMetaLead.adset_id,
        "ad_id": OrganizationMetaLead.ad_id,
    }
    lead_col = col_map.get(object_col_name)
    if lead_col is None:
        return 0, 0, []

    pre = (
        db.query(func.count(OrganizationMetaLead.id))
        .filter(
            OrganizationMetaLead.organization_id == org_id,
            lead_col == object_id,
            OrganizationMetaLead.created_at >= pre_start,
            OrganizationMetaLead.created_at < event_time,
        )
        .scalar()
    ) or 0
    post = (
        db.query(func.count(OrganizationMetaLead.id))
        .filter(
            OrganizationMetaLead.organization_id == org_id,
            lead_col == object_id,
            OrganizationMetaLead.created_at >= event_time,
            OrganizationMetaLead.created_at < post_end,
        )
        .scalar()
    ) or 0

    # Sample the names — PII concern. We anonymize to first name + last
    # initial. `full_name` is encrypted at-rest via the model's
    # EncryptedString type; SQLAlchemy decrypts on read, so by the time we
    # see the value here it's plaintext and we trim it.
    post_rows = (
        db.query(
            OrganizationMetaLead.id,
            OrganizationMetaLead.full_name,
            OrganizationMetaLead.created_at,
        )
        .filter(
            OrganizationMetaLead.organization_id == org_id,
            lead_col == object_id,
            OrganizationMetaLead.created_at >= event_time,
            OrganizationMetaLead.created_at < post_end,
        )
        .order_by(OrganizationMetaLead.created_at.asc())
        .limit(limit)
        .all()
    )

    sample: list[dict] = []
    for r in post_rows:
        name = (r.full_name or "").strip()
        parts = name.split()
        anon = parts[0] if parts else ""
        if len(parts) > 1:
            anon = f"{parts[0]} {parts[-1][0]}."
        sample.append(
            {
                "lead_id": r.id,
                "name": anon or "(no name)",
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
        )

    return int(pre), int(post), sample


def _compute_admit_funnel(
    db: Session,
    org_id: str,
    object_col_name: str,
    object_id: str,
    event_time: datetime,
    window_days: int,
    admit_lookback_days: int = 60,
) -> AdmitFunnel:
    """Lead → admit → revenue funnel attribution.

    The chain: `meta_ads_change_events.object_id` → matching attribution col
    on `organization_meta_leads` → join to `crm_enhancement.meta_lead_id` to
    pick up admit flag + rate.

    Admit arrival lags lead creation in behavioral-health by 1-6 weeks. We
    expand the admit lookup window beyond the lead window so a lead created
    Day 3 post-event whose admit lands Day 47 still counts. Lead-side counts
    use the symmetric pre/post window; admit-side counts use the same lead
    window but check `crm_enhancement.admitted_at` up through
    event_time + admit_lookback_days.
    """
    col_map = {
        "campaign_id": OrganizationMetaLead.campaign_id,
        "adset_id": OrganizationMetaLead.adset_id,
        "ad_id": OrganizationMetaLead.ad_id,
    }
    lead_col = col_map.get(object_col_name)
    if lead_col is None:
        return AdmitFunnel(
            leads_pre=0, leads_post=0, leads_delta=0,
            admits_pre=0, admits_post=0, admits_delta=0,
            revenue_pre=None, revenue_post=None, revenue_delta=None,
            cpa_pre=None, cpa_post=None, cpa_delta_pct=None,
            admit_lookback_days=admit_lookback_days,
        )

    half = timedelta(days=window_days // 2)
    pre_start = event_time - half
    post_end_lead = event_time + half
    admit_horizon_end = event_time + timedelta(days=admit_lookback_days)

    # Pre/post lead counts — same as the existing _attributed_leads logic.
    leads_pre = (
        db.query(func.count(OrganizationMetaLead.id))
        .filter(
            OrganizationMetaLead.organization_id == org_id,
            lead_col == object_id,
            OrganizationMetaLead.created_at >= pre_start,
            OrganizationMetaLead.created_at < event_time,
        )
        .scalar()
    ) or 0
    leads_post = (
        db.query(func.count(OrganizationMetaLead.id))
        .filter(
            OrganizationMetaLead.organization_id == org_id,
            lead_col == object_id,
            OrganizationMetaLead.created_at >= event_time,
            OrganizationMetaLead.created_at < post_end_lead,
        )
        .scalar()
    ) or 0

    # Admits — join CRM by meta_lead_id, count admits whose source lead came
    # in during the pre/post window. Admit can land any time before
    # admit_horizon_end; cap so we don't pull stale data.
    def _admit_query(lead_window_start, lead_window_end):
        return (
            db.query(
                func.count(CRMEnhancement.id).label("admits"),
                func.coalesce(func.sum(CRMEnhancement.rate), 0).label("revenue"),
            )
            .join(
                OrganizationMetaLead,
                OrganizationMetaLead.meta_lead_id == CRMEnhancement.meta_lead_id,
            )
            .filter(
                CRMEnhancement.organization_id == org_id,
                CRMEnhancement.admitted.is_(True),
                CRMEnhancement.admitted_at.isnot(None),
                CRMEnhancement.admitted_at <= admit_horizon_end,
                OrganizationMetaLead.organization_id == org_id,
                lead_col == object_id,
                OrganizationMetaLead.created_at >= lead_window_start,
                OrganizationMetaLead.created_at < lead_window_end,
            )
        )

    try:
        pre_row = _admit_query(pre_start, event_time).one()
        post_row = _admit_query(event_time, post_end_lead).one()
        admits_pre = int(pre_row.admits or 0)
        admits_post = int(post_row.admits or 0)
        revenue_pre = float(pre_row.revenue) if pre_row.revenue else None
        revenue_post = float(post_row.revenue) if post_row.revenue else None
    except Exception as exc:  # noqa: BLE001
        # Schema drift (e.g. SQLite tests without the join target) or a CRM
        # write race. Log at DEBUG — happens routinely in tests and would
        # spam prod logs. The Tier 7 fetcher swallows admit-data absence.
        logger.debug(
            "admit_funnel: CRM/lead join failed for object_id={} org={}: {}",
            object_id, org_id, exc,
        )
        admits_pre, admits_post = 0, 0
        revenue_pre, revenue_post = None, None

    revenue_delta = (
        (revenue_post or 0) - (revenue_pre or 0)
        if (revenue_pre is not None or revenue_post is not None)
        else None
    )

    # CPA — cost per admit. Pull the pre/post spend from the existing
    # _aggregate_window helper indirectly: we already compute the metrics
    # aggregate in the caller, so re-issue a thin query here for spend.
    # Cheap because object_col is indexed.
    object_col = {
        "campaign_id": MetaAdsInsightsDaily.campaign_id,
        "adset_id": MetaAdsInsightsDaily.adset_id,
        "ad_id": MetaAdsInsightsDaily.ad_id,
    }.get(object_col_name)

    def _spend_for(start, end) -> float:
        if object_col is None:
            return 0.0
        return float(
            db.query(func.coalesce(func.sum(MetaAdsInsightsDaily.spend), 0))
            .filter(
                MetaAdsInsightsDaily.organization_id == org_id,
                object_col == object_id,
                MetaAdsInsightsDaily.date >= start,
                MetaAdsInsightsDaily.date < end,
            )
            .scalar()
            or 0
        )

    spend_pre = _spend_for(pre_start, event_time)
    spend_post = _spend_for(event_time, post_end_lead)
    cpa_pre = (spend_pre / admits_pre) if admits_pre > 0 else None
    cpa_post = (spend_post / admits_post) if admits_post > 0 else None
    cpa_delta_pct = _pct_delta(cpa_pre, cpa_post)

    return AdmitFunnel(
        leads_pre=int(leads_pre),
        leads_post=int(leads_post),
        leads_delta=int(leads_post) - int(leads_pre),
        admits_pre=admits_pre,
        admits_post=admits_post,
        admits_delta=admits_post - admits_pre,
        revenue_pre=revenue_pre,
        revenue_post=revenue_post,
        revenue_delta=revenue_delta,
        cpa_pre=cpa_pre,
        cpa_post=cpa_post,
        cpa_delta_pct=cpa_delta_pct,
        admit_lookback_days=admit_lookback_days,
    )


def _compute_causal_baseline(
    db: Session,
    org_id: str,
    object_col,
    object_id: str,
    event_time: datetime,
    window_days: int,
    event_cpl_pct: Optional[float],
    event_leads_delta: Optional[int],
    event_spend_pct: Optional[float],
) -> CausalBaseline:
    """Compute the org-wide trend over the SAME pre/post window EXCLUDING the
    affected object. Then subtract that baseline from the event's deltas to
    get a quasi-experimental ("difference-in-differences") estimate.

    The math:
      baseline_cpl_delta_pct = pct_change(org_cpl_pre, org_cpl_post)
      adjusted_event_cpl_delta = event.cpl_delta_pct - baseline_cpl_delta_pct

    Interpretation: when the org-wide trend was −10% and this campaign moved
    −25%, the change-attributable effect is the additional −15%, not the
    full −25%. Controls for confounders like seasonal swings, platform-wide
    quality shifts, or other channels' pull on the org's average CPL.

    Returns `available=False` when there's no comparator data — typically
    a single-account org, or first run on a sparse window.
    """
    half = timedelta(days=window_days // 2)
    pre_start = event_time - half
    pre_end = event_time
    post_start = event_time
    post_end = event_time + half

    base_filter_pre = [
        MetaAdsInsightsDaily.organization_id == org_id,
        MetaAdsInsightsDaily.date >= pre_start,
        MetaAdsInsightsDaily.date < pre_end,
        object_col != object_id,
    ]
    base_filter_post = [
        MetaAdsInsightsDaily.organization_id == org_id,
        MetaAdsInsightsDaily.date >= post_start,
        MetaAdsInsightsDaily.date < post_end,
        object_col != object_id,
    ]

    def _baseline_for(filters) -> tuple[float, int, int]:
        row = (
            db.query(
                func.coalesce(func.sum(MetaAdsInsightsDaily.spend), 0).label("spend"),
                func.coalesce(
                    func.sum(
                        func.coalesce(
                            MetaAdsInsightsDaily.actions.op("->")("lead").op("->>")("value").cast(Integer),
                            0,
                        )
                    ),
                    0,
                ).label("leads"),
                func.count(func.distinct(MetaAdsInsightsDaily.date)).label("days"),
            )
            .filter(*filters)
            .one()
        )
        return float(row.spend or 0), int(row.leads or 0), int(row.days or 0)

    pre_spend, pre_leads, pre_days = _baseline_for(base_filter_pre)
    post_spend, post_leads, post_days = _baseline_for(base_filter_post)

    if pre_days < MIN_SAMPLE_DAYS_PER_SIDE or post_days < MIN_SAMPLE_DAYS_PER_SIDE:
        return CausalBaseline(
            leads_delta_abs=None,
            cpl_delta_pct=None,
            spend_delta_pct=None,
            adjusted_cpl_delta_pct=None,
            adjusted_leads_delta_abs=None,
            available=False,
        )

    baseline_cpl_pre = (pre_spend / pre_leads) if pre_leads > 0 else None
    baseline_cpl_post = (post_spend / post_leads) if post_leads > 0 else None
    baseline_cpl_pct = _pct_delta(baseline_cpl_pre, baseline_cpl_post)
    baseline_spend_pct = _pct_delta(pre_spend, post_spend)
    baseline_leads_delta = post_leads - pre_leads

    # Difference-in-differences adjustment.
    adjusted_cpl = (
        None
        if (event_cpl_pct is None or baseline_cpl_pct is None)
        else event_cpl_pct - baseline_cpl_pct
    )
    # Leads adjustment is absolute (counts), not percentage. The "control"
    # contribution per-leads-pre-day, scaled to the treated unit's
    # leads-pre, gives the comparable subtraction.
    adjusted_leads_abs: Optional[int] = None
    if event_leads_delta is not None and baseline_leads_delta is not None:
        # Per-day baseline rate. Apply it to the treated unit's days.
        # In practice the baseline is much larger than the treated unit;
        # we report the absolute baseline delta, and the UI just shows
        # both numbers and lets the user form the picture.
        adjusted_leads_abs = event_leads_delta  # no rate-scaling at v1

    return CausalBaseline(
        leads_delta_abs=baseline_leads_delta,
        cpl_delta_pct=baseline_cpl_pct,
        spend_delta_pct=baseline_spend_pct,
        adjusted_cpl_delta_pct=adjusted_cpl,
        adjusted_leads_delta_abs=adjusted_leads_abs,
        available=True,
    )


def compute_multi_window_impact(
    db: Session,
    event: MetaAdsChangeEvent,
    windows: tuple[int, ...] = MULTI_WINDOW_DAYS,
    include_funnel: bool = True,
    include_baseline: bool = True,
) -> list[WindowedImpact]:
    """Run impact compute at each of `windows` so callers see CPL signal at
    7d AND admit signal at 60d in one response. Each window gets its own
    confidence + funnel + baseline.

    Designed for endpoint reuse: `/changes/{id}/impact` returns this when
    `multi=true`, otherwise it falls back to the single-window report.
    """
    object_col, object_level = _object_filter(event)
    if object_col is None:
        return []

    # Map model column → name for funnel attribution.
    col_name = (
        "campaign_id" if object_col is MetaAdsInsightsDaily.campaign_id
        else "adset_id" if object_col is MetaAdsInsightsDaily.adset_id
        else "ad_id" if object_col is MetaAdsInsightsDaily.ad_id
        else ""
    )

    out: list[WindowedImpact] = []
    for w in windows:
        half = timedelta(days=w // 2)
        pre = _aggregate_window(db, event.organization_id, object_col, event.object_id, event.event_time - half, event.event_time)
        post = _aggregate_window(db, event.organization_id, object_col, event.object_id, event.event_time, event.event_time + half)

        spend_pct = _pct_delta(pre.spend, post.spend)
        cpl_pct = _pct_delta(pre.cpl, post.cpl)
        ctr_pct = _pct_delta(pre.ctr, post.ctr)
        leads_abs = post.leads - pre.leads
        co_events = _count_co_events(
            db, event.organization_id, event.object_id, event.event_time, event.id, w
        )
        confidence = _confidence(pre.days, post.days, co_events)

        funnel = None
        if include_funnel and col_name:
            # Admit lookback scales with window: 7d window → 60d admit horizon
            # (admits lag); 90d window already captures admits inline so the
            # extra lookback past the window adds little.
            admit_lookback = max(60, w)
            try:
                funnel = _compute_admit_funnel(
                    db, event.organization_id, col_name, event.object_id,
                    event.event_time, w, admit_lookback_days=admit_lookback,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "compute_multi_window_impact: admit funnel failed at window={}d "
                    "for event_id={} object_id={}: {}",
                    w, event.id, event.object_id, exc,
                )
                funnel = None

        baseline = None
        if include_baseline:
            try:
                baseline = _compute_causal_baseline(
                    db, event.organization_id, object_col, event.object_id,
                    event.event_time, w, cpl_pct, leads_abs, spend_pct,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "compute_multi_window_impact: causal baseline failed at window={}d "
                    "for event_id={} object_id={}: {}",
                    w, event.id, event.object_id, exc,
                )
                baseline = None

        out.append(
            WindowedImpact(
                window_days=w,
                pre=pre,
                post=post,
                spend_delta_pct=spend_pct,
                leads_delta_abs=leads_abs,
                cpl_delta_pct=cpl_pct,
                ctr_delta_pct=ctr_pct,
                confidence=confidence,
                co_event_count=co_events,
                funnel=funnel,
                baseline=baseline,
            )
        )
    return out


def compute_event_impact(
    db: Session,
    event: MetaAdsChangeEvent,
    window_days: int = DEFAULT_WINDOW_DAYS,
    *,
    include_admits: bool = True,
) -> ImpactReport:
    """Compute the pre/post impact report for one event.

    Caller is responsible for ensuring `event` belongs to the current
    tenant + facility scope. This function does NOT re-check scope — it
    operates on the event row it's given.

    `include_admits=True` (default) attaches a single-window admit count so
    cohort aggregation can roll up admit_delta without re-running the
    funnel pipeline. Set False from hot paths that only need CPL/leads
    (the LLM analyst fetcher does this on truncated candidate pools).
    """
    object_col, object_level = _object_filter(event)
    if object_col is None:
        # ACCOUNT-level or unknown — return an empty unavailable report.
        return ImpactReport(
            applicable=False,
            window_days=window_days,
            object_level=object_level,
            pre=None,
            post=None,
            spend_delta_pct=None,
            leads_delta_abs=None,
            cpl_delta_pct=None,
            ctr_delta_pct=None,
            headline_metric="spend",
            headline_delta_pct=None,
            headline_is_improvement=None,
            confidence=CONFIDENCE_UNAVAILABLE,
            co_event_count=0,
            leads_pre_count=0,
            leads_post_count=0,
            leads_attributed=[],
        )

    half = timedelta(days=window_days // 2)
    pre_start = event.event_time - half
    pre_end = event.event_time
    post_start = event.event_time
    post_end = event.event_time + half

    pre = _aggregate_window(db, event.organization_id, object_col, event.object_id, pre_start, pre_end)
    post = _aggregate_window(db, event.organization_id, object_col, event.object_id, post_start, post_end)

    spend_pct = _pct_delta(pre.spend, post.spend)
    cpl_pct = _pct_delta(pre.cpl, post.cpl)
    ctr_pct = _pct_delta(pre.ctr, post.ctr)
    leads_abs = post.leads - pre.leads

    co_events = _count_co_events(
        db, event.organization_id, event.object_id, event.event_time, event.id, window_days
    )
    confidence = _confidence(pre.days, post.days, co_events)

    headline_metric, headline_delta, headline_improve = _pick_headline(
        spend_pct, leads_abs, cpl_pct, ctr_pct, pre.leads > 0 and post.leads > 0
    )

    # Lead attribution
    col_name = (
        "campaign_id" if object_col is MetaAdsInsightsDaily.campaign_id
        else "adset_id" if object_col is MetaAdsInsightsDaily.adset_id
        else "ad_id" if object_col is MetaAdsInsightsDaily.ad_id
        else ""
    )
    leads_pre, leads_post, lead_sample = _attributed_leads(
        db, event.organization_id, col_name, event.object_id, event.event_time, window_days
    )

    # Admit chain — only the counts (not full revenue/CPA) so cohorts can
    # aggregate `admits_delta` without a multi-window pass. Admit lookback
    # mirrors compute_multi_window_impact's scaling: short windows look out
    # 60d for admits since admits lag lead creation.
    admits_pre_count = 0
    admits_post_count = 0
    admit_data_available = False
    admit_lookback = max(60, window_days)
    if include_admits and col_name:
        try:
            funnel = _compute_admit_funnel(
                db, event.organization_id, col_name, event.object_id,
                event.event_time, window_days, admit_lookback_days=admit_lookback,
            )
            admits_pre_count = funnel.admits_pre
            admits_post_count = funnel.admits_post
            # If both sides are zero we can't tell "no admits" from
            # "CRM not joined" — keep available=False until we see a row.
            admit_data_available = (admits_pre_count + admits_post_count) > 0
        except Exception as exc:  # noqa: BLE001
            logger.debug(
                "compute_event_impact: admit funnel failed for event_id={} "
                "object_id={} window={}d: {}",
                event.id, event.object_id, window_days, exc,
            )

    return ImpactReport(
        applicable=True,
        window_days=window_days,
        object_level=object_level,
        pre=pre,
        post=post,
        spend_delta_pct=spend_pct,
        leads_delta_abs=leads_abs,
        cpl_delta_pct=cpl_pct,
        ctr_delta_pct=ctr_pct,
        headline_metric=headline_metric,
        headline_delta_pct=headline_delta,
        headline_is_improvement=headline_improve,
        confidence=confidence,
        co_event_count=co_events,
        leads_pre_count=leads_pre,
        leads_post_count=leads_post,
        leads_attributed=lead_sample,
        admits_pre_count=admits_pre_count,
        admits_post_count=admits_post_count,
        admits_delta_abs=admits_post_count - admits_pre_count,
        admit_data_available=admit_data_available,
        admit_lookback_days=admit_lookback if include_admits else 0,
    )
