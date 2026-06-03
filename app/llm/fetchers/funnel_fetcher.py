"""
Funnel Fetcher Mixin.

Provides the full-funnel view method combining campaign performance,
call tracking, and CRM data into a staged marketing funnel.
"""

from typing import Any, Dict, List, Optional
from datetime import date as date_type
from sqlalchemy import func, Integer
from loguru import logger

from app.models.sqlalchemy_models import (
    CampaignPerformance,
    CallLevelData,
    CRMEnhancement,
)


class FunnelFetcherMixin:
    """Mixin providing funnel data fetching methods. Expects self.db (SQLAlchemy Session)."""

    async def fetch_full_funnel(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
    ) -> Dict[str, Any]:
        """
        Build full-funnel view: Spend -> Clicks -> Calls -> Leads -> VOBs -> Admits.

        Combines campaign_performance (spend/clicks), call_level_data (calls),
        and crm_enhancement (leads/vob/admits) into staged funnel with
        conversion rates and cost-per-stage.
        """
        try:
            logger.info(f"Fetching Google Ads full funnel ({start_date} to {end_date})")

            # Stage 1: Spend + Clicks from campaign_performance
            ads_query = self.db.query(
                func.sum(CampaignPerformance.impressions).label("impressions"),
                func.sum(CampaignPerformance.clicks).label("clicks"),
                func.sum(CampaignPerformance.cost_micros).label("cost_micros"),
                func.sum(CampaignPerformance.conversions).label("conversions"),
            ).filter(
                CampaignPerformance.date >= start_date,
                CampaignPerformance.date <= end_date,
            )
            if getattr(self, 'organization_id', None):
                ads_query = ads_query.filter(CampaignPerformance.organization_id == self.organization_id)
            if campaign_ids:
                ads_query = ads_query.filter(CampaignPerformance.campaign_id.in_(campaign_ids))
            ads_row = ads_query.one_or_none()

            impressions = int(ads_row.impressions or 0) if ads_row else 0
            clicks = int(ads_row.clicks or 0) if ads_row else 0
            spend = float(ads_row.cost_micros or 0) / 1_000_000 if ads_row else 0
            ga_conversions = float(ads_row.conversions or 0) if ads_row else 0

            # Stage 2: Qualified calls from call_level_data (inbound, >30s)
            calls_query = self.db.query(
                func.count(CallLevelData.call_id).label("total_calls"),
            ).filter(
                CallLevelData.call_datetime >= start_date,
                CallLevelData.call_datetime <= end_date,
                CallLevelData.direction == 'inbound',
                CallLevelData.call_duration_seconds > 30,
            )
            if getattr(self, 'organization_id', None):
                calls_query = calls_query.filter(CallLevelData.organization_id == self.organization_id)
            if campaign_ids:
                calls_query = calls_query.filter(CallLevelData.campaign_id.in_(campaign_ids))
            calls_row = calls_query.one_or_none()
            total_calls = int(calls_row.total_calls or 0) if calls_row else 0

            # Stage 3: Leads, VOBs, Admits from crm_enhancement
            crm_query = self.db.query(
                func.count(CRMEnhancement.id).label("total_leads"),
                func.sum(func.cast(CRMEnhancement.vob_verified == True, Integer)).label("vob_count"),
                func.sum(func.cast(CRMEnhancement.admitted == True, Integer)).label("admit_count"),
            ).filter(
                CRMEnhancement.lead_created_at >= start_date,
                CRMEnhancement.lead_created_at <= end_date,
            )
            if getattr(self, 'organization_id', None):
                crm_query = crm_query.filter(CRMEnhancement.organization_id == self.organization_id)
            if campaign_ids:
                crm_query = crm_query.filter(CRMEnhancement.campaign_id.in_(campaign_ids))
            crm_row = crm_query.one_or_none()

            leads = int(crm_row.total_leads or 0) if crm_row else 0
            vobs = int(crm_row.vob_count or 0) if crm_row else 0
            admits = int(crm_row.admit_count or 0) if crm_row else 0

            funnel = {
                "platform": "google",
                "spend": round(spend, 2),
                "impressions": impressions,
                "clicks": clicks,
                "ga_conversions": ga_conversions,
                "calls": total_calls,
                "leads": leads,
                "vobs": vobs,
                "admits": admits,
                "conversion_rates": {
                    "impression_to_click": round(clicks / impressions * 100, 2) if impressions else 0,
                    "click_to_call": round(total_calls / clicks * 100, 2) if clicks else 0,
                    "click_to_lead": round(leads / clicks * 100, 2) if clicks else 0,
                    "lead_to_vob": round(vobs / leads * 100, 1) if leads else 0,
                    "vob_to_admit": round(admits / vobs * 100, 1) if vobs else 0,
                    "lead_to_admit": round(admits / leads * 100, 1) if leads else 0,
                },
                "cost_per_stage": {
                    "cost_per_click": round(spend / clicks, 2) if clicks else 0,
                    "cost_per_call": round(spend / total_calls, 2) if total_calls else 0,
                    "cost_per_lead": round(spend / leads, 2) if leads else 0,
                    "cost_per_vob": round(spend / vobs, 2) if vobs else 0,
                    "cost_per_admit": round(spend / admits, 2) if admits else 0,
                },
            }

            logger.info(
                f"Google funnel: ${spend:,.0f} spend -> {clicks:,} clicks -> "
                f"{total_calls:,} calls -> {leads} leads -> {vobs} VOBs -> {admits} admits"
            )
            return funnel

        except Exception as e:
            logger.error(f"Error fetching Google full funnel: {e}")
            self.db.rollback()
            return {}
