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
    MetaAdsInsightsDaily,
    OrganizationSalesforceLead,
    OrganizationSalesforceOpportunity,
    SynthReportTakeaway,
)
from app.services.sf_mapping_context import OrgSFContext
from app.constants.salesforce_mapping import SYNTH_FUNNEL_STAGES
from app.llm.prompts import (
    SYNTH_TAKEAWAYS_SYSTEM_ADDENDUM,
    SYNTH_TAKEAWAYS_30D_ADDENDUM,
    SYNTH_TAKEAWAYS_7D_ADDENDUM,
    MARKETING_ANALYST_SYSTEM_PROMPT,
)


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


@celery_app.task(
    name="app.workers.synth_takeaway_tasks.generate_synth_takeaways",
    bind=True,
    max_retries=2,
    soft_time_limit=900,
    time_limit=960,
)
def generate_synth_takeaways(self):
    """Generate weekly Key Takeaways for all active orgs, per report type."""
    db = get_unscoped_session()
    try:
        logger.info("Starting synth report takeaway generation")

        orgs = db.execute(text("""
            SELECT DISTINCT o.id, o.name FROM organizations o WHERE o.status = 'active'
        """)).fetchall()

        if not orgs:
            return {"status": "no_orgs", "count": 0}

        logger.info(f"Found {len(orgs)} orgs for takeaway generation")

        end_date = datetime.now(timezone.utc)
        week_start = end_date - timedelta(days=end_date.weekday())
        week_start = week_start.replace(hour=0, minute=0, second=0, microsecond=0)
        results = {"generated": 0, "failed": 0, "skipped": 0}

        for org_id, org_name in orgs:
            for report_type in REPORT_TYPES:
                for window_slug, window_days in WINDOWS:
                    try:
                        start_date = end_date - timedelta(days=window_days)

                        # Dedup: skip if already generated this week for this
                        # (report_type, window) pair. Two rows per (org, report_type)
                        # per week — one '30d', one '7d'.
                        existing = db.execute(text("""
                            SELECT 1 FROM synth_report_takeaways
                            WHERE organization_id = :org_id
                              AND report_type = :rt
                              AND window = :win
                              AND generated_at >= :ws
                            LIMIT 1
                        """), {
                            "org_id": org_id,
                            "rt": report_type,
                            "win": window_slug,
                            "ws": week_start,
                        }).fetchone()

                        if existing:
                            results["skipped"] += 1
                            continue

                        success = _generate_for_org_and_type(
                            org_id, org_name, report_type, start_date, end_date,
                            window_slug=window_slug, window_days=window_days,
                        )
                        if success:
                            results["generated"] += 1
                        else:
                            results["skipped"] += 1
                    except Exception as e:
                        logger.error(
                            f"Failed {report_type} ({window_slug}) takeaways for {org_name}: {e}"
                        )
                        results["failed"] += 1

        logger.info(f"Takeaway generation complete: {results}")
        return results

    except Exception as e:
        logger.error(f"Takeaway generation task failed: {e}")
        raise self.retry(exc=e, countdown=300)
    finally:
        db.close()


def _generate_for_org_and_type(
    org_id: str,
    org_name: str,
    report_type: str,
    start_date: datetime,
    end_date: datetime,
    *,
    window_slug: str = "30d",
    window_days: int = 30,
) -> bool:
    """Generate takeaways for one org + one report type + one window. Returns True if stored."""
    db = get_org_scoped_session(org_id)
    try:
        # Fetch data specific to this report type
        if report_type == "sf_leads":
            data_text = _fetch_sf_leads_data(db, org_id, start_date, end_date, org_name, window_days=window_days)
        elif report_type == "sf_opps":
            data_text = _fetch_sf_opps_data(db, org_id, start_date, end_date, org_name, window_days=window_days)
        elif report_type == "google_ads":
            data_text = _fetch_google_ads_data(db, org_id, start_date, end_date, org_name, window_days=window_days)
        elif report_type == "meta_ads":
            data_text = _fetch_meta_ads_data(db, org_id, start_date, end_date, org_name, window_days=window_days)
        else:
            return False

        if not data_text:
            return False

        logger.info(f"Generating {report_type} ({window_slug}) takeaways for {org_name}")
        insights_json = _call_clarion(data_text, window_slug=window_slug, window_days=window_days)

        if not insights_json or not insights_json.get("insights"):
            logger.warning(f"No insights returned for {org_name} ({report_type} {window_slug})")
            return False

        takeaway = SynthReportTakeaway(
            organization_id=org_id,
            period_start=start_date,
            period_end=end_date,
            report_type=report_type,
            window=window_slug,
            insights=insights_json.get("insights", []),
            recommended_actions=insights_json.get("recommended_actions", []),
            model_used=settings.ANTHROPIC_MODEL,
        )
        db.add(takeaway)
        db.commit()
        logger.info(
            f"Stored {len(insights_json.get('insights', []))} {report_type} ({window_slug}) insights for {org_name}"
        )
        return True

    except Exception as e:
        db.rollback()
        raise
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Data fetchers — one per report type
# ---------------------------------------------------------------------------

def _fetch_sf_leads_data(db: Session, org_id: str, start_date: datetime, end_date: datetime, org_name: str, *, window_days: int = 30) -> Optional[str]:
    """Fetch SF Leads data and format as text."""
    ctx = OrgSFContext(db, org_id)
    base = [
        OrganizationSalesforceLead.organization_id == org_id,
        OrganizationSalesforceLead.created_date >= start_date,
        OrganizationSalesforceLead.created_date <= end_date,
    ]
    total = db.query(func.count(OrganizationSalesforceLead.id)).filter(*base).scalar() or 0
    if total == 0:
        return None

    funnel_rows = db.query(OrganizationSalesforceLead.stage_status, func.count(OrganizationSalesforceLead.id).label("cnt")).filter(*base).group_by(OrganizationSalesforceLead.stage_status).all()
    funnel = {k: 0 for k in SYNTH_FUNNEL_STAGES}
    for r in funnel_rows:
        fs = ctx.lead_value_to_funnel.get(r.stage_status)
        if fs and fs != "new":
            funnel[fs] += r.cnt
    funnel["new"] = total

    source_rows = db.query(OrganizationSalesforceLead.lead_source, func.count(OrganizationSalesforceLead.id).label("cnt")).filter(*base).group_by(OrganizationSalesforceLead.lead_source).all()
    source_by_group = defaultdict(int)
    for r in source_rows:
        source_by_group[ctx.source_value_to_group.get(r.lead_source, "other")] += r.cnt

    referred_out = db.query(func.count(OrganizationSalesforceLead.id)).filter(*base, func.lower(OrganizationSalesforceLead.stage_status) == "referred out").scalar() or 0
    converted = db.query(func.count(OrganizationSalesforceLead.id)).filter(*base, OrganizationSalesforceLead.is_converted == True).scalar() or 0  # noqa
    prior_total = db.query(func.count(OrganizationSalesforceLead.id)).filter(OrganizationSalesforceLead.organization_id == org_id, OrganizationSalesforceLead.created_date >= start_date - timedelta(days=window_days), OrganizationSalesforceLead.created_date < start_date).scalar() or 0

    lines = [
        f"Organization: {org_name}", f"Report: SF Leads", f"Period: {start_date.strftime('%b %d')} — {end_date.strftime('%b %d, %Y')}", "",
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


def _fetch_sf_opps_data(db: Session, org_id: str, start_date: datetime, end_date: datetime, org_name: str, *, window_days: int = 30) -> Optional[str]:
    """Fetch SF Opps data and format as text."""
    ctx = OrgSFContext(db, org_id)
    base = [
        OrganizationSalesforceOpportunity.organization_id == org_id,
        OrganizationSalesforceOpportunity.created_date >= start_date,
        OrganizationSalesforceOpportunity.created_date <= end_date,
    ]
    total = db.query(func.count(OrganizationSalesforceOpportunity.id)).filter(*base).scalar() or 0
    if total == 0:
        return None

    funnel_rows = db.query(OrganizationSalesforceOpportunity.stage_name, func.count(OrganizationSalesforceOpportunity.id).label("cnt")).filter(*base).group_by(OrganizationSalesforceOpportunity.stage_name).all()
    funnel = {k: 0 for k in SYNTH_FUNNEL_STAGES}
    for r in funnel_rows:
        fs = ctx.opp_value_to_funnel.get(r.stage_name)
        if fs and fs != "new":
            funnel[fs] += r.cnt
    funnel["new"] = total

    total_amount = db.query(func.coalesce(func.sum(OrganizationSalesforceOpportunity.amount), 0)).filter(*base).scalar() or 0
    referred_out = db.query(func.count(OrganizationSalesforceOpportunity.id)).filter(*base, func.lower(OrganizationSalesforceOpportunity.stage_name) == "referred out").scalar() or 0
    prior_total = db.query(func.count(OrganizationSalesforceOpportunity.id)).filter(OrganizationSalesforceOpportunity.organization_id == org_id, OrganizationSalesforceOpportunity.created_date >= start_date - timedelta(days=window_days), OrganizationSalesforceOpportunity.created_date < start_date).scalar() or 0

    lines = [
        f"Organization: {org_name}", f"Report: SF Opportunities", f"Period: {start_date.strftime('%b %d')} — {end_date.strftime('%b %d, %Y')}", "",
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


def _fetch_google_ads_data(db: Session, org_id: str, start_date: datetime, end_date: datetime, org_name: str, *, window_days: int = 30) -> Optional[str]:
    """Fetch Google Ads data and format as text."""
    rows = db.query(
        CampaignPerformance.campaign_name,
        func.sum(CampaignPerformance.cost_micros).label("spend_micros"),
        func.sum(CampaignPerformance.clicks).label("clicks"),
        func.sum(CampaignPerformance.impressions).label("impressions"),
        func.sum(CampaignPerformance.conversions).label("conversions"),
    ).filter(
        CampaignPerformance.organization_id == org_id,
        CampaignPerformance.date >= start_date,
        CampaignPerformance.date <= end_date,
    ).group_by(CampaignPerformance.campaign_name).all()

    if not rows:
        return None

    total_spend = sum(float(r.spend_micros or 0) / 1e6 for r in rows)
    total_clicks = sum(int(r.clicks or 0) for r in rows)
    total_impressions = sum(int(r.impressions or 0) for r in rows)
    total_conversions = sum(float(r.conversions or 0) for r in rows)

    if total_spend == 0 and total_clicks == 0:
        return None

    lines = [
        f"Organization: {org_name}", f"Report: Google Ads", f"Period: {start_date.strftime('%b %d')} — {end_date.strftime('%b %d, %Y')}", "",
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
    prior_spend = db.query(func.coalesce(func.sum(CampaignPerformance.cost_micros), 0)).filter(
        CampaignPerformance.organization_id == org_id, CampaignPerformance.date >= start_date - timedelta(days=window_days), CampaignPerformance.date < start_date,
    ).scalar()
    prior_spend_usd = float(prior_spend or 0) / 1e6
    lines.extend(["", f"Prior {window_days}-day spend: ${prior_spend_usd:,.2f}", f"Current {window_days}-day spend: ${total_spend:,.2f}"])
    if prior_spend_usd > 0:
        lines.append(f"Spend change: {(total_spend - prior_spend_usd)/prior_spend_usd*100:+.1f}%")
    return "\n".join(lines)


def _fetch_meta_ads_data(db: Session, org_id: str, start_date: datetime, end_date: datetime, org_name: str, *, window_days: int = 30) -> Optional[str]:
    """Fetch Meta Ads data and format as text."""
    rows = db.query(
        MetaAdsInsightsDaily.campaign_id,
        func.sum(MetaAdsInsightsDaily.spend).label("spend"),
        func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
        func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
    ).filter(
        MetaAdsInsightsDaily.organization_id == org_id,
        MetaAdsInsightsDaily.date >= start_date,
        MetaAdsInsightsDaily.date <= end_date,
    ).group_by(MetaAdsInsightsDaily.campaign_id).all()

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

    lines = [
        f"Organization: {org_name}", f"Report: Meta Ads", f"Period: {start_date.strftime('%b %d')} — {end_date.strftime('%b %d, %Y')}", "",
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
    prior_spend = db.query(func.coalesce(func.sum(MetaAdsInsightsDaily.spend), 0)).filter(
        MetaAdsInsightsDaily.organization_id == org_id, MetaAdsInsightsDaily.date >= start_date - timedelta(days=window_days), MetaAdsInsightsDaily.date < start_date,
    ).scalar()
    prior_spend_usd = float(prior_spend or 0)
    lines.extend(["", f"Prior {window_days}-day spend: ${prior_spend_usd:,.2f}", f"Current {window_days}-day spend: ${total_spend:,.2f}"])
    if prior_spend_usd > 0:
        lines.append(f"Spend change: {(total_spend - prior_spend_usd)/prior_spend_usd*100:+.1f}%")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Clarion caller with retry
# ---------------------------------------------------------------------------

def _call_clarion(formatted_data: str, max_retries: int = 3, *, window_slug: str = "30d", window_days: int = 30) -> dict:
    """Call Clarion via ClaudeService. No tools. Retries on connection errors.

    System prompt is layered:
      MARKETING_ANALYST_SYSTEM_PROMPT
        + SYNTH_TAKEAWAYS_SYSTEM_ADDENDUM (JSON shape & insight categories)
        + horizon-aware addendum (how to think about 30d vs 7d)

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
    user_message = (
        f"Here is the performance data for the last {window_days} days. "
        "Analyze it and generate Key Takeaways in the exact JSON format "
        f"specified in your instructions. The horizon for this analysis is "
        f"{window_slug} — anchor your insights and recommendations to that horizon.\n\n"
        f"{formatted_data}"
    )

    for attempt in range(max_retries):
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            result = loop.run_until_complete(
                service.generate_insight(system_prompt=system_prompt, user_message=user_message, tools=None)
            )
            loop.close()

            if not result:
                return {}

            text = result.get("text") if isinstance(result, dict) else str(result)
            if not text:
                return {}
            text = text.strip()
            if text.startswith("```"):
                text = text.split("\n", 1)[1] if "\n" in text else text[3:]
                if text.endswith("```"):
                    text = text[:-3]
                text = text.strip()

            return json.loads(text)

        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse Clarion JSON: {e}")
            return {}
        except Exception as e:
            if attempt < max_retries - 1:
                wait = (attempt + 1) * 10
                logger.warning(f"Clarion call failed (attempt {attempt + 1}/{max_retries}): {e}. Retrying in {wait}s...")
                time.sleep(wait)
            else:
                logger.error(f"Clarion call failed after {max_retries} attempts: {e}")
                return {}
