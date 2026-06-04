"""
Account trajectory — cumulative state from change events + insights.

Reframes an ad account from "current snapshot" to "trajectory shaped by
decisions": for the window, walks every change event in chronological order
and computes the cumulative net effect.

Backs `/changes/accounts/{account_id}/trajectory`. UI renders this as a
single chart with metric series + change markers, so the user sees both
"what changed when" and "where the metric was when each change happened."
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import Integer, func
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import (
    MetaAdsChangeEvent,
    MetaAdsInsightsDaily,
)
from app.services.meta_change_event_renderer import (
    classify_significance,
    render_event,
    safe_payload,
    translate_object_type,
)


@dataclass
class TrajectoryDay:
    """One day of metric series — used for the trajectory chart's x-axis."""

    date: str  # YYYY-MM-DD
    spend: float
    impressions: int
    clicks: int
    leads: int


@dataclass
class TrajectoryChange:
    """One change event in the trajectory — used for the chart's markers."""

    event_id: int
    event_time: datetime
    object_type: str
    object_id: str
    object_name: Optional[str]
    actor_name: Optional[str]
    event_type: str
    significance: str
    headline: str


@dataclass
class CumulativeState:
    """Net change in metrics over the window — the "story so far" for the
    account. Compare these to the window's metric series to see how much
    of the movement the changes account for."""

    days: int
    net_spend_delta_pct: Optional[float]
    net_leads_delta_abs: int
    net_cpl_delta_pct: Optional[float]
    total_high_impact_changes: int
    total_changes: int


def _date_str(d):
    # SQLite returns python date or string; normalize.
    if hasattr(d, "isoformat"):
        return d.isoformat()
    return str(d)


def compute_account_trajectory(
    db: Session,
    org_id: str,
    account_id: str,
    days: int = 90,
) -> dict:
    """Build a per-day metric series + chronological change-event list +
    cumulative-state summary for one ad account over the window.

    Returns a structured dict the frontend renders as a single timeline
    chart. Insights-daily is queried once per account per window; events
    are pulled by (org, account_id, event_time DESC) — both hit existing
    composite indexes.
    """
    # UTC-explicit to match the rest of the change-events service layer.
    # SQLAlchemy DateTime columns are naive UTC — strip tzinfo at boundary.
    end = datetime.now(timezone.utc).replace(tzinfo=None)
    start = end - timedelta(days=days)

    # Daily metric series.
    rows = (
        db.query(
            MetaAdsInsightsDaily.date,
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
        )
        .filter(
            MetaAdsInsightsDaily.organization_id == org_id,
            MetaAdsInsightsDaily.account_id == account_id,
            MetaAdsInsightsDaily.date >= start,
            MetaAdsInsightsDaily.date <= end,
        )
        .group_by(MetaAdsInsightsDaily.date)
        .order_by(MetaAdsInsightsDaily.date)
        .all()
    )
    series = [
        TrajectoryDay(
            date=_date_str(r.date),
            spend=float(r.spend or 0),
            impressions=int(r.impressions or 0),
            clicks=int(r.clicks or 0),
            leads=int(r.leads or 0),
        )
        for r in rows
    ]

    # Change events — chronological.
    ev_rows = (
        db.query(MetaAdsChangeEvent)
        .filter(
            MetaAdsChangeEvent.organization_id == org_id,
            MetaAdsChangeEvent.account_id == account_id,
            MetaAdsChangeEvent.event_time >= start,
            MetaAdsChangeEvent.event_time <= end,
        )
        .order_by(MetaAdsChangeEvent.event_time.asc())
        .limit(500)
        .all()
    )
    changes: list[TrajectoryChange] = []
    high_impact_count = 0
    for ev in ev_rows:
        sig = classify_significance(ev.event_type)
        if sig == "high":
            high_impact_count += 1
        rendered = render_event(
            ev.event_type,
            safe_payload(ev.extra_data),
            ev.translated_event_type,
        )
        changes.append(
            TrajectoryChange(
                event_id=ev.id,
                event_time=ev.event_time,
                object_type=translate_object_type(ev.object_type),
                object_id=ev.object_id,
                object_name=ev.object_name,
                actor_name=ev.actor_name,
                event_type=ev.event_type,
                significance=sig,
                headline=rendered.get("headline", ""),
            )
        )

    cum = _compute_cumulative(series, changes, days, high_impact_count)
    return {"series": series, "changes": changes, "cumulative": cum, "window_days": days}


def _compute_cumulative(
    series: list,
    changes: list,
    days: int,
    high_impact_count: int,
) -> CumulativeState:
    """First-half vs second-half compare of the trajectory window.

    Extracted from `compute_account_trajectory` so the math is unit-testable
    independent of the SQL. Empty series → zero/None deltas; single-day
    series → identical halves (delta is always zero by definition). The
    `or series[:1]` / `or series[-1:]` fallbacks keep `_agg` from receiving
    an empty list when len(series) < 2.
    """
    if not series:
        return CumulativeState(
            days=days,
            net_spend_delta_pct=None,
            net_leads_delta_abs=0,
            net_cpl_delta_pct=None,
            total_high_impact_changes=high_impact_count,
            total_changes=len(changes),
        )

    half = len(series) // 2
    first = series[:half] or series[:1]
    second = series[half:] or series[-1:]

    def _agg(rows_):
        return (
            sum(r.spend for r in rows_),
            sum(r.leads for r in rows_),
        )

    f_spend, f_leads = _agg(first)
    s_spend, s_leads = _agg(second)

    def _pct(a, b):
        if a == 0:
            return None
        return ((b - a) / a) * 100.0

    net_spend_pct = _pct(f_spend, s_spend)
    net_leads_abs = int(s_leads) - int(f_leads)
    f_cpl = (f_spend / f_leads) if f_leads > 0 else None
    s_cpl = (s_spend / s_leads) if s_leads > 0 else None
    net_cpl_pct = (
        None
        if f_cpl is None or s_cpl is None
        else ((s_cpl - f_cpl) / f_cpl) * 100.0
    )

    return CumulativeState(
        days=days,
        net_spend_delta_pct=net_spend_pct,
        net_leads_delta_abs=net_leads_abs,
        net_cpl_delta_pct=net_cpl_pct,
        total_high_impact_changes=high_impact_count,
        total_changes=len(changes),
    )
