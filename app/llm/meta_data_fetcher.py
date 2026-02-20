"""
Meta Ads data fetcher for AI Analyst.
Mirrors the pattern of EnhancedDataFetcher for Google Ads.
"""

from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from sqlalchemy import select, func, and_, or_, desc, Integer
from sqlalchemy.orm import Session
from loguru import logger

from app.models.sqlalchemy_models import (
    MetaAdsAccount, MetaAdsCampaign, MetaAdsAdSet,
    MetaAdsAd, MetaAdsCreative, MetaAdsInsightsDaily,
    MetaAdsInsightsDemographics, MetaAdsImage,
    PowerDialerLead,
)
from app.llm.data_budget import DataBudget


class MetaDataFetcher:
    """
    Fetches and aggregates Meta Ads data for AI analysis.
    """

    def __init__(self, db: Session):
        self.db = db

    def fetch_comprehensive_data(
        self,
        account_ids: Optional[List[str]] = None,
        campaign_ids: Optional[List[str]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        include_demographics: bool = True,
        include_creatives: bool = True,
        include_media: bool = False,
        data_budget: Optional[DataBudget] = None,
    ) -> Dict[str, Any]:
        """
        Fetch comprehensive Meta Ads data for AI analysis.

        Args:
            account_ids: Filter by account IDs
            campaign_ids: Filter by campaign IDs
            start_date: Start of date range
            end_date: End of date range
            include_demographics: Include demographic breakdown
            include_creatives: Include creative content data
            include_media: Include S3 media paths
            data_budget: Optional DataBudget for token-aware limits

        Returns:
            Structured data dict for Claude to analyze
        """
        # Default to last 30 days if no date range
        if not end_date:
            end_date = datetime.now()
        if not start_date:
            start_date = end_date - timedelta(days=30)

        # Build budget if not provided
        if data_budget is None:
            data_budget = DataBudget.for_query(
                tables_needed=["meta_campaigns", "meta_ad_sets", "meta_ads",
                               "meta_daily_trends", "meta_demographics", "meta_creatives"],
            )

        logger.info(f"Fetching Meta data: accounts={account_ids}, campaigns={campaign_ids}, "
                    f"dates={start_date.date()} to {end_date.date()}")

        # Get budget-aware limits
        adset_limit = data_budget.get_row_limit('meta_ad_sets')
        ads_limit = data_budget.get_row_limit('meta_ads')
        creative_limit = data_budget.get_row_limit('meta_creatives')

        # Fetch data from each source
        accounts = self._fetch_account_summary(account_ids)
        campaigns = self._fetch_campaign_performance(account_ids, campaign_ids, start_date, end_date)
        ad_sets = self._fetch_adset_performance(account_ids, campaign_ids, start_date, end_date,
                                                limit=adset_limit)
        ads = self._fetch_ad_performance(account_ids, campaign_ids, start_date, end_date,
                                         limit=ads_limit)
        daily_trends = self._fetch_daily_trends(account_ids, campaign_ids, start_date, end_date)

        demographics = None
        if include_demographics:
            demographics = self._fetch_demographics(account_ids, campaign_ids, start_date, end_date)

        creatives = None
        if include_creatives:
            creatives = self._fetch_creative_performance(account_ids, campaign_ids, start_date, end_date,
                                                          limit=creative_limit)

        # Calculate summary
        summary = self._calculate_comprehensive_summary({
            "campaigns": campaigns,
            "ads": ads,
            "demographics": demographics
        })

        # Get data freshness info
        data_freshness = self._get_data_freshness(account_ids, start_date, end_date)

        # Record actuals and build truncation warnings
        data_budget.record_actual('meta_campaigns', len(campaigns))
        data_budget.record_actual('meta_ad_sets', len(ad_sets))
        data_budget.record_actual('meta_ads', len(ads))
        data_budget.record_actual('meta_daily_trends', len(daily_trends))
        if demographics:
            data_budget.record_actual('meta_demographics', len(demographics))
        if creatives:
            data_budget.record_actual('meta_creatives', len(creatives))
        data_budget.log_token_usage()

        # Check for truncation warnings
        data_warnings = data_budget.get_truncation_warnings()
        if len(ad_sets) >= adset_limit:
            data_warnings.append(f"Ad sets limited to top {adset_limit} by spend. Some ad sets may not be shown.")
        if len(ads) >= ads_limit:
            data_warnings.append(f"Ads limited to top {ads_limit} by spend. Some ads may not be shown.")
        if creatives and len(creatives) >= creative_limit:
            data_warnings.append(f"Creatives limited to top {creative_limit} by spend. Some creatives may not be shown.")

        result = {
            "accounts": accounts,
            "campaigns": campaigns,
            "ad_sets": ad_sets,
            "ads": ads,
            "daily_trends": daily_trends,
            "demographics": demographics or [],
            "creatives": creatives or [],
            "date_range": {"start": start_date.isoformat(), "end": end_date.isoformat()},
            "summary": summary,
            "data_freshness": data_freshness,
            "data_warnings": data_warnings if data_warnings else None,
            "data_sources": self._get_available_sources(
                accounts, campaigns, ad_sets, ads, daily_trends, demographics, creatives
            )
        }

        logger.info(f"Meta data fetch complete: {len(campaigns)} campaigns, {len(ads)} ads, "
                    f"{len(demographics or [])} demographic rows")

        return result

    def _fetch_account_summary(
        self,
        account_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """Fetch account-level summary."""
        try:
            query = self.db.query(MetaAdsAccount)
            if account_ids:
                query = query.filter(MetaAdsAccount.account_id.in_(account_ids))

            accounts = query.all()

            return [
                {
                    "account_id": acc.account_id,
                    "name": acc.name,
                    "currency": acc.currency,
                    "timezone": acc.timezone_name,
                    "status": acc.account_status
                }
                for acc in accounts
            ]
        except Exception as e:
            logger.error(f"Error fetching account summary: {e}")
            return []

    def _batch_fetch_leads_by_campaign(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime
    ) -> Dict[str, int]:
        """
        Batch fetch leads for all campaigns in ONE query (fixes N+1 problem).
        Performance: O(N) queries → O(1) query
        """
        try:
            query = self.db.query(
                MetaAdsAd.campaign_id,
                MetaAdsInsightsDaily.actions
            ).join(
                MetaAdsInsightsDaily, MetaAdsInsightsDaily.ad_id == MetaAdsAd.ad_id
            ).filter(
                and_(
                    MetaAdsInsightsDaily.date >= start_date.date(),
                    MetaAdsInsightsDaily.date <= end_date.date()
                )
            )
            if account_ids:
                query = query.filter(MetaAdsAd.account_id.in_(account_ids))
            if campaign_ids:
                query = query.filter(MetaAdsAd.campaign_id.in_(campaign_ids))

            campaign_leads: Dict[str, int] = {}
            for row in query.all():
                leads = self._extract_leads_from_actions(row.actions)
                campaign_leads[row.campaign_id] = campaign_leads.get(row.campaign_id, 0) + leads
            return campaign_leads
        except Exception as e:
            logger.error(f"Error batch fetching campaign leads: {e}")
            return {}

    def _batch_fetch_leads_by_ad(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime
    ) -> Dict[str, int]:
        """
        Batch fetch leads for all ads in ONE query (fixes N+1 problem).
        Performance: O(N) queries → O(1) query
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

    def _fetch_campaign_performance(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime
    ) -> List[Dict]:
        """Fetch campaign-level performance metrics."""
        try:
            # OPTIMIZATION: Batch fetch all leads in ONE query (fixes N+1)
            campaign_leads_map = self._batch_fetch_leads_by_campaign(
                account_ids, campaign_ids, start_date, end_date
            )

            # Join campaigns with daily insights
            query = self.db.query(
                MetaAdsCampaign.campaign_id,
                MetaAdsCampaign.name,
                MetaAdsCampaign.objective,
                MetaAdsCampaign.status,
                MetaAdsCampaign.daily_budget,
                MetaAdsCampaign.lifetime_budget,
                func.sum(MetaAdsInsightsDaily.spend).label("spend"),
                func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
                func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
                func.sum(MetaAdsInsightsDaily.reach).label("reach"),
                func.avg(MetaAdsInsightsDaily.frequency).label("avg_frequency")
            ).join(
                MetaAdsAd, MetaAdsAd.campaign_id == MetaAdsCampaign.campaign_id
            ).join(
                MetaAdsInsightsDaily, MetaAdsInsightsDaily.ad_id == MetaAdsAd.ad_id
            ).filter(
                and_(
                    MetaAdsInsightsDaily.date >= start_date.date(),
                    MetaAdsInsightsDaily.date <= end_date.date()
                )
            ).group_by(
                MetaAdsCampaign.campaign_id,
                MetaAdsCampaign.name,
                MetaAdsCampaign.objective,
                MetaAdsCampaign.status,
                MetaAdsCampaign.daily_budget,
                MetaAdsCampaign.lifetime_budget
            ).order_by(desc(func.sum(MetaAdsInsightsDaily.spend)))

            if account_ids:
                query = query.filter(MetaAdsCampaign.account_id.in_(account_ids))
            if campaign_ids:
                query = query.filter(MetaAdsCampaign.campaign_id.in_(campaign_ids))

            rows = query.all()

            campaigns = []
            for row in rows:
                spend = float(row.spend or 0)
                impressions = int(row.impressions or 0)
                clicks = int(row.clicks or 0)
                reach = int(row.reach or 0)

                # Use pre-fetched leads map (O(1) lookup instead of N+1 queries)
                leads = campaign_leads_map.get(row.campaign_id, 0)

                campaigns.append({
                    "campaign_id": row.campaign_id,
                    "name": row.name,
                    "objective": row.objective,
                    "status": row.status,
                    "daily_budget": float(row.daily_budget) if row.daily_budget else None,
                    "lifetime_budget": float(row.lifetime_budget) if row.lifetime_budget else None,
                    "spend": round(spend, 2),
                    "impressions": impressions,
                    "clicks": clicks,
                    "reach": reach,
                    "frequency": round(float(row.avg_frequency or 0), 2),
                    "leads": leads,
                    "ctr": round((clicks / impressions * 100), 2) if impressions > 0 else 0,
                    "cpc": round(spend / clicks, 2) if clicks > 0 else 0,
                    "cpm": round(spend / impressions * 1000, 2) if impressions > 0 else 0,
                    "cpl": round(spend / leads, 2) if leads > 0 else None
                })

            return campaigns
        except Exception as e:
            logger.error(f"Error fetching campaign performance: {e}")
            return []

    def _get_campaign_leads(
        self,
        campaign_id: str,
        start_date: datetime,
        end_date: datetime
    ) -> int:
        """Get lead count for a campaign from actions JSONB."""
        try:
            # Query insights and sum leads from actions field
            insights = self.db.query(MetaAdsInsightsDaily).join(
                MetaAdsAd, MetaAdsAd.ad_id == MetaAdsInsightsDaily.ad_id
            ).filter(
                and_(
                    MetaAdsAd.campaign_id == campaign_id,
                    MetaAdsInsightsDaily.date >= start_date.date(),
                    MetaAdsInsightsDaily.date <= end_date.date()
                )
            ).all()

            total_leads = 0
            for insight in insights:
                total_leads += self._extract_leads_from_actions(insight.actions)

            return total_leads
        except Exception as e:
            logger.error(f"Error getting campaign leads: {e}")
            return 0

    def _fetch_adset_performance(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime,
        limit: int = 500,
    ) -> List[Dict]:
        """Fetch ad set level performance with targeting info."""
        try:
            query = self.db.query(
                MetaAdsAdSet.adset_id,
                MetaAdsAdSet.name,
                MetaAdsAdSet.campaign_id,
                MetaAdsAdSet.targeting,
                MetaAdsAdSet.optimization_goal,
                MetaAdsAdSet.billing_event,
                MetaAdsAdSet.status,
                func.sum(MetaAdsInsightsDaily.spend).label("spend"),
                func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
                func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
                func.sum(MetaAdsInsightsDaily.reach).label("reach")
            ).join(
                MetaAdsAd, MetaAdsAd.adset_id == MetaAdsAdSet.adset_id
            ).join(
                MetaAdsInsightsDaily, MetaAdsInsightsDaily.ad_id == MetaAdsAd.ad_id
            ).filter(
                and_(
                    MetaAdsInsightsDaily.date >= start_date.date(),
                    MetaAdsInsightsDaily.date <= end_date.date()
                )
            ).group_by(
                MetaAdsAdSet.adset_id,
                MetaAdsAdSet.name,
                MetaAdsAdSet.campaign_id,
                MetaAdsAdSet.targeting,
                MetaAdsAdSet.optimization_goal,
                MetaAdsAdSet.billing_event,
                MetaAdsAdSet.status
            )

            # Apply filters before order_by and limit
            if account_ids:
                query = query.filter(MetaAdsAdSet.account_id.in_(account_ids))
            if campaign_ids:
                query = query.filter(MetaAdsAdSet.campaign_id.in_(campaign_ids))

            # Now apply order and limit
            query = query.order_by(desc(func.sum(MetaAdsInsightsDaily.spend))).limit(limit)

            rows = query.all()

            ad_sets = []
            for row in rows:
                targeting_summary = self._summarize_targeting(row.targeting)

                ad_sets.append({
                    "adset_id": row.adset_id,
                    "name": row.name,
                    "campaign_id": row.campaign_id,
                    "optimization_goal": row.optimization_goal,
                    "billing_event": row.billing_event,
                    "status": row.status,
                    "targeting_summary": targeting_summary,
                    "spend": round(float(row.spend or 0), 2),
                    "impressions": int(row.impressions or 0),
                    "clicks": int(row.clicks or 0),
                    "reach": int(row.reach or 0)
                })

            return ad_sets
        except Exception as e:
            logger.error(f"Error fetching ad set performance: {e}")
            return []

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

    def _fetch_daily_trends(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime
    ) -> List[Dict]:
        """Fetch daily aggregated metrics for trend analysis."""
        try:
            query = self.db.query(
                MetaAdsInsightsDaily.date,
                func.sum(MetaAdsInsightsDaily.spend).label("spend"),
                func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
                func.sum(MetaAdsInsightsDaily.clicks).label("clicks"),
                func.sum(MetaAdsInsightsDaily.reach).label("reach"),
                func.avg(MetaAdsInsightsDaily.frequency).label("frequency")
            ).join(
                MetaAdsAd, MetaAdsAd.ad_id == MetaAdsInsightsDaily.ad_id
            ).filter(
                and_(
                    MetaAdsInsightsDaily.date >= start_date.date(),
                    MetaAdsInsightsDaily.date <= end_date.date()
                )
            ).group_by(MetaAdsInsightsDaily.date).order_by(MetaAdsInsightsDaily.date)

            if account_ids:
                query = query.filter(MetaAdsAd.account_id.in_(account_ids))
            if campaign_ids:
                query = query.filter(MetaAdsAd.campaign_id.in_(campaign_ids))

            rows = query.all()

            return [
                {
                    "date": row.date.isoformat() if row.date else None,
                    "spend": round(float(row.spend or 0), 2),
                    "impressions": int(row.impressions or 0),
                    "clicks": int(row.clicks or 0),
                    "reach": int(row.reach or 0),
                    "frequency": round(float(row.frequency or 0), 2)
                }
                for row in rows
            ]
        except Exception as e:
            logger.error(f"Error fetching daily trends: {e}")
            return []

    def _fetch_demographics(
        self,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime
    ) -> List[Dict]:
        """Fetch demographic breakdown."""
        try:
            query = self.db.query(
                MetaAdsInsightsDemographics.age,
                MetaAdsInsightsDemographics.gender,
                func.sum(MetaAdsInsightsDemographics.spend).label("spend"),
                func.sum(MetaAdsInsightsDemographics.impressions).label("impressions"),
                func.sum(MetaAdsInsightsDemographics.clicks).label("clicks")
            ).join(
                MetaAdsAd, MetaAdsAd.ad_id == MetaAdsInsightsDemographics.ad_id
            ).filter(
                and_(
                    MetaAdsInsightsDemographics.date >= start_date.date(),
                    MetaAdsInsightsDemographics.date <= end_date.date()
                )
            ).group_by(
                MetaAdsInsightsDemographics.age,
                MetaAdsInsightsDemographics.gender
            ).order_by(desc(func.sum(MetaAdsInsightsDemographics.spend)))

            if account_ids:
                query = query.filter(MetaAdsAd.account_id.in_(account_ids))
            if campaign_ids:
                query = query.filter(MetaAdsAd.campaign_id.in_(campaign_ids))

            rows = query.all()

            demographics = []
            for row in rows:
                spend = float(row.spend or 0)
                impressions = int(row.impressions or 0)
                clicks = int(row.clicks or 0)

                # Get leads for this demographic segment
                leads = self._get_demographic_leads(
                    row.age, row.gender, account_ids, campaign_ids, start_date, end_date
                )

                demographics.append({
                    "age": row.age,
                    "gender": row.gender,
                    "spend": round(spend, 2),
                    "impressions": impressions,
                    "clicks": clicks,
                    "leads": leads,
                    "ctr": round((clicks / impressions * 100), 2) if impressions > 0 else 0,
                    "cpl": round(spend / leads, 2) if leads > 0 else None
                })

            return demographics
        except Exception as e:
            logger.error(f"Error fetching demographics: {e}")
            return []

    def _get_demographic_leads(
        self,
        age: str,
        gender: str,
        account_ids: Optional[List[str]],
        campaign_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime
    ) -> int:
        """Get lead count for a specific demographic segment."""
        try:
            query = self.db.query(MetaAdsInsightsDemographics).join(
                MetaAdsAd, MetaAdsAd.ad_id == MetaAdsInsightsDemographics.ad_id
            ).filter(
                and_(
                    MetaAdsInsightsDemographics.age == age,
                    MetaAdsInsightsDemographics.gender == gender,
                    MetaAdsInsightsDemographics.date >= start_date.date(),
                    MetaAdsInsightsDemographics.date <= end_date.date()
                )
            )

            if account_ids:
                query = query.filter(MetaAdsAd.account_id.in_(account_ids))
            if campaign_ids:
                query = query.filter(MetaAdsAd.campaign_id.in_(campaign_ids))

            insights = query.all()

            total_leads = 0
            for insight in insights:
                total_leads += self._extract_leads_from_actions(insight.actions)

            return total_leads
        except Exception as e:
            logger.error(f"Error getting demographic leads: {e}")
            return 0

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
                func.sum(MetaAdsInsightsDaily.spend).label("spend"),
                func.sum(MetaAdsInsightsDaily.impressions).label("impressions"),
                func.sum(MetaAdsInsightsDaily.clicks).label("clicks")
            ).join(
                MetaAdsAd, MetaAdsAd.creative_id == MetaAdsCreative.creative_id
            ).join(
                MetaAdsInsightsDaily, MetaAdsInsightsDaily.ad_id == MetaAdsAd.ad_id
            ).outerjoin(
                MetaAdsImage, MetaAdsImage.image_hash == MetaAdsCreative.image_hash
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
                MetaAdsImage.s3_path
            ).order_by(desc(func.sum(MetaAdsInsightsDaily.spend))).limit(limit)

            if account_ids:
                query = query.filter(MetaAdsCreative.account_id.in_(account_ids))
            if campaign_ids:
                query = query.filter(MetaAdsAd.campaign_id.in_(campaign_ids))

            rows = query.all()

            creatives = []
            for row in rows:
                spend = float(row.spend or 0)
                impressions = int(row.impressions or 0)
                clicks = int(row.clicks or 0)

                # Get leads for this creative
                leads = self._get_creative_leads(row.creative_id, start_date, end_date)

                creatives.append({
                    "creative_id": row.creative_id,
                    "name": row.name,
                    "headline": row.headline,
                    "body": row.body[:200] + "..." if row.body and len(row.body) > 200 else row.body,
                    "cta_type": row.cta_type,
                    "has_image": bool(row.image_hash),
                    "has_video": bool(row.video_id),
                    "image_s3_path": row.image_s3_path,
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

    def _extract_leads_from_actions(self, actions_json: Optional[Any]) -> int:
        """
        Extract lead count from JSONB actions field.

        IMPORTANT: Meta reports the same lead under multiple action types
        (lead, onsite_conversion.lead_grouped, offsite_*_add_meta_leads, etc.)
        We ONLY use the FIRST match from priority list to avoid double-counting.

        Priority order (first match wins):
        1. lead - Meta's canonical lead action (most common)
        2. onsite_conversion.lead_grouped - Grouped lead conversions
        3. onsite_web_lead - Web-based lead form submissions
        4. offsite_conversion.fb_pixel_lead - Pixel-tracked leads
        5. offline_conversion.lead - Offline/CRM imported leads
        6. omni_complete_registration - Some accounts use this for leads
        """
        if not actions_json:
            return 0

        # Priority order - use FIRST one found (they represent the same leads)
        # DO NOT sum multiple types - they are duplicates!
        lead_action_types = [
            "lead",                                # Primary canonical lead action
            "onsite_conversion.lead_grouped",      # Grouped lead conversions
            "onsite_web_lead",                     # Web-based lead forms
            "offsite_conversion.fb_pixel_lead",    # Pixel-tracked leads
            "offline_conversion.lead",             # Offline/CRM imported leads
            "omni_complete_registration",          # Registration-based leads
            "complete_registration",               # Legacy registration action
        ]

        try:
            if isinstance(actions_json, list):
                # Check each lead type in priority order
                for lead_type in lead_action_types:
                    for action in actions_json:
                        if isinstance(action, dict):
                            if action.get("action_type") == lead_type:
                                return int(action.get("value", 0))
            elif isinstance(actions_json, dict):
                # Check each lead type in priority order
                for lead_type in lead_action_types:
                    if lead_type in actions_json:
                        return int(actions_json[lead_type])
        except (TypeError, ValueError) as e:
            logger.warning(f"Error extracting leads from actions: {e}")

        return 0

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

    def _summarize_targeting(self, targeting: Optional[Dict]) -> str:
        """Create human-readable targeting summary from JSONB."""
        if not targeting:
            return "No targeting data"

        parts = []

        try:
            # Locations
            if "geo_locations" in targeting:
                geo = targeting["geo_locations"]
                if "countries" in geo:
                    parts.append(f"Countries: {', '.join(geo['countries'])}")
                if "regions" in geo:
                    regions = [r.get("name", r.get("key", "")) for r in geo["regions"][:3]]
                    parts.append(f"Regions: {', '.join(regions)}")

            # Age
            if "age_min" in targeting or "age_max" in targeting:
                age_min = targeting.get("age_min", 18)
                age_max = targeting.get("age_max", 65)
                parts.append(f"Age: {age_min}-{age_max}")

            # Gender
            if "genders" in targeting:
                gender_map = {1: "Male", 2: "Female"}
                genders = [gender_map.get(g, "All") for g in targeting["genders"]]
                parts.append(f"Gender: {', '.join(genders)}")

            # Interests
            if "interests" in targeting:
                interests = [i.get("name", "") for i in targeting["interests"][:3]]
                if interests:
                    parts.append(f"Interests: {', '.join(interests)}")
        except (TypeError, KeyError, AttributeError) as e:
            logger.warning(f"Error summarizing targeting: {e}")

        return " | ".join(parts) if parts else "Broad targeting"

    def _calculate_comprehensive_summary(self, data: Dict) -> Dict:
        """Calculate summary metrics across all data."""
        campaigns = data.get("campaigns", [])
        ads = data.get("ads", [])
        demographics = data.get("demographics", [])

        total_spend = sum(c.get("spend", 0) for c in campaigns)
        total_impressions = sum(c.get("impressions", 0) for c in campaigns)
        total_clicks = sum(c.get("clicks", 0) for c in campaigns)
        total_reach = sum(c.get("reach", 0) for c in campaigns)
        total_leads = sum(c.get("leads", 0) for c in campaigns)

        return {
            "total_spend": round(total_spend, 2),
            "total_impressions": total_impressions,
            "total_clicks": total_clicks,
            "total_reach": total_reach,
            "total_leads": total_leads,
            "overall_ctr": round((total_clicks / total_impressions * 100), 2) if total_impressions > 0 else 0,
            "overall_cpl": round(total_spend / total_leads, 2) if total_leads > 0 else None,
            "overall_cpm": round(total_spend / total_impressions * 1000, 2) if total_impressions > 0 else 0,
            "overall_frequency": round(total_impressions / total_reach, 2) if total_reach > 0 else 0,
            "campaign_count": len(campaigns),
            "ad_count": len(ads),
            "demographic_segments": len(demographics) if demographics else 0
        }

    def _get_data_freshness(
        self,
        account_ids: Optional[List[str]],
        start_date: datetime,
        end_date: datetime
    ) -> Dict[str, Any]:
        """
        Get data freshness information for transparency.

        Returns:
            Dict with sync timestamps and data coverage info
        """
        try:
            # Get the most recent data date and sync time
            query = self.db.query(
                func.max(MetaAdsInsightsDaily.date).label("latest_data_date"),
                func.max(MetaAdsInsightsDaily.created_at).label("latest_sync_time"),
                func.min(MetaAdsInsightsDaily.date).label("earliest_data_date")
            ).join(
                MetaAdsAd, MetaAdsAd.ad_id == MetaAdsInsightsDaily.ad_id
            ).filter(
                and_(
                    MetaAdsInsightsDaily.date >= start_date.date(),
                    MetaAdsInsightsDaily.date <= end_date.date()
                )
            )

            if account_ids:
                query = query.filter(MetaAdsAd.account_id.in_(account_ids))

            result = query.first()

            if result and result.latest_sync_time:
                # Calculate data age
                from datetime import timezone
                sync_time = result.latest_sync_time
                if sync_time.tzinfo is None:
                    sync_time = sync_time.replace(tzinfo=timezone.utc)
                now = datetime.now(timezone.utc)
                hours_old = (now - sync_time).total_seconds() / 3600

                return {
                    "latest_data_date": result.latest_data_date.isoformat() if result.latest_data_date else None,
                    "earliest_data_date": result.earliest_data_date.isoformat() if result.earliest_data_date else None,
                    "last_synced_at": result.latest_sync_time.isoformat() if result.latest_sync_time else None,
                    "data_age_hours": round(hours_old, 1),
                    "freshness_status": "fresh" if hours_old < 24 else ("stale" if hours_old < 72 else "very_stale"),
                    "freshness_warning": None if hours_old < 24 else f"Data is {round(hours_old / 24, 1)} days old"
                }
        except Exception as e:
            logger.warning(f"Error getting data freshness: {e}")

        return {
            "latest_data_date": None,
            "last_synced_at": None,
            "data_age_hours": None,
            "freshness_status": "unknown",
            "freshness_warning": "Unable to determine data freshness"
        }

    def _get_available_sources(self, *args) -> List[str]:
        """Determine which data sources returned data."""
        source_names = [
            "accounts", "campaigns", "ad_sets", "ads",
            "daily_trends", "demographics", "creatives"
        ]

        sources = []
        for i, result in enumerate(args):
            if result and len(result) > 0:
                if i < len(source_names):
                    sources.append(source_names[i])

        return sources

    # =========================================================================
    # SEARCH METHODS - Find entities by name across accounts
    # =========================================================================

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
                MetaAdsAccount.name.label("account_name")
            ).join(
                MetaAdsAccount, MetaAdsAccount.account_id == MetaAdsCreative.account_id
            ).filter(
                MetaAdsCreative.name.ilike(f"%{creative_name}%")
            )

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

    def search_campaign_by_name(
        self,
        campaign_name: str,
        account_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """
        Search for campaigns by name across accounts.

        Args:
            campaign_name: Name or partial name to search for
            account_ids: Optional filter by account IDs (None = search all)

        Returns:
            List of matches with campaign info and account details
        """
        try:
            query = self.db.query(
                MetaAdsCampaign.campaign_id,
                MetaAdsCampaign.name,
                MetaAdsCampaign.account_id,
                MetaAdsCampaign.objective,
                MetaAdsCampaign.status,
                MetaAdsAccount.name.label("account_name")
            ).join(
                MetaAdsAccount, MetaAdsAccount.account_id == MetaAdsCampaign.account_id
            ).filter(
                MetaAdsCampaign.name.ilike(f"%{campaign_name}%")
            )

            if account_ids:
                query = query.filter(MetaAdsCampaign.account_id.in_(account_ids))

            rows = query.limit(50).all()

            return [
                {
                    "campaign_id": row.campaign_id,
                    "campaign_name": row.name,
                    "account_id": row.account_id,
                    "facility_name": row.account_name,
                    "objective": row.objective,
                    "status": row.status
                }
                for row in rows
            ]
        except Exception as e:
            logger.error(f"Error searching campaigns by name: {e}")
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
                MetaAdsAccount.name.label("account_name")
            ).join(
                MetaAdsAccount, MetaAdsAccount.account_id == MetaAdsAd.account_id
            ).filter(
                MetaAdsAd.name.ilike(f"%{ad_name}%")
            )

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

    def search_adset_by_name(
        self,
        adset_name: str,
        account_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """
        Search for ad sets by name across accounts.

        Args:
            adset_name: Name or partial name to search for
            account_ids: Optional filter by account IDs (None = search all)

        Returns:
            List of matches with ad set info and account details
        """
        try:
            query = self.db.query(
                MetaAdsAdSet.adset_id,
                MetaAdsAdSet.name,
                MetaAdsAdSet.account_id,
                MetaAdsAdSet.campaign_id,
                MetaAdsAdSet.status,
                MetaAdsAccount.name.label("account_name")
            ).join(
                MetaAdsAccount, MetaAdsAccount.account_id == MetaAdsAdSet.account_id
            ).filter(
                MetaAdsAdSet.name.ilike(f"%{adset_name}%")
            )

            if account_ids:
                query = query.filter(MetaAdsAdSet.account_id.in_(account_ids))

            rows = query.limit(50).all()

            return [
                {
                    "adset_id": row.adset_id,
                    "adset_name": row.name,
                    "account_id": row.account_id,
                    "facility_name": row.account_name,
                    "campaign_id": row.campaign_id,
                    "status": row.status
                }
                for row in rows
            ]
        except Exception as e:
            logger.error(f"Error searching ad sets by name: {e}")
            return []

    # ----------------------------------------------------------------
    # Admission Attribution (Phase 2)
    # ----------------------------------------------------------------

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
                PowerDialerLead.created_time >= start_date,
                PowerDialerLead.created_time <= end_date,
                PowerDialerLead.campaign_id.isnot(None),
            )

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
                PowerDialerLead.created_time >= start_date,
                PowerDialerLead.created_time <= end_date,
                PowerDialerLead.ad_id.isnot(None),
            )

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
                PowerDialerLead.created_time >= start_date,
                PowerDialerLead.created_time <= end_date,
            )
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
