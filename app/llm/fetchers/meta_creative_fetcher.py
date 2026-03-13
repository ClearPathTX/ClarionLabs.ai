"""
Meta Ads creative and ad-level data fetcher mixin.
Handles creative performance, ad performance, lead extraction, and search methods.
"""

from datetime import datetime
from typing import Dict, List, Optional, Any
from sqlalchemy import func, and_, desc
from loguru import logger

from app.models.sqlalchemy_models import (
    MetaAdsAd, MetaAdsCreative, MetaAdsInsightsDaily,
    MetaAdsImage, MetaAdsVideo, OrganizationMetaAdsAccount, MetaAdsCampaign,
    MetaAdsAdSet,
)
from app.schemas.meta_jsonb import extract_leads_from_actions as _shared_extract_leads


class MetaCreativeFetcherMixin:
    """
    Mixin providing creative-level, ad-level, and search methods for MetaDataFetcher.
    Includes lead extraction from JSONB actions, batch lead fetching,
    and name-based search across Meta Ads entities.
    """

    def _fetch_creative_performance(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime,
        limit: int = 500,
    ) -> List[Dict]:
        """Fetch creative content with performance metrics."""
        try:
            query = self.db.query(
                MetaAdsCreative.creative_id,
                MetaAdsCreative.name,
                MetaAdsCreative.headline,
                MetaAdsCreative.body,
                MetaAdsCreative.cta_type,
                MetaAdsCreative.image_hash,
                MetaAdsCreative.video_id,
                MetaAdsImage.s3_path.label("image_s3_path"),
                MetaAdsVideo.title.label("video_title"),
                MetaAdsVideo.length_seconds.label("video_duration"),
                MetaAdsVideo.s3_thumbnail_path.label("video_thumbnail"),
                func.sum(MetaAdsInsightsDaily.spend).label("spend"),
                func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
                func.sum(MetaAdsInsightsDaily.clicks).label("clicks")
            ).join(
                MetaAdsAd, MetaAdsAd.creative_id == MetaAdsCreative.creative_id
            ).join(
                MetaAdsInsightsDaily, MetaAdsInsightsDaily.ad_id == MetaAdsAd.ad_id
            ).outerjoin(
                MetaAdsImage, MetaAdsImage.image_hash == MetaAdsCreative.image_hash
            ).outerjoin(
                MetaAdsVideo, MetaAdsVideo.video_id == MetaAdsCreative.video_id
            ).filter(
                and_(
                    MetaAdsInsightsDaily.date >= start_date.date(),
                    MetaAdsInsightsDaily.date <= end_date.date()
                )
            ).group_by(
                MetaAdsCreative.creative_id,
                MetaAdsCreative.name,
                MetaAdsCreative.headline,
                MetaAdsCreative.body,
                MetaAdsCreative.cta_type,
                MetaAdsCreative.image_hash,
                MetaAdsCreative.video_id,
                MetaAdsImage.s3_path,
                MetaAdsVideo.title,
                MetaAdsVideo.length_seconds,
                MetaAdsVideo.s3_thumbnail_path,
            ).order_by(desc(func.sum(MetaAdsInsightsDaily.spend))).limit(limit)

            if getattr(self, 'organization_id', None):
                query = query.filter(MetaAdsCreative.organization_id == self.organization_id)
            if account_ids:
                query = query.filter(MetaAdsCreative.account_id.in_(account_ids))
            if campaign_ids:
                query = query.filter(MetaAdsAd.campaign_id.in_(campaign_ids))

            rows = query.all()

            # OPTIMIZATION: Batch fetch all leads in ONE query (fixes N+1)
            creative_leads_map = self._batch_fetch_leads_by_creative(
                account_ids, campaign_ids, start_date, end_date
            )

            creatives = []
            for row in rows:
                spend = float(row.spend or 0)
                impressions = int(row.impressions or 0)
                clicks = int(row.clicks or 0)

                # Use pre-fetched leads map (O(1) lookup instead of N+1 queries)
                leads = creative_leads_map.get(row.creative_id, 0)

                creatives.append({
                    "creative_id": row.creative_id,
                    "name": row.name,
                    "headline": row.headline,
                    "body": row.body[:200] + "..." if row.body and len(row.body) > 200 else row.body,
                    "cta_type": row.cta_type,
                    "has_image": bool(row.image_hash),
                    "has_video": bool(row.video_id),
                    "image_s3_path": row.image_s3_path,
                    "video_title": row.video_title,
                    "video_duration_seconds": float(row.video_duration) if row.video_duration else None,
                    "video_thumbnail": row.video_thumbnail,
                    "spend": round(spend, 2),
                    "impressions": impressions,
                    "clicks": clicks,
                    "leads": leads,
                    "ctr": round((clicks / impressions * 100), 2) if impressions > 0 else 0,
                    "cpl": round(spend / leads, 2) if leads > 0 else None
                })

            return creatives
        except Exception as e:
            logger.error(f"Error fetching creative performance: {e}")
            return []

    def fetch_video_details(
        self,
        account_ids: Optional[List[str]] = None,
        limit: int = 50,
    ) -> List[Dict]:
        """Fetch video metadata from meta_ads_videos for AI Analyst context."""
        try:
            query = self.db.query(
                MetaAdsVideo.video_id,
                MetaAdsVideo.title,
                MetaAdsVideo.length_seconds,
                MetaAdsVideo.s3_thumbnail_path,
                MetaAdsVideo.download_status,
                MetaAdsVideo.account_id,
            )

            if account_ids:
                query = query.filter(MetaAdsVideo.account_id.in_(account_ids))

            query = query.filter(
                MetaAdsVideo.download_status == 'success'
            ).order_by(MetaAdsVideo.meta_created_time.desc()).limit(limit)

            rows = query.all()
            return [
                {
                    "video_id": row.video_id,
                    "title": row.title,
                    "duration_seconds": float(row.length_seconds) if row.length_seconds else None,
                    "thumbnail_s3_path": row.s3_thumbnail_path,
                    "account_id": row.account_id,
                }
                for row in rows
            ]
        except Exception as e:
            logger.error(f"Error fetching video details: {e}")
            return []

    def _get_creative_leads(
        self,
        creative_id: str,
        start_date: datetime,
        end_date: datetime
    ) -> int:
        """Get lead count for a specific creative."""
        try:
            insights = self.db.query(MetaAdsInsightsDaily).join(
                MetaAdsAd, MetaAdsAd.ad_id == MetaAdsInsightsDaily.ad_id
            ).filter(
                and_(
                    MetaAdsAd.creative_id == creative_id,
                    MetaAdsInsightsDaily.date >= start_date.date(),
                    MetaAdsInsightsDaily.date <= end_date.date()
                )
            ).all()

            total_leads = 0
            for insight in insights:
                total_leads += self._extract_leads_from_actions(insight.actions)

            return total_leads
        except Exception as e:
            logger.error(f"Error getting creative leads: {e}")
            return 0

    def _fetch_ad_performance(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime,
        limit: int = 1000,
    ) -> List[Dict]:
        """Fetch individual ad performance."""
        try:
            # OPTIMIZATION: Batch fetch all leads in ONE query (fixes N+1)
            ad_leads_map = self._batch_fetch_leads_by_ad(
                account_ids, campaign_ids, start_date, end_date
            )

            query = self.db.query(
                MetaAdsAd.ad_id,
                MetaAdsAd.name,
                MetaAdsAd.campaign_id,
                MetaAdsAd.adset_id,
                MetaAdsAd.creative_id,
                MetaAdsAd.status,
                func.sum(MetaAdsInsightsDaily.spend).label("spend"),
                func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
                func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
                func.sum(MetaAdsInsightsDaily.reach).label("reach"),
                # Use max() for ranking columns since they're text (e.g., "ABOVE_AVERAGE")
                func.max(MetaAdsInsightsDaily.quality_ranking).label("quality_ranking"),
                func.max(MetaAdsInsightsDaily.engagement_rate_ranking).label("engagement_ranking"),
                func.max(MetaAdsInsightsDaily.conversion_rate_ranking).label("conversion_ranking")
            ).join(
                MetaAdsInsightsDaily, MetaAdsInsightsDaily.ad_id == MetaAdsAd.ad_id
            ).filter(
                and_(
                    MetaAdsInsightsDaily.date >= start_date.date(),
                    MetaAdsInsightsDaily.date <= end_date.date()
                )
            ).group_by(
                MetaAdsAd.ad_id,
                MetaAdsAd.name,
                MetaAdsAd.campaign_id,
                MetaAdsAd.adset_id,
                MetaAdsAd.creative_id,
                MetaAdsAd.status
            )

            # Apply filters before order_by and limit
            if getattr(self, 'organization_id', None):
                query = query.filter(MetaAdsAd.organization_id == self.organization_id)
            if account_ids:
                query = query.filter(MetaAdsAd.account_id.in_(account_ids))
            if campaign_ids:
                query = query.filter(MetaAdsAd.campaign_id.in_(campaign_ids))

            # Now apply order and limit
            query = query.order_by(desc(func.sum(MetaAdsInsightsDaily.spend))).limit(limit)

            rows = query.all()

            ads = []
            for row in rows:
                spend = float(row.spend or 0)
                impressions = int(row.impressions or 0)
                clicks = int(row.clicks or 0)

                # Use pre-fetched leads map (O(1) lookup instead of N+1 queries)
                leads = ad_leads_map.get(row.ad_id, 0)

                ads.append({
                    "ad_id": row.ad_id,
                    "name": row.name,
                    "campaign_id": row.campaign_id,
                    "adset_id": row.adset_id,
                    "creative_id": row.creative_id,
                    "status": row.status,
                    "spend": round(spend, 2),
                    "impressions": impressions,
                    "clicks": clicks,
                    "reach": int(row.reach or 0),
                    "leads": leads,
                    "ctr": round((clicks / impressions * 100), 2) if impressions > 0 else 0,
                    "cpc": round(spend / clicks, 2) if clicks > 0 else 0,
                    "cpl": round(spend / leads, 2) if leads > 0 else None,
                    "quality_ranking": row.quality_ranking,
                    "engagement_ranking": row.engagement_ranking,
                    "conversion_ranking": row.conversion_ranking
                })

            return ads
        except Exception as e:
            logger.error(f"Error fetching ad performance: {e}")
            return []

    def _get_ad_leads(
        self,
        ad_id: str,
        start_date: datetime,
        end_date: datetime
    ) -> int:
        """Get lead count for a specific ad."""
        try:
            insights = self.db.query(MetaAdsInsightsDaily).filter(
                and_(
                    MetaAdsInsightsDaily.ad_id == ad_id,
                    MetaAdsInsightsDaily.date >= start_date.date(),
                    MetaAdsInsightsDaily.date <= end_date.date()
                )
            ).all()

            total_leads = 0
            for insight in insights:
                total_leads += self._extract_leads_from_actions(insight.actions)

            return total_leads
        except Exception as e:
            logger.error(f"Error getting ad leads: {e}")
            return 0

    def _batch_fetch_leads_by_ad(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime
    ) -> Dict[str, int]:
        """
        Batch fetch leads for all ads in ONE query (fixes N+1 problem).
        Performance: O(N) queries -> O(1) query
        """
        try:
            query = self.db.query(
                MetaAdsInsightsDaily.ad_id,
                MetaAdsInsightsDaily.actions
            ).join(
                MetaAdsAd, MetaAdsAd.ad_id == MetaAdsInsightsDaily.ad_id
            ).filter(
                and_(
                    MetaAdsInsightsDaily.date >= start_date.date(),
                    MetaAdsInsightsDaily.date <= end_date.date()
                )
            )
            if getattr(self, 'organization_id', None):
                query = query.filter(MetaAdsAd.organization_id == self.organization_id)
            if account_ids:
                query = query.filter(MetaAdsAd.account_id.in_(account_ids))
            if campaign_ids:
                query = query.filter(MetaAdsAd.campaign_id.in_(campaign_ids))

            ad_leads: Dict[str, int] = {}
            for row in query.all():
                leads = self._extract_leads_from_actions(row.actions)
                ad_leads[row.ad_id] = ad_leads.get(row.ad_id, 0) + leads
            return ad_leads
        except Exception as e:
            logger.error(f"Error batch fetching ad leads: {e}")
            return {}

    def _batch_fetch_leads_by_creative(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime,
    ) -> Dict[str, int]:
        """
        Batch fetch leads for all creatives in ONE query (fixes N+1 problem).
        Performance: O(N) queries -> O(1) query
        """
        try:
            # FROM meta_ads_ads JOIN meta_ads_insights_daily — same direction as _fetch_ad_performance
            query = self.db.query(
                MetaAdsAd.creative_id,
                MetaAdsInsightsDaily.actions
            ).join(
                MetaAdsInsightsDaily, MetaAdsInsightsDaily.ad_id == MetaAdsAd.ad_id
            ).filter(
                and_(
                    MetaAdsInsightsDaily.date >= start_date.date(),
                    MetaAdsInsightsDaily.date <= end_date.date(),
                    MetaAdsAd.creative_id.isnot(None),
                )
            )
            if getattr(self, 'organization_id', None):
                query = query.filter(MetaAdsAd.organization_id == self.organization_id)
            if account_ids:
                query = query.filter(MetaAdsAd.account_id.in_(account_ids))
            if campaign_ids:
                query = query.filter(MetaAdsAd.campaign_id.in_(campaign_ids))

            creative_leads: Dict[str, int] = {}
            for row in query.all():
                leads = self._extract_leads_from_actions(row.actions)
                creative_leads[row.creative_id] = creative_leads.get(row.creative_id, 0) + leads
            return creative_leads
        except Exception as e:
            logger.error(f"Error batch fetching creative leads: {e}")
            return {}

    def _extract_leads_from_actions(self, actions_json: Optional[Any]) -> int:
        """Extract lead count from JSONB actions field.

        Delegates to the shared validated implementation in app.schemas.meta_jsonb.
        """
        return _shared_extract_leads(actions_json)

    def get_action_type_summary(
        self,
        account_ids: Optional[List[str]] = None,
        limit: int = 100
    ) -> Dict[str, int]:
        """
        Debug method: Get all action types present in the database.

        Useful for verifying lead extraction is using the correct action types.

        Returns:
            Dict mapping action_type to count of occurrences
        """
        try:
            query = self.db.query(MetaAdsInsightsDaily.actions).join(
                MetaAdsAd, MetaAdsAd.ad_id == MetaAdsInsightsDaily.ad_id
            ).filter(MetaAdsInsightsDaily.actions.isnot(None))

            if getattr(self, 'organization_id', None):
                query = query.filter(MetaAdsAd.organization_id == self.organization_id)
            if account_ids:
                query = query.filter(MetaAdsAd.account_id.in_(account_ids))

            query = query.limit(limit)
            rows = query.all()

            action_counts: Dict[str, int] = {}
            for row in rows:
                actions = row.actions
                if isinstance(actions, list):
                    for action in actions:
                        if isinstance(action, dict):
                            action_type = action.get("action_type", "unknown")
                            action_counts[action_type] = action_counts.get(action_type, 0) + 1

            return dict(sorted(action_counts.items(), key=lambda x: x[1], reverse=True))
        except Exception as e:
            logger.error(f"Error getting action type summary: {e}")
            return {}

    def search_creative_by_name(
        self,
        creative_name: str,
        account_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """
        Search for creatives by name across accounts.

        Args:
            creative_name: Name or partial name to search for
            account_ids: Optional filter by account IDs (None = search all)

        Returns:
            List of matches with account_id, account_name, creative_id, creative_name
        """
        try:
            query = self.db.query(
                MetaAdsCreative.creative_id,
                MetaAdsCreative.name,
                MetaAdsCreative.account_id,
                MetaAdsCreative.headline,
                MetaAdsCreative.body,
                OrganizationMetaAdsAccount.account_name.label("account_name")
            ).outerjoin(
                OrganizationMetaAdsAccount, OrganizationMetaAdsAccount.account_id == MetaAdsCreative.account_id
            ).filter(
                MetaAdsCreative.name.ilike(f"%{creative_name}%")
            )

            if getattr(self, 'organization_id', None):
                query = query.filter(MetaAdsCreative.organization_id == self.organization_id)
            if account_ids:
                query = query.filter(MetaAdsCreative.account_id.in_(account_ids))

            rows = query.limit(50).all()

            return [
                {
                    "creative_id": row.creative_id,
                    "creative_name": row.name,
                    "account_id": row.account_id,
                    "facility_name": row.account_name,
                    "headline": row.headline,
                    "body": row.body[:100] + "..." if row.body and len(row.body) > 100 else row.body
                }
                for row in rows
            ]
        except Exception as e:
            logger.error(f"Error searching creatives by name: {e}")
            return []

    def search_ad_by_name(
        self,
        ad_name: str,
        account_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """
        Search for ads by name across accounts.

        Args:
            ad_name: Name or partial name to search for
            account_ids: Optional filter by account IDs (None = search all)

        Returns:
            List of matches with ad info and account details
        """
        try:
            query = self.db.query(
                MetaAdsAd.ad_id,
                MetaAdsAd.name,
                MetaAdsAd.account_id,
                MetaAdsAd.campaign_id,
                MetaAdsAd.status,
                OrganizationMetaAdsAccount.account_name.label("account_name")
            ).outerjoin(
                OrganizationMetaAdsAccount, OrganizationMetaAdsAccount.account_id == MetaAdsAd.account_id
            ).filter(
                MetaAdsAd.name.ilike(f"%{ad_name}%")
            )

            if getattr(self, 'organization_id', None):
                query = query.filter(MetaAdsAd.organization_id == self.organization_id)
            if account_ids:
                query = query.filter(MetaAdsAd.account_id.in_(account_ids))

            rows = query.limit(50).all()

            return [
                {
                    "ad_id": row.ad_id,
                    "ad_name": row.name,
                    "account_id": row.account_id,
                    "facility_name": row.account_name,
                    "campaign_id": row.campaign_id,
                    "status": row.status
                }
                for row in rows
            ]
        except Exception as e:
            logger.error(f"Error searching ads by name: {e}")
            return []

    def search_by_name(
        self,
        search_term: str,
        search_type: str,
        account_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """
        Generic search method that dispatches to the appropriate search function.

        Args:
            search_term: Name or partial name to search for
            search_type: "creative", "campaign", "ad", or "adset"
            account_ids: Optional filter by account IDs (None = search all)

        Returns:
            List of search results
        """
        search_functions = {
            "creative": self.search_creative_by_name,
            "campaign": self.search_campaign_by_name,
            "ad": self.search_ad_by_name,
            "adset": self.search_adset_by_name,
        }

        search_func = search_functions.get(search_type)
        if search_func:
            return search_func(search_term, account_ids)
        else:
            logger.warning(f"Unknown search type: {search_type}")
            return []
