"""Cross-facility benchmark service (Epic 12 Phase 5.1).

Single source of truth for per-facility KPI computation. Consumed by:
  - GET /benchmark/facilities (app/routes/benchmark_api.py)
  - compare_facilities analyst tool (app/llm/analyst_tools.py, Phase 5.3)
  - detect_facility_variance worker (app/workers/facility_variance_tasks.py, Phase 5.4)

Everything routes through the Phase 4 derivation helpers — no stored
`facility_id` on the sync-written fact tables; facility attribution is
derived at read time via FacilityResolver caches.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Iterable, Optional

from loguru import logger
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import (
    CampaignPerformance,
    Facility,
    MetaAdsInsightsDaily,
    OrganizationMetaLead,
    OrganizationSalesforceLead,
)
from app.services.facility_derivation import (
    derive_campaign_perf_facility,
    derive_meta_insights_facility,
    derive_meta_leads_facility,
    derive_sf_lead_facility,
)
from app.services.facility_resolver import FacilityResolver


# Stable canonical metric ids surfaced everywhere. Kept here so the
# analyst tool's input_schema enum and the frontend metric multi-select
# stay in sync with the service.
SUPPORTED_METRICS: tuple[str, ...] = (
    "spend",
    "leads",
    "cpl",
    "admit_rate",
    "conversion_rate",
)

# 2σ threshold for outlier alerts. Configurable later if Phase 5.4
# tuning needs it.
_OUTLIER_ZSCORE = 2.0


def _round_money(v: float) -> float:
    return round(float(v), 2)


def _round_rate(v: float) -> float:
    return round(float(v), 4)


def _safe_div(num: float, denom: float) -> Optional[float]:
    if not denom:
        return None
    return num / denom


def _facility_raw_metrics(
    db: Session,
    *,
    org_id: str,
    facility_id: Optional[str],
    start_date: date,
    end_date: date,
    resolver: FacilityResolver,
) -> dict[str, float]:
    """Compute raw per-facility values for one facility (or org-aggregate
    when facility_id is None).

    Returns a dict with keys:
        spend          USD, sum of Google Ads cost_micros/1e6 + Meta spend
        leads          SF lead count + Meta lead count (over the window)
        cpl            spend / leads, None when leads = 0
        admitted       count of SF leads with status flag mapping to "admitted"
        admit_rate     admitted / leads
        converted      count of SF leads where is_converted = True
        conversion_rate converted / leads
    """
    # --- Spend (Google + Meta) ---
    google_q = (
        db.query(func.coalesce(func.sum(CampaignPerformance.cost_micros), 0))
        .filter(CampaignPerformance.organization_id == org_id)
        .filter(CampaignPerformance.date >= start_date)
        .filter(CampaignPerformance.date <= end_date)
    )
    google_q = derive_campaign_perf_facility(google_q, facility_id, resolver)
    google_spend_micros = google_q.scalar() or 0
    google_spend = float(google_spend_micros) / 1e6

    meta_q = (
        db.query(func.coalesce(func.sum(MetaAdsInsightsDaily.spend), 0))
        .filter(MetaAdsInsightsDaily.organization_id == org_id)
        .filter(MetaAdsInsightsDaily.date >= start_date)
        .filter(MetaAdsInsightsDaily.date <= end_date)
    )
    meta_q = derive_meta_insights_facility(meta_q, facility_id, resolver)
    meta_spend = float(meta_q.scalar() or 0)

    spend = google_spend + meta_spend

    # --- Leads (SF + Meta) ---
    sf_q = (
        db.query(func.count(OrganizationSalesforceLead.id))
        .filter(OrganizationSalesforceLead.organization_id == org_id)
        .filter(OrganizationSalesforceLead.created_date >= start_date)
        .filter(
            OrganizationSalesforceLead.created_date
            < datetime.combine(end_date, datetime.min.time()) + timedelta(days=1)
        )
    )
    sf_q = derive_sf_lead_facility(sf_q, facility_id, resolver)
    sf_leads = int(sf_q.scalar() or 0)

    meta_leads_q = (
        db.query(func.count(OrganizationMetaLead.id))
        .filter(OrganizationMetaLead.organization_id == org_id)
        .filter(OrganizationMetaLead.created_time >= start_date)
        .filter(
            OrganizationMetaLead.created_time
            < datetime.combine(end_date, datetime.min.time()) + timedelta(days=1)
        )
    )
    meta_leads_q = derive_meta_leads_facility(meta_leads_q, facility_id, resolver)
    meta_leads = int(meta_leads_q.scalar() or 0)

    leads = sf_leads + meta_leads

    # --- Conversion / admit rate from SF leads ---
    # The funnel logic in salesforce_fetcher.py uses sf_context to map
    # stage names; here we use the canonical fields directly:
    #   is_converted = True   → converted
    #   status = 'admitted'   → admitted (raw match; sf_context refinement
    #                           is a future enhancement)
    converted = 0
    admitted = 0
    if sf_leads > 0:
        cv_q = (
            db.query(func.count(OrganizationSalesforceLead.id))
            .filter(OrganizationSalesforceLead.organization_id == org_id)
            .filter(OrganizationSalesforceLead.created_date >= start_date)
            .filter(
                OrganizationSalesforceLead.created_date
                < datetime.combine(end_date, datetime.min.time()) + timedelta(days=1)
            )
            .filter(OrganizationSalesforceLead.is_converted == True)  # noqa: E712
        )
        cv_q = derive_sf_lead_facility(cv_q, facility_id, resolver)
        converted = int(cv_q.scalar() or 0)

        adm_q = (
            db.query(func.count(OrganizationSalesforceLead.id))
            .filter(OrganizationSalesforceLead.organization_id == org_id)
            .filter(OrganizationSalesforceLead.created_date >= start_date)
            .filter(
                OrganizationSalesforceLead.created_date
                < datetime.combine(end_date, datetime.min.time()) + timedelta(days=1)
            )
            .filter(func.lower(OrganizationSalesforceLead.status) == "admitted")
        )
        adm_q = derive_sf_lead_facility(adm_q, facility_id, resolver)
        admitted = int(adm_q.scalar() or 0)

    cpl = _safe_div(spend, leads)
    admit_rate = _safe_div(admitted, leads)
    conversion_rate = _safe_div(converted, leads)

    return {
        "spend": _round_money(spend),
        "leads": leads,
        "cpl": _round_money(cpl) if cpl is not None else None,
        "admitted": admitted,
        "admit_rate": _round_rate(admit_rate) if admit_rate is not None else None,
        "converted": converted,
        "conversion_rate": _round_rate(conversion_rate)
        if conversion_rate is not None
        else None,
    }


def _rank_metric(
    values: list[tuple[str, Optional[float]]],
    *,
    lower_is_better: bool,
) -> dict[str, dict[str, Any]]:
    """Given [(facility_id, value), ...] return per-facility rank/percentile.

    `lower_is_better` controls direction: True for CPL (lower CPL wins).
    Facilities with None values get rank=None (they sit out of the ranking).
    """
    eligible = [(fid, v) for fid, v in values if v is not None]
    if not eligible:
        return {fid: {"rank": None, "percentile": None, "winner": False} for fid, _ in values}

    eligible.sort(key=lambda x: x[1], reverse=not lower_is_better)
    n = len(eligible)
    out: dict[str, dict[str, Any]] = {}
    for rank0, (fid, _v) in enumerate(eligible):
        rank = rank0 + 1
        # Percentile: higher = better. The #1 rank gets 100; the last
        # gets ~0. Use (n - rank0) / n * 100 so the best is 100%.
        percentile = round((n - rank0) / n * 100)
        out[fid] = {"rank": rank, "percentile": percentile, "winner": rank == 1}
    # Facilities with None values get rank=None.
    for fid, v in values:
        if fid not in out:
            out[fid] = {"rank": None, "percentile": None, "winner": False}
    return out


def _zscore(value: Optional[float], peers: list[float]) -> Optional[float]:
    """Compute z-score of `value` against the `peers` distribution.

    Returns None when value is None, peers has <3 entries, or stdev=0.
    """
    if value is None or len(peers) < 3:
        return None
    try:
        mean = statistics.mean(peers)
        stdev = statistics.stdev(peers)
    except statistics.StatisticsError:
        return None
    if stdev <= 0:
        return None
    return (value - mean) / stdev


def compute_facility_benchmark(
    db: Session,
    *,
    org_id: str,
    start_date: date,
    end_date: date,
    metrics: Optional[Iterable[str]] = None,
) -> dict[str, Any]:
    """Build the full benchmark payload for an org.

    Returns the JSON shape consumed by /benchmark/facilities and the
    analyst's compare_facilities tool:

        {
          "date_range": { "start": str, "end": str },
          "facilities": [
            { "id", "name", "is_active", "is_default",
              "metrics": { "spend": {"value", "rank", "percentile", "winner"}, ... },
              "delta_vs_org_total": { "cpl": -47.2, ... },
            }, ...
          ],
          "org_aggregate": { "spend", "leads", "cpl", ... },
          "alerts": [
            { "facility_id", "facility_name", "metric", "z_score",
              "severity", "message" }, ...
          ],
          "supported_metrics": [...],
        }

    Single-facility orgs receive a single-row array with no rank/percentile
    (eligible list size = 1 → no comparison). Empty alerts.
    """
    selected_metrics: list[str] = (
        list(metrics) if metrics else list(SUPPORTED_METRICS)
    )
    # Validate metric list, drop unknowns silently (don't 400 on
    # frontend bugs).
    selected_metrics = [m for m in selected_metrics if m in SUPPORTED_METRICS]
    if not selected_metrics:
        selected_metrics = list(SUPPORTED_METRICS)

    resolver = FacilityResolver.warm_for_org(db, org_id)
    facilities = (
        db.query(Facility)
        .filter(Facility.organization_id == org_id, Facility.is_active == True)  # noqa: E712
        .order_by(Facility.name)
        .all()
    )

    # --- Per-facility raw metrics ---
    per_facility: dict[str, dict[str, Any]] = {}
    for fac in facilities:
        try:
            raw = _facility_raw_metrics(
                db,
                org_id=org_id,
                facility_id=fac.id,
                start_date=start_date,
                end_date=end_date,
                resolver=resolver,
            )
        except Exception as e:
            logger.warning(
                f"[BENCHMARK] metric computation failed for {fac.name} ({fac.id}): {e}"
            )
            raw = {m: None for m in SUPPORTED_METRICS}
        per_facility[fac.id] = {"facility": fac, "raw": raw}

    # --- Org aggregate (single pass with facility_id=None) ---
    try:
        org_aggregate = _facility_raw_metrics(
            db,
            org_id=org_id,
            facility_id=None,
            start_date=start_date,
            end_date=end_date,
            resolver=resolver,
        )
    except Exception as e:
        logger.warning(f"[BENCHMARK] org aggregate failed for {org_id}: {e}")
        org_aggregate = {m: None for m in SUPPORTED_METRICS}

    # --- Rank per metric across facilities ---
    # Direction: lower is better for `cpl`; higher is better for the rest.
    lower_is_better = {"cpl": True}
    rankings: dict[str, dict[str, dict[str, Any]]] = {}
    for metric in selected_metrics:
        values: list[tuple[str, Optional[float]]] = []
        for fid, payload in per_facility.items():
            values.append((fid, payload["raw"].get(metric)))
        rankings[metric] = _rank_metric(
            values, lower_is_better=lower_is_better.get(metric, False)
        )

    # --- Outlier alerts (preview of 5.4 logic; |z| > 2) ---
    # We compute the z-score of each facility against ITS PEERS (excluding
    # self) so a single dramatic outlier doesn't inflate the population
    # stdev and hide itself.
    alerts: list[dict[str, Any]] = []
    if len(per_facility) >= 3:
        for metric in selected_metrics:
            for fid, payload in per_facility.items():
                v = payload["raw"].get(metric)
                peer_vals = [
                    other["raw"].get(metric)
                    for other_fid, other in per_facility.items()
                    if other_fid != fid and other["raw"].get(metric) is not None
                ]
                z = _zscore(v, peer_vals)
                if z is None or abs(z) < _OUTLIER_ZSCORE:
                    continue
                # CPL: high CPL is BAD (z > 0 = bad).
                # Others (leads, admit_rate, conversion_rate, spend): low
                # value is BAD (z < 0 = bad).
                bad_above = metric == "cpl"
                is_bad = (z > 0) if bad_above else (z < 0)
                # Don't surface "good" outliers as warnings; downgrade
                # them to info-severity callouts.
                severity = "warn" if is_bad else "info"
                fac = payload["facility"]
                direction = "above" if z > 0 else "below"
                alerts.append(
                    {
                        "facility_id": fac.id,
                        "facility_name": fac.name,
                        "metric": metric,
                        "z_score": round(z, 2),
                        "severity": severity,
                        "message": (
                            f"{fac.name}'s {metric} is {direction} peer "
                            f"facilities by {abs(round(z, 1))}σ"
                        ),
                    }
                )

    # --- Build response shape ---
    out_facilities: list[dict[str, Any]] = []
    for fid, payload in per_facility.items():
        fac = payload["facility"]
        raw = payload["raw"]
        metric_block: dict[str, dict[str, Any]] = {}
        delta_vs_org: dict[str, Optional[float]] = {}
        for metric in selected_metrics:
            value = raw.get(metric)
            rank_info = rankings[metric].get(fid, {})
            metric_block[metric] = {
                "value": value,
                "rank": rank_info.get("rank"),
                "percentile": rank_info.get("percentile"),
                "winner": rank_info.get("winner", False),
            }
            org_v = org_aggregate.get(metric)
            if value is not None and org_v is not None:
                delta_vs_org[metric] = round(value - org_v, 4)
            else:
                delta_vs_org[metric] = None
        out_facilities.append(
            {
                "id": fac.id,
                "name": fac.name,
                "slug": fac.slug,
                "is_active": fac.is_active,
                "is_default": fac.is_default,
                "metrics": metric_block,
                "delta_vs_org_total": delta_vs_org,
            }
        )

    return {
        "date_range": {"start": start_date.isoformat(), "end": end_date.isoformat()},
        "facilities": out_facilities,
        "org_aggregate": {m: org_aggregate.get(m) for m in selected_metrics},
        "alerts": alerts,
        "supported_metrics": list(SUPPORTED_METRICS),
        "metrics_returned": selected_metrics,
    }
