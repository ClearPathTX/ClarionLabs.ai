"""
Synth Report Key Takeaways — Weekly AI-generated performance insights.

Generates separate takeaways for 4 report types: sf_leads, sf_opps, google_ads, meta_ads.
The Celery task fetches all data directly from the DB, formats it as structured text,
and passes it to Clarion for analysis. Clarion does NOT fetch any data.
"""

import json
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Dict, Any, Optional

from loguru import logger
from sqlalchemy import text, func
from sqlalchemy.orm import Session

from app.workers.celery_app import celery_app
from app.db.session import get_unscoped_session, get_org_scoped_session
from app.core.config import settings
from app.models.sqlalchemy_models import (
    CampaignPerformance,
    Facility,
    MetaAdsInsightsDaily,
    OrganizationSalesforceLead,
    OrganizationSalesforceOpportunity,
    SynthReportTakeaway,
)
from app.services.sf_mapping_context import OrgSFContext
from app.services.anomaly_signals import format_recent_anomalies
from app.constants.salesforce_mapping import SYNTH_FUNNEL_STAGES
from app.llm.prompts import (
    SYNTH_TAKEAWAYS_SYSTEM_ADDENDUM,
    SYNTH_TAKEAWAYS_30D_ADDENDUM,
    SYNTH_TAKEAWAYS_7D_ADDENDUM,
    MARKETING_ANALYST_SYSTEM_PROMPT,
)


# ---------------------------------------------------------------------------
# Facility-awareness (Epic 12 Phase 3.6)
# ---------------------------------------------------------------------------
#
# One takeaway row per (org, facility, report_type, window). The substrate
# (`facility_id` columns on synth_report_takeaways + the 4 read-side tables
# this worker queries) was completed in migration 223 — see
# `app/core/tenant.py:apply_facility_filter` for the canonical helper used
# by HTTP request handlers. This worker is sync (no Request, no Depends) so
# it builds filters inline using the same `model.facility_id == :id` shape.
#
# Orgs with zero active facilities still produce one aggregate row
# (facility_id=None) so existing single-tenant orgs keep working.
#
# Tests in tests/test_facility_synth.py pin per-facility + aggregate rows.
# ---------------------------------------------------------------------------


def _list_facilities_for_org(db: Session, org_id: str) -> list[tuple[Optional[str], Optional[str]]]:
    """Return `[(facility_id, facility_name), ...]` for an org, plus a sentinel
    `(None, None)` row when the org has zero facilities so the outer loop still
    produces one org-aggregate takeaway (legacy behaviour).
    """
    try:
        rows = (
            db.query(Facility.id, Facility.name)
            .filter(Facility.organization_id == org_id, Facility.is_active == True)  # noqa: E712
            .order_by(Facility.name)
            .all()
        )
    except Exception as e:
        # Facility table may not exist in older deployments — degrade to a
        # single org-aggregate run rather than raise.
        logger.warning(f"Facility lookup failed for org {org_id}: {e}")
        return [(None, None)]
    if not rows:
        return [(None, None)]
    return [(r.id, r.name) for r in rows]


# report_type → KPI baseline platform. sf_leads/sf_opps both map to the
# salesforce rubric; google/meta map directly.
_REPORT_TYPE_TO_PLATFORM = {
    "sf_leads": "salesforce",
    "sf_opps": "salesforce",
    "google_ads": "google_ads",
    "meta_ads": "meta_ads",
}


def _benchmarks_addendum_for(
    db: Session, org_id: str, facility_id: Optional[str], report_type: str
) -> str:
    """Render the customized-benchmarks system addendum for a takeaway run
    (Epic 12 — benchmarks). Returns "" when the org/facility has no override
    for this report type's platform (the common case), so single-tenant /
    default orgs keep the stable prompt. Errors are swallowed."""
    platform = _REPORT_TYPE_TO_PLATFORM.get(report_type)
    if not platform:
        return ""
    try:
        from app.llm.kpi_baselines import (
            build_baseline_resolver,
            render_baselines_for_prompt,
        )

        resolver = build_baseline_resolver(db, org_id, facility_id)
        if not resolver.has_any_override():
            return ""
        rendered = render_baselines_for_prompt(platform, resolver=resolver)
        if not rendered:
            return ""
        scope = "this facility" if facility_id else "this organization"
        return (
            "## CUSTOMIZED BENCHMARKS\n"
            f"{scope.capitalize()} has set its own definition of good/bad for "
            "the metrics below. These OVERRIDE the global behavioral-health "
            "defaults earlier in this prompt — judge performance against these "
            "bands.\n\n" + rendered
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"synth benchmarks addendum failed (org={org_id}): {e!r}")
        return ""


def resolve_facility_scope(
    facility_id_q: Optional[str],
    facility_id_h: Optional[str],
) -> Optional[str]:
    """Pick a facility_id from query/header. Returns None for the all-facilities
    aggregate. The literal string "all" is normalised to None so the frontend
    can pass a single value through both controls.

    Imported by `app/routes/synth_report_api.py` — kept here (in the worker
    module) so unit tests can exercise it without dragging in the full
    synth_report_api dependency surface. When the Phase 3.5 substrate
    (`app.core.facility_context.get_facility_context`) lands, both call
    sites can switch.
    """
    raw = facility_id_q if facility_id_q is not None else facility_id_h
    if raw is None:
        return None
    raw = raw.strip()
    if not raw or raw.lower() in {"all", "aggregate", "*"}:
        return None
    return raw


class ClarionSynthFailure(RuntimeError):
    """Raised when the Clarion call for a takeaway fails in a way that
    should count toward the run summary's `failed` bucket (API error,
    parse error after retries, etc.). Distinct from `_call_clarion`
    returning an empty `insights` list, which is a legitimate
    "no findings" outcome that should count toward `skipped`."""


REPORT_TYPES = ["sf_leads", "sf_opps", "google_ads", "meta_ads"]

# (window slug, days). The same weekly run produces a row per (report_type, window),
# so the Pulse page can show both horizons without a second beat schedule.
WINDOWS: list[tuple[str, int]] = [
    ("30d", 30),
    ("7d", 7),
]

# Horizon-aware system addenda — picked by window slug. Each one tells
# Clarion what time horizon to anchor on so 7d insights don't read like a
# rehash of 30d insights.
_WINDOW_ADDENDA = {
    "30d": SYNTH_TAKEAWAYS_30D_ADDENDUM,
    "7d": SYNTH_TAKEAWAYS_7D_ADDENDUM,
}


def _run_takeaway_generation(window_slug: str, window_days: int) -> dict:
    """Shared core: generate takeaways for one window across all orgs +
    report types. Called by the two scheduled tasks below.

    Dedupe is *window-aware* — re-running the 7d task in the same week
    skips; re-running the 30d task in the same month skips. This guards
    against accidental double-runs (queue retry, manual trigger, etc.)
    without persisting a separate "last run" record.
    """
    db = get_unscoped_session()
    try:
        logger.info(
            f"Starting synth report takeaway generation (window={window_slug})"
        )

        orgs = db.execute(text("""
            SELECT DISTINCT o.id, o.name FROM organizations o WHERE o.status = 'active'
        """)).fetchall()

        if not orgs:
            return {"status": "no_orgs", "count": 0, "window": window_slug}

        logger.info(
            f"Found {len(orgs)} orgs for {window_slug} takeaway generation"
        )

        end_date = datetime.now(timezone.utc)
        # Dedupe cutoff:
        #   7d  → "this week" (last Monday 00:00 UTC).
        #   30d → "this month" (first day of current UTC month 00:00).
        # Anything older than the cutoff is a stale row we'd want to replace
        # on the next scheduled run.
        if window_days >= 30:
            dedupe_cutoff = end_date.replace(
                day=1, hour=0, minute=0, second=0, microsecond=0
            )
        else:
            dedupe_cutoff = (
                end_date - timedelta(days=end_date.weekday())
            ).replace(hour=0, minute=0, second=0, microsecond=0)

        results: dict = {"generated": 0, "failed": 0, "skipped": 0, "window": window_slug}

        for org_id, org_name in orgs:
            # Phase 3.6: one takeaway row per (org, facility, report_type, window).
            # Orgs with zero active facilities still produce one aggregate row
            # (facility_id=None) so existing single-tenant orgs keep working.
            facilities = _list_facilities_for_org(db, org_id)
            for facility_id, facility_name in facilities:
                for report_type in REPORT_TYPES:
                    try:
                        start_date = end_date - timedelta(days=window_days)

                        # Dedupe per (org, facility, report_type, window).
                        # IS NOT DISTINCT FROM gives NULL = NULL equality so
                        # the aggregate row (facility_id=NULL) dedupes correctly.
                        existing = db.execute(text("""
                            SELECT 1 FROM synth_report_takeaways
                            WHERE organization_id = :org_id
                              AND report_type = :rt
                              AND window = :win
                              AND facility_id IS NOT DISTINCT FROM :fid
                              AND generated_at >= :cutoff
                            LIMIT 1
                        """), {
                            "org_id": org_id,
                            "rt": report_type,
                            "win": window_slug,
                            "fid": facility_id,
                            "cutoff": dedupe_cutoff,
                        }).fetchone()

                        if existing:
                            results["skipped"] += 1
                            continue

                        success = _generate_for_org_and_type(
                            org_id, org_name, report_type, start_date, end_date,
                            window_slug=window_slug, window_days=window_days,
                            facility_id=facility_id, facility_name=facility_name,
                        )
                        if success:
                            results["generated"] += 1
                        else:
                            results["skipped"] += 1
                    except Exception as e:
                        logger.error(
                            f"Failed {report_type} ({window_slug}) takeaways "
                            f"for {org_name} facility={facility_name or 'aggregate'}: {e}"
                        )
                        results["failed"] += 1

        logger.info(f"{window_slug} takeaway generation complete: {results}")
        return results

    finally:
        db.close()


@celery_app.task(
    name="app.workers.synth_takeaway_tasks.generate_synth_takeaways_7d",
    bind=True,
    max_retries=2,
    soft_time_limit=900,
    time_limit=960,
)
def generate_synth_takeaways_7d(self):
    """Generate the 7-day Key Takeaways for all active orgs, per report type.

    Scheduled weekly on Monday morning (see celery_app.beat_schedule). The
    7d window is the tactical horizon — "this week vs last week" — so a
    weekly cadence matches when operators naturally re-plan tactics.
    """
    try:
        return _run_takeaway_generation(window_slug="7d", window_days=7)
    except Exception as e:
        logger.error(f"7d takeaway generation task failed: {e}")
        raise self.retry(exc=e, countdown=300)


@celery_app.task(
    name="app.workers.synth_takeaway_tasks.generate_synth_takeaways_30d",
    bind=True,
    max_retries=2,
    soft_time_limit=1800,
    time_limit=1860,
)
def generate_synth_takeaways_30d(self):
    """Generate the 30-day Key Takeaways for all active orgs, per report type.

    Scheduled monthly on the 1st (see celery_app.beat_schedule). The 30d
    window is the strategic horizon — daily refresh would surface noise,
    not signal, and decision-makers don't re-set strategy every week.
    """
    try:
        return _run_takeaway_generation(window_slug="30d", window_days=30)
    except Exception as e:
        logger.error(f"30d takeaway generation task failed: {e}")
        raise self.retry(exc=e, countdown=300)


@celery_app.task(
    name="app.workers.synth_takeaway_tasks.generate_synth_takeaways",
    bind=True,
    max_retries=2,
    soft_time_limit=1800,
    time_limit=1860,
)
def generate_synth_takeaways(self):
    """Backward-compat shim — runs BOTH windows in one task.

    Kept so the old weekly schedule + any manual triggers ("regenerate
    everything for org X") still work. New cadence-aware scheduling
    routes through the 7d / 30d tasks above; do not add this to the
    beat schedule.
    """
    try:
        r7 = _run_takeaway_generation(window_slug="7d", window_days=7)
        r30 = _run_takeaway_generation(window_slug="30d", window_days=30)
        return {
            "generated": r7.get("generated", 0) + r30.get("generated", 0),
            "failed": r7.get("failed", 0) + r30.get("failed", 0),
            "skipped": r7.get("skipped", 0) + r30.get("skipped", 0),
            "7d": r7,
            "30d": r30,
        }
    except Exception as e:
        logger.error(f"Combined takeaway generation task failed: {e}")
        raise self.retry(exc=e, countdown=300)


def _generate_for_org_and_type(
    org_id: str,
    org_name: str,
    report_type: str,
    start_date: datetime,
    end_date: datetime,
    *,
    window_slug: str = "30d",
    window_days: int = 30,
    facility_id: Optional[str] = None,
    facility_name: Optional[str] = None,
) -> bool:
    """Generate takeaways for one (org, facility, report_type, window) tuple.

    Returns True if a row was stored. `facility_id=None` produces the
    org-aggregate row.
    """
    db = get_org_scoped_session(org_id)
    try:
        # Fetch data specific to this report type. Facility scope is honoured
        # only on models that already carry a `facility_id` column — the
        # helper degrades to org-only filtering otherwise (see Phase 2 note).
        if report_type == "sf_leads":
            data_text = _fetch_sf_leads_data(
                db, org_id, start_date, end_date, org_name,
                window_days=window_days, facility_id=facility_id, facility_name=facility_name,
            )
        elif report_type == "sf_opps":
            data_text = _fetch_sf_opps_data(
                db, org_id, start_date, end_date, org_name,
                window_days=window_days, facility_id=facility_id, facility_name=facility_name,
            )
        elif report_type == "google_ads":
            data_text = _fetch_google_ads_data(
                db, org_id, start_date, end_date, org_name,
                window_days=window_days, facility_id=facility_id, facility_name=facility_name,
            )
        elif report_type == "meta_ads":
            data_text = _fetch_meta_ads_data(
                db, org_id, start_date, end_date, org_name,
                window_days=window_days, facility_id=facility_id, facility_name=facility_name,
            )
        else:
            return False

        if not data_text:
            return False

        # Phase 6 fold-in — append a `=== RECENT ANOMALIES ===` section
        # describing any anomaly_detected notifications fired for this
        # (org, report_type) in the trailing `window_days`. Pulse used to
        # surface these in a separate sidebar inbox; that surface is gone
        # and Clarion's takeaways are the canonical consumer instead.
        anomaly_section = format_recent_anomalies(
            db, org_id, report_type=report_type, window_days=window_days
        )
        if anomaly_section:
            data_text = data_text + "\n\n" + anomaly_section

        facility_log = facility_name or "aggregate"
        logger.info(
            f"Generating {report_type} ({window_slug}) takeaways for {org_name} "
            f"facility={facility_log}"
        )
        # Epic 12 — when this org/facility has overridden the global KPI
        # bands for this report type's platform, inject them so Clarion
        # judges performance against the customer's own benchmarks.
        benchmarks_addendum = _benchmarks_addendum_for(
            db, org_id, facility_id, report_type
        )
        insights_json = _call_clarion(
            data_text,
            window_slug=window_slug,
            window_days=window_days,
            benchmarks_addendum=benchmarks_addendum,
        )

        if not insights_json or not insights_json.get("insights"):
            logger.warning(
                f"No insights returned for {org_name} facility={facility_log} "
                f"({report_type} {window_slug})"
            )
            return False

        insights = insights_json.get("insights", [])
        recommended = insights_json.get("recommended_actions", [])

        takeaway = SynthReportTakeaway(
            organization_id=org_id,
            facility_id=facility_id,
            period_start=start_date,
            period_end=end_date,
            report_type=report_type,
            window=window_slug,
            insights=insights,
            recommended_actions=recommended,
            model_used=settings.ANTHROPIC_MODEL,
        )

        db.add(takeaway)
        db.commit()
        logger.info(
            f"Stored {len(insights)} {report_type} ({window_slug}) insights "
            f"for {org_name} facility={facility_log}"
        )
        return True

    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Data fetchers — one per report type
# ---------------------------------------------------------------------------

def _fetch_sf_leads_data(
    db: Session,
    org_id: str,
    start_date: datetime,
    end_date: datetime,
    org_name: str,
    *,
    window_days: int = 30,
    facility_id: Optional[str] = None,
    facility_name: Optional[str] = None,
) -> Optional[str]:
    """Fetch SF Leads data and format as text."""
    from app.services.facility_derivation import derive_sf_lead_facility
    from app.services.facility_resolver import FacilityResolver

    ctx = OrgSFContext(db, org_id)
    resolver = FacilityResolver.warm_for_org(db, org_id)

    def _scope(q):
        """Apply org + facility scoping to a query (Phase 4 rearchitect:
        facility derived from facility_lead_source_overrides, not stamped)."""
        q = q.filter(OrganizationSalesforceLead.organization_id == org_id)
        return derive_sf_lead_facility(q, facility_id, resolver)

    def _date_range(q, start, end):
        return q.filter(
            OrganizationSalesforceLead.created_date >= start,
            OrganizationSalesforceLead.created_date <= end,
        )

    base_q = _date_range(_scope(db.query(OrganizationSalesforceLead)), start_date, end_date)

    total = base_q.with_entities(func.count(OrganizationSalesforceLead.id)).scalar() or 0
    if total == 0:
        return None

    funnel_rows = (
        base_q.with_entities(
            OrganizationSalesforceLead.stage_status,
            func.count(OrganizationSalesforceLead.id).label("cnt"),
        )
        .group_by(OrganizationSalesforceLead.stage_status)
        .all()
    )
    funnel = {k: 0 for k in SYNTH_FUNNEL_STAGES}
    for r in funnel_rows:
        fs = ctx.lead_value_to_funnel.get(r.stage_status)
        if fs and fs != "new" and fs in funnel:
            funnel[fs] += r.cnt
    funnel["new"] = total

    source_rows = (
        base_q.with_entities(
            OrganizationSalesforceLead.lead_source,
            func.count(OrganizationSalesforceLead.id).label("cnt"),
        )
        .group_by(OrganizationSalesforceLead.lead_source)
        .all()
    )
    source_by_group = defaultdict(int)
    for r in source_rows:
        source_by_group[ctx.source_value_to_group.get(r.lead_source, "other")] += r.cnt

    referred_out = (
        base_q.with_entities(func.count(OrganizationSalesforceLead.id))
        .filter(func.lower(OrganizationSalesforceLead.stage_status) == "referred out")
        .scalar()
        or 0
    )
    converted = (
        base_q.with_entities(func.count(OrganizationSalesforceLead.id))
        .filter(OrganizationSalesforceLead.is_converted == True)  # noqa
        .scalar()
        or 0
    )
    prior_q = _date_range(
        _scope(db.query(OrganizationSalesforceLead)),
        start_date - timedelta(days=window_days),
        start_date,
    )
    # _date_range uses `<=` for the upper bound which is fine for the
    # "prior" window since start_date isn't included in the live window
    # (we filter `< start_date` here by using `created_date <= start - epsilon`
    # implicitly via the next-day boundary — but to match the previous
    # behavior exactly, we re-filter:
    prior_q = prior_q.filter(OrganizationSalesforceLead.created_date < start_date)
    prior_total = prior_q.with_entities(func.count(OrganizationSalesforceLead.id)).scalar() or 0

    facility_line = f"Facility: {facility_name}" if facility_name else "Facility: (org-aggregate)"
    lines = [
        f"Organization: {org_name}", facility_line, f"Report: SF Leads", f"Period: {start_date.strftime('%b %d')} — {end_date.strftime('%b %d, %Y')}", "",
        "=== LEAD FUNNEL ===",
        f"Total Leads: {total}",
        f"  Pending VOB: {funnel['pending_vob']}", f"  Viable VOB: {funnel['viable_vob']}", f"  Pitched: {funnel['pitched']}", f"  Admitted: {funnel['admitted']}",
        f"  Referred Out: {referred_out}", f"  Converted to Opp: {converted}", "",
    ]
    if total > 0:
        lines.extend([
            f"Lead → VOB Rate: {funnel['pending_vob']/total*100:.1f}%",
            f"VOB → Viable Rate: {funnel['viable_vob']/funnel['pending_vob']*100:.1f}%" if funnel['pending_vob'] > 0 else "VOB → Viable Rate: N/A",
            f"Viable → Pitched Rate: {funnel['pitched']/funnel['viable_vob']*100:.1f}%" if funnel['viable_vob'] > 0 else "Viable → Pitched Rate: N/A",
            f"Pitched → Admitted Rate: {funnel['admitted']/funnel['pitched']*100:.1f}%" if funnel['pitched'] > 0 else "Pitched → Admitted Rate: N/A", "",
        ])
    lines.append("=== SOURCE BREAKDOWN ===")
    for g, cnt in sorted(source_by_group.items(), key=lambda x: x[1], reverse=True):
        lines.append(f"  {ctx.source_group_labels.get(g, g)}: {cnt} ({cnt/total*100:.1f}%)")
    lines.extend(["", f"Prior {window_days}-day leads: {prior_total}", f"Current {window_days}-day leads: {total}"])
    if prior_total > 0:
        lines.append(f"Change: {(total - prior_total)/prior_total*100:+.1f}%")
    return "\n".join(lines)


def _fetch_sf_opps_data(
    db: Session,
    org_id: str,
    start_date: datetime,
    end_date: datetime,
    org_name: str,
    *,
    window_days: int = 30,
    facility_id: Optional[str] = None,
    facility_name: Optional[str] = None,
) -> Optional[str]:
    """Fetch SF Opps data and format as text."""
    ctx = OrgSFContext(db, org_id)
    base = [
        OrganizationSalesforceOpportunity.organization_id == org_id,
        OrganizationSalesforceOpportunity.created_date >= start_date,
        OrganizationSalesforceOpportunity.created_date <= end_date,
    ]
    if facility_id is not None:
        base.append(OrganizationSalesforceOpportunity.facility_id == facility_id)
    total = db.query(func.count(OrganizationSalesforceOpportunity.id)).filter(*base).scalar() or 0
    if total == 0:
        return None

    funnel_rows = db.query(OrganizationSalesforceOpportunity.stage_name, func.count(OrganizationSalesforceOpportunity.id).label("cnt")).filter(*base).group_by(OrganizationSalesforceOpportunity.stage_name).all()
    funnel = {k: 0 for k in SYNTH_FUNNEL_STAGES}
    for r in funnel_rows:
        fs = ctx.opp_value_to_funnel.get(r.stage_name)
        if fs and fs != "new" and fs in funnel:
            funnel[fs] += r.cnt
    funnel["new"] = total

    total_amount = db.query(func.coalesce(func.sum(OrganizationSalesforceOpportunity.amount), 0)).filter(*base).scalar() or 0
    referred_out = db.query(func.count(OrganizationSalesforceOpportunity.id)).filter(*base, func.lower(OrganizationSalesforceOpportunity.stage_name) == "referred out").scalar() or 0
    prior_filter = [
        OrganizationSalesforceOpportunity.organization_id == org_id,
        OrganizationSalesforceOpportunity.created_date >= start_date - timedelta(days=window_days),
        OrganizationSalesforceOpportunity.created_date < start_date,
    ]
    if facility_id is not None:
        prior_filter.append(OrganizationSalesforceOpportunity.facility_id == facility_id)
    prior_total = db.query(func.count(OrganizationSalesforceOpportunity.id)).filter(*prior_filter).scalar() or 0

    facility_line = f"Facility: {facility_name}" if facility_name else "Facility: (org-aggregate)"
    lines = [
        f"Organization: {org_name}", facility_line, f"Report: SF Opportunities", f"Period: {start_date.strftime('%b %d')} — {end_date.strftime('%b %d, %Y')}", "",
        "=== OPPORTUNITY FUNNEL ===",
        f"Total Opps: {total}", f"Total Amount: ${float(total_amount):,.2f}",
        f"  Pending VOB: {funnel['pending_vob']}", f"  Viable VOB: {funnel['viable_vob']}", f"  Pitched: {funnel['pitched']}", f"  Admitted: {funnel['admitted']}",
        f"  Referred Out: {referred_out}", "",
    ]
    if total > 0:
        lines.extend([
            f"Lead → VOB Rate: {funnel['pending_vob']/total*100:.1f}%",
            f"VOB → Viable Rate: {funnel['viable_vob']/funnel['pending_vob']*100:.1f}%" if funnel['pending_vob'] > 0 else "VOB → Viable Rate: N/A",
            f"Admitted Rate: {funnel['admitted']/total*100:.1f}%", "",
        ])
    lines.extend([f"Prior {window_days}-day opps: {prior_total}", f"Current {window_days}-day opps: {total}"])
    if prior_total > 0:
        lines.append(f"Change: {(total - prior_total)/prior_total*100:+.1f}%")
    return "\n".join(lines)


def _fetch_google_ads_data(
    db: Session,
    org_id: str,
    start_date: datetime,
    end_date: datetime,
    org_name: str,
    *,
    window_days: int = 30,
    facility_id: Optional[str] = None,
    facility_name: Optional[str] = None,
) -> Optional[str]:
    """Fetch Google Ads data and format as text."""
    from app.services.facility_derivation import derive_campaign_perf_facility
    from app.services.facility_resolver import FacilityResolver

    resolver = FacilityResolver.warm_for_org(db, org_id)

    def _scope(q):
        q = q.filter(CampaignPerformance.organization_id == org_id)
        return derive_campaign_perf_facility(q, facility_id, resolver)

    base_q = _scope(db.query(CampaignPerformance)).filter(
        CampaignPerformance.date >= start_date,
        CampaignPerformance.date <= end_date,
    )

    rows = (
        base_q.with_entities(
            CampaignPerformance.campaign_name,
            func.sum(CampaignPerformance.cost_micros).label("spend_micros"),
            func.sum(CampaignPerformance.clicks).label("clicks"),
            func.sum(CampaignPerformance.impressions).label("impressions"),
            func.sum(CampaignPerformance.conversions).label("conversions"),
        )
        .group_by(CampaignPerformance.campaign_name)
        .all()
    )

    if not rows:
        return None

    total_spend = sum(float(r.spend_micros or 0) / 1e6 for r in rows)
    total_clicks = sum(int(r.clicks or 0) for r in rows)
    total_impressions = sum(int(r.impressions or 0) for r in rows)
    total_conversions = sum(float(r.conversions or 0) for r in rows)

    if total_spend == 0 and total_clicks == 0:
        return None

    facility_line = f"Facility: {facility_name}" if facility_name else "Facility: (org-aggregate)"
    lines = [
        f"Organization: {org_name}", facility_line, f"Report: Google Ads", f"Period: {start_date.strftime('%b %d')} — {end_date.strftime('%b %d, %Y')}", "",
        "=== OVERALL METRICS ===",
        f"Total Spend: ${total_spend:,.2f}",
        f"Total Clicks: {total_clicks:,}", f"Total Impressions: {total_impressions:,}",
        f"Avg CPC: ${total_spend/total_clicks:.2f}" if total_clicks > 0 else "Avg CPC: N/A",
        f"CTR: {total_clicks/total_impressions*100:.2f}%" if total_impressions > 0 else "CTR: N/A",
        f"Conversions: {total_conversions:.0f}",
        f"Cost Per Conversion: ${total_spend/total_conversions:.2f}" if total_conversions > 0 else "Cost Per Conversion: N/A", "",
        "=== CAMPAIGNS (by spend) ===",
    ]
    for r in sorted(rows, key=lambda x: float(x.spend_micros or 0), reverse=True)[:15]:
        spend = float(r.spend_micros or 0) / 1e6
        clicks = int(r.clicks or 0)
        conv = float(r.conversions or 0)
        lines.append(f"  {r.campaign_name}: ${spend:,.2f} spend, {clicks:,} clicks, {conv:.0f} conv")

    # Prior period
    prior_q = _scope(db.query(CampaignPerformance)).filter(
        CampaignPerformance.date >= start_date - timedelta(days=window_days),
        CampaignPerformance.date < start_date,
    )
    prior_spend = prior_q.with_entities(
        func.coalesce(func.sum(CampaignPerformance.cost_micros), 0)
    ).scalar()
    prior_spend_usd = float(prior_spend or 0) / 1e6
    lines.extend(["", f"Prior {window_days}-day spend: ${prior_spend_usd:,.2f}", f"Current {window_days}-day spend: ${total_spend:,.2f}"])
    if prior_spend_usd > 0:
        lines.append(f"Spend change: {(total_spend - prior_spend_usd)/prior_spend_usd*100:+.1f}%")
    return "\n".join(lines)


def _fetch_meta_ads_data(
    db: Session,
    org_id: str,
    start_date: datetime,
    end_date: datetime,
    org_name: str,
    *,
    window_days: int = 30,
    facility_id: Optional[str] = None,
    facility_name: Optional[str] = None,
) -> Optional[str]:
    """Fetch Meta Ads data and format as text."""
    from app.services.facility_derivation import derive_meta_insights_facility
    from app.services.facility_resolver import FacilityResolver

    resolver = FacilityResolver.warm_for_org(db, org_id)

    def _scope(q):
        q = q.filter(MetaAdsInsightsDaily.organization_id == org_id)
        return derive_meta_insights_facility(q, facility_id, resolver)

    base_q = _scope(db.query(MetaAdsInsightsDaily)).filter(
        MetaAdsInsightsDaily.date >= start_date,
        MetaAdsInsightsDaily.date <= end_date,
    )

    rows = (
        base_q.with_entities(
            MetaAdsInsightsDaily.campaign_id,
            func.sum(MetaAdsInsightsDaily.spend).label("spend"),
            func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
            func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
        )
        .group_by(MetaAdsInsightsDaily.campaign_id)
        .all()
    )

    if not rows:
        return None

    total_spend = sum(float(r.spend or 0) for r in rows)
    total_clicks = sum(int(r.clicks or 0) for r in rows)
    total_impressions = sum(int(r.impressions or 0) for r in rows)

    if total_spend == 0 and total_clicks == 0:
        return None

    # Get campaign names
    from app.models.sqlalchemy_models import MetaAdsCampaign
    camp_names = {c.campaign_id: c.name for c in db.query(MetaAdsCampaign).filter(MetaAdsCampaign.organization_id == org_id).all()}

    facility_line = f"Facility: {facility_name}" if facility_name else "Facility: (org-aggregate)"
    lines = [
        f"Organization: {org_name}", facility_line, f"Report: Meta Ads", f"Period: {start_date.strftime('%b %d')} — {end_date.strftime('%b %d, %Y')}", "",
        "=== OVERALL METRICS ===",
        f"Total Spend: ${total_spend:,.2f}",
        f"Total Clicks: {total_clicks:,}", f"Total Impressions: {total_impressions:,}",
        f"Avg CPC: ${total_spend/total_clicks:.2f}" if total_clicks > 0 else "Avg CPC: N/A",
        f"CTR: {total_clicks/total_impressions*100:.2f}%" if total_impressions > 0 else "CTR: N/A",
        f"CPM: ${total_spend/total_impressions*1000:.2f}" if total_impressions > 0 else "CPM: N/A", "",
        "=== CAMPAIGNS (by spend) ===",
    ]
    for r in sorted(rows, key=lambda x: float(x.spend or 0), reverse=True)[:15]:
        spend = float(r.spend or 0)
        clicks = int(r.clicks or 0)
        name = camp_names.get(r.campaign_id, r.campaign_id)
        lines.append(f"  {name}: ${spend:,.2f} spend, {clicks:,} clicks")

    # Prior period
    prior_q = _scope(db.query(MetaAdsInsightsDaily)).filter(
        MetaAdsInsightsDaily.date >= start_date - timedelta(days=window_days),
        MetaAdsInsightsDaily.date < start_date,
    )
    prior_spend = prior_q.with_entities(
        func.coalesce(func.sum(MetaAdsInsightsDaily.spend), 0)
    ).scalar()
    prior_spend_usd = float(prior_spend or 0)
    lines.extend(["", f"Prior {window_days}-day spend: ${prior_spend_usd:,.2f}", f"Current {window_days}-day spend: ${total_spend:,.2f}"])
    if prior_spend_usd > 0:
        lines.append(f"Spend change: {(total_spend - prior_spend_usd)/prior_spend_usd*100:+.1f}%")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Clarion caller with retry
# ---------------------------------------------------------------------------

def _call_clarion(
    formatted_data: str,
    max_retries: int = 3,
    *,
    window_slug: str = "30d",
    window_days: int = 30,
    benchmarks_addendum: str = "",
) -> dict:
    """Call Clarion via ClaudeService. No tools. Retries on connection errors.

    System prompt is layered:
      MARKETING_ANALYST_SYSTEM_PROMPT
        + SYNTH_TAKEAWAYS_SYSTEM_ADDENDUM (JSON shape & insight categories)
        + horizon-aware addendum (how to think about 30d vs 7d)
        + optional customized-benchmarks addendum (Epic 12 — when this
          org/facility has overridden the global KPI bands)

    The horizon addendum is the difference between a 30d and 7d run; the
    rest is identical so output shape stays stable across windows.
    """
    import asyncio
    from app.llm.llm_service import ClaudeService

    service = ClaudeService()
    horizon_addendum = _WINDOW_ADDENDA.get(window_slug, SYNTH_TAKEAWAYS_30D_ADDENDUM)
    system_prompt = (
        MARKETING_ANALYST_SYSTEM_PROMPT
        + "\n\n" + SYNTH_TAKEAWAYS_SYSTEM_ADDENDUM
        + "\n\n" + horizon_addendum
    )
    if benchmarks_addendum:
        system_prompt = system_prompt + "\n\n" + benchmarks_addendum
    user_message = (
        f"Here is the performance data for the last {window_days} days. "
        "Analyze it and generate Key Takeaways in the exact JSON format "
        f"specified in your instructions. The horizon for this analysis is "
        f"{window_slug} — anchor your insights and recommendations to that horizon.\n\n"
        f"{formatted_data}"
    )

    # Real API/parse failures raise `ClarionSynthFailure`; the caller
    # (_run_takeaway_generation) catches it and counts the run as
    # `failed` in the summary. A successful call that returns valid JSON
    # with an empty `insights` list returns that dict and is counted as
    # `skipped` upstream — that's a legitimate "no findings" outcome,
    # distinct from a broken pipeline.
    for attempt in range(max_retries):
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            result = loop.run_until_complete(
                service.generate_insight(system_prompt=system_prompt, user_message=user_message, tools=None)
            )
            loop.close()

            if not result:
                raise ClarionSynthFailure(
                    "Clarion returned no result object (generate_insight returned falsy)"
                )

            text = result.get("text") if isinstance(result, dict) else str(result)
            if not text:
                raise ClarionSynthFailure(
                    "Clarion returned an empty text payload"
                )
            text = text.strip()
            if text.startswith("```"):
                text = text.split("\n", 1)[1] if "\n" in text else text[3:]
                if text.endswith("```"):
                    text = text[:-3]
                text = text.strip()

            return json.loads(text)

        except json.JSONDecodeError as e:
            # Parse errors are non-retryable — the model returned text but
            # not valid JSON. Counting these as `failed` surfaces prompt
            # drift to the run summary instead of letting them masquerade
            # as "no findings".
            logger.error(f"Failed to parse Clarion JSON: {e}")
            raise ClarionSynthFailure(f"JSON parse error: {e}") from e
        except ClarionSynthFailure:
            # Don't retry our own signal — propagate immediately.
            raise
        except Exception as e:
            if attempt < max_retries - 1:
                wait = (attempt + 1) * 10
                logger.warning(f"Clarion call failed (attempt {attempt + 1}/{max_retries}): {e}. Retrying in {wait}s...")
                time.sleep(wait)
            else:
                logger.error(f"Clarion call failed after {max_retries} attempts: {e}")
                raise ClarionSynthFailure(
                    f"Clarion call failed after {max_retries} attempts: {e}"
                ) from e
    # Defensive — the loop above either returns or raises on the final
    # attempt. This line is unreachable but keeps the linter happy about
    # the implicit None return.
    raise ClarionSynthFailure("Clarion call exited retry loop without result")
