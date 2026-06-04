"""
Cohort analysis for `meta_ads_change_events`.

Aggregates per-event impact reports across the ORG's history to surface
"this kind of change works here, this one doesn't" — typed knowledge,
not just per-event correlations.

Backs the `/changes/cohorts` endpoint + the CohortInsightsPanel on the
Changes tab. Also folded into the AI Analyst prompt context so Claude
can answer "have targeting expansions ever worked for us?"

Performance notes:
- Cohorts are computed lazily per request; cached for 1h.
- Inner loop is bounded by `max_events_per_cohort` (default 30) so a chatty
  org's "creative_thumbnail_regenerated" cohort doesn't drag down the whole
  endpoint.
- ACCOUNT-level events excluded — no row-level join target in insights_daily.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from statistics import median, mean
from typing import Optional

from loguru import logger
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import MetaAdsChangeEvent
from app.services.meta_change_event_renderer import classify_significance
from app.services.meta_change_impact import compute_event_impact, ImpactReport


@dataclass
class CohortStats:
    """Aggregated impact stats for one event_type cohort over the window."""

    event_type: str
    sample_size: int
    high_confidence_count: int
    # Wins / regressions where the post-window pulled the headline metric
    # in the helpful / harmful direction at >= MEDIUM confidence.
    wins: int
    regressions: int
    no_change: int
    # Median CPL delta % across the cohort. Median over mean → robust to a
    # single outlier campaign destroying the read.
    median_cpl_delta_pct: Optional[float]
    median_leads_delta_abs: Optional[float]
    median_admits_delta_abs: Optional[float]
    # Lead arrival rate — total leads attributed to all events in this
    # cohort. Useful for low-volume cohorts where "+1 lead" is meaningful.
    total_leads_attributed: int
    total_admits_attributed: int
    # Most-recent event in the cohort — lets the UI sort by "what's been
    # tried lately?"
    last_event_at: Optional[datetime]


def compute_cohorts(
    db: Session,
    org_id: str,
    *,
    days: int = 90,
    account_id: Optional[str] = None,
    facility_account_ids: Optional[list[str]] = None,
    max_events_per_cohort: int = 30,
    min_cohort_size: int = 3,
) -> list[CohortStats]:
    """Group every change in the window by event_type, aggregate impact.

    Args:
        days: Lookback window. 90d is a sensible default for cohort signal
            in a low-volume B2B-style account; longer windows pick up
            seasonal effects we don't want to attribute to the change.
        account_id: Filter to one account when provided.
        facility_account_ids: Multi-account narrow (Epic 12 facility scope).
        max_events_per_cohort: Per-cohort inner loop cap.
        min_cohort_size: Drop cohorts with fewer than this many events
            (statistical floor — 2 events isn't a cohort, it's anecdote).

    Returns:
        Cohorts sorted by sample_size desc.
    """
    # UTC-explicit so freshness comparisons don't depend on the host TZ;
    # we strip tzinfo at the boundary because SQLAlchemy DateTime columns
    # are naive UTC in this codebase.
    end = datetime.now(timezone.utc).replace(tzinfo=None)
    start = end - timedelta(days=days)

    filters = [
        MetaAdsChangeEvent.organization_id == org_id,
        MetaAdsChangeEvent.event_time >= start,
        MetaAdsChangeEvent.event_time <= end,
        MetaAdsChangeEvent.object_type != "ACCOUNT",
    ]
    if account_id:
        filters.append(MetaAdsChangeEvent.account_id == account_id)
    if facility_account_ids is not None:
        if not facility_account_ids:
            # Facility has no accounts → empty cohort set, not a crash.
            return []
        filters.append(MetaAdsChangeEvent.account_id.in_(facility_account_ids))

    # Group events by event_type. We pull rows (not just counts) because we
    # need to compute impact per event. Bounded by max_events_per_cohort *
    # ~10 event types = ~300 events worst case → fast.
    rows = (
        db.query(MetaAdsChangeEvent)
        .filter(*filters)
        .order_by(MetaAdsChangeEvent.event_time.desc())
        .limit(max_events_per_cohort * 12)  # 12 candidate cohorts max
        .all()
    )

    bucketed: dict[str, list[MetaAdsChangeEvent]] = defaultdict(list)
    for r in rows:
        if classify_significance(r.event_type) == "low":
            # Skip noisy low-significance events from cohort analysis —
            # they'd dominate raw counts but add no decision-grade signal.
            continue
        if len(bucketed[r.event_type]) < max_events_per_cohort:
            bucketed[r.event_type].append(r)

    out: list[CohortStats] = []
    for event_type, events in bucketed.items():
        if len(events) < min_cohort_size:
            continue
        reports: list[ImpactReport] = []
        for ev in events:
            try:
                r = compute_event_impact(db, ev)
            except Exception as exc:  # noqa: BLE001
                logger.debug(
                    "cohort: compute_event_impact failed for event_id={} type={}: {}",
                    ev.id, event_type, exc,
                )
                continue
            if r.applicable and r.confidence in ("medium", "high"):
                reports.append(r)
        if len(reports) < min_cohort_size:
            continue

        wins = sum(1 for r in reports if r.headline_is_improvement is True)
        regressions = sum(1 for r in reports if r.headline_is_improvement is False)
        no_change = len(reports) - wins - regressions
        high_conf = sum(1 for r in reports if r.confidence == "high")

        cpl_deltas = [r.cpl_delta_pct for r in reports if r.cpl_delta_pct is not None]
        leads_deltas = [r.leads_delta_abs for r in reports if r.leads_delta_abs is not None]

        total_leads = sum(r.leads_post_count for r in reports)
        # Admit data — wired through from compute_event_impact's single-window
        # funnel. Only roll up reports where the admit join actually returned
        # data; otherwise zero admits would silently dominate the median.
        admit_reports = [r for r in reports if r.admit_data_available]
        total_admits = sum(r.admits_post_count for r in admit_reports)
        admits_deltas: list[int] = [r.admits_delta_abs for r in admit_reports]

        out.append(
            CohortStats(
                event_type=event_type,
                sample_size=len(reports),
                high_confidence_count=high_conf,
                wins=wins,
                regressions=regressions,
                no_change=no_change,
                median_cpl_delta_pct=median(cpl_deltas) if cpl_deltas else None,
                median_leads_delta_abs=median(leads_deltas) if leads_deltas else None,
                median_admits_delta_abs=median(admits_deltas) if admits_deltas else None,
                total_leads_attributed=int(total_leads),
                total_admits_attributed=total_admits,
                last_event_at=max(ev.event_time for ev in events),
            )
        )

    out.sort(key=lambda c: c.sample_size, reverse=True)
    return out
