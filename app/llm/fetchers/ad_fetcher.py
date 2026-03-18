"""
Ad Fetcher Mixin.

Provides methods for fetching ad group performance and
individual ad performance data.
"""

from typing import Dict, List, Optional
from datetime import date as date_type
from loguru import logger

from app.models.sqlalchemy_models import (
    AdGroupPerformance,
    AdsPerformance,
)


class AdFetcherMixin:
    """Mixin providing ad performance data fetching methods. Expects self.db (SQLAlchemy Session)."""

    async def fetch_ad_group_performance(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        limit: int = 1000
    ) -> List[Dict]:
        """Fetch ad group performance data."""
        try:
            logger.info("=" * 80)
            logger.info("FETCHING AD_GROUP_PERFORMANCE")
            logger.info(f"  Campaign IDs: {campaign_ids}")
            logger.info(f"  Date Range: {start_date} to {end_date}")

            query = self.db.query(AdGroupPerformance).filter(
                AdGroupPerformance.date >= start_date,
                AdGroupPerformance.date <= end_date
            )

            if getattr(self, 'organization_id', None):
                query = query.filter(AdGroupPerformance.organization_id == self.organization_id)

            if campaign_ids:
                query = query.filter(AdGroupPerformance.campaign_id.in_(campaign_ids))

            ad_groups = query.order_by(
                AdGroupPerformance.conversions.desc().nullslast()
            ).limit(limit).all()

            logger.info(f"  Retrieved {len(ad_groups)} rows from ad_group_performance")
            logger.info("=" * 80)

            return [
                {
                    'campaign_id': ag.campaign_id,
                    'campaign_name': ag.campaign_name,
                    'ad_group_id': ag.ad_group_id,
                    'ad_group_name': ag.ad_group_name,
                    'ad_group_status': ag.ad_group_status,
                    'ad_group_type': ag.ad_group_type,
                    'date': ag.date.isoformat() if ag.date else None,
                    'target_roas': float(ag.target_roas) if ag.target_roas else None,
                    'effective_target_roas': float(ag.effective_target_roas) if ag.effective_target_roas else None,
                    'optimized_targeting_enabled': ag.optimized_targeting_enabled,
                    'impressions': ag.impressions or 0,
                    'clicks': ag.clicks or 0,
                    'cost': float(ag.cost_micros / 1_000_000) if ag.cost_micros else 0,
                    'conversions': float(ag.conversions) if ag.conversions else 0,
                    'all_conversions': float(ag.all_conversions) if ag.all_conversions else 0,
                    'all_conversions_value': float(ag.all_conversions_value) if ag.all_conversions_value else 0,
                    'conversion_value': float(ag.conversion_value) if ag.conversion_value else 0,
                    'value_per_conversion': float(ag.value_per_conversion) if ag.value_per_conversion else 0,
                    'ctr': float(ag.click_through_rate) if ag.click_through_rate else 0,
                    'cpa': float(ag.cost_per_conversion) if ag.cost_per_conversion else None,
                    'roas': float(ag.roas) if ag.roas else 0,
                    'search_impression_share': float(ag.search_impression_share) if ag.search_impression_share else 0,
                    'search_top_impression_share': float(ag.search_top_impression_share) if ag.search_top_impression_share else 0,
                    'search_absolute_top_impression_share': float(ag.search_absolute_top_impression_share) if ag.search_absolute_top_impression_share else 0,
                    'search_rank_lost_impression_share': float(ag.search_rank_lost_impression_share) if ag.search_rank_lost_impression_share else 0,
                    'ad_network_type': ag.ad_network_type,
                    'device': ag.device,
                    'day_of_week': ag.day_of_week,
                }
                for ag in ad_groups
            ]

        except Exception as e:
            logger.error(f"Error fetching ad group performance: {str(e)}")
            self.db.rollback()
            return []

    async def fetch_ads_performance(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        limit: int = 1000
    ) -> List[Dict]:
        """Fetch individual ad performance data."""
        try:
            logger.info("=" * 80)
            logger.info("FETCHING ADS_PERFORMANCE")
            logger.info(f"  Campaign IDs: {campaign_ids}")
            logger.info(f"  Date Range: {start_date} to {end_date}")

            query = self.db.query(AdsPerformance).filter(
                AdsPerformance.date >= start_date,
                AdsPerformance.date <= end_date
            )

            if getattr(self, 'organization_id', None):
                query = query.filter(AdsPerformance.organization_id == self.organization_id)

            if campaign_ids:
                query = query.filter(AdsPerformance.campaign_id.in_(campaign_ids))

            ads = query.order_by(
                AdsPerformance.conversions.desc().nullslast()
            ).limit(limit).all()

            logger.info(f"  Retrieved {len(ads)} rows from ads_performance")
            logger.info("=" * 80)

            return [
                {
                    'campaign_id': ad.campaign_id,
                    'campaign_name': ad.campaign_name,
                    'ad_id': ad.ad_id,
                    'ad_type': ad.ad_type,
                    'ad_status': ad.ad_status,
                    'ad_strength': ad.ad_strength,
                    'headline': ad.text_ad_headline,
                    'description_1': ad.text_ad_description_1,
                    'description_2': ad.text_ad_description_2,
                    'date': ad.date.isoformat() if ad.date else None,
                    'impressions': ad.impressions or 0,
                    'clicks': ad.clicks or 0,
                    'cost': float(ad.cost_micros / 1_000_000) if ad.cost_micros else 0,
                    'conversions': float(ad.conversions) if ad.conversions else 0,
                    'conversion_value': float(ad.conversion_value) if ad.conversion_value else 0,
                    'ctr': float(ad.click_through_rate) if ad.click_through_rate else 0,
                    'cpa': float(ad.cost_per_conversion) if ad.cost_per_conversion else None,
                    'device': ad.device,
                }
                for ad in ads
            ]

        except Exception as e:
            logger.error(f"Error fetching ads performance: {str(e)}")
            self.db.rollback()
            return []
