"""
Meta Ads attribution fetcher mixin.

Provides admit attribution, ad-level attribution, and full-funnel
analysis for Meta Ads campaigns.
"""

from datetime import date as date_type, datetime, timedelta
from typing import Dict, List, Optional, Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, Integer
from loguru import logger

from app.models.sqlalchemy_models import (
    MetaAdsCampaign,
    MetaAdsAd,
    MetaAdsInsightsDaily,
    PowerDialerLead,
)


_UTC = ZoneInfo("UTC")
_DEFAULT_TZ = "America/New_York"


def _to_utc_bounds(start, end, tz_name: Optional[str]):
    """Convert calendar-day bounds in the org's TZ into naive-UTC datetimes.

    Accepts either ``date`` or ``datetime``; only the date portion is used.
    """
    try:
        tz = ZoneInfo(tz_name or _DEFAULT_TZ)
    except Exception:
        tz = ZoneInfo(_DEFAULT_TZ)
    s = start.date() if isinstance(start, datetime) else start
    e = end.date() if isinstance(end, datetime) else end
    start_local = datetime.combine(s, datetime.min.time(), tzinfo=tz)
    end_local = datetime.combine(e + timedelta(days=1), datetime.min.time(), tzinfo=tz)
    return (
        start_local.astimezone(_UTC).replace(tzinfo=None),
        end_local.astimezone(_UTC).replace(tzinfo=None),
    )


class MetaAttributionFetcherMixin:
    """Mixin that provides Meta Ads attribution and full-funnel methods."""

    def fetch_admit_attribution(
        self,
        account_ids: Optional[List[str]] = None,
        campaign_ids: Optional[List[str]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> Dict:
        """
        Cost-per-admit attribution for Meta Ads.

        Joins power_dialer_leads (admits/lead quality) → meta_ads_insights_daily (spend)
        via campaign_id to compute per-campaign: admits, spend, cost_per_admit.
        """
        try:
            if not end_date:
                end_date = datetime.now()
            if not start_date:
                start_date = end_date - timedelta(days=30)
            _start_utc, _end_utc = _to_utc_bounds(
                start_date, end_date, getattr(self, "org_timezone", None)
            )

            logger.info("Fetching Meta Ads admit attribution")

            # ---- Per-campaign lead quality from power_dialer_leads ----
            lead_query = self.db.query(
                PowerDialerLead.campaign_id,
                PowerDialerLead.campaign_name,
                func.count(PowerDialerLead.id).label("total_leads"),
                func.sum(
                    func.cast(PowerDialerLead.admitted, Integer)
                ).label("admitted"),
                func.sum(
                    func.cast(PowerDialerLead.vob_verified, Integer)
                ).label("vob_verified"),
                func.sum(
                    func.cast(PowerDialerLead.is_duplicate, Integer)
                ).label("duplicates"),
            ).filter(
                PowerDialerLead.created_time >= _start_utc,
                PowerDialerLead.created_time < _end_utc,
                PowerDialerLead.campaign_id.isnot(None),
            )

            if getattr(self, 'organization_id', None):
                lead_query = lead_query.filter(PowerDialerLead.organization_id == self.organization_id)
            if campaign_ids:
                lead_query = lead_query.filter(PowerDialerLead.campaign_id.in_(campaign_ids))
            elif account_ids:
                # Filter by account via campaign table
                camp_ids = [
                    c.campaign_id for c in
                    self.db.query(MetaAdsCampaign.campaign_id).filter(
                        MetaAdsCampaign.account_id.in_(account_ids)
                    ).all()
                ]
                if camp_ids:
                    lead_query = lead_query.filter(PowerDialerLead.campaign_id.in_(camp_ids))

            lead_query = lead_query.group_by(
                PowerDialerLead.campaign_id, PowerDialerLead.campaign_name
            )
            lead_rows = lead_query.all()

            if not lead_rows:
                logger.info("No Meta leads with campaign_id found for attribution")
                return {}

            lead_campaign_ids = [r[0] for r in lead_rows if r[0]]

            # ---- Per-campaign spend from meta_ads_insights_daily ----
            spend_query = self.db.query(
                MetaAdsInsightsDaily.campaign_id,
                func.sum(MetaAdsInsightsDaily.spend).label("total_spend"),
                func.sum(MetaAdsInsightsDaily.impressions).label("total_impressions"),
                func.sum(MetaAdsInsightsDaily.clicks).label("total_clicks"),
            ).filter(
                MetaAdsInsightsDaily.date >= start_date,
                MetaAdsInsightsDaily.date <= end_date,
                MetaAdsInsightsDaily.campaign_id.in_(lead_campaign_ids),
            )
            if getattr(self, 'organization_id', None):
                spend_query = spend_query.filter(
                    MetaAdsInsightsDaily.organization_id == self.organization_id
                )
            spend_query = spend_query.group_by(MetaAdsInsightsDaily.campaign_id)
            spend_map = {r[0]: r for r in spend_query.all()}

            # ---- Combine ----
            campaigns = []
            totals = {"leads": 0, "admitted": 0, "vob_verified": 0, "spend": 0.0, "duplicates": 0}

            for row in lead_rows:
                cid, cname, leads_count, admits, vob, dupes = row
                admits = admits or 0
                vob = vob or 0
                dupes = dupes or 0

                spend_row = spend_map.get(cid)
                spend = float(spend_row[1]) if spend_row and spend_row[1] else 0.0

                campaigns.append({
                    "campaign_id": cid,
                    "campaign_name": cname or "Unknown",
                    "leads": leads_count,
                    "admitted": admits,
                    "vob_verified": vob,
                    "duplicates": dupes,
                    "spend": round(spend, 2),
                    "cost_per_admit": round(spend / admits, 2) if admits else None,
                    "cost_per_lead": round(spend / leads_count, 2) if leads_count and spend else None,
                    "lead_to_admit_rate": round(admits / leads_count * 100, 2) if leads_count else 0,
                })

                totals["leads"] += leads_count
                totals["admitted"] += admits
                totals["vob_verified"] += vob
                totals["duplicates"] += dupes
                totals["spend"] += spend

            campaigns.sort(key=lambda c: c["admitted"] or 0, reverse=True)

            totals["cost_per_admit"] = (
                round(totals["spend"] / totals["admitted"], 2)
                if totals["admitted"] else None
            )
            totals["lead_to_admit_rate"] = (
                round(totals["admitted"] / totals["leads"] * 100, 2)
                if totals["leads"] else 0
            )

            logger.info(
                f"Meta admit attribution: {totals['admitted']} admits from "
                f"{totals['leads']} leads across {len(campaigns)} campaigns"
            )

            return {"campaigns": campaigns, "totals": totals}

        except Exception as e:
            logger.error(f"Error fetching Meta admit attribution: {e}")
            return {}

    def fetch_ad_level_attribution(
        self,
        account_ids: Optional[List[str]] = None,
        campaign_ids: Optional[List[str]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> List[Dict]:
        """
        Ad-level admit attribution for Meta Ads.

        Joins power_dialer_leads.ad_id → meta_ads_ads → meta_ads_insights_daily
        for per-ad cost-per-admit.
        """
        try:
            if not end_date:
                end_date = datetime.now()
            if not start_date:
                start_date = end_date - timedelta(days=30)
            _start_utc, _end_utc = _to_utc_bounds(
                start_date, end_date, getattr(self, "org_timezone", None)
            )

            logger.info("Fetching Meta ad-level admit attribution")

            # Per-ad lead quality
            ad_query = self.db.query(
                PowerDialerLead.ad_id,
                PowerDialerLead.ad_name,
                PowerDialerLead.campaign_name,
                func.count(PowerDialerLead.id).label("total_leads"),
                func.sum(
                    func.cast(PowerDialerLead.admitted, Integer)
                ).label("admitted"),
            ).filter(
                PowerDialerLead.created_time >= _start_utc,
                PowerDialerLead.created_time < _end_utc,
                PowerDialerLead.ad_id.isnot(None),
            )

            if getattr(self, 'organization_id', None):
                ad_query = ad_query.filter(PowerDialerLead.organization_id == self.organization_id)
            if campaign_ids:
                ad_query = ad_query.filter(PowerDialerLead.campaign_id.in_(campaign_ids))

            ad_query = ad_query.group_by(
                PowerDialerLead.ad_id, PowerDialerLead.ad_name, PowerDialerLead.campaign_name
            )
            ad_rows = ad_query.all()

            if not ad_rows:
                return []

            ad_ids = [r[0] for r in ad_rows if r[0]]

            # Per-ad spend
            spend_query = self.db.query(
                MetaAdsInsightsDaily.ad_id,
                func.sum(MetaAdsInsightsDaily.spend).label("total_spend"),
            ).filter(
                MetaAdsInsightsDaily.date >= start_date,
                MetaAdsInsightsDaily.date <= end_date,
                MetaAdsInsightsDaily.ad_id.in_(ad_ids),
            )
            if getattr(self, 'organization_id', None):
                spend_query = spend_query.filter(
                    MetaAdsInsightsDaily.organization_id == self.organization_id
                )
            spend_query = spend_query.group_by(MetaAdsInsightsDaily.ad_id)
            spend_map = {r[0]: float(r[1]) for r in spend_query.all()}

            results = []
            for row in ad_rows:
                aid, aname, cname, leads_count, admits = row
                admits = admits or 0
                spend = spend_map.get(aid, 0.0)

                results.append({
                    "ad_id": aid,
                    "ad_name": aname or "Unknown",
                    "campaign_name": cname or "Unknown",
                    "leads": leads_count,
                    "admitted": admits,
                    "spend": round(spend, 2),
                    "cost_per_admit": round(spend / admits, 2) if admits else None,
                    "lead_to_admit_rate": round(admits / leads_count * 100, 2) if leads_count else 0,
                })

            results.sort(key=lambda r: r["admitted"] or 0, reverse=True)
            logger.info(f"Meta ad-level attribution: {len(results)} ads with lead data")
            return results[:50]

        except Exception as e:
            logger.error(f"Error fetching Meta ad-level attribution: {e}")
            return []

    def fetch_full_funnel(
        self,
        account_ids: Optional[List[str]] = None,
        campaign_ids: Optional[List[str]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """
        Build Meta full-funnel view: Spend → Impressions → Clicks → Leads → VOBs → Admits.

        Uses MetaAdsInsightsDaily for spend/clicks and PowerDialerLead for leads/vob/admits.
        No call stage (Meta doesn't have call tracking).
        """
        try:
            if not end_date:
                end_date = datetime.now()
            if not start_date:
                start_date = end_date - timedelta(days=30)
            _start_utc, _end_utc = _to_utc_bounds(
                start_date, end_date, getattr(self, "org_timezone", None)
            )

            logger.info(f"Fetching Meta full funnel ({start_date.date()} to {end_date.date()})")

            # Stage 1: Spend, impressions, clicks from insights
            ads_query = self.db.query(
                func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
                func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
                func.sum(MetaAdsInsightsDaily.spend).label("spend"),
            ).filter(
                MetaAdsInsightsDaily.date >= start_date,
                MetaAdsInsightsDaily.date <= end_date,
            )
            if getattr(self, 'organization_id', None):
                ads_query = ads_query.filter(MetaAdsInsightsDaily.organization_id == self.organization_id)
            if account_ids:
                ads_query = ads_query.filter(MetaAdsInsightsDaily.account_id.in_(account_ids))
            if campaign_ids:
                ads_query = ads_query.filter(MetaAdsInsightsDaily.campaign_id.in_(campaign_ids))

            ads_row = ads_query.one_or_none()
            impressions = int(ads_row.impressions or 0) if ads_row else 0
            clicks = int(ads_row.clicks or 0) if ads_row else 0
            spend = float(ads_row.spend or 0) if ads_row else 0

            # Stage 2: Leads, VOBs, Admits from power_dialer_leads
            leads_query = self.db.query(
                func.count(PowerDialerLead.id).label("total_leads"),
                func.sum(func.cast(PowerDialerLead.vob_verified == True, Integer)).label("vob_count"),
                func.sum(func.cast(PowerDialerLead.admitted == True, Integer)).label("admit_count"),
            ).filter(
                PowerDialerLead.created_time >= _start_utc,
                PowerDialerLead.created_time < _end_utc,
            )
            if getattr(self, 'organization_id', None):
                leads_query = leads_query.filter(PowerDialerLead.organization_id == self.organization_id)
            if campaign_ids:
                leads_query = leads_query.filter(PowerDialerLead.campaign_id.in_(campaign_ids))

            leads_row = leads_query.one_or_none()
            leads = int(leads_row.total_leads or 0) if leads_row else 0
            vobs = int(leads_row.vob_count or 0) if leads_row else 0
            admits = int(leads_row.admit_count or 0) if leads_row else 0

            funnel = {
                "platform": "meta",
                "spend": round(spend, 2),
                "impressions": impressions,
                "clicks": clicks,
                "leads": leads,
                "vobs": vobs,
                "admits": admits,
                "conversion_rates": {
                    "impression_to_click": round(clicks / impressions * 100, 2) if impressions else 0,
                    "click_to_lead": round(leads / clicks * 100, 2) if clicks else 0,
                    "lead_to_vob": round(vobs / leads * 100, 1) if leads else 0,
                    "vob_to_admit": round(admits / vobs * 100, 1) if vobs else 0,
                    "lead_to_admit": round(admits / leads * 100, 1) if leads else 0,
                },
                "cost_per_stage": {
                    "cost_per_click": round(spend / clicks, 2) if clicks else 0,
                    "cost_per_lead": round(spend / leads, 2) if leads else 0,
                    "cost_per_vob": round(spend / vobs, 2) if vobs else 0,
                    "cost_per_admit": round(spend / admits, 2) if admits else 0,
                },
            }

            logger.info(
                f"Meta funnel: ${spend:,.0f} spend → {clicks:,} clicks → "
                f"{leads} leads → {vobs} VOBs → {admits} admits"
            )
            return funnel

        except Exception as e:
            logger.error(f"Error fetching Meta full funnel: {e}")
            return {}
