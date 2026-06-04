"""
Meta Ads Change Events API.

Surfaces rows from `meta_ads_change_events` (Meta's Activity Log / Change
History — populated by the Meta Ads Pipeline, separate repo) for the
dashboard's new "Changes" tab and the annotation overlays in Phase 2.

Endpoints
- GET /meta/dashboard/changes              → paginated activity feed + facets
- GET /meta/dashboard/changes/summary      → counts by day / object type / event type
- GET /meta/dashboard/changes/{event_id}   → single event + 14-day metric slice
- GET /meta/dashboard/changes/health       → pipeline freshness for ops UI

All endpoints scope to `tenant.org_id`. The table also has RLS enforced
via `get_db()` so any future bypass still cannot cross tenants.

The model docstring at `MetaAdsChangeEvent` documents the legacy
`object_type` naming — we translate it before the response leaves this
module so the frontend never sees CAMPAIGN_GROUP / ADGROUP.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import Integer, and_, func, or_
from sqlalchemy.orm import Session

from app.core.facility_context import FacilityContext, get_facility_context
from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    MetaAdsAd,
    MetaAdsAdSet,
    MetaAdsCampaign,
    MetaAdsChangeEvent,
    MetaAdsCreative,
    MetaAdsInsightsDaily,
    OrganizationMetaAdsAccount,
)
from app.routes.meta_api import (
    _apply_meta_facility_scope,
    _facility_meta_scope,
    _strip_act,
)
from app.services.meta_change_event_renderer import (
    safe_payload,
    classify_significance,
    render_event,
    significance_high_patterns,
    translate_object_type,
)
from app.services.meta_change_cohort import compute_cohorts, CohortStats
from app.services.meta_change_impact import (
    DEFAULT_WINDOW_DAYS,
    MULTI_WINDOW_DAYS,
    AdmitFunnel,
    CausalBaseline,
    ImpactReport,
    WindowedImpact,
    compute_event_impact,
    compute_multi_window_impact,
)
from app.services.meta_change_trajectory import compute_account_trajectory

router = APIRouter(prefix="/meta/dashboard/changes", tags=["Meta Ads Change Events"])


# =============================================================================
# Response models
# =============================================================================


class ChangeEventDiff(BaseModel):
    field: str
    before: Any = None
    after: Any = None


class ChangeEventRow(BaseModel):
    """One row in the activity feed."""

    id: int
    event_time: datetime
    event_type: str
    translated_event_type: Optional[str] = None
    object_id: str
    object_type_raw: str
    object_type: str                # translated UI label
    object_name: Optional[str] = None
    actor_id: Optional[str] = None
    actor_name: Optional[str] = None
    account_id: str
    account_name: Optional[str] = None  # joined from organization_meta_ads_accounts
    headline: str
    icon: str
    diff: List[ChangeEventDiff]
    significance: str
    extra_data: Optional[Any] = None
    synced_at: Optional[datetime] = None  # pipeline write time — useful for per-row freshness


class FacetBucket(BaseModel):
    value: str
    label: str
    count: int


class ChangeEventFacets(BaseModel):
    event_types: List[FacetBucket]
    object_types: List[FacetBucket]
    actors: List[FacetBucket]
    significance: List[FacetBucket]


class ChangeEventFeedResponse(BaseModel):
    events: List[ChangeEventRow]
    next_cursor: Optional[int] = None
    has_more: bool
    total_in_window: int
    facets: ChangeEventFacets


class ChangeEventDayBucket(BaseModel):
    date: str  # YYYY-MM-DD
    count: int
    high_count: int
    sample_event_ids: List[int]


class ChangeEventSummaryResponse(BaseModel):
    total: int
    by_day: List[ChangeEventDayBucket]
    by_object_type: List[FacetBucket]
    by_event_type: List[FacetBucket]
    top_actors: List[FacetBucket]
    top_changed_objects: List[FacetBucket]


class MetricSlicePoint(BaseModel):
    date: str
    spend: float
    impressions: int
    clicks: int
    leads: int


class ChangeEventDetailResponse(BaseModel):
    event: ChangeEventRow
    metric_slice: List[MetricSlicePoint]
    metric_slice_object_level: str  # "campaign" | "ad set" | "ad" | "account" | "unavailable"


class ImpactMetrics(BaseModel):
    """One pre/post pair as the API renders it. Optional decimals collapse
    cleanly to nulls in JSON when the upstream math couldn't compute (zero
    denominator, no rows in window, etc.)."""

    days: int
    spend: float
    impressions: int
    clicks: int
    leads: int
    cpl: Optional[float] = None
    cpm: Optional[float] = None
    ctr: Optional[float] = None


class ImpactLead(BaseModel):
    lead_id: int
    name: str
    created_at: Optional[str] = None


class ImpactResponse(BaseModel):
    """Per-event impact report — what the UI chip + detail strip read.

    `applicable=False` for ACCOUNT-level events (no row-level join target
    in insights_daily). UI hides the chip in that case.
    """

    event_id: int
    applicable: bool
    window_days: int
    object_level: str
    pre: Optional[ImpactMetrics] = None
    post: Optional[ImpactMetrics] = None
    spend_delta_pct: Optional[float] = None
    leads_delta_abs: Optional[int] = None
    cpl_delta_pct: Optional[float] = None
    ctr_delta_pct: Optional[float] = None
    headline_metric: str
    headline_delta_pct: Optional[float] = None
    headline_is_improvement: Optional[bool] = None
    confidence: str   # high | medium | low | insufficient_data | unavailable
    co_event_count: int
    leads_pre_count: int
    leads_post_count: int
    leads_attributed: List[ImpactLead] = []
    # Admit chain — single-window counts so the UI can show "X admits" in
    # the cohort row without forcing a separate /funnel call. Zero with
    # admit_data_available=False means the CRM join returned nothing (typical
    # for new accounts, SQLite tests, or pre-CRM-enhancement data).
    admits_pre_count: int = 0
    admits_post_count: int = 0
    admits_delta_abs: int = 0
    admit_data_available: bool = False
    admit_lookback_days: int = 0


class AdmitFunnelModel(BaseModel):
    leads_pre: int
    leads_post: int
    leads_delta: int
    admits_pre: int
    admits_post: int
    admits_delta: int
    revenue_pre: Optional[float] = None
    revenue_post: Optional[float] = None
    revenue_delta: Optional[float] = None
    cpa_pre: Optional[float] = None
    cpa_post: Optional[float] = None
    cpa_delta_pct: Optional[float] = None
    admit_lookback_days: int


class CausalBaselineModel(BaseModel):
    leads_delta_abs: Optional[int] = None
    cpl_delta_pct: Optional[float] = None
    spend_delta_pct: Optional[float] = None
    adjusted_cpl_delta_pct: Optional[float] = None
    adjusted_leads_delta_abs: Optional[int] = None
    available: bool


class WindowedImpactModel(BaseModel):
    window_days: int
    pre: Optional[ImpactMetrics] = None
    post: Optional[ImpactMetrics] = None
    spend_delta_pct: Optional[float] = None
    leads_delta_abs: Optional[int] = None
    cpl_delta_pct: Optional[float] = None
    ctr_delta_pct: Optional[float] = None
    confidence: str
    co_event_count: int
    funnel: Optional[AdmitFunnelModel] = None
    baseline: Optional[CausalBaselineModel] = None


class MultiWindowImpactResponse(BaseModel):
    """Pre/post for multiple horizons in one response — backs the window
    selector on the impact chip + the funnel panel in the expanded card."""

    event_id: int
    applicable: bool
    object_level: str
    windows: List[WindowedImpactModel]


class CohortStatsModel(BaseModel):
    event_type: str
    sample_size: int
    high_confidence_count: int
    wins: int
    regressions: int
    no_change: int
    median_cpl_delta_pct: Optional[float] = None
    median_leads_delta_abs: Optional[float] = None
    median_admits_delta_abs: Optional[float] = None
    total_leads_attributed: int
    total_admits_attributed: int
    last_event_at: Optional[datetime] = None


class CohortsResponse(BaseModel):
    cohorts: List[CohortStatsModel]
    window_days: int


class TrajectoryDayModel(BaseModel):
    date: str
    spend: float
    impressions: int
    clicks: int
    leads: int


class TrajectoryChangeModel(BaseModel):
    event_id: int
    event_time: datetime
    object_type: str
    object_id: str
    object_name: Optional[str] = None
    actor_name: Optional[str] = None
    event_type: str
    significance: str
    headline: str


class CumulativeStateModel(BaseModel):
    days: int
    net_spend_delta_pct: Optional[float] = None
    net_leads_delta_abs: int
    net_cpl_delta_pct: Optional[float] = None
    total_high_impact_changes: int
    total_changes: int


class AccountTrajectoryResponse(BaseModel):
    series: List[TrajectoryDayModel]
    changes: List[TrajectoryChangeModel]
    cumulative: CumulativeStateModel
    window_days: int


class RankedImpactRow(BaseModel):
    """One row of the /changes/ranked feed — flattened event + impact
    summary so the OverviewTab panel renders without a second roundtrip."""

    event_id: int
    event_time: datetime
    event_type: str
    object_id: str
    object_type: str            # translated UI label
    object_name: Optional[str] = None
    actor_name: Optional[str] = None
    account_id: str
    account_name: Optional[str] = None
    headline: str
    icon: str
    significance: str
    confidence: str
    headline_metric: str
    headline_delta_pct: Optional[float] = None
    headline_is_improvement: Optional[bool] = None
    leads_delta_abs: Optional[int] = None
    impact_magnitude: float    # absolute score used to rank (computed server-side)


class RankedImpactResponse(BaseModel):
    events: List[RankedImpactRow]
    window_days: int
    total_considered: int      # how many high-significance events we scored


class ActorScorecard(BaseModel):
    """One actor's activity + impact summary over the window.

    Used by the Changes tab "Top operators" panel. `wins` / `regressions`
    counts events where the actor's high-significance changes had impact
    chips pointing in the helpful / harmful direction respectively. These
    aren't causal proofs — they're correlations the user can drill into.
    """

    actor_id: Optional[str] = None
    actor_name: str
    total_changes: int
    high_impact_changes: int
    wins: int               # changes whose headline metric improved
    regressions: int        # changes whose headline metric got worse
    top_event_type: Optional[str] = None
    last_change_at: Optional[datetime] = None


class ActorScorecardsResponse(BaseModel):
    actors: List[ActorScorecard]
    window_days: int
    total_actors: int       # before truncation


class CampaignPulse(BaseModel):
    """Activity profile of a campaign over the window — used by the sparkline
    overlay on Top Campaigns / CampaignsManagerTable so users see WHICH
    campaigns are getting attention."""

    campaign_id: str
    campaign_name: Optional[str] = None
    account_id: str
    total_changes: int
    high_impact_changes: int
    last_change_at: Optional[datetime] = None
    last_change_actor: Optional[str] = None
    last_change_headline: Optional[str] = None
    # Per-day counts for the sparkline (length = window_days).
    daily_counts: List[int]


class CampaignPulseResponse(BaseModel):
    campaigns: List[CampaignPulse]
    window_days: int


class CreativeAsset(BaseModel):
    """One side of a creative diff. Fields populated best-effort from the
    creative + linked image/video rows."""

    creative_id: Optional[str] = None
    headline: Optional[str] = None
    body: Optional[str] = None
    cta_type: Optional[str] = None
    link_url: Optional[str] = None
    thumbnail_url: Optional[str] = None  # S3-mirrored asset URL or Meta CDN fallback
    media_type: Optional[str] = None
    available: bool = True
    not_available_reason: Optional[str] = None


class CreativeDiffResponse(BaseModel):
    """Old/new creative side-by-side for `creative_updated`-family events.

    `old` may be unavailable if our local mirror only keeps the currently-
    attached creative per ad (Meta's history retention) — the frontend shows
    a "previous version not mirrored" hint in that case.
    """

    event_id: int
    applicable: bool                 # False for non-ADGROUP / non-creative events
    not_applicable_reason: Optional[str] = None
    old: Optional[CreativeAsset] = None
    new: Optional[CreativeAsset] = None


class ChangeSession(BaseModel):
    """A coordinated cluster of changes — N events from the same actor on
    the same account inside K minutes. Surfaces "Alice's Monday optimization"
    as a single feed entry instead of 22 cards."""

    session_id: str               # synthetic, deterministic
    actor_id: Optional[str] = None
    actor_name: str
    account_id: str
    account_name: Optional[str] = None
    started_at: datetime
    ended_at: datetime
    event_count: int
    high_impact_count: int
    # Sample of event ids in the cluster — frontend can pull each for detail
    # without us round-tripping them all up front.
    sample_event_ids: List[int]
    # Distinct objects touched in this session.
    distinct_object_count: int


class ChangeSessionsResponse(BaseModel):
    sessions: List[ChangeSession]
    window_days: int


class ContextField(BaseModel):
    """One key/value pair in the object-context strip rendered on card expand.

    `kind` tags how the UI should render the value:
      - 'text'   → plain string
      - 'money'  → format as $X,XXX.XX (the value is already in dollars)
      - 'status' → pill chip, colored by value (ACTIVE/PAUSED/etc.)
      - 'count'  → number with optional unit
      - 'badge'  → small uppercase chip (objective / media_type / billing_event)
    """

    label: str
    value: Optional[str] = None
    kind: str = "text"
    unit: Optional[str] = None
    hint: Optional[str] = None  # tooltip text


class ChangeEventContextResponse(BaseModel):
    """Snapshot of the object that this event modified — what it looks like NOW.

    Layered above the diff in the expanded card so the user can see the
    current state of the campaign/ad set/ad and immediately reason about
    whether the change matters today. Returns a generic field list (rather
    than a per-type discriminated union) so the UI renders uniformly and we
    can add new fields without a frontend release.
    """

    object_type: str           # canonical UI label
    object_id: str
    object_name: Optional[str] = None
    account_id: str
    account_name: Optional[str] = None
    # Where the object actually lives today — None if not found in our mirror
    # (deleted, never-synced, or a different organization). UI shows a hint
    # explaining absence rather than rendering an empty strip.
    found: bool = True
    not_found_reason: Optional[str] = None
    fields: List[ContextField] = []
    # Lineage breadcrumb — present for ADGROUP/CAMPAIGN events so the user
    # sees the campaign/ad-set hierarchy this object belongs to.
    parent_campaign_name: Optional[str] = None
    parent_campaign_id: Optional[str] = None
    parent_adset_name: Optional[str] = None
    parent_adset_id: Optional[str] = None


class ChangeEventsHealthResponse(BaseModel):
    rows_total: int
    latest_synced_at: Optional[datetime] = None
    latest_event_time: Optional[datetime] = None
    sync_lag_minutes: Optional[int] = None
    is_stale: bool
    stale_threshold_hours: int
    accounts_connected: int
    accounts_with_data: int


# =============================================================================
# Helpers
# =============================================================================


_HIGH_THRESHOLD = "high"


def _window(
    days: Optional[int],
    since: Optional[datetime],
    until: Optional[datetime],
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> tuple[datetime, datetime]:
    """Resolve the time window.

    Precedence (matches `meta_dashboard_v2_api._date_range`):
      1. Explicit `start_date` + `end_date` (YYYY-MM-DD) — used by the Custom
         and All-time picker modes on the dashboard.
      2. Explicit ISO `since` / `until` — kept for detail-level callers.
      3. Rolling `days` lookback — default 30, capped at 180 days (Meta's
         retention max) per the migration spec.

    The table stores TIMESTAMPTZ; we return naive datetimes (UTC-implicit)
    matching the convention used elsewhere in this repo's dashboard layer.
    """
    if start_date and end_date:
        return (
            datetime.strptime(start_date, "%Y-%m-%d"),
            datetime.strptime(end_date, "%Y-%m-%d"),
        )
    end = until or datetime.utcnow()
    if since is not None:
        return since, end
    d = days if days is not None else 30
    return end - timedelta(days=d), end


def _apply_filters(
    query,
    *,
    org_id: str,
    account_id: Optional[str],
    object_id: Optional[str],
    object_ids: Optional[list[str]],
    object_type: Optional[str],
    event_type: Optional[str],
    actor_id: Optional[str],
    significance: Optional[str],
    since: datetime,
    until: datetime,
    search: Optional[str],
    facility_accounts: Optional[list[str]] = None,
    override_campaigns: Optional[list[str]] = None,
):
    """Single composable filter chain shared by feed + summary + facets.

    Epic 12 — `facility_accounts` / `override_campaigns` (from
    `_facility_meta_scope`) narrow rows to the current facility's accounts.
    None = all-facilities (no extra filter). MetaAdsChangeEvent has an
    `account_id` column so the account-side of the scope applies cleanly;
    it has NO `campaign_id` (the level-specific id lives in `object_id`)
    so override-campaign rows on shared accounts are intentionally not
    included — better to under-show audit entries than over-show.
    """
    query = query.filter(
        MetaAdsChangeEvent.organization_id == org_id,
        MetaAdsChangeEvent.event_time >= since,
        MetaAdsChangeEvent.event_time <= until,
    )
    # Apply facility-narrowing BEFORE the user's account_id filter so a
    # facility-scoped user can't escape their scope by passing an account_id
    # that isn't theirs (the AND of both clauses returns zero rows).
    if facility_accounts is not None:
        scope_filters: list = []
        _apply_meta_facility_scope(
            scope_filters, MetaAdsChangeEvent, facility_accounts, override_campaigns or []
        )
        if scope_filters:
            query = query.filter(*scope_filters)
    if account_id:
        query = query.filter(MetaAdsChangeEvent.account_id == account_id)
    if object_id:
        query = query.filter(MetaAdsChangeEvent.object_id == object_id)
    if object_ids:
        query = query.filter(MetaAdsChangeEvent.object_id.in_(object_ids))
    if object_type:
        # Accept either canonical UI label ("campaign") or raw Meta name.
        raw_candidates = _ui_label_to_raw(object_type)
        if raw_candidates:
            query = query.filter(MetaAdsChangeEvent.object_type.in_(raw_candidates))
    if event_type:
        # Substring match — Meta has hundreds of event_type strings and
        # users will type natural keywords like "budget".
        query = query.filter(MetaAdsChangeEvent.event_type.ilike(f"%{event_type}%"))
    if actor_id:
        query = query.filter(MetaAdsChangeEvent.actor_id == actor_id)
    if significance == _HIGH_THRESHOLD:
        # Push significance into SQL via the renderer's prefix lists so the
        # page query already excludes non-HIGH rows. Previously we returned
        # short pages and forced the client to iterate the cursor to fill.
        # Logic mirrors classify_significance:
        #   HIGH ⇔ event_type does NOT startswith any LOW prefix
        #          AND event_type contains any HIGH pattern.
        low_prefixes, high_patterns = significance_high_patterns()
        low_filters = [
            func.lower(MetaAdsChangeEvent.event_type).like(f"{p.lower()}%")
            for p in low_prefixes
        ]
        high_filters = [
            func.lower(MetaAdsChangeEvent.event_type).like(f"%{p.lower()}%")
            for p in high_patterns
        ]
        if low_filters:
            query = query.filter(and_(*(~f for f in low_filters)))
        if high_filters:
            query = query.filter(or_(*high_filters))
    if search:
        like = f"%{search}%"
        query = query.filter(
            or_(
                MetaAdsChangeEvent.object_name.ilike(like),
                MetaAdsChangeEvent.actor_name.ilike(like),
                MetaAdsChangeEvent.translated_event_type.ilike(like),
                MetaAdsChangeEvent.event_type.ilike(like),
            )
        )
    return query


def _ui_label_to_raw(label: str) -> list[str]:
    """Inverse of `translate_object_type`. Accepts the canonical UI label
    OR the raw Meta name so the API stays tolerant."""
    if not label:
        return []
    lower = label.lower()
    mapping = {
        "account": ["ACCOUNT"],
        "campaign": ["CAMPAIGN_GROUP"],
        "ad set": ["CAMPAIGN"],
        "adset": ["CAMPAIGN"],
        "ad": ["ADGROUP"],
    }
    if lower in mapping:
        return mapping[lower]
    # Allow raw passthrough so power users can still query by Meta's names.
    return [label.upper()]


def _row_to_response(
    row: MetaAdsChangeEvent,
    account_names: Optional[dict[str, str]] = None,
) -> ChangeEventRow:
    rendered = render_event(
        row.event_type,
        safe_payload(row.extra_data),
        row.translated_event_type,
    )
    return ChangeEventRow(
        id=row.id,
        event_time=row.event_time,
        event_type=row.event_type,
        translated_event_type=row.translated_event_type,
        object_id=row.object_id,
        object_type_raw=row.object_type,
        object_type=translate_object_type(row.object_type),
        object_name=row.object_name,
        actor_id=row.actor_id,
        actor_name=row.actor_name,
        account_id=row.account_id,
        account_name=(account_names or {}).get(row.account_id),
        headline=rendered.get("headline", ""),
        icon=rendered.get("icon", "activity"),
        diff=[ChangeEventDiff(**d) for d in rendered.get("diff", [])],
        significance=classify_significance(row.event_type),
        extra_data=row.extra_data,
        synced_at=row.synced_at,
    )


def _account_name_lookup(
    db: Session, org_id: str, account_ids: list[str]
) -> dict[str, str]:
    """Batch-fetch account_id → account_name for the current page.

    The change-events table stores account_id WITHOUT the `act_` prefix
    (matches insights_daily). organization_meta_ads_accounts stores it the
    same way per the model. One IN-list query, cap dedup is free.
    """
    if not account_ids:
        return {}
    unique_ids = list({a for a in account_ids if a})
    rows = (
        db.query(
            OrganizationMetaAdsAccount.account_id,
            OrganizationMetaAdsAccount.account_name,
        )
        .filter(
            OrganizationMetaAdsAccount.organization_id == org_id,
            OrganizationMetaAdsAccount.account_id.in_(unique_ids),
        )
        .all()
    )
    return {a_id: a_name for a_id, a_name in rows if a_id and a_name}


def _make_facet_buckets(
    rows: list[tuple[str, int]],
    *,
    translate: bool = False,
    limit: int = 20,
) -> List[FacetBucket]:
    """Turn (value, count) pairs into FacetBuckets. Skips empties."""
    out: list[FacetBucket] = []
    for value, count in rows[:limit]:
        if not value:
            continue
        label = translate_object_type(value) if translate else value
        out.append(FacetBucket(value=value, label=label, count=int(count)))
    return out


# =============================================================================
# GET /meta/dashboard/changes — paginated feed + facets
# =============================================================================


@router.get("", response_model=ChangeEventFeedResponse)
def get_change_events(
    days: int = Query(30, ge=1, le=180, description="Window size when start_date/end_date/since/until omitted"),
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD; pairs with end_date — used by the dashboard's Custom/All-time picker"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD; pairs with start_date"),
    since: Optional[datetime] = Query(None),
    until: Optional[datetime] = Query(None),
    account_id: Optional[str] = Query(None),
    object_id: Optional[str] = Query(None),
    object_type: Optional[str] = Query(None, description="Canonical UI label ('campaign', 'ad set', 'ad', 'account') or raw Meta name"),
    event_type: Optional[str] = Query(None, description="Substring match on event_type"),
    actor_id: Optional[str] = Query(None),
    significance: Optional[str] = Query(None, description="'high' to filter to high-significance events only"),
    search: Optional[str] = Query(None, description="Substring match across object_name / actor_name / event_type"),
    cursor: Optional[int] = Query(None, description="Pagination cursor — pass next_cursor from prior response"),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
):
    """Paginated activity feed for the Changes tab.

    Cursor is the `id` of the last event in the previous page. Ordering is
    event_time DESC, id DESC — id is a tiebreaker so equal timestamps
    don't skip rows on page boundaries.
    """
    start_dt, end_dt = _window(days, since, until, start_date, end_date)
    acct = _strip_act(account_id)
    # Epic 12 — narrow to the facility's accounts if scoped; None = all.
    fac_accounts, fac_overrides = _facility_meta_scope(db, tenant.org_id, fctx.facility_id)

    base = _apply_filters(
        db.query(MetaAdsChangeEvent),
        org_id=tenant.org_id,
        account_id=acct,
        object_id=object_id,
        object_ids=None,
        object_type=object_type,
        event_type=event_type,
        actor_id=actor_id,
        significance=significance,
        since=start_dt,
        until=end_dt,
        search=search,
        facility_accounts=fac_accounts,
        override_campaigns=fac_overrides,
    )

    # Total in window (before pagination) — drives the summary strip count.
    # Cap with a quick existence-style check so empty installs return fast.
    total_in_window = base.with_entities(func.count(MetaAdsChangeEvent.id)).scalar() or 0

    # Page query — keyset pagination over (event_time DESC, id DESC).
    page_q = base.order_by(
        MetaAdsChangeEvent.event_time.desc(),
        MetaAdsChangeEvent.id.desc(),
    )
    if cursor:
        # Resolve the cursor's event_time so we can keyset off (event_time, id)
        cursor_row = db.query(
            MetaAdsChangeEvent.event_time,
        ).filter(
            MetaAdsChangeEvent.id == cursor,
            MetaAdsChangeEvent.organization_id == tenant.org_id,
        ).first()
        if cursor_row:
            cursor_time = cursor_row[0]
            page_q = page_q.filter(
                or_(
                    MetaAdsChangeEvent.event_time < cursor_time,
                    and_(
                        MetaAdsChangeEvent.event_time == cursor_time,
                        MetaAdsChangeEvent.id < cursor,
                    ),
                )
            )

    page_rows = page_q.limit(limit + 1).all()

    has_more = len(page_rows) > limit
    if has_more:
        page_rows = page_rows[:limit]

    # Batch-resolve account_id → name once per page so the card can show
    # which account each event belongs to (critical when "All accounts" is
    # selected — without this you can't tell a Wellness Haven budget change
    # from a Flagler one).
    account_names = _account_name_lookup(
        db, tenant.org_id, [r.account_id for r in page_rows]
    )
    rendered = [_row_to_response(r, account_names) for r in page_rows]

    # Significance is now applied in SQL via _apply_filters (see the prefix
    # pushdown above). Keep a defensive Python pass for legacy bypass paths
    # that may not go through the filter chain — cheap because the rows are
    # already narrowed in SQL.
    if significance == _HIGH_THRESHOLD:
        rendered = [r for r in rendered if r.significance == _HIGH_THRESHOLD]

    next_cursor = rendered[-1].id if rendered and has_more else None

    # Facets — counts by event_type, object_type, actor, computed over the
    # FULL window (not just this page) so the UI can render filter chips.
    event_type_rows = (
        _apply_filters(
            db.query(MetaAdsChangeEvent.event_type, func.count(MetaAdsChangeEvent.id)),
            org_id=tenant.org_id,
            account_id=acct,
            object_id=object_id,
            object_ids=None,
            object_type=object_type,
            event_type=None,  # facet over full type set; don't filter by self
            actor_id=actor_id,
            significance=None,
            since=start_dt,
            until=end_dt,
            search=search,
            facility_accounts=fac_accounts,
            override_campaigns=fac_overrides,
        )
        .group_by(MetaAdsChangeEvent.event_type)
        .order_by(func.count(MetaAdsChangeEvent.id).desc())
        .limit(50)
        .all()
    )
    object_type_rows = (
        _apply_filters(
            db.query(MetaAdsChangeEvent.object_type, func.count(MetaAdsChangeEvent.id)),
            org_id=tenant.org_id,
            account_id=acct,
            object_id=object_id,
            object_ids=None,
            object_type=None,
            event_type=event_type,
            actor_id=actor_id,
            significance=None,
            since=start_dt,
            until=end_dt,
            search=search,
            facility_accounts=fac_accounts,
            override_campaigns=fac_overrides,
        )
        .group_by(MetaAdsChangeEvent.object_type)
        .all()
    )
    actor_rows = (
        _apply_filters(
            db.query(
                func.coalesce(MetaAdsChangeEvent.actor_id, ""),
                func.count(MetaAdsChangeEvent.id),
            ),
            org_id=tenant.org_id,
            account_id=acct,
            object_id=object_id,
            object_ids=None,
            object_type=object_type,
            event_type=event_type,
            actor_id=None,
            significance=None,
            since=start_dt,
            until=end_dt,
            search=search,
            facility_accounts=fac_accounts,
            override_campaigns=fac_overrides,
        )
        .group_by(MetaAdsChangeEvent.actor_id)
        .order_by(func.count(MetaAdsChangeEvent.id).desc())
        .limit(20)
        .all()
    )

    # Significance facet — bucket every event_type in the window, then sum.
    sig_counts: dict[str, int] = {"high": 0, "medium": 0, "low": 0}
    for et, cnt in event_type_rows:
        sig_counts[classify_significance(et)] = sig_counts.get(
            classify_significance(et), 0
        ) + int(cnt)

    # Actor labels — look up actor_name from the most recent event per actor
    # so the chip shows a name not a number. Cheap because we cap at 20 rows.
    actor_names: dict[str, str] = {}
    if actor_rows:
        actor_ids_seen = [a[0] for a in actor_rows if a[0]]
        if actor_ids_seen:
            name_rows = (
                db.query(MetaAdsChangeEvent.actor_id, MetaAdsChangeEvent.actor_name)
                .filter(
                    MetaAdsChangeEvent.organization_id == tenant.org_id,
                    MetaAdsChangeEvent.actor_id.in_(actor_ids_seen),
                    MetaAdsChangeEvent.actor_name.isnot(None),
                )
                .distinct()
                .all()
            )
            for aid, aname in name_rows:
                if aid and aname and aid not in actor_names:
                    actor_names[aid] = aname

    facets = ChangeEventFacets(
        event_types=_make_facet_buckets(event_type_rows, limit=50),
        object_types=_make_facet_buckets(object_type_rows, translate=True, limit=10),
        actors=[
            FacetBucket(value=aid, label=actor_names.get(aid, aid or "unknown"), count=int(cnt))
            for aid, cnt in actor_rows
            if aid
        ],
        significance=[
            FacetBucket(value=k, label=k, count=v)
            for k, v in sig_counts.items()
            if v > 0
        ],
    )

    return ChangeEventFeedResponse(
        events=rendered,
        next_cursor=next_cursor,
        has_more=has_more,
        total_in_window=int(total_in_window),
        facets=facets,
    )


# =============================================================================
# GET /meta/dashboard/changes/summary — counts for sparkline / overview card
# =============================================================================


@router.get("/summary", response_model=ChangeEventSummaryResponse)
def get_change_events_summary(
    days: int = Query(30, ge=1, le=180),
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD; pairs with end_date"),
    end_date: Optional[str] = Query(None, description="YYYY-MM-DD; pairs with start_date"),
    account_id: Optional[str] = Query(None),
    object_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
):
    """Aggregates for the changes summary strip + sparkline overlay.

    Returns counts grouped by day, object_type, event_type, and actor. The
    "by_day" buckets feed Phase 2's chart annotation marker layer.
    """
    start_dt, end_dt = _window(days, None, None, start_date, end_date)
    acct = _strip_act(account_id)
    # Epic 12 — same facility narrowing as the feed endpoint.
    fac_accounts, fac_overrides = _facility_meta_scope(db, tenant.org_id, fctx.facility_id)

    base_filters = [
        MetaAdsChangeEvent.organization_id == tenant.org_id,
        MetaAdsChangeEvent.event_time >= start_dt,
        MetaAdsChangeEvent.event_time <= end_dt,
    ]
    # Apply facility scope BEFORE the user-supplied account filter (same
    # safety argument as in _apply_filters).
    if fac_accounts is not None:
        _apply_meta_facility_scope(base_filters, MetaAdsChangeEvent, fac_accounts, fac_overrides or [])
    if acct:
        base_filters.append(MetaAdsChangeEvent.account_id == acct)
    if object_id:
        base_filters.append(MetaAdsChangeEvent.object_id == object_id)

    total = (
        db.query(func.count(MetaAdsChangeEvent.id))
        .filter(*base_filters)
        .scalar()
    ) or 0

    # By day. func.date() works on Postgres + SQLite (tests).
    # Sample is the 3 newest ids per day so the marker popover can deep-link.
    day_group = (
        db.query(
            func.date(MetaAdsChangeEvent.event_time).label("day"),
            func.count(MetaAdsChangeEvent.id),
        )
        .filter(*base_filters)
        .group_by(func.date(MetaAdsChangeEvent.event_time))
        .order_by(func.date(MetaAdsChangeEvent.event_time))
        .all()
    )

    # High-significance counts per day — fetch event_types per day, classify.
    sig_per_day_rows = (
        db.query(
            func.date(MetaAdsChangeEvent.event_time).label("day"),
            MetaAdsChangeEvent.event_type,
            func.count(MetaAdsChangeEvent.id),
        )
        .filter(*base_filters)
        .group_by(
            func.date(MetaAdsChangeEvent.event_time),
            MetaAdsChangeEvent.event_type,
        )
        .all()
    )
    high_per_day: dict[Any, int] = {}
    for day_val, et, cnt in sig_per_day_rows:
        if classify_significance(et) == _HIGH_THRESHOLD:
            high_per_day[day_val] = high_per_day.get(day_val, 0) + int(cnt)

    # Sample IDs per day (most recent 3) — fetch in one query.
    sample_rows = (
        db.query(
            func.date(MetaAdsChangeEvent.event_time).label("day"),
            MetaAdsChangeEvent.id,
        )
        .filter(*base_filters)
        .order_by(
            func.date(MetaAdsChangeEvent.event_time),
            MetaAdsChangeEvent.event_time.desc(),
        )
        .all()
    )
    samples: dict[Any, list[int]] = {}
    for day_val, eid in sample_rows:
        bucket = samples.setdefault(day_val, [])
        if len(bucket) < 3:
            bucket.append(int(eid))

    by_day = [
        ChangeEventDayBucket(
            date=str(day),
            count=int(cnt),
            high_count=int(high_per_day.get(day, 0)),
            sample_event_ids=samples.get(day, []),
        )
        for day, cnt in day_group
    ]

    object_type_rows = (
        db.query(MetaAdsChangeEvent.object_type, func.count(MetaAdsChangeEvent.id))
        .filter(*base_filters)
        .group_by(MetaAdsChangeEvent.object_type)
        .all()
    )
    event_type_rows = (
        db.query(MetaAdsChangeEvent.event_type, func.count(MetaAdsChangeEvent.id))
        .filter(*base_filters)
        .group_by(MetaAdsChangeEvent.event_type)
        .order_by(func.count(MetaAdsChangeEvent.id).desc())
        .limit(20)
        .all()
    )
    actor_rows = (
        db.query(MetaAdsChangeEvent.actor_name, func.count(MetaAdsChangeEvent.id))
        .filter(*base_filters)
        .filter(MetaAdsChangeEvent.actor_name.isnot(None))
        .group_by(MetaAdsChangeEvent.actor_name)
        .order_by(func.count(MetaAdsChangeEvent.id).desc())
        .limit(10)
        .all()
    )
    object_rows = (
        db.query(
            MetaAdsChangeEvent.object_id,
            MetaAdsChangeEvent.object_name,
            func.count(MetaAdsChangeEvent.id),
        )
        .filter(*base_filters)
        .group_by(MetaAdsChangeEvent.object_id, MetaAdsChangeEvent.object_name)
        .order_by(func.count(MetaAdsChangeEvent.id).desc())
        .limit(10)
        .all()
    )

    return ChangeEventSummaryResponse(
        total=int(total),
        by_day=by_day,
        by_object_type=_make_facet_buckets(object_type_rows, translate=True),
        by_event_type=_make_facet_buckets(event_type_rows),
        top_actors=[
            FacetBucket(value=name or "unknown", label=name or "unknown", count=int(cnt))
            for name, cnt in actor_rows
        ],
        top_changed_objects=[
            FacetBucket(
                value=oid,
                label=oname or oid,
                count=int(cnt),
            )
            for oid, oname, cnt in object_rows
        ],
    )


# =============================================================================
# GET /meta/dashboard/changes/health — pipeline-side freshness (ops + banner)
# =============================================================================


@router.get("/health", response_model=ChangeEventsHealthResponse)
def get_change_events_health(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
):
    """Pipeline-side freshness for this org (optionally scoped to a facility).

    Reads `latest synced_at` + `latest event_time` from the table plus the
    `last_change_events_synced_at` watermark on each connected Meta account.
    The frontend uses this to show a "Pipeline last ran X minutes ago" pill
    and to surface a banner when the writer goes stale.

    Threshold: 6 hours. The pipeline beat runs hourly; a 6-hour gap means
    something is wrong (or the org has no active accounts).

    Epic 12 — when scoped to a facility, the rows/accounts counts reflect
    only that facility's accounts so a stale-but-not-yours pipeline doesn't
    page facility users.
    """
    fac_accounts, fac_overrides = _facility_meta_scope(db, tenant.org_id, fctx.facility_id)

    def _scoped(q):
        if fac_accounts is None:
            return q
        scope_filters: list = []
        _apply_meta_facility_scope(scope_filters, MetaAdsChangeEvent, fac_accounts, fac_overrides or [])
        return q.filter(*scope_filters) if scope_filters else q

    rows_total = (
        _scoped(
            db.query(func.count(MetaAdsChangeEvent.id)).filter(
                MetaAdsChangeEvent.organization_id == tenant.org_id
            )
        )
        .scalar()
    ) or 0

    latest_synced = (
        _scoped(
            db.query(func.max(MetaAdsChangeEvent.synced_at)).filter(
                MetaAdsChangeEvent.organization_id == tenant.org_id
            )
        )
        .scalar()
    )
    latest_event = (
        _scoped(
            db.query(func.max(MetaAdsChangeEvent.event_time)).filter(
                MetaAdsChangeEvent.organization_id == tenant.org_id
            )
        )
        .scalar()
    )

    # Active account count — also narrowed to facility scope when set.
    accounts_q = db.query(func.count(OrganizationMetaAdsAccount.id)).filter(
        OrganizationMetaAdsAccount.organization_id == tenant.org_id,
        OrganizationMetaAdsAccount.is_active.is_(True),
    )
    if fac_accounts is not None and fac_accounts:
        accounts_q = accounts_q.filter(OrganizationMetaAdsAccount.account_id.in_(fac_accounts))
    elif fac_accounts is not None and not fac_accounts:
        # Facility scoped but has no accounts → none visible.
        accounts_q = accounts_q.filter(OrganizationMetaAdsAccount.id == "__never__")
    accounts_connected = accounts_q.scalar() or 0

    accounts_with_data = (
        _scoped(
            db.query(func.count(func.distinct(MetaAdsChangeEvent.account_id))).filter(
                MetaAdsChangeEvent.organization_id == tenant.org_id
            )
        )
        .scalar()
    ) or 0

    sync_lag_minutes: Optional[int] = None
    if latest_synced:
        # latest_synced may be naive or aware depending on DB driver — strip tz
        # for the subtraction. We're computing a duration, not a wall-clock.
        ls = latest_synced.replace(tzinfo=None) if latest_synced.tzinfo else latest_synced
        sync_lag_minutes = int((datetime.utcnow() - ls).total_seconds() // 60)

    stale_threshold_hours = 6
    is_stale = bool(
        accounts_connected > 0
        and (sync_lag_minutes is None or sync_lag_minutes > stale_threshold_hours * 60)
    )

    return ChangeEventsHealthResponse(
        rows_total=int(rows_total),
        latest_synced_at=latest_synced,
        latest_event_time=latest_event,
        sync_lag_minutes=sync_lag_minutes,
        is_stale=is_stale,
        stale_threshold_hours=stale_threshold_hours,
        accounts_connected=int(accounts_connected),
        accounts_with_data=int(accounts_with_data),
    )


# =============================================================================
# GET /meta/dashboard/changes/ranked — top events by absolute impact magnitude
# REGISTERED BEFORE /{event_id} so the static path takes priority — FastAPI
# matches routes in registration order and "ranked" would otherwise hit the
# {event_id: int} handler and 422 on type coercion.
# =============================================================================


def _magnitude_for_ranking(report: ImpactReport) -> float:
    """Single scalar for ranking. CPL delta gets a multiplier so a 10% CPL
    swing outranks a 10% spend swing — CPL is what users actually optimize.
    Falls back to spend delta and absolute lead delta to keep events with
    only one signal in contention."""
    score = 0.0
    if report.cpl_delta_pct is not None:
        # CPL down is positive (improvement). We weight magnitude regardless
        # of direction — both wins and losses are interesting.
        score += abs(report.cpl_delta_pct) * 1.5
    if report.leads_delta_abs is not None and report.leads_delta_abs != 0:
        score += abs(report.leads_delta_abs) * 5.0  # raw lead counts dominate
    if report.spend_delta_pct is not None:
        score += abs(report.spend_delta_pct) * 0.5
    return score


@router.get("/ranked", response_model=RankedImpactResponse)
def get_ranked_change_events(
    days: int = Query(7, ge=1, le=30, description="Lookback window for picking events to rank"),
    window_days: int = Query(DEFAULT_WINDOW_DAYS, ge=2, le=30, description="Pre/post window for each event"),
    account_id: Optional[str] = Query(None),
    limit: int = Query(5, ge=1, le=20),
    min_confidence: str = Query("medium", description="'high', 'medium', or 'any'"),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
):
    """Top events by absolute impact magnitude over the window.

    Scoring runs only on HIGH-significance events (per `classify_significance`)
    to keep the loop bounded — a window with 500 creative-thumbnail events
    would otherwise burn cycles on no-op changes. The headline panel on the
    OverviewTab reads this endpoint.
    """
    fac_accounts, fac_overrides = _facility_meta_scope(db, tenant.org_id, fctx.facility_id)
    acct = _strip_act(account_id)
    end = datetime.utcnow()
    start = end - timedelta(days=days)

    candidate_filters = [
        MetaAdsChangeEvent.organization_id == tenant.org_id,
        MetaAdsChangeEvent.event_time >= start,
        MetaAdsChangeEvent.event_time <= end,
        # ACCOUNT-level events don't have a row-level metric join, skip them
        # entirely for ranking.
        MetaAdsChangeEvent.object_type != "ACCOUNT",
    ]
    if acct:
        candidate_filters.append(MetaAdsChangeEvent.account_id == acct)
    if fac_accounts is not None:
        _apply_meta_facility_scope(candidate_filters, MetaAdsChangeEvent, fac_accounts, fac_overrides or [])

    candidates = (
        db.query(MetaAdsChangeEvent)
        .filter(*candidate_filters)
        .order_by(MetaAdsChangeEvent.event_time.desc())
        .limit(250)  # safety bound — top 250 newest high-significance candidates
        .all()
    )
    candidates = [
        c for c in candidates if classify_significance(c.event_type) == "high"
    ]

    scored: list[tuple[float, MetaAdsChangeEvent, ImpactReport]] = []
    min_conf_rank = {"any": 0, "low": 1, "medium": 2, "high": 3}.get(min_confidence, 2)
    conf_rank = {"insufficient_data": 0, "low": 1, "medium": 2, "high": 3, "unavailable": 0}
    for ev in candidates:
        report = compute_event_impact(db, ev, window_days=window_days)
        if not report.applicable:
            continue
        if conf_rank.get(report.confidence, 0) < min_conf_rank:
            continue
        scored.append((_magnitude_for_ranking(report), ev, report))

    scored.sort(key=lambda x: x[0], reverse=True)
    top = scored[:limit]

    account_names = _account_name_lookup(db, tenant.org_id, [t[1].account_id for t in top])
    rows: list[RankedImpactRow] = []
    for magnitude, ev, report in top:
        rendered = render_event(
            ev.event_type,
            safe_payload(ev.extra_data),
            ev.translated_event_type,
        )
        rows.append(
            RankedImpactRow(
                event_id=ev.id,
                event_time=ev.event_time,
                event_type=ev.event_type,
                object_id=ev.object_id,
                object_type=translate_object_type(ev.object_type),
                object_name=ev.object_name,
                actor_name=ev.actor_name,
                account_id=ev.account_id,
                account_name=account_names.get(ev.account_id),
                headline=rendered.get("headline", ""),
                icon=rendered.get("icon", "activity"),
                significance=classify_significance(ev.event_type),
                confidence=report.confidence,
                headline_metric=report.headline_metric,
                headline_delta_pct=report.headline_delta_pct,
                headline_is_improvement=report.headline_is_improvement,
                leads_delta_abs=report.leads_delta_abs,
                impact_magnitude=magnitude,
            )
        )

    return RankedImpactResponse(
        events=rows,
        window_days=window_days,
        total_considered=len(scored),
    )


# =============================================================================
# GET /meta/dashboard/changes/actors — actor scorecards (Tier 5a)
# REGISTERED BEFORE /{event_id} (FastAPI matches in registration order).
# =============================================================================


@router.get("/actors", response_model=ActorScorecardsResponse)
def get_change_event_actors(
    days: int = Query(30, ge=1, le=180),
    account_id: Optional[str] = Query(None),
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
):
    """Aggregated activity + impact per actor over the window.

    `wins` / `regressions` count high-significance events whose pre/post
    pulled spend, leads, CPL, or CTR in the helpful / harmful direction.
    Lower bound for impact considered = MEDIUM confidence (same threshold
    the `/ranked` endpoint uses) so we don't ascribe credit/blame to
    noisy moves.
    """
    fac_accounts, fac_overrides = _facility_meta_scope(db, tenant.org_id, fctx.facility_id)
    acct = _strip_act(account_id)
    end = datetime.utcnow()
    start = end - timedelta(days=days)

    base_filters = [
        MetaAdsChangeEvent.organization_id == tenant.org_id,
        MetaAdsChangeEvent.event_time >= start,
        MetaAdsChangeEvent.event_time <= end,
    ]
    if acct:
        base_filters.append(MetaAdsChangeEvent.account_id == acct)
    if fac_accounts is not None:
        _apply_meta_facility_scope(base_filters, MetaAdsChangeEvent, fac_accounts, fac_overrides or [])

    # Per-actor base counts come from a SQL aggregate — fast, cap-bounded.
    per_actor_counts = (
        db.query(
            MetaAdsChangeEvent.actor_id,
            func.coalesce(MetaAdsChangeEvent.actor_name, "(unknown)").label("actor_name"),
            func.count(MetaAdsChangeEvent.id).label("total_changes"),
            func.max(MetaAdsChangeEvent.event_time).label("last_change_at"),
        )
        .filter(*base_filters)
        .filter(MetaAdsChangeEvent.actor_name.isnot(None))
        .group_by(MetaAdsChangeEvent.actor_id, MetaAdsChangeEvent.actor_name)
        .order_by(func.count(MetaAdsChangeEvent.id).desc())
        .limit(limit)
        .all()
    )

    # For each actor, walk their high-significance events and tally
    # wins/regressions by recomputing impact. The candidate set per actor is
    # bounded by `limit * actor's high-significance count` — we cap the inner
    # loop at 50 per actor so a power-user with 500 changes doesn't blow the
    # request budget.
    INNER_CAP = 50
    out: list[ActorScorecard] = []
    for row in per_actor_counts:
        actor_filters = list(base_filters) + [
            MetaAdsChangeEvent.actor_name == row.actor_name,
        ]
        candidates = (
            db.query(MetaAdsChangeEvent)
            .filter(*actor_filters)
            .order_by(MetaAdsChangeEvent.event_time.desc())
            .limit(INNER_CAP)
            .all()
        )
        high_count = sum(
            1 for c in candidates if classify_significance(c.event_type) == "high"
        )
        wins = 0
        regressions = 0
        # Top event type — quick mode over the actor's events.
        type_counter: dict[str, int] = {}
        for c in candidates:
            type_counter[c.event_type] = type_counter.get(c.event_type, 0) + 1
            if classify_significance(c.event_type) != "high":
                continue
            if (c.object_type or "").upper() == "ACCOUNT":
                continue
            report = compute_event_impact(db, c)
            if report.confidence not in ("medium", "high"):
                continue
            if report.headline_is_improvement is True:
                wins += 1
            elif report.headline_is_improvement is False:
                regressions += 1
        top_type = max(type_counter.items(), key=lambda kv: kv[1])[0] if type_counter else None
        out.append(
            ActorScorecard(
                actor_id=row.actor_id,
                actor_name=row.actor_name,
                total_changes=int(row.total_changes),
                high_impact_changes=int(high_count),
                wins=wins,
                regressions=regressions,
                top_event_type=top_type,
                last_change_at=row.last_change_at,
            )
        )

    return ActorScorecardsResponse(
        actors=out,
        window_days=days,
        total_actors=len(out),
    )


# =============================================================================
# GET /meta/dashboard/changes/pulse/campaigns — campaign pulse (Tier 5b)
# =============================================================================


@router.get("/pulse/campaigns", response_model=CampaignPulseResponse)
def get_campaign_pulse(
    days: int = Query(30, ge=1, le=90),
    account_id: Optional[str] = Query(None),
    campaign_ids: Optional[str] = Query(
        None,
        description="Comma-separated campaign IDs to focus the pulse — without it, returns top 20 by change volume",
    ),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
):
    """Per-campaign activity profile — total changes, high-impact count,
    daily sparkline, last-change attribution. Drives the inline sparkline
    overlay on Top Campaigns + CampaignsManagerTable."""
    fac_accounts, fac_overrides = _facility_meta_scope(db, tenant.org_id, fctx.facility_id)
    acct = _strip_act(account_id)
    end_dt = datetime.utcnow()
    start_dt = end_dt - timedelta(days=days)

    base_filters = [
        MetaAdsChangeEvent.organization_id == tenant.org_id,
        MetaAdsChangeEvent.event_time >= start_dt,
        MetaAdsChangeEvent.event_time <= end_dt,
        MetaAdsChangeEvent.object_type == "CAMPAIGN_GROUP",  # campaign-level only
    ]
    if acct:
        base_filters.append(MetaAdsChangeEvent.account_id == acct)
    if campaign_ids:
        ids = [c.strip() for c in campaign_ids.split(",") if c.strip()]
        if ids:
            base_filters.append(MetaAdsChangeEvent.object_id.in_(ids))
    if fac_accounts is not None:
        _apply_meta_facility_scope(base_filters, MetaAdsChangeEvent, fac_accounts, fac_overrides or [])

    # Per-campaign aggregate — total events + last_change_at.
    per_campaign = (
        db.query(
            MetaAdsChangeEvent.object_id.label("campaign_id"),
            MetaAdsChangeEvent.account_id,
            func.count(MetaAdsChangeEvent.id).label("total"),
            func.max(MetaAdsChangeEvent.event_time).label("last_at"),
        )
        .filter(*base_filters)
        .group_by(MetaAdsChangeEvent.object_id, MetaAdsChangeEvent.account_id)
        .order_by(func.count(MetaAdsChangeEvent.id).desc())
        .limit(20)
        .all()
    )
    if not per_campaign:
        return CampaignPulseResponse(campaigns=[], window_days=days)

    target_ids = [r.campaign_id for r in per_campaign]

    # Per-day counts — one row per (campaign_id, day). We pivot in Python.
    daily_rows = (
        db.query(
            MetaAdsChangeEvent.object_id.label("campaign_id"),
            func.date(MetaAdsChangeEvent.event_time).label("day"),
            func.count(MetaAdsChangeEvent.id).label("cnt"),
        )
        .filter(*base_filters)
        .filter(MetaAdsChangeEvent.object_id.in_(target_ids))
        .group_by(MetaAdsChangeEvent.object_id, func.date(MetaAdsChangeEvent.event_time))
        .all()
    )
    daily_map: dict[str, dict[str, int]] = {}
    for r in daily_rows:
        daily_map.setdefault(r.campaign_id, {})[str(r.day)] = int(r.cnt)

    # All high-impact event_types per campaign in one pass — saves us round
    # trips classifying every row in Python.
    high_count_rows = (
        db.query(
            MetaAdsChangeEvent.object_id.label("campaign_id"),
            MetaAdsChangeEvent.event_type,
            func.count(MetaAdsChangeEvent.id).label("cnt"),
        )
        .filter(*base_filters)
        .filter(MetaAdsChangeEvent.object_id.in_(target_ids))
        .group_by(MetaAdsChangeEvent.object_id, MetaAdsChangeEvent.event_type)
        .all()
    )
    high_per_campaign: dict[str, int] = {}
    for r in high_count_rows:
        if classify_significance(r.event_type) == "high":
            high_per_campaign[r.campaign_id] = high_per_campaign.get(r.campaign_id, 0) + int(r.cnt)

    # Last-change actor + headline per campaign — single query per campaign
    # is fine because N ≤ 20.
    last_event_by_campaign: dict[str, MetaAdsChangeEvent] = {}
    last_rows = (
        db.query(MetaAdsChangeEvent)
        .filter(*base_filters)
        .filter(MetaAdsChangeEvent.object_id.in_(target_ids))
        .order_by(MetaAdsChangeEvent.event_time.desc())
        .all()
    )
    for ev in last_rows:
        if ev.object_id not in last_event_by_campaign:
            last_event_by_campaign[ev.object_id] = ev

    # Campaign names — one IN-query against the campaigns table.
    name_map: dict[str, str] = {}
    name_rows = (
        db.query(MetaAdsCampaign.campaign_id, MetaAdsCampaign.name)
        .filter(
            MetaAdsCampaign.organization_id == tenant.org_id,
            MetaAdsCampaign.campaign_id.in_(target_ids),
        )
        .all()
    )
    for cid, n in name_rows:
        if cid and n:
            name_map[cid] = n

    # Build the daily_counts arrays — length = days, oldest first.
    day_keys = []
    today_dt = end_dt.date()
    for i in range(days - 1, -1, -1):
        d = today_dt - timedelta(days=i)
        day_keys.append(d.isoformat())

    out: list[CampaignPulse] = []
    for r in per_campaign:
        counts = [daily_map.get(r.campaign_id, {}).get(k, 0) for k in day_keys]
        last_ev = last_event_by_campaign.get(r.campaign_id)
        last_headline: Optional[str] = None
        last_actor: Optional[str] = None
        if last_ev is not None:
            rendered = render_event(
                last_ev.event_type,
                safe_payload(last_ev.extra_data),
                last_ev.translated_event_type,
            )
            last_headline = rendered.get("headline", "")
            last_actor = last_ev.actor_name
        out.append(
            CampaignPulse(
                campaign_id=r.campaign_id,
                campaign_name=name_map.get(r.campaign_id),
                account_id=r.account_id,
                total_changes=int(r.total),
                high_impact_changes=int(high_per_campaign.get(r.campaign_id, 0)),
                last_change_at=r.last_at,
                last_change_actor=last_actor,
                last_change_headline=last_headline,
                daily_counts=counts,
            )
        )
    return CampaignPulseResponse(campaigns=out, window_days=days)


# =============================================================================
# GET /meta/dashboard/changes/sessions — coordinated change clusters (Tier 5c)
# =============================================================================


def _cluster_into_sessions(
    rows: list[MetaAdsChangeEvent],
    *,
    inactivity_minutes: int = 30,
    min_cluster_size: int = 4,
) -> list[ChangeSession]:
    """Group consecutive events by the same actor on the same account into
    sessions. A new session starts when the gap from the previous event
    exceeds `inactivity_minutes`. Clusters smaller than `min_cluster_size`
    are dropped — single-event "sessions" aren't sessions.

    Rows must be pre-sorted by (actor, account, event_time ASC) — this fn
    walks linearly without re-sorting.
    """
    sessions: list[ChangeSession] = []
    buffer: list[MetaAdsChangeEvent] = []
    cur_actor: Optional[str] = None
    cur_account: Optional[str] = None

    def flush():
        if len(buffer) < min_cluster_size:
            buffer.clear()
            return
        first = buffer[0]
        last = buffer[-1]
        high = sum(1 for r in buffer if classify_significance(r.event_type) == "high")
        distinct_objects = len({r.object_id for r in buffer})
        session_id = f"{first.actor_id or first.actor_name}-{first.account_id}-{int(first.event_time.timestamp())}"
        sessions.append(
            ChangeSession(
                session_id=session_id,
                actor_id=first.actor_id,
                actor_name=first.actor_name or "(unknown)",
                account_id=first.account_id,
                account_name=None,  # filled in by caller via batch lookup
                started_at=first.event_time,
                ended_at=last.event_time,
                event_count=len(buffer),
                high_impact_count=high,
                sample_event_ids=[r.id for r in buffer[:5]],
                distinct_object_count=distinct_objects,
            )
        )
        buffer.clear()

    for r in rows:
        if (
            cur_actor is None
            or r.actor_name != cur_actor
            or r.account_id != cur_account
            or (buffer and (r.event_time - buffer[-1].event_time).total_seconds() > inactivity_minutes * 60)
        ):
            flush()
            cur_actor = r.actor_name
            cur_account = r.account_id
        buffer.append(r)
    flush()
    return sessions


@router.get("/cohorts", response_model=CohortsResponse)
def get_change_cohorts(
    days: int = Query(90, ge=14, le=365),
    account_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
):
    """Per-event-type cohort impact aggregates over the window.

    Answers "what kinds of changes work in this org?" by aggregating every
    high-confidence impact report and grouping by event_type. Returns
    median deltas + wins/regressions counts per cohort. Drops cohorts
    with <3 events (statistical floor).
    """
    fac_accounts, _ = _facility_meta_scope(db, tenant.org_id, fctx.facility_id)
    acct = _strip_act(account_id)
    cohorts = compute_cohorts(
        db,
        tenant.org_id,
        days=days,
        account_id=acct,
        facility_account_ids=fac_accounts,
    )
    return CohortsResponse(
        cohorts=[
            CohortStatsModel(
                event_type=c.event_type,
                sample_size=c.sample_size,
                high_confidence_count=c.high_confidence_count,
                wins=c.wins,
                regressions=c.regressions,
                no_change=c.no_change,
                median_cpl_delta_pct=c.median_cpl_delta_pct,
                median_leads_delta_abs=c.median_leads_delta_abs,
                median_admits_delta_abs=c.median_admits_delta_abs,
                total_leads_attributed=c.total_leads_attributed,
                total_admits_attributed=c.total_admits_attributed,
                last_event_at=c.last_event_at,
            )
            for c in cohorts
        ],
        window_days=days,
    )


@router.get(
    "/accounts/{account_id}/trajectory",
    response_model=AccountTrajectoryResponse,
)
def get_account_trajectory(
    account_id: str,
    days: int = Query(90, ge=7, le=180),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
):
    """Per-day metric series + chronological change-event list + cumulative
    state for one ad account. The UI overlays the events onto the metric
    series so the user sees both 'what changed when' and 'where the metric
    was when each change happened'."""
    fac_accounts, _ = _facility_meta_scope(db, tenant.org_id, fctx.facility_id)
    acct = _strip_act(account_id)
    # If the user is facility-scoped, ensure the requested account is in
    # the facility's set — otherwise we'd leak across facilities via the
    # URL path.
    if fac_accounts is not None and acct not in fac_accounts:
        raise HTTPException(status_code=404, detail="Account not in facility scope")

    out = compute_account_trajectory(db, tenant.org_id, acct, days=days)
    return AccountTrajectoryResponse(
        series=[TrajectoryDayModel(**vars(d)) for d in out["series"]],
        changes=[TrajectoryChangeModel(**vars(c)) for c in out["changes"]],
        cumulative=CumulativeStateModel(**vars(out["cumulative"])),
        window_days=out["window_days"],
    )


@router.get("/sessions", response_model=ChangeSessionsResponse)
def get_change_sessions(
    days: int = Query(7, ge=1, le=30),
    account_id: Optional[str] = Query(None),
    inactivity_minutes: int = Query(30, ge=5, le=180),
    min_cluster_size: int = Query(4, ge=2, le=20),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
):
    """Coordinated change sessions — N+ events from the same actor on the
    same account inside `inactivity_minutes`. Surfaces "Alice's Monday
    optimization" as one feed entry instead of 22 separate cards.

    Excludes events without an `actor_name` (system / Meta-billing events
    don't represent a human session).
    """
    fac_accounts, fac_overrides = _facility_meta_scope(db, tenant.org_id, fctx.facility_id)
    acct = _strip_act(account_id)
    end_dt = datetime.utcnow()
    start_dt = end_dt - timedelta(days=days)

    base_filters = [
        MetaAdsChangeEvent.organization_id == tenant.org_id,
        MetaAdsChangeEvent.event_time >= start_dt,
        MetaAdsChangeEvent.event_time <= end_dt,
        MetaAdsChangeEvent.actor_name.isnot(None),
    ]
    if acct:
        base_filters.append(MetaAdsChangeEvent.account_id == acct)
    if fac_accounts is not None:
        _apply_meta_facility_scope(base_filters, MetaAdsChangeEvent, fac_accounts, fac_overrides or [])

    rows = (
        db.query(MetaAdsChangeEvent)
        .filter(*base_filters)
        .order_by(
            MetaAdsChangeEvent.actor_name.asc(),
            MetaAdsChangeEvent.account_id.asc(),
            MetaAdsChangeEvent.event_time.asc(),
        )
        .limit(5000)  # bounded — beyond 5k events in a day-or-so window we'd cluster too coarsely anyway
        .all()
    )
    sessions = _cluster_into_sessions(
        rows,
        inactivity_minutes=inactivity_minutes,
        min_cluster_size=min_cluster_size,
    )

    # Backfill account names in a single IN-query (≤ session count).
    name_map = _account_name_lookup(
        db, tenant.org_id, [s.account_id for s in sessions]
    )
    for s in sessions:
        s.account_name = name_map.get(s.account_id)

    sessions.sort(key=lambda s: s.started_at, reverse=True)
    return ChangeSessionsResponse(sessions=sessions, window_days=days)


# =============================================================================
# GET /meta/dashboard/changes/{event_id} — single event + metric slice
# =============================================================================


@router.get("/{event_id}", response_model=ChangeEventDetailResponse)
def get_change_event_detail(
    event_id: int,
    window_days: int = Query(14, ge=2, le=60),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
):
    """Single event + ±N day metric slice for the affected object.

    The slice is built off `meta_ads_insights_daily` matched on the object's
    natural ID at its level (campaign / ad set / ad). ACCOUNT-level events
    are too noisy to slice meaningfully, so we return an empty slice and
    mark the response so the UI can hide the chart.

    Epic 12 — also enforces facility scope so a facility user can't fetch
    an event whose account they don't own (would otherwise be a cross-
    facility leak via direct event_id URL).
    """
    fac_accounts, fac_overrides = _facility_meta_scope(db, tenant.org_id, fctx.facility_id)

    base_q = db.query(MetaAdsChangeEvent).filter(
        MetaAdsChangeEvent.id == event_id,
        MetaAdsChangeEvent.organization_id == tenant.org_id,
    )
    if fac_accounts is not None:
        scope_filters: list = []
        _apply_meta_facility_scope(scope_filters, MetaAdsChangeEvent, fac_accounts, fac_overrides or [])
        if scope_filters:
            base_q = base_q.filter(*scope_filters)
    row = (
        base_q.first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Change event not found")

    event_resp = _row_to_response(
        row, _account_name_lookup(db, tenant.org_id, [row.account_id])
    )

    half = timedelta(days=window_days // 2)
    slice_start = row.event_time - half
    slice_end = row.event_time + half

    # Pick the insights column matching this object's level.
    level_label = translate_object_type(row.object_type)
    filters = [
        MetaAdsInsightsDaily.organization_id == tenant.org_id,
        MetaAdsInsightsDaily.date >= slice_start,
        MetaAdsInsightsDaily.date <= slice_end,
    ]
    # Mirror the row-level facility scope onto the slice — same cross-facility
    # safety as above. Re-uses the helper against MetaAdsInsightsDaily.
    if fac_accounts is not None:
        _apply_meta_facility_scope(filters, MetaAdsInsightsDaily, fac_accounts, fac_overrides or [])
    object_col = None
    if row.object_type == "CAMPAIGN_GROUP":
        object_col = MetaAdsInsightsDaily.campaign_id
    elif row.object_type == "CAMPAIGN":
        object_col = MetaAdsInsightsDaily.adset_id
    elif row.object_type == "ADGROUP":
        object_col = MetaAdsInsightsDaily.ad_id
    # ACCOUNT-level — too noisy; skip slice.

    points: list[MetricSlicePoint] = []
    metric_slice_level = level_label
    if object_col is not None:
        filters.append(object_col == row.object_id)
        slice_rows = (
            db.query(
                MetaAdsInsightsDaily.date,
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
            .group_by(MetaAdsInsightsDaily.date)
            .order_by(MetaAdsInsightsDaily.date)
            .all()
        )
        points = [
            MetricSlicePoint(
                date=str(d.date()) if hasattr(d, "date") else str(d),
                spend=float(spend or 0),
                impressions=int(impressions or 0),
                clicks=int(clicks or 0),
                leads=int(leads or 0),
            )
            for d, spend, impressions, clicks, leads in slice_rows
        ]
    else:
        metric_slice_level = "unavailable"

    return ChangeEventDetailResponse(
        event=event_resp,
        metric_slice=points,
        metric_slice_object_level=metric_slice_level,
    )


# =============================================================================
# GET /meta/dashboard/changes/{event_id}/context — object snapshot
# =============================================================================


def _money_str(cents_or_dollars: Optional[float]) -> Optional[str]:
    """Format a Meta budget value as a dollar string.

    Meta budget columns are stored as integer cents in most places — apply
    the same >=1000 heuristic as the renderer (no campaign runs $1000/day
    micro-budgets, so big values are cents, small ones are dollars). Returns
    None for null/zero so the UI can skip the field entirely instead of
    rendering "$0.00" rows that mislead.
    """
    if cents_or_dollars is None:
        return None
    try:
        n = float(cents_or_dollars)
    except (TypeError, ValueError):
        return None
    if n <= 0:
        return None
    if n >= 1000:
        n = n / 100.0
    return f"${n:,.2f}"


def _campaign_context(
    db: Session, org_id: str, campaign_id: str
) -> tuple[Optional[MetaAdsCampaign], list[ContextField], int]:
    """Returns (row, fields, child_count) — child_count is # of ad sets under
    this campaign, used as a "size" indicator on the context strip."""
    row = (
        db.query(MetaAdsCampaign)
        .filter(
            MetaAdsCampaign.organization_id == org_id,
            MetaAdsCampaign.campaign_id == campaign_id,
        )
        .first()
    )
    if row is None:
        return None, [], 0
    fields: list[ContextField] = []
    status_value = row.effective_status or row.status
    if status_value:
        fields.append(ContextField(label="Status", value=status_value, kind="status"))
    if row.objective:
        fields.append(ContextField(label="Objective", value=row.objective, kind="badge"))
    # Daily/lifetime budget at the campaign level.
    daily = _money_str(row.daily_budget)
    if daily:
        fields.append(ContextField(label="Daily budget", value=daily, kind="money"))
    lifetime = _money_str(row.lifetime_budget)
    if lifetime:
        fields.append(ContextField(label="Lifetime budget", value=lifetime, kind="money"))

    # Active ad-set count for this campaign — gives a sense of scale.
    # adset_id is the PK on MetaAdsAdSet (string), not a synthetic id.
    adset_count = (
        db.query(func.count(MetaAdsAdSet.adset_id))
        .filter(
            MetaAdsAdSet.organization_id == org_id,
            MetaAdsAdSet.campaign_id == campaign_id,
        )
        .scalar()
    ) or 0
    if adset_count:
        fields.append(
            ContextField(
                label="Ad sets",
                value=str(adset_count),
                kind="count",
                hint="Ad sets currently in this campaign",
            )
        )
    return row, fields, int(adset_count)


def _adset_context(
    db: Session, org_id: str, adset_id: str
) -> tuple[Optional[MetaAdsAdSet], list[ContextField]]:
    row = (
        db.query(MetaAdsAdSet)
        .filter(
            MetaAdsAdSet.organization_id == org_id,
            MetaAdsAdSet.adset_id == adset_id,
        )
        .first()
    )
    if row is None:
        return None, []
    fields: list[ContextField] = []
    status_value = row.effective_status or row.status if hasattr(row, "effective_status") else row.status
    if status_value:
        fields.append(ContextField(label="Status", value=status_value, kind="status"))
    if row.optimization_goal:
        fields.append(
            ContextField(label="Optimizing for", value=row.optimization_goal, kind="badge")
        )
    if row.billing_event:
        fields.append(
            ContextField(label="Billing event", value=row.billing_event, kind="badge")
        )
    daily = _money_str(row.daily_budget)
    if daily:
        fields.append(ContextField(label="Daily budget", value=daily, kind="money"))
    lifetime = _money_str(row.lifetime_budget)
    if lifetime:
        fields.append(ContextField(label="Lifetime budget", value=lifetime, kind="money"))
    # Targeting is a deeply nested JSONB — surface just the top-level keys
    # as a readable summary instead of dumping the whole structure.
    if isinstance(row.targeting, dict) and row.targeting:
        keys = sorted(row.targeting.keys())
        summary = ", ".join(keys[:4])
        if len(keys) > 4:
            summary += f", +{len(keys) - 4} more"
        fields.append(
            ContextField(
                label="Targeting",
                value=summary,
                kind="text",
                hint="Top-level targeting dimensions currently set",
            )
        )
    return row, fields


def _ad_context(
    db: Session, org_id: str, ad_id: str
) -> tuple[Optional[MetaAdsAd], list[ContextField], Optional[MetaAdsCreative]]:
    row = (
        db.query(MetaAdsAd)
        .filter(
            MetaAdsAd.organization_id == org_id,
            MetaAdsAd.ad_id == ad_id,
        )
        .first()
    )
    if row is None:
        return None, [], None
    fields: list[ContextField] = []
    status_value = row.effective_status or row.status
    if status_value:
        fields.append(ContextField(label="Status", value=status_value, kind="status"))
    if row.media_type:
        fields.append(ContextField(label="Media", value=row.media_type, kind="badge"))
    # Pull the linked creative if present so the headline shows up — gives
    # the user instant recall of which ad this was without leaving the card.
    creative: Optional[MetaAdsCreative] = None
    if row.creative_id:
        creative = (
            db.query(MetaAdsCreative)
            .filter(
                MetaAdsCreative.organization_id == org_id,
                MetaAdsCreative.creative_id == row.creative_id,
            )
            .first()
        )
        if creative is not None:
            if creative.headline:
                fields.append(
                    ContextField(label="Headline", value=creative.headline, kind="text")
                )
            if creative.cta_type:
                fields.append(
                    ContextField(label="CTA", value=creative.cta_type, kind="badge")
                )
    return row, fields, creative


def _account_context(
    db: Session, org_id: str, account_id: str
) -> tuple[Optional[OrganizationMetaAdsAccount], list[ContextField]]:
    row = (
        db.query(OrganizationMetaAdsAccount)
        .filter(
            OrganizationMetaAdsAccount.organization_id == org_id,
            OrganizationMetaAdsAccount.account_id == account_id,
        )
        .first()
    )
    if row is None:
        return None, []
    fields: list[ContextField] = []
    fields.append(
        ContextField(
            label="Status",
            value="ACTIVE" if row.is_active else "INACTIVE",
            kind="status",
        )
    )
    if row.sync_enabled is not None:
        fields.append(
            ContextField(
                label="Sync",
                value="ENABLED" if row.sync_enabled else "DISABLED",
                kind="badge",
            )
        )
    if row.last_sync_at:
        # Format as ISO date — frontend turns it into "N days ago" via the
        # same helper used by the synced_at field on the event itself.
        fields.append(
            ContextField(
                label="Last sync",
                value=row.last_sync_at.isoformat(),
                kind="text",
                hint="Most recent successful insights sync for this account",
            )
        )
    return row, fields


@router.get("/{event_id}/context", response_model=ChangeEventContextResponse)
def get_change_event_context(
    event_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
):
    """Object snapshot for the object this event modified — current state.

    Layered above the diff on card expand so users can see what the campaign
    / ad set / ad looks like NOW, not just what the event changed. Reuses the
    existing per-level metadata tables (no new joins beyond what the rest of
    the dashboard already queries).

    Returns a generic ContextField list so the UI renders uniformly across
    object types. The renderer adds parent-lineage breadcrumbs for ADGROUP /
    CAMPAIGN (ad set) events so users see the campaign/ad-set hierarchy.

    Facility scope enforced same as `/changes/{event_id}` — the event lookup
    is narrowed before we ever load the object snapshot, so a facility user
    can't probe arbitrary event ids.
    """
    fac_accounts, fac_overrides = _facility_meta_scope(db, tenant.org_id, fctx.facility_id)

    base_q = db.query(MetaAdsChangeEvent).filter(
        MetaAdsChangeEvent.id == event_id,
        MetaAdsChangeEvent.organization_id == tenant.org_id,
    )
    if fac_accounts is not None:
        scope_filters: list = []
        _apply_meta_facility_scope(scope_filters, MetaAdsChangeEvent, fac_accounts, fac_overrides or [])
        if scope_filters:
            base_q = base_q.filter(*scope_filters)
    event = base_q.first()
    if not event:
        raise HTTPException(status_code=404, detail="Change event not found")

    # Account name lookup is cheap — single row.
    account_name = _account_name_lookup(db, tenant.org_id, [event.account_id]).get(
        event.account_id
    )

    obj_type_raw = (event.object_type or "").upper()
    obj_label = translate_object_type(obj_type_raw)
    fields: list[ContextField] = []
    found = True
    not_found_reason: Optional[str] = None
    parent_campaign_id: Optional[str] = None
    parent_campaign_name: Optional[str] = None
    parent_adset_id: Optional[str] = None
    parent_adset_name: Optional[str] = None

    if obj_type_raw == "CAMPAIGN_GROUP":
        row, fields, _ = _campaign_context(db, tenant.org_id, event.object_id)
        if row is None:
            found = False
            not_found_reason = "Campaign not in our local mirror — may have been deleted or never synced."
    elif obj_type_raw == "CAMPAIGN":
        row, fields = _adset_context(db, tenant.org_id, event.object_id)
        if row is None:
            found = False
            not_found_reason = "Ad set not in our local mirror."
        else:
            # Parent breadcrumb — single outerjoin instead of a follow-up SELECT.
            if row.campaign_id:
                parent_campaign_id = row.campaign_id
                parent_row = (
                    db.query(MetaAdsCampaign.name)
                    .filter(
                        MetaAdsCampaign.organization_id == tenant.org_id,
                        MetaAdsCampaign.campaign_id == row.campaign_id,
                    )
                    .first()
                )
                if parent_row:
                    parent_campaign_name = parent_row[0]
    elif obj_type_raw == "ADGROUP":
        row, fields, _ = _ad_context(db, tenant.org_id, event.object_id)
        if row is None:
            found = False
            not_found_reason = "Ad not in our local mirror."
        else:
            # Lineage: ad → ad set → campaign. Batched into ONE joined query
            # so card-expand pays a single round-trip instead of three.
            # Outerjoin so an orphaned ad set (rare but seen in tests) still
            # surfaces the ad set name without losing the lineage entirely.
            if row.adset_id:
                parent_adset_id = row.adset_id
                lineage = (
                    db.query(
                        MetaAdsAdSet.name.label("adset_name"),
                        MetaAdsAdSet.campaign_id.label("campaign_id"),
                        MetaAdsCampaign.name.label("campaign_name"),
                    )
                    .outerjoin(
                        MetaAdsCampaign,
                        and_(
                            MetaAdsCampaign.organization_id == tenant.org_id,
                            MetaAdsCampaign.campaign_id == MetaAdsAdSet.campaign_id,
                        ),
                    )
                    .filter(
                        MetaAdsAdSet.organization_id == tenant.org_id,
                        MetaAdsAdSet.adset_id == row.adset_id,
                    )
                    .first()
                )
                if lineage is not None:
                    parent_adset_name = lineage.adset_name
                    if lineage.campaign_id:
                        parent_campaign_id = lineage.campaign_id
                        parent_campaign_name = lineage.campaign_name
    elif obj_type_raw == "ACCOUNT":
        row, fields = _account_context(db, tenant.org_id, event.object_id)
        if row is None:
            found = False
            not_found_reason = "Account not in our connected accounts table."
    else:
        found = False
        not_found_reason = f"Unknown object type '{obj_type_raw}'."

    return ChangeEventContextResponse(
        object_type=obj_label,
        object_id=event.object_id,
        object_name=event.object_name,
        account_id=event.account_id,
        account_name=account_name,
        found=found,
        not_found_reason=not_found_reason,
        fields=fields,
        parent_campaign_id=parent_campaign_id,
        parent_campaign_name=parent_campaign_name,
        parent_adset_id=parent_adset_id,
        parent_adset_name=parent_adset_name,
    )


# =============================================================================
# GET /meta/dashboard/changes/{event_id}/impact — pre/post deltas + confidence
# (Tier 2 + Tier 3 integrated)
# =============================================================================


def _serialize_metrics(agg) -> ImpactMetrics:
    return ImpactMetrics(
        days=agg.days,
        spend=agg.spend,
        impressions=agg.impressions,
        clicks=agg.clicks,
        leads=agg.leads,
        cpl=agg.cpl,
        cpm=agg.cpm,
        ctr=agg.ctr,
    )


def _impact_to_response(event_id: int, report: ImpactReport) -> ImpactResponse:
    return ImpactResponse(
        event_id=event_id,
        applicable=report.applicable,
        window_days=report.window_days,
        object_level=report.object_level,
        pre=_serialize_metrics(report.pre) if report.pre else None,
        post=_serialize_metrics(report.post) if report.post else None,
        spend_delta_pct=report.spend_delta_pct,
        leads_delta_abs=report.leads_delta_abs,
        cpl_delta_pct=report.cpl_delta_pct,
        ctr_delta_pct=report.ctr_delta_pct,
        headline_metric=report.headline_metric,
        headline_delta_pct=report.headline_delta_pct,
        headline_is_improvement=report.headline_is_improvement,
        confidence=report.confidence,
        co_event_count=report.co_event_count,
        leads_pre_count=report.leads_pre_count,
        leads_post_count=report.leads_post_count,
        leads_attributed=[ImpactLead(**l) for l in report.leads_attributed],
        admits_pre_count=report.admits_pre_count,
        admits_post_count=report.admits_post_count,
        admits_delta_abs=report.admits_delta_abs,
        admit_data_available=report.admit_data_available,
        admit_lookback_days=report.admit_lookback_days,
    )


@router.get("/{event_id}/impact", response_model=ImpactResponse)
def get_change_event_impact(
    event_id: int,
    window_days: int = Query(DEFAULT_WINDOW_DAYS, ge=2, le=30),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
):
    """Pre/post metric deltas + lead attribution + confidence for one event.

    Facility-scoped same as other detail endpoints — the event lookup is
    narrowed first, so impact compute only runs on events the user can see.
    """
    fac_accounts, fac_overrides = _facility_meta_scope(db, tenant.org_id, fctx.facility_id)
    base_q = db.query(MetaAdsChangeEvent).filter(
        MetaAdsChangeEvent.id == event_id,
        MetaAdsChangeEvent.organization_id == tenant.org_id,
    )
    if fac_accounts is not None:
        scope_filters: list = []
        _apply_meta_facility_scope(scope_filters, MetaAdsChangeEvent, fac_accounts, fac_overrides or [])
        if scope_filters:
            base_q = base_q.filter(*scope_filters)
    event = base_q.first()
    if not event:
        raise HTTPException(status_code=404, detail="Change event not found")
    report = compute_event_impact(db, event, window_days=window_days)
    return _impact_to_response(event_id, report)


# =============================================================================
# GET /meta/dashboard/changes/{event_id}/funnel — multi-window + admit funnel
#                                                + causal baseline (Deep tier)
# =============================================================================


def _serialize_funnel(funnel) -> Optional[AdmitFunnelModel]:
    if funnel is None:
        return None
    return AdmitFunnelModel(**vars(funnel))


def _serialize_baseline(bl) -> Optional[CausalBaselineModel]:
    if bl is None:
        return None
    return CausalBaselineModel(**vars(bl))


@router.get("/{event_id}/funnel", response_model=MultiWindowImpactResponse)
def get_change_event_funnel(
    event_id: int,
    windows: Optional[str] = Query(
        None, description="Comma-separated window-day list (e.g. '7,30,60,90'). Default: all four."
    ),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
):
    """Full pre/post + admit funnel + causal baseline at MULTIPLE horizons.

    Where `/impact` returns one window, this returns 7d/30d/60d/90d in a
    single response so the UI can show CPL signal at 7d AND admit signal at
    60d. Admit data joins through `organization_meta_leads` → `crm_enhancement`;
    causal baseline subtracts the org-wide trend over the same window
    (difference-in-differences proxy).

    Facility scope enforced — event row lookup is narrowed first, so a
    facility user can't probe events whose account they don't own.
    """
    fac_accounts, fac_overrides = _facility_meta_scope(db, tenant.org_id, fctx.facility_id)
    base_q = db.query(MetaAdsChangeEvent).filter(
        MetaAdsChangeEvent.id == event_id,
        MetaAdsChangeEvent.organization_id == tenant.org_id,
    )
    if fac_accounts is not None:
        scope_filters: list = []
        _apply_meta_facility_scope(scope_filters, MetaAdsChangeEvent, fac_accounts, fac_overrides or [])
        if scope_filters:
            base_q = base_q.filter(*scope_filters)
    event = base_q.first()
    if not event:
        raise HTTPException(status_code=404, detail="Change event not found")

    # Parse window list from query — default to the service's standard set.
    window_tuple = MULTI_WINDOW_DAYS
    if windows:
        try:
            parsed = tuple(int(w.strip()) for w in windows.split(",") if w.strip())
            if parsed:
                # Validate range — same bounds as single-window endpoint.
                window_tuple = tuple(w for w in parsed if 2 <= w <= 180)
        except (TypeError, ValueError):
            pass

    reports = compute_multi_window_impact(db, event, windows=window_tuple)
    if not reports:
        # ACCOUNT-level event — no row-level join. Return applicable=False
        # consistently.
        return MultiWindowImpactResponse(
            event_id=event_id,
            applicable=False,
            object_level=translate_object_type(event.object_type),
            windows=[],
        )

    return MultiWindowImpactResponse(
        event_id=event_id,
        applicable=True,
        object_level=translate_object_type(event.object_type),
        windows=[
            WindowedImpactModel(
                window_days=r.window_days,
                pre=_serialize_metrics(r.pre) if r.pre else None,
                post=_serialize_metrics(r.post) if r.post else None,
                spend_delta_pct=r.spend_delta_pct,
                leads_delta_abs=r.leads_delta_abs,
                cpl_delta_pct=r.cpl_delta_pct,
                ctr_delta_pct=r.ctr_delta_pct,
                confidence=r.confidence,
                co_event_count=r.co_event_count,
                funnel=_serialize_funnel(r.funnel),
                baseline=_serialize_baseline(r.baseline),
            )
            for r in reports
        ],
    )


# =============================================================================
# GET /meta/dashboard/changes/{event_id}/creative-diff — old vs new creative
# (Tier 4)
# =============================================================================


def _build_creative_asset(
    creative: Optional[MetaAdsCreative],
    *,
    not_available_reason: Optional[str] = None,
) -> CreativeAsset:
    if creative is None:
        return CreativeAsset(available=False, not_available_reason=not_available_reason)
    return CreativeAsset(
        creative_id=creative.creative_id,
        headline=getattr(creative, "headline", None),
        body=getattr(creative, "body", None),
        cta_type=getattr(creative, "cta_type", None),
        link_url=getattr(creative, "link_url", None),
        thumbnail_url=getattr(creative, "thumbnail_s3_path", None) or getattr(creative, "image_hash", None),
        media_type=None,
        available=True,
    )


@router.get("/{event_id}/creative-diff", response_model=CreativeDiffResponse)
def get_creative_diff(
    event_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
):
    """Old vs new creative for `creative_updated` family events.

    Only applies to ADGROUP events. For non-creative events, returns
    `applicable=False` with a hint so the UI can hide the panel.

    Best-effort: Meta only retains the currently-attached creative per ad
    in our local mirror, so `old` is often unavailable. When it is, the
    response is still returned with `old.available=false` and a hint —
    the UI shows the new creative + a "previous version not retained" note
    rather than 500ing.
    """
    fac_accounts, fac_overrides = _facility_meta_scope(db, tenant.org_id, fctx.facility_id)
    base_q = db.query(MetaAdsChangeEvent).filter(
        MetaAdsChangeEvent.id == event_id,
        MetaAdsChangeEvent.organization_id == tenant.org_id,
    )
    if fac_accounts is not None:
        scope_filters: list = []
        _apply_meta_facility_scope(scope_filters, MetaAdsChangeEvent, fac_accounts, fac_overrides or [])
        if scope_filters:
            base_q = base_q.filter(*scope_filters)
    event = base_q.first()
    if not event:
        raise HTTPException(status_code=404, detail="Change event not found")

    if (event.object_type or "").upper() != "ADGROUP":
        return CreativeDiffResponse(
            event_id=event_id,
            applicable=False,
            not_applicable_reason=f"Creative diff applies only to ad-level events. This event targets {translate_object_type(event.object_type)}.",
        )
    is_creative_event = "creative" in (event.event_type or "").lower()
    if not is_creative_event:
        return CreativeDiffResponse(
            event_id=event_id,
            applicable=False,
            not_applicable_reason=f"Event type '{event.event_type}' doesn't change a creative.",
        )

    # NEW creative — what the ad currently links to.
    new_creative: Optional[MetaAdsCreative] = None
    ad = (
        db.query(MetaAdsAd)
        .filter(
            MetaAdsAd.organization_id == tenant.org_id,
            MetaAdsAd.ad_id == event.object_id,
        )
        .first()
    )
    if ad is not None and ad.creative_id:
        new_creative = (
            db.query(MetaAdsCreative)
            .filter(
                MetaAdsCreative.organization_id == tenant.org_id,
                MetaAdsCreative.creative_id == ad.creative_id,
            )
            .first()
        )

    # OLD creative — try the extra_data payload's old_value field (Meta
    # typically writes the previous creative_id there). May or may not be
    # in our mirror. Schema contract with the Meta Ads Pipeline:
    #   extra_data: {"old_value": "<creative_id>", "new_value": "..."}
    # If the writer ever changes the key, safe_payload + the multi-key
    # _get_str probe keeps us from KeyError'ing on bad rows.
    old_creative: Optional[MetaAdsCreative] = None
    old_reason: Optional[str] = None
    payload = safe_payload(event.extra_data)
    if payload:
        old_id_raw = payload.get("old_value") or payload.get("old_creative_id") or payload.get("previous_creative_id")
        if isinstance(old_id_raw, (str, int)) and str(old_id_raw).strip():
            old_id = str(old_id_raw).strip()
            old_creative = (
                db.query(MetaAdsCreative)
                .filter(
                    MetaAdsCreative.organization_id == tenant.org_id,
                    MetaAdsCreative.creative_id == old_id,
                )
                .first()
            )
            if old_creative is None:
                old_reason = (
                    f"Previous creative ({old_id}) is not in our local mirror — "
                    "Meta only retains the currently-attached creative per ad."
                )
        else:
            old_reason = "Event payload didn't include a previous creative_id."
    else:
        old_reason = "Event payload was empty."

    return CreativeDiffResponse(
        event_id=event_id,
        applicable=True,
        old=_build_creative_asset(old_creative, not_available_reason=old_reason),
        new=_build_creative_asset(
            new_creative,
            not_available_reason="No creative currently attached to this ad." if new_creative is None else None,
        ),
    )


